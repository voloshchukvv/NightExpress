//! SSD1306 / SH1106 monochrome OLED over I2C: the 0.96" (128×64) and 0.91" (128×32) modules with
//! an SSD1306, the 1.3" (128×64) ones with an SH1106; pins GND, VCC, SCL, SDA. Added to the
//! project by NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c`. Drawing changes a frame buffer in RAM (1 KB);
//! `flush` sends it to the display, so draw everything first, then flush once. `true` is a lit
//! pixel, `false` a dark one.
//!
//! Which chip: the 0.96" modules almost always have an SSD1306, the 1.3" ones an SH1106. With the
//! wrong one the picture is shifted by two pixels and a stripe of noise shows at an edge.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::I2c;

/// The address of most modules (the resistor on the back at "0x78", the address shifted left).
pub const ADDRESS: u8 = 0x3C;
/// The other address ("0x7A" on the back).
pub const ADDRESS_ALT: u8 = 0x3D;

/// The width of the picture in pixels.
pub const WIDTH: u16 = 128;
/// The frame buffer holds the tallest panel: 8 pages of 8 rows, a byte a column in each page,
/// bit 0 the top row.
const MAX_PAGES: usize = 8;
const BUFFER_SIZE: usize = WIDTH as usize * MAX_PAGES;

/// The contrast `init` sets (0..=255).
pub const DEFAULT_CONTRAST: u8 = 0xCF;

// Commands (SSD1306 datasheet, chapter 9; the SH1106 understands the same ones used here).
const DISPLAY_OFF: u8 = 0xAE;
const DISPLAY_ON: u8 = 0xAF;
const CLOCK_DIVIDE: u8 = 0xD5;
const MULTIPLEX: u8 = 0xA8;
const DISPLAY_OFFSET: u8 = 0xD3;
const START_LINE: u8 = 0x40;
const CHARGE_PUMP: u8 = 0x8D; // SSD1306 only
const DC_DC: u8 = 0xAD; // SH1106 only
const MEMORY_MODE: u8 = 0x20; // SSD1306 only
const SEGMENT_NORMAL: u8 = 0xA0;
const SEGMENT_REMAP: u8 = 0xA1; // column 127 is SEG0: the picture is not mirrored
const COM_NORMAL: u8 = 0xC0;
const COM_REMAP: u8 = 0xC8; // scan from the bottom: the picture is not upside down
const COM_PINS: u8 = 0xDA;
const CONTRAST: u8 = 0x81;
const PRECHARGE: u8 = 0xD9;
const VCOMH: u8 = 0xDB;
const RESUME: u8 = 0xA4; // show the memory (not all pixels on)
const NORMAL: u8 = 0xA6;
const INVERSE: u8 = 0xA7;
const SCROLL_OFF: u8 = 0x2E;
const PAGE: u8 = 0xB0; // | page
const COLUMN_LOW: u8 = 0x00; // | low nibble of the column
const COLUMN_HIGH: u8 = 0x10; // | high nibble

// The first byte of every I2C write: what the rest of it is.
const COMMANDS: u8 = 0x00;
const DATA: u8 = 0x40;

/// The chip and the size of the panel.
#[allow(non_camel_case_types)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Panel {
    /// SSD1306, 128×64: the 0.96" modules.
    Ssd1306_128x64,
    /// SSD1306, 128×32: the 0.91" modules.
    Ssd1306_128x32,
    /// SH1106, 128×64 (its memory is 132 columns wide, the panel in the middle): the 1.3"
    /// modules.
    Sh1106_128x64,
}

impl Panel {
    pub fn height(self) -> u16 {
        match self {
            Panel::Ssd1306_128x32 => 32,
            _ => 64,
        }
    }

    fn pages(self) -> usize {
        usize::from(self.height() / 8)
    }

    /// The first column of the panel in the chip's memory.
    fn column_offset(self) -> u8 {
        match self {
            Panel::Sh1106_128x64 => 2,
            _ => 0,
        }
    }
}

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at 0x3C or 0x3D (wiring, power) or a bus error.
    Bus(E),
}

pub struct Ssd1306<I> {
    i2c: I,
    address: u8,
    panel: Panel,
    buffer: [u8; BUFFER_SIZE],
    inverted: bool,
}

impl<I: I2c> Ssd1306<I> {
    /// The display on the bus; nothing is sent until `init`.
    pub fn new(i2c: I, panel: Panel) -> Self {
        Ssd1306 { i2c, address: ADDRESS, panel, buffer: [0; BUFFER_SIZE], inverted: false }
    }

    /// Find the display (0x3C, then 0x3D), set it up, clear the screen and switch it on.
    /// ``delay_ms(n)`` must wait at least ``n`` milliseconds: the module's own supply needs
    /// about 50 ms after power-up. Returns the address the display answered at.
    pub fn init(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<u8, Error<I::Error>> {
        delay_ms(50);
        let mut answer = Ok(());
        for address in [ADDRESS, ADDRESS_ALT] {
            self.address = address;
            answer = self.commands(&[DISPLAY_OFF]);
            if answer.is_ok() {
                break;
            }
        }
        answer?;
        let height = self.panel.height() as u8;
        let com_pins = if height == 32 { 0x02 } else { 0x12 };
        #[rustfmt::skip]
        let setup = [
            CLOCK_DIVIDE, 0x80,
            MULTIPLEX, height - 1,
            DISPLAY_OFFSET, 0x00,
            START_LINE,
            SEGMENT_REMAP,
            COM_REMAP,
            COM_PINS, com_pins,
            CONTRAST, DEFAULT_CONTRAST,
            PRECHARGE, 0xF1,
            VCOMH, 0x40,
            SCROLL_OFF,
            RESUME,
            NORMAL,
        ];
        self.commands(&setup)?;
        match self.panel {
            // The SSD1306 makes its panel voltage with a charge pump, off after a reset; page
            // addressing, as the SH1106 always does.
            Panel::Ssd1306_128x64 | Panel::Ssd1306_128x32 => {
                self.commands(&[CHARGE_PUMP, 0x14, MEMORY_MODE, 0x02])?
            }
            Panel::Sh1106_128x64 => self.commands(&[DC_DC, 0x8B])?,
        }
        self.inverted = false;
        self.clear();
        self.flush()?;
        self.commands(&[DISPLAY_ON])?;
        delay_ms(100); // the panel voltage rises
        Ok(self.address)
    }

    pub fn width(&self) -> u16 {
        WIDTH
    }

    pub fn height(&self) -> u16 {
        self.panel.height()
    }

    /// The address the display was found at (0x3C or 0x3D).
    pub fn address(&self) -> u8 {
        self.address
    }

    /// Send the frame buffer to the display: everything drawn since the last flush appears.
    pub fn flush(&mut self) -> Result<(), Error<I::Error>> {
        let column = self.panel.column_offset();
        for page in 0..self.panel.pages() {
            self.commands(&[PAGE | page as u8, COLUMN_LOW | (column & 0x0F), COLUMN_HIGH | (column >> 4)])?;
            let mut out = [0u8; 1 + WIDTH as usize];
            out[0] = DATA;
            let start = page * WIDTH as usize;
            out[1..].copy_from_slice(&self.buffer[start..start + WIDTH as usize]);
            self.i2c.write(self.address, &out).map_err(Error::Bus)?;
        }
        Ok(())
    }

    /// The brightness, 0..=255.
    pub fn set_contrast(&mut self, contrast: u8) -> Result<(), Error<I::Error>> {
        self.commands(&[CONTRAST, contrast])
    }

    /// Dark pixels on a lit screen and back; the frame buffer stays as it is.
    pub fn set_inverted(&mut self, inverted: bool) -> Result<(), Error<I::Error>> {
        self.commands(&[if inverted { INVERSE } else { NORMAL }])?;
        self.inverted = inverted;
        Ok(())
    }

    pub fn is_inverted(&self) -> bool {
        self.inverted
    }

    /// Turn the picture by 180° (a module mounted upside down); flush again afterwards.
    pub fn set_flipped(&mut self, flipped: bool) -> Result<(), Error<I::Error>> {
        if flipped {
            self.commands(&[SEGMENT_NORMAL, COM_NORMAL])
        } else {
            self.commands(&[SEGMENT_REMAP, COM_REMAP])
        }
    }

    /// Switch the picture off (the panel draws almost nothing) and on.
    pub fn set_display_on(&mut self, on: bool) -> Result<(), Error<I::Error>> {
        self.commands(&[if on { DISPLAY_ON } else { DISPLAY_OFF }])
    }

    /// Make the whole frame buffer dark.
    pub fn clear(&mut self) {
        self.buffer = [0; BUFFER_SIZE];
    }

    /// Whether the pixel is lit in the frame buffer; false outside the screen.
    pub fn get_pixel(&self, x: i32, y: i32) -> bool {
        match self.index(x, y) {
            Some((at, bit)) => self.buffer[at] & bit != 0,
            None => false,
        }
    }

    /// One pixel, lit (`true`) or dark; nothing happens outside the screen.
    pub fn pixel(&mut self, x: i32, y: i32, on: bool) {
        if let Some((at, bit)) = self.index(x, y) {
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
        let y1 = (y + i32::from(height)).min(i32::from(self.height()));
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

    /// A line of text from (x, y); returns the x where the next character would go. 21
    /// characters fit on a row (scale 1); what does not fit is cut off.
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

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    /// Where pixel (x, y) is in the frame buffer: the byte and the bit; None outside the
    /// screen.
    fn index(&self, x: i32, y: i32) -> Option<(usize, u8)> {
        if !(0..i32::from(WIDTH)).contains(&x) || !(0..i32::from(self.height())).contains(&y) {
            return None;
        }
        Some(((y / 8) as usize * WIDTH as usize + x as usize, 1 << (y % 8)))
    }

    /// Commands in one write, at most 31 of them.
    fn commands(&mut self, bytes: &[u8]) -> Result<(), Error<I::Error>> {
        let mut out = [0u8; 32];
        out[0] = COMMANDS;
        out[1..=bytes.len()].copy_from_slice(bytes);
        self.i2c.write(self.address, &out[..=bytes.len()]).map_err(Error::Bus)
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
    use embedded_hal::i2c::{ErrorKind, ErrorType, NoAcknowledgeSource, Operation};
    use std::vec::Vec;

    /// What the display saw: each write with its address; nothing answers at `missing`.
    #[derive(Default)]
    struct Bus {
        writes: Vec<(u8, Vec<u8>)>,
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
                    self.writes.push((address, bytes.to_vec()));
                }
            }
            Ok(())
        }
    }

    fn commands(d: &Ssd1306<Bus>) -> Vec<u8> {
        d.i2c.writes.iter().filter(|(_, w)| w[0] == COMMANDS).flat_map(|(_, w)| w[1..].to_vec()).collect()
    }

    fn data(d: &Ssd1306<Bus>) -> Vec<u8> {
        d.i2c.writes.iter().filter(|(_, w)| w[0] == DATA).flat_map(|(_, w)| w[1..].to_vec()).collect()
    }

    #[test]
    fn init_finds_the_display_sets_it_up_and_clears_it() {
        let mut d = Ssd1306::new(Bus::default(), Panel::Ssd1306_128x64);
        let mut waited = 0;
        assert_eq!(d.init(|ms| waited += ms).unwrap(), ADDRESS);
        assert!(waited >= 50);
        let sent = commands(&d);
        assert_eq!(sent[0], DISPLAY_OFF);
        assert!(sent.windows(2).any(|w| w == [MULTIPLEX, 63]));
        assert!(sent.windows(2).any(|w| w == [CHARGE_PUMP, 0x14]));
        assert!(sent.windows(2).any(|w| w == [COM_PINS, 0x12]));
        assert_eq!(*sent.last().unwrap(), DISPLAY_ON);
        assert_eq!(data(&d), [0u8; 1024]);
    }

    #[test]
    fn the_second_address_is_tried() {
        let bus = Bus { missing: std::vec![ADDRESS], ..Bus::default() };
        let mut d = Ssd1306::new(bus, Panel::Ssd1306_128x64);
        assert_eq!(d.init(|_| {}).unwrap(), ADDRESS_ALT);
        assert!(d.i2c.writes.iter().all(|(a, _)| *a == ADDRESS_ALT));
        let bus = Bus { missing: std::vec![ADDRESS, ADDRESS_ALT], ..Bus::default() };
        assert!(Ssd1306::new(bus, Panel::Ssd1306_128x64).init(|_| {}).is_err());
    }

    #[test]
    fn a_short_panel_has_four_pages() {
        let mut d = Ssd1306::new(Bus::default(), Panel::Ssd1306_128x32);
        d.init(|_| {}).unwrap();
        let sent = commands(&d);
        assert!(sent.windows(2).any(|w| w == [MULTIPLEX, 31]));
        assert!(sent.windows(2).any(|w| w == [COM_PINS, 0x02]));
        assert_eq!(data(&d).len(), 512);
        d.pixel(0, 32, true); // below the panel: ignored
        assert!(!d.get_pixel(0, 32));
        assert_eq!(d.height(), 32);
    }

    #[test]
    fn the_sh1106_starts_at_column_two_without_a_charge_pump() {
        let mut d = Ssd1306::new(Bus::default(), Panel::Sh1106_128x64);
        d.init(|_| {}).unwrap();
        let sent = commands(&d);
        assert!(!sent.windows(2).any(|w| w == [CHARGE_PUMP, 0x14]));
        assert!(sent.windows(2).any(|w| w == [DC_DC, 0x8B]));
        d.i2c.writes.clear();
        d.flush().unwrap();
        assert_eq!(d.i2c.writes[0].1, [COMMANDS, PAGE, COLUMN_LOW | 2, COLUMN_HIGH]);
        assert_eq!(d.i2c.writes[2].1[..2], [COMMANDS, PAGE | 1]);
    }

    #[test]
    fn pixels_land_in_their_page_and_bit() {
        let mut d = Ssd1306::new(Bus::default(), Panel::Ssd1306_128x64);
        d.pixel(0, 0, true);
        d.pixel(127, 63, true);
        d.pixel(5, 10, true); // page 1, bit 2
        d.pixel(-1, 0, true);
        d.pixel(128, 0, true);
        assert!(d.get_pixel(5, 10) && !d.get_pixel(5, 11));
        d.flush().unwrap();
        let sent = data(&d);
        assert_eq!(sent.len(), 1024);
        assert_eq!(sent[0], 0x01);
        assert_eq!(sent[1023], 0x80);
        assert_eq!(sent[128 + 5], 0x04);
        assert_eq!(sent.iter().filter(|&&b| b != 0).count(), 3);
        // One write a page: the control byte and 128 columns.
        assert!(d.i2c.writes.iter().filter(|(_, w)| w[0] == DATA).all(|(_, w)| w.len() == 129));
    }

    #[test]
    fn text_covers_its_cell() {
        let mut d = Ssd1306::new(Bus::default(), Panel::Ssd1306_128x64);
        d.fill_rect(0, 8, 12, 8, true);
        assert_eq!(d.draw_text(0, 8, "A", true, 1), 6);
        let base = 128;
        assert_eq!(&d.buffer[base..base + 5], glyph('A'));
        assert_eq!(d.buffer[base + 5], 0x00);
        assert_eq!(d.buffer[base + 6], 0xFF);
        assert_eq!(d.draw_number(0, 0, -42, true, 2), 36);
        assert_eq!(d.draw_text(124, 0, "abc", true, 1), 130);
    }

    #[test]
    fn contrast_inversion_and_flip() {
        let mut d = Ssd1306::new(Bus::default(), Panel::Ssd1306_128x64);
        d.set_contrast(10).unwrap();
        d.set_inverted(true).unwrap();
        assert!(d.is_inverted());
        d.set_flipped(true).unwrap();
        assert_eq!(commands(&d), [CONTRAST, 10, INVERSE, SEGMENT_NORMAL, COM_NORMAL]);
    }

    #[test]
    fn numbers() {
        let mut buffer = [0u8; 11];
        assert_eq!(format_number(0, &mut buffer), "0");
        assert_eq!(format_number(i32::MIN, &mut buffer), "-2147483648");
        assert_eq!(glyph('é'), glyph('?'));
    }
}
