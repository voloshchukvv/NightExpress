//! HD44780 character LCD, 16×2 (LCD1602) or 20×4 (LCD2004), with an I2C backpack (a PCF8574 on
//! the back, pins GND, VCC, SDA, SCL). Added to the project by NightExpress ("Add module"); it is
//! yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c` up to 400 kHz. The backpack drives the display in
//! 4-bit mode: P0 = RS, P1 = RW, P2 = E, P3 = backlight, P4..P7 = D4..D7 (almost every backpack;
//! the display is only written to, RW stays low). Each I2C write takes longer than the 37 µs a
//! command needs, so only clearing the screen has to wait.
//!
//! The characters are those of the display's ROM (A00, the usual one): ASCII from space to "}",
//! but "\" is a yen sign there and "~" an arrow; "°" is there too. Anything else shows as "?";
//! '\u{0}'..'\u{7}' are the characters made with `create_char`.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::I2c;

/// The address of a PCF8574T backpack with A0..A2 open (the usual one).
pub const ADDRESS: u8 = 0x27;
/// The address of a PCF8574AT backpack with A0..A2 open.
pub const ADDRESS_A: u8 = 0x3F;

// What the backpack's outputs drive.
const RS: u8 = 1 << 0; // high: a character, low: a command
const EN: u8 = 1 << 2; // the display reads D4..D7 when E falls
const BACKLIGHT: u8 = 1 << 3;

// Commands (HD44780 datasheet, table 6).
const CLEAR: u8 = 0x01;
const HOME: u8 = 0x02;
const ENTRY_MODE: u8 = 0x04;
const ENTRY_INCREMENT: u8 = 0x02; // the cursor moves right after each character
const DISPLAY_CONTROL: u8 = 0x08;
const DISPLAY_ON: u8 = 0x04;
const CURSOR_ON: u8 = 0x02;
const BLINK_ON: u8 = 0x01;
const FUNCTION_SET: u8 = 0x20; // 4-bit interface
const TWO_LINES: u8 = 0x08; // also for 4 rows: they are two long lines
const SET_CGRAM: u8 = 0x40;
const SET_DDRAM: u8 = 0x80;

/// The ROM code of "?" and of "°".
const QUESTION: u8 = b'?';
const DEGREE: u8 = 0xDF;

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at 0x27 or 0x3F (wiring, power, address) or a bus error.
    Bus(E),
}

pub struct Lcd<I> {
    i2c: I,
    address: u8,
    columns: u8,
    rows: u8,
    backlight: u8, // BACKLIGHT or 0, sent with every write
    control: u8,   // DISPLAY_ON | CURSOR_ON | BLINK_ON as set
}

impl<I: I2c> Lcd<I> {
    /// A display of ``columns`` × ``rows`` characters (16, 2 or 20, 4) on the bus; nothing is
    /// sent until `init`.
    pub fn new(i2c: I, columns: u8, rows: u8) -> Self {
        Lcd { i2c, address: ADDRESS, columns, rows: rows.clamp(1, 4), backlight: BACKLIGHT, control: 0 }
    }

    /// The same at another address (A0..A2 bridged: 0x20..0x27, or 0x38..0x3F for a
    /// PCF8574AT); `init` then looks only there.
    pub fn with_address(i2c: I, address: u8, columns: u8, rows: u8) -> Self {
        let mut lcd = Self::new(i2c, columns, rows);
        lcd.address = address;
        lcd
    }

    /// Find the backpack (0x27, then 0x3F, unless an address was given), switch the display to
    /// 4-bit mode, clear it and switch it on with the backlight. ``delay_ms(n)`` must wait at
    /// least ``n`` milliseconds; the set-up takes about 60 ms. Returns the address.
    pub fn init(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<u8, Error<I::Error>> {
        delay_ms(50); // the display's own reset after power-up
        let candidates = if self.address == ADDRESS { [ADDRESS, ADDRESS_A] } else { [self.address; 2] };
        let mut answer = Ok(());
        for address in candidates {
            self.address = address;
            answer = self.i2c.write(address, &[self.backlight]).map_err(Error::Bus);
            if answer.is_ok() {
                break;
            }
        }
        answer?;
        // "Initializing by instruction" (datasheet, figure 24): whatever mode the display was
        // in, three times 8-bit mode, then 4-bit mode.
        self.nibble(0x3, 0)?;
        delay_ms(5);
        self.nibble(0x3, 0)?;
        delay_ms(1);
        self.nibble(0x3, 0)?;
        delay_ms(1);
        self.nibble(0x2, 0)?;
        self.command(FUNCTION_SET | TWO_LINES)?;
        self.control = DISPLAY_ON;
        self.command(DISPLAY_CONTROL | self.control)?;
        self.clear(&mut delay_ms)?;
        self.command(ENTRY_MODE | ENTRY_INCREMENT)?;
        Ok(self.address)
    }

    /// The address the backpack was found at.
    pub fn address(&self) -> u8 {
        self.address
    }

    pub fn columns(&self) -> u8 {
        self.columns
    }

    pub fn rows(&self) -> u8 {
        self.rows
    }

    /// Clear the screen and put the cursor at the top left; this takes the display 1.5 ms,
    /// which ``delay_ms`` waits.
    pub fn clear(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<(), Error<I::Error>> {
        self.command(CLEAR)?;
        delay_ms(2);
        Ok(())
    }

    /// Put the cursor at ``column``, ``row`` (from 0, the top left): the next character goes
    /// there.
    pub fn set_cursor(&mut self, column: u8, row: u8) -> Result<(), Error<I::Error>> {
        let row = row.min(self.rows - 1);
        let start = [0x00, 0x40, self.columns, 0x40 + self.columns][usize::from(row)];
        self.command(SET_DDRAM | (start + column.min(self.columns - 1)))
    }

    /// Text from the cursor on, to the right. There is no wrapping: what goes past the end of
    /// the row is lost (or shows on another row).
    pub fn print(&mut self, text: &str) -> Result<(), Error<I::Error>> {
        for ch in text.chars() {
            self.write(rom_code(ch), RS)?;
        }
        Ok(())
    }

    /// A whole number in decimal, from the cursor on.
    pub fn print_number(&mut self, value: i32) -> Result<(), Error<I::Error>> {
        let mut digits = [0u8; 11]; // "-2147483648"
        let text = format_number(value, &mut digits);
        self.print(text)
    }

    /// Make one of the eight characters of your own, '\u{0}'..'\u{7}': ``rows`` are its 8 rows
    /// from the top, the lowest 5 bits of each the pixels (bit 4 the left one). The cursor goes
    /// to the top left afterwards.
    pub fn create_char(&mut self, slot: u8, rows: [u8; 8]) -> Result<(), Error<I::Error>> {
        self.command(SET_CGRAM | ((slot & 0x07) << 3))?;
        for row in rows {
            self.write(row & 0x1F, RS)?;
        }
        self.set_cursor(0, 0)
    }

    /// Switch the backlight on and off (the jumper on the backpack must be on).
    pub fn set_backlight(&mut self, on: bool) -> Result<(), Error<I::Error>> {
        self.backlight = if on { BACKLIGHT } else { 0 };
        self.i2c.write(self.address, &[self.backlight]).map_err(Error::Bus)
    }

    /// Show the cursor as a line under the next character.
    pub fn set_cursor_visible(&mut self, visible: bool) -> Result<(), Error<I::Error>> {
        self.set_control(CURSOR_ON, visible)
    }

    /// Make the character at the cursor blink.
    pub fn set_blink(&mut self, blink: bool) -> Result<(), Error<I::Error>> {
        self.set_control(BLINK_ON, blink)
    }

    /// Hide the text and show it again (it stays in the display's memory).
    pub fn set_display_on(&mut self, on: bool) -> Result<(), Error<I::Error>> {
        self.set_control(DISPLAY_ON, on)
    }

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    fn set_control(&mut self, bit: u8, on: bool) -> Result<(), Error<I::Error>> {
        self.control = if on { self.control | bit } else { self.control & !bit };
        self.command(DISPLAY_CONTROL | self.control)
    }

    fn command(&mut self, command: u8) -> Result<(), Error<I::Error>> {
        self.write(command, 0)
    }

    /// One byte in two halves, high first, each with a pulse on E, in one I2C write.
    fn write(&mut self, byte: u8, mode: u8) -> Result<(), Error<I::Error>> {
        let high = (byte & 0xF0) | mode | self.backlight;
        let low = (byte << 4) | mode | self.backlight;
        self.i2c.write(self.address, &[high | EN, high, low | EN, low]).map_err(Error::Bus)
    }

    /// Only the high half (D4..D7): the steps of the set-up.
    fn nibble(&mut self, value: u8, mode: u8) -> Result<(), Error<I::Error>> {
        let bits = (value << 4) | mode | self.backlight;
        self.i2c.write(self.address, &[bits | EN, bits]).map_err(Error::Bus)
    }
}

/// The ROM code of a character (A00 ROM).
fn rom_code(ch: char) -> u8 {
    match ch {
        '\u{0}'..='\u{7}' => ch as u8,
        '°' => DEGREE,
        '\\' | '~' => QUESTION, // a yen sign and an arrow in this ROM
        ' '..='}' => ch as u8,
        _ => QUESTION,
    }
}

/// ``value`` in decimal, written into the end of ``buffer``.
fn format_number(value: i32, buffer: &mut [u8; 11]) -> &str {
    let mut at = buffer.len();
    let mut rest = value.unsigned_abs();
    loop {
        at -= 1;
        buffer[at] = b'0' + (rest % 10) as u8;
        rest /= 10;
        if rest == 0 {
            break;
        }
    }
    if value < 0 {
        at -= 1;
        buffer[at] = b'-';
    }
    core::str::from_utf8(&buffer[at..]).unwrap_or("")
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use embedded_hal::i2c::{ErrorKind, ErrorType, NoAcknowledgeSource, Operation};
    use std::vec::Vec;

    /// The backpack: every byte written to it, at its address; nothing answers at `missing`.
    #[derive(Default)]
    struct Bus {
        bytes: Vec<u8>,
        addresses: Vec<u8>,
        missing: Vec<u8>,
    }

    impl ErrorType for Bus {
        type Error = ErrorKind;
    }

    impl I2c for Bus {
        fn transaction(&mut self, address: u8, operations: &mut [Operation<'_>]) -> Result<(), ErrorKind> {
            if self.missing.contains(&address) {
                return Err(ErrorKind::NoAcknowledge(NoAcknowledgeSource::Address));
            }
            for operation in operations {
                if let Operation::Write(bytes) = operation {
                    self.bytes.extend_from_slice(bytes);
                    self.addresses.push(address);
                }
            }
            Ok(())
        }
    }

    /// What the display read: (RS, D4..D7) at each falling edge of E.
    fn nibbles(bus: &Bus) -> Vec<(bool, u8)> {
        bus.bytes
            .windows(2)
            .filter(|w| w[0] & EN != 0 && w[1] & EN == 0)
            .map(|w| (w[1] & RS != 0, w[1] >> 4))
            .collect()
    }

    /// The bytes after the four set-up nibbles, two nibbles each.
    fn bytes(bus: &Bus) -> Vec<(bool, u8)> {
        nibbles(bus)[4..].chunks(2).map(|n| (n[0].0, (n[0].1 << 4) | n[1].1)).collect()
    }

    fn lcd(columns: u8, rows: u8) -> Lcd<Bus> {
        let mut lcd = Lcd::new(Bus::default(), columns, rows);
        lcd.init(|_| {}).unwrap();
        lcd
    }

    #[test]
    fn init_switches_to_four_bits_and_clears() {
        let mut waited = 0;
        let mut lcd = Lcd::new(Bus::default(), 16, 2);
        assert_eq!(lcd.init(|ms| waited += ms).unwrap(), ADDRESS);
        assert!(waited >= 50 + 5 + 2);
        let n = nibbles(&lcd.i2c);
        assert_eq!(n[..4], [(false, 3), (false, 3), (false, 3), (false, 2)]);
        assert_eq!(bytes(&lcd.i2c), [(false, 0x28), (false, 0x0C), (false, 0x01), (false, 0x06)]);
        assert!(lcd.i2c.bytes.iter().all(|b| b & BACKLIGHT != 0));
    }

    #[test]
    fn the_pcf8574a_address_is_tried() {
        let bus = Bus { missing: std::vec![ADDRESS], ..Bus::default() };
        let mut lcd = Lcd::new(bus, 16, 2);
        assert_eq!(lcd.init(|_| {}).unwrap(), ADDRESS_A);
        let bus = Bus { missing: std::vec![0x27, 0x3F], ..Bus::default() };
        let mut lcd = Lcd::with_address(bus, 0x23, 16, 2);
        assert_eq!(lcd.init(|_| {}).unwrap(), 0x23);
        assert!(lcd.i2c.addresses.iter().all(|&a| a == 0x23));
    }

    #[test]
    fn text_and_numbers_are_characters() {
        let mut lcd = lcd(16, 2);
        lcd.i2c.bytes.clear();
        lcd.print("A°é").unwrap();
        lcd.print_number(-42).unwrap();
        let sent: Vec<(bool, u8)> = nibbles(&lcd.i2c).chunks(2).map(|n| (n[0].0, (n[0].1 << 4) | n[1].1)).collect();
        assert_eq!(sent, [(true, b'A'), (true, DEGREE), (true, b'?'), (true, b'-'), (true, b'4'), (true, b'2')]);
    }

    #[test]
    fn rows_start_where_the_display_keeps_them() {
        for (columns, rows, expected) in [(16, 2, [0x80, 0xC0, 0xC0, 0xC0]), (20, 4, [0x80, 0xC0, 0x94, 0xD4])] {
            let mut lcd = lcd(columns, rows);
            for row in 0..4 {
                lcd.i2c.bytes.clear();
                lcd.set_cursor(0, row).unwrap();
                let n = nibbles(&lcd.i2c);
                assert_eq!((n[0].1 << 4) | n[1].1, expected[usize::from(row)], "{columns}x{rows} row {row}");
            }
        }
        let mut lcd = lcd(16, 2);
        lcd.i2c.bytes.clear();
        lcd.set_cursor(3, 1).unwrap();
        assert_eq!(nibbles(&lcd.i2c), [(false, 0xC), (false, 0x3)]);
    }

    #[test]
    fn backlight_cursor_and_custom_characters() {
        let mut lcd = lcd(16, 2);
        lcd.set_backlight(false).unwrap();
        assert_eq!(*lcd.i2c.bytes.last().unwrap(), 0);
        lcd.i2c.bytes.clear();
        lcd.set_cursor_visible(true).unwrap();
        lcd.set_blink(true).unwrap();
        lcd.create_char(1, [0x1F; 8]).unwrap();
        let sent: Vec<(bool, u8)> = nibbles(&lcd.i2c).chunks(2).map(|n| (n[0].0, (n[0].1 << 4) | n[1].1)).collect();
        assert_eq!(sent[..3], [(false, 0x0E), (false, 0x0F), (false, 0x48)]);
        assert_eq!(sent[3..11], [(true, 0x1F); 8]);
        assert_eq!(sent[11], (false, 0x80));
        assert!(lcd.i2c.bytes.iter().all(|b| b & BACKLIGHT == 0));
        assert_eq!(rom_code('\u{1}'), 1);
    }
}
