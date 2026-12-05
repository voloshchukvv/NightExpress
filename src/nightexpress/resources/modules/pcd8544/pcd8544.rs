//! PCD8544 monochrome LCD, 84×48, over SPI: the Nokia 5110 / 3310 display, sold on a red (or
//! blue) board with pins RST, CE, DC, DIN, CLK, VCC, LIGHT (BL), GND. Added to the project by
//! NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::spi::SpiBus` (SPI mode 0, up to 4 MHz) and three `OutputPin`s
//! (CE, DC, RST). The display is only written to. Drawing changes a frame buffer in RAM (504
//! bytes); `flush` sends it to the display, so draw everything first, then flush once.
//! `true` is a dark pixel, `false` a light one.
//!
//! The backlight: on the red boards LIGHT to GND switches it on (on the blue ones LIGHT to
//! 3.3V); it is not controlled here.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::digital::OutputPin;
use embedded_hal::spi::SpiBus;

/// The size of the screen in pixels.
pub const WIDTH: u16 = 84;
pub const HEIGHT: u16 = 48;

/// The frame buffer: 6 banks of 8 rows, a byte a column in each bank, bit 0 the top row.
const BANKS: usize = HEIGHT as usize / 8;
const BUFFER_SIZE: usize = WIDTH as usize * BANKS;

/// The contrast `init` sets (the operating voltage, 0..=127). Too light: raise it; dark
/// rectangles instead of pixels: lower it. Red boards usually look right between 40 and 70.
pub const DEFAULT_CONTRAST: u8 = 0x31;

// Instructions (PCD8544 datasheet, table 1). Function set: power on, horizontal addressing.
const FUNCTION_SET: u8 = 0x20;
const EXTENDED: u8 = 0x01; // H = 1: the extended instruction set follows
// Basic set (H = 0).
const DISPLAY_NORMAL: u8 = 0x0C;
const DISPLAY_INVERSE: u8 = 0x0D;
const SET_Y: u8 = 0x40; // the bank, 0..=5
const SET_X: u8 = 0x80; // the column, 0..=83
// Extended set (H = 1).
const TEMPERATURE: u8 = 0x04; // temperature coefficient 0
const BIAS: u8 = 0x14; // bias system 4: the 1:48 multiplex of this display
const SET_VOP: u8 = 0x80; // | contrast

#[derive(Debug)]
pub enum Error<S, P> {
    /// The SPI bus failed.
    Spi(S),
    /// Setting CE, DC or RST failed.
    Pin(P),
}

pub struct Pcd8544<SPI, CS, DC, RST> {
    spi: SPI,
    cs: CS,
    dc: DC,
    rst: RST,
    buffer: [u8; BUFFER_SIZE],
    inverted: bool,
}

impl<SPI, CS, DC, RST, P> Pcd8544<SPI, CS, DC, RST>
where
    SPI: SpiBus,
    CS: OutputPin<Error = P>,
    DC: OutputPin<Error = P>,
    RST: OutputPin<Error = P>,
{
    /// The display on its own SPI bus (CLK and DIN wired, at most 4 MHz), with chip enable
    /// (CE), data/command (DC) and reset (RST) on GPIO outputs. Nothing is sent until `init`.
    pub fn new(spi: SPI, cs: CS, dc: DC, rst: RST) -> Self {
        Pcd8544 { spi, cs, dc, rst, buffer: [0; BUFFER_SIZE], inverted: false }
    }

    /// Reset the display and set it up with `DEFAULT_CONTRAST`, then clear the screen.
    /// ``delay_ms(n)`` must wait at least ``n`` milliseconds; the set-up takes about 20 ms.
    pub fn init(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<(), Error<SPI::Error, P>> {
        self.cs.set_high().map_err(Error::Pin)?;
        // RST must go low soon after power-up: until then the chip's state is undefined.
        self.rst.set_high().map_err(Error::Pin)?;
        delay_ms(1);
        self.rst.set_low().map_err(Error::Pin)?;
        delay_ms(10);
        self.rst.set_high().map_err(Error::Pin)?;
        delay_ms(5);
        self.commands(&[
            FUNCTION_SET | EXTENDED,
            SET_VOP | DEFAULT_CONTRAST,
            TEMPERATURE,
            BIAS,
            FUNCTION_SET,
            DISPLAY_NORMAL,
        ])?;
        self.inverted = false;
        self.clear();
        self.flush()
    }

    /// Set the contrast, 0..=127 (larger is darker); see `DEFAULT_CONTRAST`.
    pub fn set_contrast(&mut self, contrast: u8) -> Result<(), Error<SPI::Error, P>> {
        self.commands(&[FUNCTION_SET | EXTENDED, SET_VOP | contrast.min(0x7F), FUNCTION_SET])
    }

    /// Light pixels on a dark screen and back; the frame buffer stays as it is.
    pub fn set_inverted(&mut self, inverted: bool) -> Result<(), Error<SPI::Error, P>> {
        self.commands(&[if inverted { DISPLAY_INVERSE } else { DISPLAY_NORMAL }])?;
        self.inverted = inverted;
        Ok(())
    }

    pub fn is_inverted(&self) -> bool {
        self.inverted
    }

    /// Send the frame buffer to the display: everything drawn since the last flush appears.
    pub fn flush(&mut self) -> Result<(), Error<SPI::Error, P>> {
        let sent = self.send(&[SET_X, SET_Y]).and_then(|()| {
            // Horizontal addressing: after column 83 the display moves on to the next bank.
            self.dc.set_high().map_err(Error::Pin)?;
            self.spi.write(&self.buffer).map_err(Error::Spi)
        });
        let end = self.end();
        sent.and(end)
    }

    /// Make the whole frame buffer light.
    pub fn clear(&mut self) {
        self.buffer = [0; BUFFER_SIZE];
    }

    /// Whether the pixel is dark in the frame buffer; false outside the screen.
    pub fn get_pixel(&self, x: i32, y: i32) -> bool {
        match index(x, y) {
            Some((at, bit)) => self.buffer[at] & bit != 0,
            None => false,
        }
    }

    /// One pixel, dark (`true`) or light; nothing happens outside the screen.
    pub fn pixel(&mut self, x: i32, y: i32, on: bool) {
        if let Some((at, bit)) = index(x, y) {
            if on {
                self.buffer[at] |= bit;
            } else {
                self.buffer[at] &= !bit;
            }
        }
    }

    /// Fill a rectangle; the part outside the screen is cut off.
    pub fn fill_rect(&mut self, x: i32, y: i32, width: u16, height: u16, on: bool) {
        let (x0, y0) = (x.max(0), y.max(0));
        let x1 = (x + i32::from(width)).min(i32::from(WIDTH));
        let y1 = (y + i32::from(height)).min(i32::from(HEIGHT));
        for row in y0..y1 {
            for col in x0..x1 {
                self.pixel(col, row, on);
            }
        }
    }

    /// A horizontal line from (x, y) to the right.
    pub fn hline(&mut self, x: i32, y: i32, length: u16, on: bool) {
        self.fill_rect(x, y, length, 1, on);
    }

    /// A vertical line from (x, y) down.
    pub fn vline(&mut self, x: i32, y: i32, length: u16, on: bool) {
        self.fill_rect(x, y, 1, length, on);
    }

    /// The outline of a rectangle, one pixel thick.
    pub fn rect(&mut self, x: i32, y: i32, width: u16, height: u16, on: bool) {
        if width == 0 || height == 0 {
            return;
        }
        self.hline(x, y, width, on);
        self.hline(x, y + i32::from(height) - 1, width, on);
        self.vline(x, y, height, on);
        self.vline(x + i32::from(width) - 1, y, height, on);
    }

    /// A line between two points (Bresenham).
    pub fn line(&mut self, x0: i32, y0: i32, x1: i32, y1: i32, on: bool) {
        let (dx, dy) = ((x1 - x0).abs(), -(y1 - y0).abs());
        let (sx, sy) = (if x0 < x1 { 1 } else { -1 }, if y0 < y1 { 1 } else { -1 });
        let (mut x, mut y, mut error) = (x0, y0, dx + dy);
        loop {
            self.pixel(x, y, on);
            if x == x1 && y == y1 {
                return;
            }
            let twice = 2 * error;
            if twice >= dy {
                error += dy;
                x += sx;
            }
            if twice <= dx {
                error += dx;
                y += sy;
            }
        }
    }

    /// One character of the built-in 5×7 font (printable ASCII; anything else is drawn as "?")
    /// in a cell of 6×8 pixels times ``scale``: the glyph ``on``, the rest of the cell the
    /// opposite, so new text covers the old.
    pub fn draw_char(&mut self, x: i32, y: i32, ch: char, on: bool, scale: u8) {
        let scale = i32::from(scale.max(1));
        let glyph = glyph(ch);
        for col in 0..i32::from(CELL_WIDTH) * scale {
            for row in 0..i32::from(CELL_HEIGHT) * scale {
                let (c, r) = (col / scale, row / scale);
                let lit = c < 5 && r < 7 && glyph[c as usize] & (1 << r) != 0;
                self.pixel(x + col, y + row, lit == on);
            }
        }
    }

    /// A line of text from (x, y); returns the x where the next character would go. 14
    /// characters fit on a row, 6 rows on the screen (scale 1); what does not fit is cut off.
    pub fn draw_text(&mut self, x: i32, y: i32, text: &str, on: bool, scale: u8) -> i32 {
        let step = i32::from(CELL_WIDTH) * i32::from(scale.max(1));
        let mut at = x;
        for ch in text.chars() {
            if at >= i32::from(WIDTH) {
                break;
            }
            self.draw_char(at, y, ch, on, scale);
            at += step;
        }
        at
    }

    /// A whole number in decimal; returns the x after it, like `draw_text`.
    pub fn draw_number(&mut self, x: i32, y: i32, value: i32, on: bool, scale: u8) -> i32 {
        let mut digits = [0u8; 11]; // "-2147483648"
        let text = format_number(value, &mut digits);
        self.draw_text(x, y, text, on, scale)
    }

    /// Give the bus and the pins back.
    pub fn release(self) -> (SPI, CS, DC, RST) {
        (self.spi, self.cs, self.dc, self.rst)
    }

    /// Instructions (DC low), CE low for all of them.
    fn commands(&mut self, bytes: &[u8]) -> Result<(), Error<SPI::Error, P>> {
        let sent = self.send(bytes);
        let end = self.end(); // CE high again even when sending failed
        sent.and(end)
    }

    /// CE low and ``bytes`` as instructions, waiting until they are out: the display reads DC
    /// with the last bit of each byte, so DC may change only after that. CE stays low.
    fn send(&mut self, bytes: &[u8]) -> Result<(), Error<SPI::Error, P>> {
        self.cs.set_low().map_err(Error::Pin)?;
        self.dc.set_low().map_err(Error::Pin)?;
        self.spi.write(bytes).map_err(Error::Spi)?;
        self.spi.flush().map_err(Error::Spi)
    }

    /// Wait until everything is out, then CE high.
    fn end(&mut self) -> Result<(), Error<SPI::Error, P>> {
        let flushed = self.spi.flush().map_err(Error::Spi);
        let released = self.cs.set_high().map_err(Error::Pin);
        flushed.and(released)
    }
}

/// Where pixel (x, y) is in the frame buffer: the byte and the bit; None outside the screen.
fn index(x: i32, y: i32) -> Option<(usize, u8)> {
    if !(0..i32::from(WIDTH)).contains(&x) || !(0..i32::from(HEIGHT)).contains(&y) {
        return None;
    }
    Some(((y / 8) as usize * WIDTH as usize + x as usize, 1 << (y % 8)))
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

/// A character cell: 5×7 glyph plus a column and a row of space.
pub const CELL_WIDTH: u16 = 6;
pub const CELL_HEIGHT: u16 = 8;

fn glyph(ch: char) -> &'static [u8; 5] {
    let code = ch as u32;
    let index = if (0x20..0x7F).contains(&code) { code - 0x20 } else { u32::from(b'?') - 0x20 };
    &FONT[index as usize]
}

/// 5×7 font for ASCII 0x20..0x7E, made for NightExpress: five columns a character, bit 0 the
/// top row.
const FONT: [[u8; 5]; 95] = [
    [0x00, 0x00, 0x00, 0x00, 0x00], //
    [0x00, 0x00, 0x5F, 0x00, 0x00], // !
    [0x00, 0x07, 0x00, 0x07, 0x00], // "
    [0x14, 0x7F, 0x14, 0x7F, 0x14], // #
    [0x24, 0x2A, 0x7F, 0x2A, 0x12], // $
    [0x23, 0x13, 0x08, 0x64, 0x62], // %
    [0x36, 0x49, 0x55, 0x22, 0x50], // &
    [0x00, 0x04, 0x03, 0x00, 0x00], // quote
    [0x00, 0x1C, 0x22, 0x41, 0x00], // (
    [0x00, 0x41, 0x22, 0x1C, 0x00], // )
    [0x14, 0x08, 0x3E, 0x08, 0x14], // *
    [0x08, 0x08, 0x3E, 0x08, 0x08], // +
    [0x00, 0x50, 0x30, 0x00, 0x00], // ,
    [0x08, 0x08, 0x08, 0x08, 0x08], // -
    [0x00, 0x60, 0x60, 0x00, 0x00], // .
    [0x20, 0x10, 0x08, 0x04, 0x02], // /
    [0x3E, 0x51, 0x49, 0x45, 0x3E], // 0
    [0x00, 0x42, 0x7F, 0x40, 0x00], // 1
    [0x42, 0x61, 0x51, 0x49, 0x46], // 2
    [0x21, 0x41, 0x45, 0x4B, 0x31], // 3
    [0x18, 0x14, 0x12, 0x7F, 0x10], // 4
    [0x27, 0x45, 0x45, 0x45, 0x39], // 5
    [0x3C, 0x4A, 0x49, 0x49, 0x30], // 6
    [0x01, 0x71, 0x09, 0x05, 0x03], // 7
    [0x36, 0x49, 0x49, 0x49, 0x36], // 8
    [0x06, 0x49, 0x49, 0x29, 0x1E], // 9
    [0x00, 0x36, 0x36, 0x00, 0x00], // :
    [0x00, 0x56, 0x36, 0x00, 0x00], // ;
    [0x08, 0x14, 0x22, 0x41, 0x00], // <
    [0x14, 0x14, 0x14, 0x14, 0x14], // =
    [0x00, 0x41, 0x22, 0x14, 0x08], // >
    [0x02, 0x01, 0x51, 0x09, 0x06], // ?
    [0x32, 0x49, 0x79, 0x41, 0x3E], // @
    [0x7E, 0x09, 0x09, 0x09, 0x7E], // A
    [0x7F, 0x49, 0x49, 0x49, 0x36], // B
    [0x3E, 0x41, 0x41, 0x41, 0x22], // C
    [0x7F, 0x41, 0x41, 0x22, 0x1C], // D
    [0x7F, 0x49, 0x49, 0x49, 0x41], // E
    [0x7F, 0x09, 0x09, 0x09, 0x01], // F
    [0x3E, 0x41, 0x49, 0x49, 0x7A], // G
    [0x7F, 0x08, 0x08, 0x08, 0x7F], // H
    [0x00, 0x41, 0x7F, 0x41, 0x00], // I
    [0x20, 0x40, 0x41, 0x3F, 0x01], // J
    [0x7F, 0x08, 0x14, 0x22, 0x41], // K
    [0x7F, 0x40, 0x40, 0x40, 0x40], // L
    [0x7F, 0x02, 0x0C, 0x02, 0x7F], // M
    [0x7F, 0x04, 0x08, 0x10, 0x7F], // N
    [0x3E, 0x41, 0x41, 0x41, 0x3E], // O
    [0x7F, 0x09, 0x09, 0x09, 0x06], // P
    [0x3E, 0x41, 0x51, 0x21, 0x5E], // Q
    [0x7F, 0x09, 0x19, 0x29, 0x46], // R
    [0x46, 0x49, 0x49, 0x49, 0x31], // S
    [0x01, 0x01, 0x7F, 0x01, 0x01], // T
    [0x3F, 0x40, 0x40, 0x40, 0x3F], // U
    [0x1F, 0x20, 0x40, 0x20, 0x1F], // V
    [0x3F, 0x40, 0x38, 0x40, 0x3F], // W
    [0x63, 0x14, 0x08, 0x14, 0x63], // X
    [0x07, 0x08, 0x70, 0x08, 0x07], // Y
    [0x61, 0x51, 0x49, 0x45, 0x43], // Z
    [0x00, 0x7F, 0x41, 0x41, 0x00], // [
    [0x02, 0x04, 0x08, 0x10, 0x20], // backslash
    [0x00, 0x41, 0x41, 0x7F, 0x00], // ]
    [0x04, 0x02, 0x01, 0x02, 0x04], // ^
    [0x40, 0x40, 0x40, 0x40, 0x40], // _
    [0x00, 0x01, 0x02, 0x04, 0x00], // `
    [0x20, 0x54, 0x54, 0x54, 0x78], // a
    [0x7F, 0x48, 0x44, 0x44, 0x38], // b
    [0x38, 0x44, 0x44, 0x44, 0x20], // c
    [0x38, 0x44, 0x44, 0x48, 0x7F], // d
    [0x38, 0x54, 0x54, 0x54, 0x18], // e
    [0x08, 0x7E, 0x09, 0x01, 0x02], // f
    [0x0C, 0x52, 0x52, 0x52, 0x3E], // g
    [0x7F, 0x08, 0x04, 0x04, 0x78], // h
    [0x00, 0x44, 0x7D, 0x40, 0x00], // i
    [0x20, 0x40, 0x44, 0x3D, 0x00], // j
    [0x7F, 0x10, 0x28, 0x44, 0x00], // k
    [0x00, 0x41, 0x7F, 0x40, 0x00], // l
    [0x7C, 0x04, 0x18, 0x04, 0x78], // m
    [0x7C, 0x08, 0x04, 0x04, 0x78], // n
    [0x38, 0x44, 0x44, 0x44, 0x38], // o
    [0x7C, 0x14, 0x14, 0x14, 0x08], // p
    [0x08, 0x14, 0x14, 0x18, 0x7C], // q
    [0x7C, 0x08, 0x04, 0x04, 0x08], // r
    [0x48, 0x54, 0x54, 0x54, 0x20], // s
    [0x04, 0x3F, 0x44, 0x40, 0x20], // t
    [0x3C, 0x40, 0x40, 0x20, 0x7C], // u
    [0x1C, 0x20, 0x40, 0x20, 0x1C], // v
    [0x3C, 0x40, 0x30, 0x40, 0x3C], // w
    [0x44, 0x28, 0x10, 0x28, 0x44], // x
    [0x0C, 0x50, 0x50, 0x50, 0x3C], // y
    [0x44, 0x64, 0x54, 0x4C, 0x44], // z
    [0x00, 0x08, 0x36, 0x41, 0x00], // {
    [0x00, 0x00, 0x7F, 0x00, 0x00], // |
    [0x00, 0x41, 0x36, 0x08, 0x00], // }
    [0x08, 0x04, 0x08, 0x10, 0x08], // ~
];

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use core::convert::Infallible;
    use std::cell::RefCell;
    use std::rc::Rc;
    use std::vec::Vec;

    /// What the display saw: each byte with the DC level, only while CE was low.
    #[derive(Default)]
    struct Wire {
        cs_low: bool,
        dc_high: bool,
        bytes: Vec<(bool, u8)>, // (data, byte); data = DC high
        resets: u32,
        fail_write: bool,
    }

    type Shared = Rc<RefCell<Wire>>;

    struct Bus(Shared);
    struct Pin(Shared, &'static str);

    impl embedded_hal::spi::ErrorType for Bus {
        type Error = embedded_hal::spi::ErrorKind;
    }

    impl SpiBus for Bus {
        fn read(&mut self, _words: &mut [u8]) -> Result<(), Self::Error> {
            Ok(())
        }
        fn write(&mut self, words: &[u8]) -> Result<(), Self::Error> {
            let mut wire = self.0.borrow_mut();
            if wire.fail_write {
                return Err(embedded_hal::spi::ErrorKind::Other);
            }
            assert!(wire.cs_low, "a byte sent with CE high");
            let data = wire.dc_high;
            wire.bytes.extend(words.iter().map(|&b| (data, b)));
            Ok(())
        }
        fn transfer(&mut self, _read: &mut [u8], write: &[u8]) -> Result<(), Self::Error> {
            self.write(write)
        }
        fn transfer_in_place(&mut self, _words: &mut [u8]) -> Result<(), Self::Error> {
            Ok(())
        }
        fn flush(&mut self) -> Result<(), Self::Error> {
            Ok(())
        }
    }

    impl embedded_hal::digital::ErrorType for Pin {
        type Error = Infallible;
    }

    impl OutputPin for Pin {
        fn set_low(&mut self) -> Result<(), Infallible> {
            let mut wire = self.0.borrow_mut();
            match self.1 {
                "cs" => wire.cs_low = true,
                "dc" => wire.dc_high = false,
                _ => wire.resets += 1,
            }
            Ok(())
        }
        fn set_high(&mut self) -> Result<(), Infallible> {
            let mut wire = self.0.borrow_mut();
            match self.1 {
                "cs" => wire.cs_low = false,
                "dc" => wire.dc_high = true,
                _ => {}
            }
            Ok(())
        }
    }

    fn display() -> (Pcd8544<Bus, Pin, Pin, Pin>, Shared) {
        let wire: Shared = Rc::default();
        let d = Pcd8544::new(
            Bus(wire.clone()),
            Pin(wire.clone(), "cs"),
            Pin(wire.clone(), "dc"),
            Pin(wire.clone(), "rst"),
        );
        (d, wire)
    }

    fn instructions(wire: &Shared) -> Vec<u8> {
        wire.borrow().bytes.iter().filter(|(data, _)| !data).map(|&(_, b)| b).collect()
    }

    fn data(wire: &Shared) -> Vec<u8> {
        wire.borrow().bytes.iter().filter(|(data, _)| *data).map(|&(_, b)| b).collect()
    }

    #[test]
    fn init_resets_sets_up_and_clears() {
        let (mut d, wire) = display();
        let mut waited = 0;
        d.init(|ms| waited += ms).unwrap();
        assert_eq!(wire.borrow().resets, 1);
        assert!(waited >= 10);
        assert_eq!(
            instructions(&wire),
            [0x21, 0x80 | DEFAULT_CONTRAST, 0x04, 0x14, 0x20, 0x0C, 0x80, 0x40]
        );
        assert_eq!(data(&wire), [0u8; 504]);
        assert!(!wire.borrow().cs_low, "CE released");
    }

    #[test]
    fn pixels_land_in_their_bank_and_bit() {
        let (mut d, wire) = display();
        d.pixel(0, 0, true);
        d.pixel(83, 47, true);
        d.pixel(5, 10, true); // bank 1, bit 2
        d.pixel(-1, 0, true); // outside: ignored
        d.pixel(84, 0, true);
        d.pixel(0, 48, true);
        assert!(d.get_pixel(5, 10) && !d.get_pixel(5, 11) && !d.get_pixel(-1, 0));
        d.flush().unwrap();
        let sent = data(&wire);
        assert_eq!(sent.len(), 504);
        assert_eq!(sent[0], 0x01);
        assert_eq!(sent[503], 0x80);
        assert_eq!(sent[84 + 5], 0x04);
        assert_eq!(sent.iter().filter(|&&b| b != 0).count(), 3);
        d.pixel(5, 10, false);
        assert!(!d.get_pixel(5, 10));
    }

    #[test]
    fn shapes_are_cut_at_the_edges() {
        let (mut d, _) = display();
        d.fill_rect(80, 44, 10, 10, true);
        assert!(d.get_pixel(83, 47) && d.get_pixel(80, 44) && !d.get_pixel(79, 44));
        d.clear();
        d.rect(0, 0, 84, 48, true);
        assert!(d.get_pixel(0, 0) && d.get_pixel(83, 0) && d.get_pixel(0, 47) && d.get_pixel(83, 47));
        assert!(!d.get_pixel(1, 1));
        d.clear();
        d.line(0, 0, 3, 3, true);
        assert!((0..4).all(|i| d.get_pixel(i, i)));
        assert!(!d.get_pixel(1, 0));
    }

    #[test]
    fn a_character_on_a_bank_is_its_glyph() {
        let (mut d, wire) = display();
        d.fill_rect(0, 8, 12, 8, true); // dark under the text: the cell covers it
        let next = d.draw_text(0, 8, "A", true, 1);
        assert_eq!(next, 6);
        d.flush().unwrap();
        let sent = data(&wire);
        assert_eq!(&sent[84..89], glyph('A'));
        assert_eq!(sent[89], 0x00); // the space column of the cell
        assert_eq!(sent[90], 0xFF); // past the cell: untouched
    }

    #[test]
    fn light_text_and_scaled_text() {
        let (mut d, _) = display();
        d.draw_char(0, 0, '|', false, 2);
        // '|' is column 2 lit: light pixels there, dark elsewhere in the 12×16 cell.
        assert!(!d.get_pixel(4, 0) && !d.get_pixel(5, 13));
        assert!(d.get_pixel(0, 0) && d.get_pixel(11, 15) && !d.get_pixel(12, 0));
    }

    #[test]
    fn numbers() {
        let mut buffer = [0u8; 11];
        assert_eq!(format_number(0, &mut buffer), "0");
        assert_eq!(format_number(-42, &mut buffer), "-42");
        assert_eq!(format_number(i32::MIN, &mut buffer), "-2147483648");
        let (mut d, _) = display();
        assert_eq!(d.draw_number(0, 0, -42, true, 1), 18);
        assert_eq!(d.draw_text(80, 0, "abc", true, 1), 86); // cut after the first
    }

    #[test]
    fn contrast_and_inversion() {
        let (mut d, wire) = display();
        d.set_contrast(200).unwrap();
        d.set_inverted(true).unwrap();
        assert!(d.is_inverted());
        d.set_inverted(false).unwrap();
        assert_eq!(instructions(&wire), [0x21, 0xFF, 0x20, 0x0D, 0x0C]);
        assert!(data(&wire).is_empty());
    }

    #[test]
    fn failed_inversion_preserves_the_last_confirmed_state_and_releases_ce() {
        let (mut d, wire) = display();
        wire.borrow_mut().fail_write = true;
        assert!(d.set_inverted(true).is_err());
        assert!(!d.is_inverted());
        assert!(!wire.borrow().cs_low);
        wire.borrow_mut().fail_write = false;
        d.set_inverted(true).unwrap();
        assert!(d.is_inverted());
    }

    #[test]
    fn unknown_characters_are_question_marks() {
        assert_eq!(glyph('é'), glyph('?'));
        assert_eq!(glyph('\n'), glyph('?'));
    }
}
