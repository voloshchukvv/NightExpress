//! MAX7219 8×8 LED matrices over SPI: one, or several in a chain (the "4 in 1" FC-16 modules,
//! 32×8, pins VCC, GND, DIN, CS, CLK). Added to the project by NightExpress ("Add module"); it
//! is yours to change (0BSD).
//!
//! Works with any `embedded_hal::spi::SpiBus` (up to 10 MHz) and an `OutputPin` for CS: the
//! matrices take what is sent while CS is low and show it when CS goes high. Drawing changes a
//! frame buffer in RAM (8 bytes a matrix); `flush` sends it, so draw everything first, then
//! flush once. `true` is a lit LED. The matrix at DIN is the rightmost one.
//!
//! Which layout: on the FC-16 modules (SMD chips under the matrices) each register of a chip is a
//! row; on the single modules with a DIP chip it is a column. With the wrong `Layout` the picture
//! is mirrored or turned; a module mounted upside down: `set_flipped(true)`.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::digital::OutputPin;
use embedded_hal::spi::SpiBus;

/// The height of the picture: one matrix.
pub const HEIGHT: u16 = 8;

/// The brightness `init` sets (0..=15).
pub const DEFAULT_INTENSITY: u8 = 2;

// Registers (MAX7219 datasheet, table 2); 1..=8 are the digits.
const DECODE_MODE: u8 = 0x09;
const INTENSITY: u8 = 0x0A;
const SCAN_LIMIT: u8 = 0x0B;
const SHUTDOWN: u8 = 0x0C;
const DISPLAY_TEST: u8 = 0x0F;

/// How a chip's LEDs are wired to its registers.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Layout {
    /// FC-16 (most "4 in 1" modules): digit 1 the top row, bit 0 the left column.
    Fc16,
    /// The single modules with a DIP chip: digit 1 the left column, bit 0 the top row.
    Generic,
}

#[derive(Debug)]
pub enum Error<S, P> {
    /// The SPI bus failed.
    Spi(S),
    /// Setting CS failed.
    Pin(P),
}

pub struct Max7219<SPI, CS, const N: usize> {
    spi: SPI,
    cs: CS,
    layout: Layout,
    flipped: bool,
    buffer: [[u8; 8]; N], // [matrix, from DIN][digit register - 1]
}

impl<SPI, CS, P, const N: usize> Max7219<SPI, CS, N>
where
    SPI: SpiBus,
    CS: OutputPin<Error = P>,
{
    /// ``N`` matrices in a chain on their own SPI bus (CLK and DIN wired), CS on a GPIO output.
    /// Nothing is sent until `init`.
    pub fn new(spi: SPI, cs: CS, layout: Layout) -> Self {
        Max7219 { spi, cs, layout, flipped: false, buffer: [[0; 8]; N] }
    }

    /// Set the chips up (no digit decoding, all 8 digits, `DEFAULT_INTENSITY`), clear them and
    /// switch them on.
    pub fn init(&mut self) -> Result<(), Error<SPI::Error, P>> {
        self.cs.set_high().map_err(Error::Pin)?;
        self.all(SHUTDOWN, 0)?;
        self.all(DISPLAY_TEST, 0)?;
        self.all(DECODE_MODE, 0)?;
        self.all(SCAN_LIMIT, 7)?;
        self.all(INTENSITY, DEFAULT_INTENSITY)?;
        self.clear();
        self.flush()?;
        self.all(SHUTDOWN, 1)
    }

    /// The width of the picture: 8 a matrix.
    pub fn width(&self) -> u16 {
        8 * N as u16
    }

    pub fn height(&self) -> u16 {
        HEIGHT
    }

    /// The brightness of every LED, 0..=15.
    pub fn set_intensity(&mut self, intensity: u8) -> Result<(), Error<SPI::Error, P>> {
        self.all(INTENSITY, intensity.min(15))
    }

    /// Turn the picture by 180° (a module mounted upside down); flush again afterwards.
    pub fn set_flipped(&mut self, flipped: bool) {
        self.flipped = flipped;
    }

    /// Switch the LEDs off (the picture is kept) and on.
    pub fn set_display_on(&mut self, on: bool) -> Result<(), Error<SPI::Error, P>> {
        self.all(SHUTDOWN, u8::from(on))
    }

    /// Send the frame buffer: everything drawn since the last flush appears.
    pub fn flush(&mut self) -> Result<(), Error<SPI::Error, P>> {
        for digit in 0..8 {
            let rows = self.buffer.map(|matrix| matrix[digit]);
            self.frame(|matrix| (digit as u8 + 1, rows[matrix]))?;
        }
        Ok(())
    }

    /// Make the whole frame buffer dark.
    pub fn clear(&mut self) {
        self.buffer = [[0; 8]; N];
    }

    /// Whether the LED is lit in the frame buffer; false outside the picture.
    pub fn get_pixel(&self, x: i32, y: i32) -> bool {
        match self.index(x, y) {
            Some((matrix, digit, bit)) => self.buffer[matrix][digit] & bit != 0,
            None => false,
        }
    }

    /// One LED, lit (`true`) or dark; nothing happens outside the picture.
    pub fn pixel(&mut self, x: i32, y: i32, on: bool) {
        if let Some((matrix, digit, bit)) = self.index(x, y) {
            if on {
                self.buffer[matrix][digit] |= bit;
            } else {
                self.buffer[matrix][digit] &= !bit;
            }
        }
    }

    /// Fill a rectangle; the part outside the picture is cut off.
    pub fn fill_rect(&mut self, x: i32, y: i32, width: u16, height: u16, on: bool) {
        let (x0, y0) = (x.max(0), y.max(0));
        let x1 = (x + i32::from(width)).min(i32::from(self.width()));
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

    /// The outline of a rectangle, one LED thick.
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
    /// in a cell of 6×8: the glyph ``on``, the rest of the cell the opposite, so new text covers
    /// the old. ``x`` may be outside the picture: text can scroll in and out.
    pub fn draw_char(&mut self, x: i32, y: i32, ch: char, on: bool) {
        let glyph = glyph(ch);
        for col in 0..i32::from(CELL_WIDTH) {
            for row in 0..i32::from(CELL_HEIGHT) {
                let lit = col < 5 && row < 7 && glyph[col as usize] & (1 << row) != 0;
                self.pixel(x + col, y + row, lit == on);
            }
        }
    }

    /// A line of text from (x, y); returns the x where the next character would go. Five
    /// characters fit on a chain of four matrices; for a longer text move ``x`` a little on
    /// every frame (see `text_width`).
    pub fn draw_text(&mut self, x: i32, y: i32, text: &str, on: bool) -> i32 {
        let mut at = x;
        for ch in text.chars() {
            if at >= i32::from(self.width()) {
                break;
            }
            if at + i32::from(CELL_WIDTH) > 0 {
                self.draw_char(at, y, ch, on);
            }
            at += i32::from(CELL_WIDTH);
        }
        at
    }

    /// A whole number in decimal; returns the x after it, like `draw_text`.
    pub fn draw_number(&mut self, x: i32, y: i32, value: i32, on: bool) -> i32 {
        let mut digits = [0u8; 11]; // "-2147483648"
        let text = format_number(value, &mut digits);
        self.draw_text(x, y, text, on)
    }

    /// Give the bus and the pin back.
    pub fn release(self) -> (SPI, CS) {
        (self.spi, self.cs)
    }

    /// Where LED (x, y) is: the matrix (from DIN), the digit register (from 0) and the bit;
    /// None outside the picture.
    fn index(&self, x: i32, y: i32) -> Option<(usize, usize, u8)> {
        let width = i32::from(self.width());
        if !(0..width).contains(&x) || !(0..i32::from(HEIGHT)).contains(&y) {
            return None;
        }
        let (x, y) = if self.flipped { (width - 1 - x, 7 - y) } else { (x, y) };
        let matrix = N - 1 - (x / 8) as usize; // the one at DIN is on the right
        let (col, row) = ((x % 8) as usize, y as usize);
        Some(match self.layout {
            Layout::Fc16 => (matrix, row, 1 << col),
            Layout::Generic => (matrix, col, 1 << row),
        })
    }

    /// One register, the same value, in every matrix.
    fn all(&mut self, register: u8, value: u8) -> Result<(), Error<SPI::Error, P>> {
        self.frame(|_| (register, value))
    }

    /// One frame along the chain, CS low for all of it: ``what(matrix)`` gives the register
    /// and value for each. The farthest matrix's comes first: it is shifted through the others.
    fn frame(&mut self, what: impl Fn(usize) -> (u8, u8)) -> Result<(), Error<SPI::Error, P>> {
        self.cs.set_low().map_err(Error::Pin)?;
        let mut sent = Ok(());
        for matrix in (0..N).rev() {
            let (register, value) = what(matrix);
            sent = self.spi.write(&[register, value]).map_err(Error::Spi);
            if sent.is_err() {
                break;
            }
        }
        let flushed = self.spi.flush().map_err(Error::Spi);
        let latched = self.cs.set_high().map_err(Error::Pin); // CS high: the chips take it
        sent.and(flushed).and(latched)
    }
}

/// The width of ``text`` in LEDs, for scrolling it.
pub fn text_width(text: &str) -> i32 {
    text.chars().count() as i32 * i32::from(CELL_WIDTH)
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

    /// What the chain saw: the bytes of each frame (between CS low and CS high).
    #[derive(Default)]
    struct Wire {
        cs_low: bool,
        frame: Vec<u8>,
        frames: Vec<Vec<u8>>,
    }

    type Shared = Rc<RefCell<Wire>>;

    struct Bus(Shared);
    struct Cs(Shared);

    impl embedded_hal::spi::ErrorType for Bus {
        type Error = Infallible;
    }

    impl SpiBus for Bus {
        fn read(&mut self, _words: &mut [u8]) -> Result<(), Infallible> {
            Ok(())
        }
        fn write(&mut self, words: &[u8]) -> Result<(), Infallible> {
            let mut wire = self.0.borrow_mut();
            assert!(wire.cs_low, "a byte sent with CS high");
            wire.frame.extend_from_slice(words);
            Ok(())
        }
        fn transfer(&mut self, _read: &mut [u8], write: &[u8]) -> Result<(), Infallible> {
            self.write(write)
        }
        fn transfer_in_place(&mut self, _words: &mut [u8]) -> Result<(), Infallible> {
            Ok(())
        }
        fn flush(&mut self) -> Result<(), Infallible> {
            Ok(())
        }
    }

    impl embedded_hal::digital::ErrorType for Cs {
        type Error = Infallible;
    }

    impl OutputPin for Cs {
        fn set_low(&mut self) -> Result<(), Infallible> {
            self.0.borrow_mut().cs_low = true;
            Ok(())
        }
        fn set_high(&mut self) -> Result<(), Infallible> {
            let mut wire = self.0.borrow_mut();
            if wire.cs_low {
                let frame = core::mem::take(&mut wire.frame);
                wire.frames.push(frame);
            }
            wire.cs_low = false;
            Ok(())
        }
    }

    fn chain<const N: usize>(layout: Layout) -> (Max7219<Bus, Cs, N>, Shared) {
        let wire: Shared = Rc::default();
        (Max7219::new(Bus(wire.clone()), Cs(wire.clone()), layout), wire)
    }

    #[test]
    fn init_sets_every_chip_up_and_switches_it_on() {
        let (mut m, wire) = chain::<4>(Layout::Fc16);
        m.init().unwrap();
        let frames = &wire.borrow().frames;
        assert_eq!(frames[0], [SHUTDOWN, 0].repeat(4));
        assert!(frames.contains(&[SCAN_LIMIT, 7].repeat(4)));
        assert!(frames.contains(&[DECODE_MODE, 0].repeat(4)));
        assert_eq!(*frames.last().unwrap(), [SHUTDOWN, 1].repeat(4));
        assert_eq!(frames.len(), 5 + 8 + 1); // the set-up, the 8 digits cleared, on
        assert_eq!(m.width(), 32);
    }

    #[test]
    fn the_matrix_at_din_is_on_the_right_and_comes_last() {
        let (mut m, wire) = chain::<4>(Layout::Fc16);
        m.pixel(0, 0, true); // the top left LED: the farthest matrix, digit 1, bit 0
        m.pixel(31, 7, true); // the bottom right: the matrix at DIN, digit 8, bit 7
        m.flush().unwrap();
        let frames = &wire.borrow().frames;
        assert_eq!(frames[0], [1, 0x01, 1, 0, 1, 0, 1, 0]);
        assert_eq!(frames[7], [8, 0, 8, 0, 8, 0, 8, 0x80]);
    }

    #[test]
    fn a_generic_module_has_its_digits_in_columns() {
        let (mut m, wire) = chain::<1>(Layout::Generic);
        m.pixel(2, 5, true);
        assert!(m.get_pixel(2, 5) && !m.get_pixel(5, 2));
        m.flush().unwrap();
        assert_eq!(wire.borrow().frames[2], [3, 1 << 5]);
    }

    #[test]
    fn flipping_turns_the_picture_round() {
        let (mut m, _) = chain::<4>(Layout::Fc16);
        m.set_flipped(true);
        m.pixel(0, 0, true);
        assert_eq!(m.buffer[0][7], 0x80); // stored where the bottom right LED is
        m.pixel(32, 0, true); // outside: ignored
        assert_eq!(m.buffer.iter().flatten().filter(|&&b| b != 0).count(), 1);
    }

    #[test]
    fn text_scrolls_in_and_out() {
        let (mut m, _) = chain::<4>(Layout::Fc16);
        assert_eq!(m.draw_text(-3, 0, "AB", true), 9);
        // "A" from its fourth column on: 0x09 (rows 0 and 3) at x = 0.
        assert!(m.get_pixel(0, 0) && m.get_pixel(0, 3) && !m.get_pixel(0, 1));
        assert_eq!(text_width("Hello"), 30);
        assert_eq!(m.draw_number(0, 0, -42, true), 18);
        let mut buffer = [0u8; 11];
        assert_eq!(format_number(i32::MIN, &mut buffer), "-2147483648");
        assert_eq!(glyph('é'), glyph('?'));
    }

    #[test]
    fn intensity_is_at_most_15() {
        let (mut m, wire) = chain::<2>(Layout::Fc16);
        m.set_intensity(99).unwrap();
        assert_eq!(wire.borrow().frames[0], [INTENSITY, 15, INTENSITY, 15]);
    }
}
