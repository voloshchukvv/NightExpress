//! WS2812B addressable RGB LEDs (strips, rings, the 8-LED sticks; "NeoPixel"), driven through
//! the MOSI pin of an SPI bus: no SCK, no exact delays, the bus keeps the timing. Added to the
//! project by NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::spi::SpiBus` clocked at 2..8 MHz: each bit for the LEDs is sent
//! as 4 or 8 bits of SPI, a long or a short pulse (0.25..0.55 µs for 0, 0.65..1 µs for 1). Pass
//! the bus's real frequency to `new`. The colours are kept in RAM; `show` sends them all.
//!
//! Power: each LED takes up to 60 mA at full white, so the brightness starts low (see
//! `set_brightness`); feed long strips from their own 5 V supply, with GND shared.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::spi::SpiBus;

/// A colour: red, green and blue, 0..=255 each.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Color {
    pub r: u8,
    pub g: u8,
    pub b: u8,
}

pub const fn rgb(r: u8, g: u8, b: u8) -> Color {
    Color { r, g, b }
}

pub const OFF: Color = rgb(0, 0, 0);
pub const WHITE: Color = rgb(255, 255, 255);
pub const RED: Color = rgb(255, 0, 0);
pub const GREEN: Color = rgb(0, 255, 0);
pub const BLUE: Color = rgb(0, 0, 255);
pub const YELLOW: Color = rgb(255, 255, 0);
pub const CYAN: Color = rgb(0, 255, 255);
pub const MAGENTA: Color = rgb(255, 0, 255);
pub const ORANGE: Color = rgb(255, 100, 0);

/// The brightness `new` sets, out of 255: about an eighth, kind to USB power and to eyes.
pub const DEFAULT_BRIGHTNESS: u8 = 32;

/// The low time before a frame (and after one, the LEDs show it): more than the 280 µs the
/// newer WS2812B wait for.
const RESET_US: u32 = 300;

// The pulses the WS2812B take, in nanoseconds (its datasheet, with the margins found in
// practice).
const ZERO_HIGH: (u32, u32) = (250, 550);
const ONE_HIGH: (u32, u32) = (650, 1_000);
const ZERO_LOW_MIN: u32 = 450;
const ONE_LOW_MIN: u32 = 200;
const PERIOD_MIN: u32 = 1_000;

#[derive(Debug)]
pub enum Error<E> {
    /// The SPI bus failed.
    Spi(E),
    /// No pulses fit at this SPI frequency (Hz): it must be about 2..8 MHz.
    UnsupportedFrequency(u32),
}

/// How a bit for the LEDs is sent: `bits` bits of SPI (4 or 8), of which the first `zero` or
/// `one` are high.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Encoding {
    pub bits: u8,
    pub zero: u8,
    pub one: u8,
}

impl Encoding {
    /// The encoding for an SPI clock of ``spi_hz``, if one fits the LEDs' timing.
    pub fn for_frequency(spi_hz: u32) -> Option<Encoding> {
        if spi_hz == 0 {
            return None;
        }
        let bit_ns = (1_000_000_000 + spi_hz / 2) / spi_hz;
        let zero = ZERO_HIGH.0.div_ceil(bit_ns);
        let one = ONE_HIGH.0.div_ceil(bit_ns);
        [4u32, 8].into_iter().find_map(|bits| {
            let fits = zero * bit_ns <= ZERO_HIGH.1
                && one * bit_ns <= ONE_HIGH.1
                && one < bits
                && (bits - zero) * bit_ns >= ZERO_LOW_MIN
                && (bits - one) * bit_ns >= ONE_LOW_MIN
                && bits * bit_ns >= PERIOD_MIN;
            fits.then_some(Encoding { bits: bits as u8, zero: zero as u8, one: one as u8 })
        })
    }

    /// The SPI bits of one bit for the LEDs, at the top of a byte.
    fn pattern(self, bit: bool) -> u8 {
        let high = if bit { self.one } else { self.zero };
        (0xFFu8 << (8 - high)) & (0xFFu8 << (8 - self.bits))
    }
}

pub struct Ws2812<SPI, const N: usize> {
    spi: SPI,
    spi_hz: u32,
    encoding: Option<Encoding>,
    colors: [Color; N],
    brightness: u8,
}

impl<SPI: SpiBus, const N: usize> Ws2812<SPI, N> {
    /// ``N`` LEDs on the MOSI pin of ``spi``, which runs at ``spi_hz``; all off. Nothing is
    /// sent until `show`.
    pub fn new(spi: SPI, spi_hz: u32) -> Self {
        Ws2812 {
            spi,
            spi_hz,
            encoding: Encoding::for_frequency(spi_hz),
            colors: [OFF; N],
            brightness: DEFAULT_BRIGHTNESS,
        }
    }

    /// How many LEDs.
    pub fn len(&self) -> usize {
        N
    }

    pub fn is_empty(&self) -> bool {
        N == 0
    }

    /// The colour of LED ``index`` (from 0, the one at DIN); nothing happens past the end.
    pub fn set(&mut self, index: usize, color: Color) {
        if let Some(led) = self.colors.get_mut(index) {
            *led = color;
        }
    }

    pub fn get(&self, index: usize) -> Color {
        self.colors.get(index).copied().unwrap_or(OFF)
    }

    /// Every LED the same colour.
    pub fn fill(&mut self, color: Color) {
        self.colors = [color; N];
    }

    /// Every LED off (after the next `show`).
    pub fn clear(&mut self) {
        self.fill(OFF);
    }

    /// How bright `show` makes the colours, 0..=255 (255: as they are).
    pub fn set_brightness(&mut self, brightness: u8) {
        self.brightness = brightness;
    }

    /// Send the colours to the LEDs.
    pub fn show(&mut self) -> Result<(), Error<SPI::Error>> {
        let encoding = self.encoding.ok_or(Error::UnsupportedFrequency(self.spi_hz))?;
        // A low line first: whatever came before is latched, and the first pulse is clean.
        let zeros = [0u8; 16];
        let reset_bytes = (u64::from(self.spi_hz) * u64::from(RESET_US) / 8_000_000) as usize + 1;
        for _ in 0..reset_bytes.div_ceil(zeros.len()) {
            self.spi.write(&zeros).map_err(Error::Spi)?;
        }
        for index in 0..N {
            let mut out = [0u8; 24];
            let used = encode(encoding, self.scaled(self.colors[index]), &mut out);
            self.spi.write(&out[..used]).map_err(Error::Spi)?;
        }
        // Every pattern ends low and the line stays low: after RESET_US the LEDs show it.
        self.spi.flush().map_err(Error::Spi)
    }

    /// Give the bus back.
    pub fn release(self) -> SPI {
        self.spi
    }

    fn scaled(&self, color: Color) -> Color {
        let scale = |c: u8| ((u16::from(c) * (u16::from(self.brightness) + 1)) >> 8) as u8;
        rgb(scale(color.r), scale(color.g), scale(color.b))
    }
}

/// One LED: green, red, blue (the WS2812B order), most significant bit first, as SPI bytes in
/// ``out``; returns how many (12 or 24).
fn encode(encoding: Encoding, color: Color, out: &mut [u8; 24]) -> usize {
    let bits = u32::from(color.g) << 16 | u32::from(color.r) << 8 | u32::from(color.b);
    let per_byte = 8 / usize::from(encoding.bits);
    for (i, slot) in out.iter_mut().take(24 / per_byte).enumerate() {
        *slot = 0;
        for j in 0..per_byte {
            let bit = 23 - (i * per_byte + j);
            let pattern = encoding.pattern(bits >> bit & 1 != 0);
            *slot |= pattern >> (j * usize::from(encoding.bits));
        }
    }
    24 / per_byte
}

/// A colour of the rainbow, round the wheel: 0 red, 85 green, 170 blue, back to red at 255.
pub fn wheel(position: u8) -> Color {
    let p = position;
    match p {
        0..=84 => rgb(255 - p * 3, p * 3, 0),
        85..=169 => rgb(0, 255 - (p - 85) * 3, (p - 85) * 3),
        _ => rgb((p - 170) * 3, 0, 255 - (p - 170) * 3),
    }
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use core::convert::Infallible;
    use std::vec::Vec;

    #[derive(Default)]
    struct Bus {
        bytes: Vec<u8>,
    }

    impl embedded_hal::spi::ErrorType for Bus {
        type Error = Infallible;
    }

    impl SpiBus for Bus {
        fn read(&mut self, _words: &mut [u8]) -> Result<(), Infallible> {
            Ok(())
        }
        fn write(&mut self, words: &[u8]) -> Result<(), Infallible> {
            self.bytes.extend_from_slice(words);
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

    #[test]
    fn every_frequency_embassy_can_give_for_4_mhz_fits() {
        // 4 MHz asked for comes out between 2.5 and 6 MHz, by the bus clock and its dividers.
        for hz in [2_000_000, 2_250_000, 2_500_000, 3_000_000, 3_125_000, 4_000_000, 4_500_000, 5_000_000, 6_000_000, 8_000_000] {
            let e = Encoding::for_frequency(hz).unwrap_or_else(|| panic!("{hz} Hz"));
            let bit_ns = 1e9 / f64::from(hz);
            let (zero, one, period) = (f64::from(e.zero) * bit_ns, f64::from(e.one) * bit_ns, f64::from(e.bits) * bit_ns);
            assert!((245.0..=555.0).contains(&zero), "{hz}: 0 high {zero}");
            assert!((645.0..=1005.0).contains(&one), "{hz}: 1 high {one}");
            assert!(period - one >= 195.0 && period - zero >= 445.0 && period >= 995.0, "{hz}");
        }
        assert_eq!(Encoding::for_frequency(4_000_000), Some(Encoding { bits: 4, zero: 1, one: 3 }));
        assert_eq!(Encoding::for_frequency(4_500_000), Some(Encoding { bits: 8, zero: 2, one: 3 }));
        assert_eq!(Encoding::for_frequency(1_000_000), None);
        assert_eq!(Encoding::for_frequency(12_000_000), None);
        assert_eq!(Encoding::for_frequency(0), None);
    }

    #[test]
    fn patterns_start_high_and_end_low() {
        let e = Encoding { bits: 4, zero: 1, one: 3 };
        assert_eq!((e.pattern(false), e.pattern(true)), (0b1000_0000, 0b1110_0000));
        let e = Encoding { bits: 8, zero: 2, one: 6 };
        assert_eq!((e.pattern(false), e.pattern(true)), (0b1100_0000, 0b1111_1100));
    }

    #[test]
    fn an_led_is_green_red_blue_msb_first() {
        let mut out = [0u8; 24];
        let e = Encoding { bits: 4, zero: 1, one: 3 };
        assert_eq!(encode(e, rgb(0x00, 0x80, 0x01), &mut out), 12);
        // Green 0x80: 1 then seven 0; red 0x00; blue 0x01: seven 0 then 1.
        assert_eq!(out[0], 0b1110_1000);
        assert!(out[1..4].iter().all(|&b| b == 0b1000_1000));
        assert!(out[4..8].iter().all(|&b| b == 0b1000_1000));
        assert_eq!(out[11], 0b1000_1110);
        let e = Encoding { bits: 8, zero: 2, one: 6 };
        assert_eq!(encode(e, rgb(0xFF, 0, 0), &mut out), 24);
        assert_eq!(out[7], 0b1100_0000); // green ends
        assert_eq!(out[8], 0b1111_1100); // red starts
    }

    #[test]
    fn show_sends_a_reset_then_every_led() {
        let mut leds: Ws2812<Bus, 3> = Ws2812::new(Bus::default(), 4_000_000);
        leds.set_brightness(255);
        leds.set(1, WHITE);
        leds.set(7, WHITE); // past the end: ignored
        leds.show().unwrap();
        let bytes = &leds.spi.bytes;
        let reset = bytes.len() - 3 * 12;
        assert!(reset * 8 >= 300 * 4, "300 µs low at 4 MHz: {reset} bytes");
        assert!(bytes[..reset].iter().all(|&b| b == 0));
        assert!(bytes[reset..reset + 12].iter().all(|&b| b == 0b1000_1000)); // off
        assert!(bytes[reset + 12..reset + 24].iter().all(|&b| b == 0b1110_1110)); // white
    }

    #[test]
    fn brightness_scales_the_colours() {
        let mut leds: Ws2812<Bus, 1> = Ws2812::new(Bus::default(), 4_000_000);
        assert_eq!(leds.scaled(WHITE), rgb(32, 32, 32));
        leds.set_brightness(255);
        assert_eq!(leds.scaled(rgb(255, 128, 1)), rgb(255, 128, 1));
        leds.set_brightness(0);
        assert_eq!(leds.scaled(WHITE), rgb(0, 0, 0));
    }

    #[test]
    fn a_bus_too_slow_is_reported() {
        let mut leds: Ws2812<Bus, 1> = Ws2812::new(Bus::default(), 1_000_000);
        assert!(matches!(leds.show(), Err(Error::UnsupportedFrequency(1_000_000))));
        assert!(leds.spi.bytes.is_empty());
    }

    #[test]
    fn the_wheel() {
        assert_eq!(wheel(0), RED);
        assert_eq!(wheel(85), GREEN);
        assert_eq!(wheel(170), BLUE);
        assert_eq!(wheel(255), rgb(255, 0, 0));
    }
}
