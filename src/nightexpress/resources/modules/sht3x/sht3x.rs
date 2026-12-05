//! SHT30 / SHT31 / SHT35 thermometer and hygrometer over I2C (the GY-SHT31-D and similar
//! modules, pins VIN, GND, SCL, SDA, ADR, ALR). Added to the project by NightExpress ("Add
//! module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c`. Integer maths, no floating point. The chip measures
//! on its own twice a second (periodic mode); a reading fetches the latest result, so it does
//! not wait.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::{Error as _, ErrorKind, I2c};

/// ADR at GND (or open on most modules).
pub const ADDRESS: u8 = 0x44;
/// ADR at 3.3 V.
pub const ADDRESS_ADR_HIGH: u8 = 0x45;

// Commands (SHT3x datasheet, section 4), sent most significant byte first.
const BREAK: u16 = 0x3093; // stop measuring periodically
const SOFT_RESET: u16 = 0x30A2;
const READ_STATUS: u16 = 0xF32D;
const PERIODIC_2_MPS_HIGH: u16 = 0x2236; // two measurements a second, high repeatability
const FETCH: u16 = 0xE000;
const HEATER_ON: u16 = 0x306D;
const HEATER_OFF: u16 = 0x3066;

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at 0x44 or 0x45 (wiring, power) or a bus error.
    Bus(E),
    /// No new measurement since the last reading (they come twice a second).
    NotReady,
    /// A checksum did not match: a disturbed bus (long wires?).
    Crc,
}

/// One reading: temperature in hundredths of a degree Celsius, relative humidity in
/// hundredths of a percent.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Reading {
    pub temperature_centi_c: i32,
    pub humidity_centi_percent: u32,
}

pub struct Sht3x<I> {
    i2c: I,
    address: u8,
}

impl<I: I2c> Sht3x<I> {
    pub fn new(i2c: I) -> Self {
        Sht3x { i2c, address: ADDRESS }
    }

    /// Find the chip (0x44, then 0x45), reset it and start measuring twice a second.
    /// ``delay_ms(n)`` must wait at least ``n`` milliseconds; this takes about 5 ms. Returns the
    /// address.
    pub fn init(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<u8, Error<I::Error>> {
        delay_ms(2); // the chip starts up
        let mut answer = Ok(());
        for address in [ADDRESS, ADDRESS_ADR_HIGH] {
            self.address = address;
            // It keeps measuring after the microcontroller restarts: stop that first.
            answer = self.command(BREAK);
            if answer.is_ok() {
                break;
            }
        }
        answer?;
        delay_ms(1);
        self.command(SOFT_RESET)?;
        delay_ms(2);
        self.command(READ_STATUS)?;
        let mut status = [0u8; 3];
        self.i2c.read(self.address, &mut status).map_err(Error::Bus)?;
        if crc8(&status[..2]) != status[2] {
            return Err(Error::Crc);
        }
        self.command(PERIODIC_2_MPS_HIGH)?;
        Ok(self.address)
    }

    /// The latest temperature and humidity; `Error::NotReady` if none came since the last
    /// reading.
    pub fn read(&mut self) -> Result<Reading, Error<I::Error>> {
        self.command(FETCH)?;
        let mut raw = [0u8; 6];
        if let Err(error) = self.i2c.read(self.address, &mut raw) {
            // With nothing new the chip does not acknowledge the read.
            return Err(match error.kind() {
                ErrorKind::NoAcknowledge(_) => Error::NotReady,
                _ => Error::Bus(error),
            });
        }
        if crc8(&raw[..2]) != raw[2] || crc8(&raw[3..5]) != raw[5] {
            return Err(Error::Crc);
        }
        Ok(convert(u16::from_be_bytes([raw[0], raw[1]]), u16::from_be_bytes([raw[3], raw[4]])))
    }

    /// Switch the built-in heater on (a few degrees warmer: dries the sensor after
    /// condensation) or off.
    pub fn set_heater(&mut self, on: bool) -> Result<(), Error<I::Error>> {
        self.command(if on { HEATER_ON } else { HEATER_OFF })
    }

    /// The address the chip was found at (0x44 or 0x45).
    pub fn address(&self) -> u8 {
        self.address
    }

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    fn command(&mut self, command: u16) -> Result<(), Error<I::Error>> {
        self.i2c.write(self.address, &command.to_be_bytes()).map_err(Error::Bus)
    }
}

/// The datasheet's formulas: T = −45 + 175 × raw / 65535 °C, RH = 100 × raw / 65535 %.
pub fn convert(raw_temperature: u16, raw_humidity: u16) -> Reading {
    Reading {
        temperature_centi_c: -4_500 + (17_500 * i32::from(raw_temperature)) / 65_535,
        humidity_centi_percent: (10_000 * u32::from(raw_humidity)) / 65_535,
    }
}

/// CRC-8, polynomial 0x31, starting at 0xFF (datasheet, section 4.12).
fn crc8(bytes: &[u8]) -> u8 {
    let mut crc = 0xFFu8;
    for &byte in bytes {
        crc ^= byte;
        for _ in 0..8 {
            crc = if crc & 0x80 != 0 { (crc << 1) ^ 0x31 } else { crc << 1 };
        }
    }
    crc
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use embedded_hal::i2c::{NoAcknowledgeSource, Operation};
    use std::vec::Vec;

    /// A chip at `address` with one measurement waiting (`fresh`).
    struct Chip {
        address: u8,
        commands: Vec<u16>,
        fresh: bool,
        sample: [u8; 6],
    }

    impl embedded_hal::i2c::ErrorType for Chip {
        type Error = ErrorKind;
    }

    impl I2c for Chip {
        fn transaction(&mut self, address: u8, operations: &mut [Operation<'_>]) -> Result<(), ErrorKind> {
            if address != self.address {
                return Err(ErrorKind::NoAcknowledge(NoAcknowledgeSource::Address));
            }
            for operation in operations {
                match operation {
                    Operation::Write(bytes) => self.commands.push(u16::from_be_bytes([bytes[0], bytes[1]])),
                    Operation::Read(buffer) if buffer.len() == 3 => {
                        buffer.copy_from_slice(&[0x80, 0x10, crc8(&[0x80, 0x10])])
                    }
                    Operation::Read(buffer) => {
                        if !self.fresh {
                            return Err(ErrorKind::NoAcknowledge(NoAcknowledgeSource::Address));
                        }
                        self.fresh = false;
                        buffer.copy_from_slice(&self.sample);
                    }
                }
            }
            Ok(())
        }
    }

    fn sample(t: u16, rh: u16) -> [u8; 6] {
        let (t, rh) = (t.to_be_bytes(), rh.to_be_bytes());
        [t[0], t[1], crc8(&t), rh[0], rh[1], crc8(&rh)]
    }

    #[test]
    fn the_crc_of_the_datasheet() {
        assert_eq!(crc8(&[0xBE, 0xEF]), 0x92);
    }

    #[test]
    fn the_datasheet_formulas() {
        assert_eq!(convert(0, 0), Reading { temperature_centi_c: -4_500, humidity_centi_percent: 0 });
        assert_eq!(convert(65_535, 65_535), Reading { temperature_centi_c: 13_000, humidity_centi_percent: 10_000 });
        // 25 °C: raw = (25 + 45) / 175 × 65535 = 26214; 50 %: 32768.
        assert_eq!(convert(26_214, 32_768), Reading { temperature_centi_c: 2_500, humidity_centi_percent: 5_000 });
    }

    #[test]
    fn init_resets_and_starts_measuring() {
        let chip = Chip { address: ADDRESS_ADR_HIGH, commands: Vec::new(), fresh: true, sample: sample(26_214, 32_768) };
        let mut sht = Sht3x::new(chip);
        assert_eq!(sht.init(|_| {}).unwrap(), ADDRESS_ADR_HIGH);
        assert_eq!(sht.i2c.commands, [BREAK, SOFT_RESET, READ_STATUS, PERIODIC_2_MPS_HIGH]);
        assert_eq!(sht.read().unwrap().humidity_centi_percent, 5_000);
        assert!(matches!(sht.read(), Err(Error::NotReady))); // nothing new yet
    }

    #[test]
    fn a_wrong_checksum_is_refused() {
        let mut raw = sample(26_214, 32_768);
        raw[5] ^= 1;
        let mut sht = Sht3x::new(Chip { address: ADDRESS, commands: Vec::new(), fresh: true, sample: raw });
        assert!(matches!(sht.read(), Err(Error::Crc)));
    }
}
