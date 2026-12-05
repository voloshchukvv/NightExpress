//! ILI9341 colour TFT display, 240×320, over SPI (the red 2.2" / 2.4" / 2.8" / 3.2" modules with
//! pins VCC, GND, CS, RESET, DC, SDI(MOSI), SCK, LED, SDO(MISO)). Added to the project by
//! NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::spi::SpiBus` and three `OutputPin`s (CS, DC, RESET). The
//! display is only written to, so SDO (MISO) can stay unconnected. There is no frame buffer
//! (the picture would need 150 KB of RAM): everything is drawn straight to the display, a
//! rectangle at a time. Colours are RGB565, see `rgb`.
//!
//! The touch panel (T_* pins) and the SD card slot (SD_* pins) of such modules are separate
//! chips and are not used here.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::digital::OutputPin;
use embedded_hal::spi::SpiBus;

/// The size of the panel in portrait orientation.
pub const WIDTH: u16 = 240;
pub const HEIGHT: u16 = 320;

/// A colour in RGB565: 5 bits of red, 6 of green, 5 of blue.
pub type Color = u16;

/// RGB565 from 8-bit red, green and blue (the lowest bits are dropped).
pub const fn rgb(r: u8, g: u8, b: u8) -> Color {
    ((r as u16 & 0xF8) << 8) | ((g as u16 & 0xFC) << 3) | (b as u16 >> 3)
}

pub const BLACK: Color = rgb(0, 0, 0);
pub const WHITE: Color = rgb(255, 255, 255);
pub const RED: Color = rgb(255, 0, 0);
pub const GREEN: Color = rgb(0, 255, 0);
pub const BLUE: Color = rgb(0, 0, 255);
pub const YELLOW: Color = rgb(255, 255, 0);
pub const CYAN: Color = rgb(0, 255, 255);
pub const MAGENTA: Color = rgb(255, 0, 255);
pub const ORANGE: Color = rgb(255, 165, 0);
pub const GRAY: Color = rgb(128, 128, 128);
pub const NAVY: Color = rgb(0, 0, 128);

// Commands (ILI9341 datasheet, chapter 8).
const SWRESET: u8 = 0x01;
const SLPOUT: u8 = 0x11;
const INVOFF: u8 = 0x20;
const INVON: u8 = 0x21;
const DISPOFF: u8 = 0x28;
const DISPON: u8 = 0x29;
const CASET: u8 = 0x2A; // column address set
const PASET: u8 = 0x2B; // page (row) address set
const RAMWR: u8 = 0x2C; // memory write: the pixels follow
const MADCTL: u8 = 0x36; // memory access control: orientation and colour order
const PIXFMT: u8 = 0x3A;

// MADCTL bits: row/column order and exchange, BGR colour filter (these panels are BGR).
const MADCTL_MY: u8 = 0x80;
const MADCTL_MX: u8 = 0x40;
const MADCTL_MV: u8 = 0x20;
const MADCTL_BGR: u8 = 0x08;

/// The power, VCOM, frame rate and gamma settings the panel makers give for these modules:
/// (command, its parameters). Sent after the software reset.
const INIT_SEQUENCE: &[(u8, &[u8])] = &[
    (0xCB, &[0x39, 0x2C, 0x00, 0x34, 0x02]), // power control A
    (0xCF, &[0x00, 0xC1, 0x30]),             // power control B
    (0xE8, &[0x85, 0x00, 0x78]),             // driver timing control A
    (0xEA, &[0x00, 0x00]),                   // driver timing control B
    (0xED, &[0x64, 0x03, 0x12, 0x81]),       // power on sequence control
    (0xF7, &[0x20]),                         // pump ratio control
    (0xC0, &[0x23]),                         // power control 1: GVDD 4.6 V
    (0xC1, &[0x10]),                         // power control 2
    (0xC5, &[0x3E, 0x28]),                   // VCOM control 1
    (0xC7, &[0x86]),                         // VCOM control 2
    (PIXFMT, &[0x55]),                       // 16 bits a pixel (RGB565)
    (0xB1, &[0x00, 0x18]),                   // frame rate: 79 Hz
    (0xB6, &[0x08, 0x82, 0x27]),             // display function control
    (0xF2, &[0x00]),                         // 3-gamma off
    (0x26, &[0x01]),                         // gamma curve 1
    (
        0xE0, // positive gamma correction
        &[0x0F, 0x31, 0x2B, 0x0C, 0x0E, 0x08, 0x4E, 0xF1, 0x37, 0x07, 0x10, 0x03, 0x0E, 0x09, 0x00],
    ),
    (
        0xE1, // negative gamma correction
        &[0x00, 0x0E, 0x14, 0x03, 0x11, 0x07, 0x31, 0xC1, 0x48, 0x08, 0x0F, 0x0C, 0x31, 0x36, 0x0F],
    ),
];

/// How the picture is turned: where the pin header of the module is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Orientation {
    /// 240 wide, 320 high, the pins at the top.
    Portrait,
    /// 320 wide, 240 high, the pins on the left.
    Landscape,
    /// 240 wide, 320 high, the pins at the bottom.
    PortraitFlipped,
    /// 320 wide, 240 high, the pins on the right.
    LandscapeFlipped,
}

impl Orientation {
    fn madctl(self) -> u8 {
        MADCTL_BGR
            | match self {
                Orientation::Portrait => MADCTL_MX,
                Orientation::Landscape => MADCTL_MV,
                Orientation::PortraitFlipped => MADCTL_MY,
                Orientation::LandscapeFlipped => MADCTL_MX | MADCTL_MY | MADCTL_MV,
            }
    }

    fn is_landscape(self) -> bool {
        matches!(self, Orientation::Landscape | Orientation::LandscapeFlipped)
    }
}

#[derive(Debug)]
pub enum Error<S, P> {
    /// The SPI bus failed.
    Spi(S),
    /// Setting CS, DC or RESET failed.
    Pin(P),
}

/// Pixels sent at a time: the buffer is on the stack, 2 bytes a pixel.
const CHUNK: usize = 64;

pub struct Ili9341<SPI, CS, DC, RST> {
    spi: SPI,
    cs: CS,
    dc: DC,
    rst: RST,
    orientation: Orientation,
}

impl<SPI, CS, DC, RST, P> Ili9341<SPI, CS, DC, RST>
where
    SPI: SpiBus,
    CS: OutputPin<Error = P>,
    DC: OutputPin<Error = P>,
    RST: OutputPin<Error = P>,
{
    /// The display on its own SPI bus (SCK and MOSI wired, a few MHz to 40 MHz), with chip
    /// select, data/command and reset on GPIO outputs. Nothing is sent until `init`.
    pub fn new(spi: SPI, cs: CS, dc: DC, rst: RST) -> Self {
        Ili9341 { spi, cs, dc, rst, orientation: Orientation::Portrait }
    }

    /// Reset the display and set it up: portrait, 16-bit colour, then the screen is filled with
    /// black and switched on. ``delay_ms(n)`` must wait at least ``n`` milliseconds; the whole
    /// set-up takes about 0.3 s.
    pub fn init(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<(), Error<SPI::Error, P>> {
        self.cs.set_high().map_err(Error::Pin)?;
        // A hardware reset: RESET low for at least 10 µs, then 120 ms before the next command.
        self.rst.set_high().map_err(Error::Pin)?;
        delay_ms(5);
        self.rst.set_low().map_err(Error::Pin)?;
        delay_ms(20);
        self.rst.set_high().map_err(Error::Pin)?;
        delay_ms(150);
        self.command(SWRESET, &[])?;
        delay_ms(150);
        for (command, parameters) in INIT_SEQUENCE {
            self.command(*command, parameters)?;
        }
        self.set_orientation(Orientation::Portrait)?;
        self.command(SLPOUT, &[])?;
        delay_ms(120); // the panel wakes up
        self.clear(BLACK)?;
        self.command(DISPON, &[])?;
        delay_ms(20);
        Ok(())
    }

    /// Width in pixels in the current orientation.
    pub fn width(&self) -> u16 {
        if self.orientation.is_landscape() {
            HEIGHT
        } else {
            WIDTH
        }
    }

    /// Height in pixels in the current orientation.
    pub fn height(&self) -> u16 {
        if self.orientation.is_landscape() {
            WIDTH
        } else {
            HEIGHT
        }
    }

    pub fn orientation(&self) -> Orientation {
        self.orientation
    }

    /// Turn the picture; what is already on the screen stays where it is.
    pub fn set_orientation(
        &mut self,
        orientation: Orientation,
    ) -> Result<(), Error<SPI::Error, P>> {
        self.orientation = orientation;
        self.command(MADCTL, &[orientation.madctl()])
    }

    /// Swap the colours of the whole screen (white for black…). Some panels sold as ILI9341
    /// show inverted colours from the start: `set_inverted(true)` puts them right.
    pub fn set_inverted(&mut self, inverted: bool) -> Result<(), Error<SPI::Error, P>> {
        self.command(if inverted { INVON } else { INVOFF }, &[])
    }

    /// Switch the picture off and on (the backlight, the LED pin, is not controlled here).
    pub fn set_display_on(&mut self, on: bool) -> Result<(), Error<SPI::Error, P>> {
        self.command(if on { DISPON } else { DISPOFF }, &[])
    }

    /// Fill the whole screen with one colour.
    pub fn clear(&mut self, color: Color) -> Result<(), Error<SPI::Error, P>> {
        self.fill_rect(0, 0, self.width(), self.height(), color)
    }

    /// Fill a rectangle; the part outside the screen is cut off.
    pub fn fill_rect(
        &mut self,
        x: i32,
        y: i32,
        width: u16,
        height: u16,
        color: Color,
    ) -> Result<(), Error<SPI::Error, P>> {
        self.draw_window(x, y, width, height, |_, _| color)
    }

    /// One pixel; nothing happens outside the screen.
    pub fn pixel(&mut self, x: i32, y: i32, color: Color) -> Result<(), Error<SPI::Error, P>> {
        self.fill_rect(x, y, 1, 1, color)
    }

    /// A horizontal line from (x, y) to the right.
    pub fn hline(
        &mut self,
        x: i32,
        y: i32,
        length: u16,
        color: Color,
    ) -> Result<(), Error<SPI::Error, P>> {
        self.fill_rect(x, y, length, 1, color)
    }

    /// A vertical line from (x, y) down.
    pub fn vline(
        &mut self,
        x: i32,
        y: i32,
        length: u16,
        color: Color,
    ) -> Result<(), Error<SPI::Error, P>> {
        self.fill_rect(x, y, 1, length, color)
    }

    /// The outline of a rectangle, one pixel thick.
    pub fn rect(
        &mut self,
        x: i32,
        y: i32,
        width: u16,
        height: u16,
        color: Color,
    ) -> Result<(), Error<SPI::Error, P>> {
        if width == 0 || height == 0 {
            return Ok(());
        }
        self.hline(x, y, width, color)?;
        self.hline(x, y + i32::from(height) - 1, width, color)?;
        self.vline(x, y, height, color)?;
        self.vline(x + i32::from(width) - 1, y, height, color)
    }

    /// A line between two points (Bresenham), one pixel at a time: fine for a few lines; for
    /// horizontal and vertical ones `hline` and `vline` are much faster.
    pub fn line(
        &mut self,
        x0: i32,
        y0: i32,
        x1: i32,
        y1: i32,
        color: Color,
    ) -> Result<(), Error<SPI::Error, P>> {
        let (dx, dy) = ((x1 - x0).abs(), -(y1 - y0).abs());
        let (sx, sy) = (if x0 < x1 { 1 } else { -1 }, if y0 < y1 { 1 } else { -1 });
        let (mut x, mut y, mut error) = (x0, y0, dx + dy);
        loop {
            self.pixel(x, y, color)?;
            if x == x1 && y == y1 {
                return Ok(());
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
    /// in a cell of 6×8 pixels times ``scale``, its background filled with ``background``.
    pub fn draw_char(
        &mut self,
        x: i32,
        y: i32,
        ch: char,
        color: Color,
        background: Color,
        scale: u8,
    ) -> Result<(), Error<SPI::Error, P>> {
        let scale = u16::from(scale.max(1));
        let glyph = glyph(ch);
        self.draw_window(x, y, CELL_WIDTH * scale, CELL_HEIGHT * scale, |col, row| {
            let (col, row) = (col / scale, row / scale);
            let on = col < 5 && row < 7 && glyph[col as usize] & (1 << row) != 0;
            if on {
                color
            } else {
                background
            }
        })
    }

    /// A line of text from (x, y); returns the x where the next character would go. There is
    /// no wrapping: what does not fit is cut off.
    pub fn draw_text(
        &mut self,
        x: i32,
        y: i32,
        text: &str,
        color: Color,
        background: Color,
        scale: u8,
    ) -> Result<i32, Error<SPI::Error, P>> {
        let step = i32::from(CELL_WIDTH) * i32::from(scale.max(1));
        let mut at = x;
        for ch in text.chars() {
            if at >= i32::from(self.width()) {
                break;
            }
            self.draw_char(at, y, ch, color, background, scale)?;
            at += step;
        }
        Ok(at)
    }

    /// A whole number in decimal; returns the x after it, like `draw_text`.
    pub fn draw_number(
        &mut self,
        x: i32,
        y: i32,
        value: i32,
        color: Color,
        background: Color,
        scale: u8,
    ) -> Result<i32, Error<SPI::Error, P>> {
        let mut digits = [0u8; 11]; // "-2147483648"
        let text = format_number(value, &mut digits);
        self.draw_text(x, y, text, color, background, scale)
    }

    /// Give the bus and the pins back.
    pub fn release(self) -> (SPI, CS, DC, RST) {
        (self.spi, self.cs, self.dc, self.rst)
    }

    /// Send the pixels of the rectangle (x, y, width, height), row by row: ``color_at(column,
    /// row)`` counts from the rectangle's corner. Only the part on the screen is sent.
    fn draw_window(
        &mut self,
        x: i32,
        y: i32,
        width: u16,
        height: u16,
        mut color_at: impl FnMut(u16, u16) -> Color,
    ) -> Result<(), Error<SPI::Error, P>> {
        let Some((x0, y0, x1, y1)) = clip(x, y, width, height, self.width(), self.height()) else {
            return Ok(());
        };
        // Where the visible part starts inside the rectangle.
        let (skip_x, skip_y) = ((i32::from(x0) - x) as u16, (i32::from(y0) - y) as u16);
        self.command(CASET, &window(x0, x1))?;
        self.command(PASET, &window(y0, y1))?;
        if let Err(e) = self.begin(RAMWR) {
            let _ = self.end(); // CS high again, whatever failed
            return Err(e);
        }
        let mut buffer = [0u8; CHUNK * 2];
        let mut used = 0;
        let mut result = Ok(());
        'rows: for row in 0..=(y1 - y0) {
            for col in 0..=(x1 - x0) {
                let [high, low] = color_at(col + skip_x, row + skip_y).to_be_bytes();
                buffer[used] = high;
                buffer[used + 1] = low;
                used += 2;
                if used == buffer.len() {
                    if let Err(e) = self.spi.write(&buffer) {
                        result = Err(Error::Spi(e));
                        break 'rows;
                    }
                    used = 0;
                }
            }
        }
        if result.is_ok() && used > 0 {
            result = self.spi.write(&buffer[..used]).map_err(Error::Spi);
        }
        let end = self.end();
        result.and(end)
    }

    /// A command and its parameters, CS low for the whole of it.
    fn command(&mut self, command: u8, parameters: &[u8]) -> Result<(), Error<SPI::Error, P>> {
        let sent = self.begin(command).and_then(|()| {
            if parameters.is_empty() {
                Ok(())
            } else {
                self.spi.write(parameters).map_err(Error::Spi)
            }
        });
        let end = self.end(); // CS high again even when sending failed
        sent.and(end)
    }

    /// CS low, the command byte with DC low, then DC high for the data that follows.
    fn begin(&mut self, command: u8) -> Result<(), Error<SPI::Error, P>> {
        self.cs.set_low().map_err(Error::Pin)?;
        self.dc.set_low().map_err(Error::Pin)?;
        self.spi.write(&[command]).map_err(Error::Spi)?;
        // DC is read with the last bit of each byte: the command must be out before it changes.
        self.spi.flush().map_err(Error::Spi)?;
        self.dc.set_high().map_err(Error::Pin)
    }

    /// Wait until everything is out, then CS high.
    fn end(&mut self) -> Result<(), Error<SPI::Error, P>> {
        let flushed = self.spi.flush().map_err(Error::Spi);
        let released = self.cs.set_high().map_err(Error::Pin);
        flushed.and(released)
    }
}

/// The part of (x, y, width, height) on a screen of ``screen_width``×``screen_height``: its
/// first and last column and row; None if nothing is visible.
fn clip(
    x: i32,
    y: i32,
    width: u16,
    height: u16,
    screen_width: u16,
    screen_height: u16,
) -> Option<(u16, u16, u16, u16)> {
    let x0 = x.max(0);
    let y0 = y.max(0);
    let x1 = (x + i32::from(width)).min(i32::from(screen_width)) - 1;
    let y1 = (y + i32::from(height)).min(i32::from(screen_height)) - 1;
    if width == 0 || height == 0 || x1 < x0 || y1 < y0 {
        return None;
    }
    Some((x0 as u16, y0 as u16, x1 as u16, y1 as u16))
}

/// The parameters of CASET / PASET: first and last, big-endian.
fn window(first: u16, last: u16) -> [u8; 4] {
    let [a, b] = first.to_be_bytes();
    let [c, d] = last.to_be_bytes();
    [a, b, c, d]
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

    /// What the display saw: each byte with the DC level, only while CS was low.
    #[derive(Default)]
    struct Wire {
        cs_low: bool,
        dc_high: bool,
        bytes: Vec<(bool, u8)>, // (data, byte); data = DC high
        resets: u32,
    }

    type Shared = Rc<RefCell<Wire>>;

    struct Bus(Shared);
    struct Pin(Shared, &'static str);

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
            let data = wire.dc_high;
            wire.bytes.extend(words.iter().map(|&b| (data, b)));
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

    fn display() -> (Ili9341<Bus, Pin, Pin, Pin>, Shared) {
        let wire: Shared = Rc::default();
        let d = Ili9341::new(
            Bus(wire.clone()),
            Pin(wire.clone(), "cs"),
            Pin(wire.clone(), "dc"),
            Pin(wire.clone(), "rst"),
        );
        (d, wire)
    }

    /// The commands sent, each with its data bytes.
    fn commands(wire: &Shared) -> Vec<(u8, Vec<u8>)> {
        let mut out: Vec<(u8, Vec<u8>)> = Vec::new();
        for &(data, byte) in &wire.borrow().bytes {
            if data {
                out.last_mut().expect("data before any command").1.push(byte);
            } else {
                out.push((byte, Vec::new()));
            }
        }
        out
    }

    #[test]
    fn colours() {
        assert_eq!(rgb(255, 255, 255), 0xFFFF);
        assert_eq!(RED, 0xF800);
        assert_eq!(GREEN, 0x07E0);
        assert_eq!(BLUE, 0x001F);
    }

    #[test]
    fn init_resets_wakes_and_switches_on() {
        let (mut d, wire) = display();
        let mut waited = 0;
        d.init(|ms| waited += ms).unwrap();
        assert_eq!(wire.borrow().resets, 1);
        assert!(waited >= 120 + 120, "the resets and the wake-up need their time");
        let sent = commands(&wire);
        let order: Vec<u8> = sent.iter().map(|(c, _)| *c).collect();
        assert_eq!(order[0], SWRESET);
        assert_eq!(*order.last().unwrap(), DISPON);
        let at = |c| order.iter().position(|&x| x == c).unwrap();
        assert!(at(PIXFMT) < at(SLPOUT) && at(SLPOUT) < at(RAMWR) && at(RAMWR) < at(DISPON));
        assert!(sent.contains(&(PIXFMT, std::vec![0x55])));
        assert!(sent.contains(&(MADCTL, std::vec![MADCTL_MX | MADCTL_BGR])));
        // The screen is cleared: every pixel black.
        let (_, pixels) = sent.iter().find(|(c, _)| *c == RAMWR).unwrap();
        assert_eq!(pixels.len(), 240 * 320 * 2);
        assert!(pixels.iter().all(|&b| b == 0));
        assert!(!wire.borrow().cs_low, "CS is released at the end");
    }

    #[test]
    fn a_rectangle_sets_its_window_and_sends_its_pixels() {
        let (mut d, wire) = display();
        d.fill_rect(10, 20, 3, 2, RED).unwrap();
        assert_eq!(
            commands(&wire),
            std::vec![
                (CASET, std::vec![0, 10, 0, 12]),
                (PASET, std::vec![0, 20, 0, 21]),
                (RAMWR, [0xF8, 0x00].repeat(6)),
            ]
        );
    }

    #[test]
    fn what_is_off_screen_is_cut_off() {
        let (mut d, wire) = display();
        d.fill_rect(-5, 318, 10, 10, WHITE).unwrap();
        let sent = commands(&wire);
        assert_eq!(sent[0], (CASET, std::vec![0, 0, 0, 4]));
        assert_eq!(sent[1], (PASET, std::vec![1, 62, 1, 63])); // 318..319
        assert_eq!(sent[2].1.len(), 5 * 2 * 2);
        wire.borrow_mut().bytes.clear();
        d.fill_rect(240, 0, 10, 10, WHITE).unwrap();
        d.pixel(-1, 5, WHITE).unwrap();
        assert!(wire.borrow().bytes.is_empty());
    }

    #[test]
    fn landscape_swaps_the_sides() {
        let (mut d, wire) = display();
        d.set_orientation(Orientation::Landscape).unwrap();
        assert_eq!((d.width(), d.height()), (320, 240));
        wire.borrow_mut().bytes.clear();
        d.clear(BLACK).unwrap();
        let sent = commands(&wire);
        assert_eq!(sent[0], (CASET, std::vec![0, 0, 1, 63])); // 0..319
        assert_eq!(sent[1], (PASET, std::vec![0, 0, 0, 239]));
    }

    #[test]
    fn a_character_is_drawn_from_the_font() {
        let (mut d, wire) = display();
        d.draw_char(0, 0, 'T', WHITE, BLACK, 1).unwrap();
        let sent = commands(&wire);
        assert_eq!(sent[0], (CASET, std::vec![0, 0, 0, 5]));
        assert_eq!(sent[1], (PASET, std::vec![0, 0, 0, 7]));
        let pixels: Vec<bool> = sent[2].1.chunks(2).map(|p| p == [0xFF, 0xFF]).collect();
        let row = |r: usize| -> std::string::String {
            pixels[r * 6..r * 6 + 6].iter().map(|&on| if on { '#' } else { '.' }).collect()
        };
        assert_eq!(row(0), "#####.");
        assert_eq!(row(1), "..#...");
        assert_eq!(row(6), "..#...");
        assert_eq!(row(7), "......");
    }

    #[test]
    fn scaled_text_moves_by_whole_cells() {
        let (mut d, _wire) = display();
        assert_eq!(d.draw_text(4, 0, "Hi!", WHITE, BLACK, 2).unwrap(), 4 + 3 * 12);
        assert_eq!(glyph('ї'), glyph('?'));
    }

    /// A bus that fails every write.
    struct BrokenBus;

    impl embedded_hal::spi::ErrorType for BrokenBus {
        type Error = embedded_hal::spi::ErrorKind;
    }

    impl SpiBus for BrokenBus {
        fn read(&mut self, _words: &mut [u8]) -> Result<(), Self::Error> {
            Ok(())
        }
        fn write(&mut self, _words: &[u8]) -> Result<(), Self::Error> {
            Err(embedded_hal::spi::ErrorKind::Other)
        }
        fn transfer(&mut self, _read: &mut [u8], _write: &[u8]) -> Result<(), Self::Error> {
            Ok(())
        }
        fn transfer_in_place(&mut self, _words: &mut [u8]) -> Result<(), Self::Error> {
            Ok(())
        }
        fn flush(&mut self) -> Result<(), Self::Error> {
            Ok(())
        }
    }

    #[test]
    fn a_failed_command_releases_cs() {
        let wire: Shared = Rc::default();
        let mut d = Ili9341::new(
            BrokenBus,
            Pin(wire.clone(), "cs"),
            Pin(wire.clone(), "dc"),
            Pin(wire.clone(), "rst"),
        );
        assert!(matches!(d.fill_rect(0, 0, 4, 4, RED), Err(Error::Spi(_))));
        assert!(!wire.borrow().cs_low, "CS must not stay low after an error");
        assert!(d.set_inverted(true).is_err());
        assert!(!wire.borrow().cs_low);
    }

    #[test]
    fn numbers() {
        let mut buffer = [0u8; 11];
        assert_eq!(format_number(0, &mut buffer), "0");
        assert_eq!(format_number(1234, &mut buffer), "1234");
        assert_eq!(format_number(-56, &mut buffer), "-56");
        assert_eq!(format_number(i32::MIN, &mut buffer), "-2147483648");
    }
}
