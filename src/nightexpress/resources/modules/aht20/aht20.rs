//! AHT20 / AHT21 (and the older AHT10) thermometer and hygrometer over I2C: the small modules
//! with pins VIN, GND, SCL, SDA (also the AHT20 + BMP280 combo boards). Added to the project by
//! NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c`. Integer maths, no floating point. A reading starts a
//! measurement and waits for it (about 80 ms): the chip says when it is done.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::I2c;

/// The address of every AHT10/AHT20/AHT21.
pub const ADDRESS: u8 = 0x38;

const BUSY: u8 = 1 << 7; // a measurement runs
const CALIBRATED: u8 = 1 << 3; // the chip has loaded its calibration
const INITIALIZE: [u8; 3] = [0xBE, 0x08, 0x00]; // AHT20, AHT21
const INITIALIZE_AHT10: [u8; 3] = [0xE1, 0x08, 0x00];
const MEASURE: [u8; 3] = [0xAC, 0x33, 0x00];
/// How many times to look before giving up (a measurement takes about 80 ms, a look at least
/// 0.05 ms).
const READY_TRIES: u32 = 10_000;

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at 0x38 (wiring, power) or a bus error.
    Bus(E),
    /// The chip did not finish the measurement in time, or does not report itself calibrated.
    NotReady,
    /// The checksum did not match: a disturbed bus (long wires?). An AHT10 sends none: see
    /// `set_check_crc`.
    Crc,
}

/// One reading: temperature in hundredths of a degree Celsius, relative humidity in
/// hundredths of a percent.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Reading {
    pub temperature_centi_c: i32,
    pub humidity_centi_percent: u32,
}

pub struct Aht20<I> {
    i2c: I,
    check_crc: bool,
}

impl<I: I2c> Aht20<I> {
    pub fn new(i2c: I) -> Self {
        Aht20 { i2c, check_crc: true }
    }

    /// Wait for the chip after power-up and make sure it has its calibration.
    /// ``delay_ms(n)`` must wait at least ``n`` milliseconds; this takes about 50 ms.
    pub fn init(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<(), Error<I::Error>> {
        delay_ms(40); // the chip starts up
        if self.status()? & CALIBRATED == 0 {
            // AHT20 and AHT21 take one command, the AHT10 another.
            if self.i2c.write(ADDRESS, &INITIALIZE).is_err() {
                self.i2c.write(ADDRESS, &INITIALIZE_AHT10).map_err(Error::Bus)?;
            }
            delay_ms(10);
            if self.status()? & CALIBRATED == 0 {
                return Err(Error::NotReady);
            }
        }
        Ok(())
    }

    /// Whether `read` checks the checksum the AHT20 and AHT21 send (the default). Turn it off
    /// for an AHT10, which sends none.
    pub fn set_check_crc(&mut self, check: bool) {
        self.check_crc = check;
    }

    /// Measure the temperature and the humidity (about 80 ms).
    pub fn read(&mut self) -> Result<Reading, Error<I::Error>> {
        self.i2c.write(ADDRESS, &MEASURE).map_err(Error::Bus)?;
        let mut done = false;
        for _ in 0..READY_TRIES {
            if self.status()? & BUSY == 0 {
                done = true;
                break;
            }
        }
        if !done {
            return Err(Error::NotReady);
        }
        let mut raw = [0u8; 7];
        self.i2c.read(ADDRESS, &mut raw).map_err(Error::Bus)?;
        if self.check_crc && crc8(&raw[..6]) != raw[6] {
            return Err(Error::Crc);
        }
        Ok(convert(&raw))
    }

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    fn status(&mut self) -> Result<u8, Error<I::Error>> {
        let mut status = [0u8];
        self.i2c.read(ADDRESS, &mut status).map_err(Error::Bus)?;
        Ok(status[0])
    }
}

/// The datasheet's formulas: 20 bits of humidity, then 20 bits of temperature, after the
/// status byte. RH = raw / 2^20 × 100 %, T = raw / 2^20 × 200 − 50 °C.
pub fn convert(raw: &[u8; 7]) -> Reading {
    let humidity = (u32::from(raw[1]) << 12) | (u32::from(raw[2]) << 4) | (u32::from(raw[3]) >> 4);
    let temperature =
        ((u32::from(raw[3]) & 0x0F) << 16) | (u32::from(raw[4]) << 8) | u32::from(raw[5]);
    Reading {
        humidity_centi_percent: ((u64::from(humidity) * 10_000) >> 20) as u32,
        temperature_centi_c: ((u64::from(temperature) * 20_000) >> 20) as i32 - 5_000,
    }
}

/// CRC-8, polynomial x⁸ + x⁵ + x⁴ + 1 (0x31), starting at 0xFF.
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
    use embedded_hal::i2c::{ErrorKind, ErrorType, NoAcknowledgeSource, Operation};
    use std::vec::Vec;

    /// A chip that is busy for `busy` status reads after each measurement, then answers
    /// `sample`.
    struct Chip {
        status: u8,
        busy: u32,
        left: u32,
        sample: [u8; 7],
        written: Vec<Vec<u8>>,
        refuse_aht20_init: bool,
    }

    impl Chip {
        fn new(status: u8, sample: [u8; 7]) -> Self {
            Chip { status, busy: 3, left: 0, sample, written: Vec::new(), refuse_aht20_init: false }
        }
    }

    impl ErrorType for Chip {
        type Error = ErrorKind;
    }

    impl I2c for Chip {
        fn transaction(&mut self, address: u8, operations: &mut [Operation<'_>]) -> Result<(), ErrorKind> {
            assert_eq!(address, ADDRESS);
            for operation in operations {
                match operation {
                    Operation::Write(bytes) => {
                        if self.refuse_aht20_init && bytes[0] == 0xBE {
                            return Err(ErrorKind::NoAcknowledge(NoAcknowledgeSource::Data));
                        }
                        if bytes[0] == 0xBE || bytes[0] == 0xE1 {
                            self.status |= CALIBRATED;
                        }
                        if bytes[0] == 0xAC {
                            self.left = self.busy;
                        }
                        self.written.push(bytes.to_vec());
                    }
                    Operation::Read(buffer) => {
                        let busy = if self.left > 0 { BUSY } else { 0 };
                        self.left = self.left.saturating_sub(1);
                        if buffer.len() == 1 {
                            buffer[0] = self.status | busy;
                        } else {
                            buffer.copy_from_slice(&self.sample[..buffer.len()]);
                        }
                    }
                }
            }
            Ok(())
        }
    }

    fn sample(humidity: u32, temperature: u32) -> [u8; 7] {
        let mut raw = [
            0x1C,
            (humidity >> 12) as u8,
            (humidity >> 4) as u8,
            (((humidity & 0x0F) << 4) | (temperature >> 16)) as u8,
            (temperature >> 8) as u8,
            temperature as u8,
            0,
        ];
        raw[6] = crc8(&raw[..6]);
        raw
    }

    #[test]
    fn the_crc_of_the_datasheet() {
        assert_eq!(crc8(&[0x00]), 0xAC);
        assert_eq!(crc8(&[0xBE, 0xEF]), 0x92); // the Sensirion example, the same CRC
    }

    #[test]
    fn half_scale_is_fifty_percent_and_fifty_degrees() {
        assert_eq!(
            convert(&sample(0x80000, 0x80000)),
            Reading { humidity_centi_percent: 5_000, temperature_centi_c: 5_000 }
        );
        assert_eq!(convert(&sample(0, 0)).temperature_centi_c, -5_000);
        // 23.5 °C, 41.2 %: raw = (T + 50) / 200 × 2^20, RH / 100 × 2^20.
        let r = convert(&sample(432_013, 385_352));
        assert_eq!((r.temperature_centi_c, r.humidity_centi_percent), (2_350, 4_119));
    }

    #[test]
    fn a_reading_waits_for_the_measurement() {
        let mut aht = Aht20::new(Chip::new(0x18, sample(0x80000, 0x80000)));
        aht.init(|_| {}).unwrap();
        let r = aht.read().unwrap();
        assert_eq!(r.temperature_centi_c, 5_000);
        assert_eq!(aht.i2c.written, [MEASURE.to_vec()]); // already calibrated: no init command
        aht.i2c.busy = u32::MAX;
        assert!(matches!(aht.read(), Err(Error::NotReady)));
    }

    #[test]
    fn an_uncalibrated_chip_gets_its_command() {
        let mut aht = Aht20::new(Chip::new(0x10, sample(0, 0)));
        aht.init(|_| {}).unwrap();
        assert_eq!(aht.i2c.written[0], INITIALIZE.to_vec());
        let mut chip = Chip::new(0x10, sample(0, 0));
        chip.refuse_aht20_init = true;
        let mut aht10 = Aht20::new(chip);
        aht10.init(|_| {}).unwrap();
        assert_eq!(aht10.i2c.written, [INITIALIZE_AHT10.to_vec()]);
    }

    #[test]
    fn a_wrong_checksum_is_refused_unless_turned_off() {
        let mut raw = sample(0x80000, 0x80000);
        raw[6] ^= 1;
        let mut aht = Aht20::new(Chip::new(0x18, raw));
        assert!(matches!(aht.read(), Err(Error::Crc)));
        aht.set_check_crc(false);
        assert_eq!(aht.read().unwrap().humidity_centi_percent, 5_000);
    }
}
