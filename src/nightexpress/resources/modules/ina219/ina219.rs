//! INA219 current, voltage and power monitor over I2C (the purple modules with a 0.1 Ω "R100"
//! shunt, pins VCC, GND, SCL, SDA and the screw terminals VIN+, VIN−). Added to the project by
//! NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c`. The load's current flows through the shunt from VIN+
//! to VIN−; the chip measures the voltage across the shunt (the current) and at VIN− (the bus
//! voltage, up to 26 V), on its own, all the time. With the 0.1 Ω shunt: up to ±3.2 A, in steps
//! of 0.1 mA. The current and the power are worked out here, so the chip's calibration register
//! is not needed.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::I2c;

/// A0 and A1 at GND (most modules); bridging A0 gives 0x41, A1 0x44, both 0x45.
pub const ADDRESS: u8 = 0x40;
/// The shunt of the usual modules, in milliohms ("R100").
pub const SHUNT_MILLIOHMS: i32 = 100;

const REG_CONFIG: u8 = 0x00;
const REG_SHUNT_VOLTAGE: u8 = 0x01; // signed, 10 µV a step
const REG_BUS_VOLTAGE: u8 = 0x02; // bits 15..3, 4 mV a step
/// 32 V range, ±320 mV across the shunt, 12-bit samples, both measured continuously (the
/// chip's default after a reset).
const CONFIG: u16 = 0x399F;
const RESET: u16 = 1 << 15;

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at the address (wiring, power, address) or a bus error.
    Bus(E),
}

/// One reading: the bus voltage (at VIN−) in millivolts, the voltage across the shunt in
/// microvolts, the current in microamperes (positive from VIN+ to VIN−) and the power in
/// milliwatts.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Reading {
    pub bus_mv: i32,
    pub shunt_uv: i32,
    pub current_ua: i32,
    pub power_mw: i32,
}

pub struct Ina219<I> {
    i2c: I,
    address: u8,
    shunt_milliohms: i32,
}

impl<I: I2c> Ina219<I> {
    /// The usual module: address 0x40, 0.1 Ω shunt.
    pub fn new(i2c: I) -> Self {
        Self::with_address(i2c, ADDRESS, SHUNT_MILLIOHMS)
    }

    /// Another address or shunt (a bigger shunt for small currents, a smaller one for large).
    pub fn with_address(i2c: I, address: u8, shunt_milliohms: i32) -> Self {
        Ina219 { i2c, address, shunt_milliohms: shunt_milliohms.max(1) }
    }

    /// Reset the chip and start measuring continuously.
    pub fn init(&mut self) -> Result<(), Error<I::Error>> {
        self.write_register(REG_CONFIG, RESET)?;
        self.write_register(REG_CONFIG, CONFIG)
    }

    /// The latest voltages, current and power.
    pub fn read(&mut self) -> Result<Reading, Error<I::Error>> {
        let shunt = self.read_register(REG_SHUNT_VOLTAGE)? as i16;
        let bus = self.read_register(REG_BUS_VOLTAGE)?;
        Ok(convert(shunt, bus, self.shunt_milliohms))
    }

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    fn read_register(&mut self, register: u8) -> Result<u16, Error<I::Error>> {
        let mut value = [0u8; 2];
        self.i2c.write_read(self.address, &[register], &mut value).map_err(Error::Bus)?;
        Ok(u16::from_be_bytes(value))
    }

    fn write_register(&mut self, register: u8, value: u16) -> Result<(), Error<I::Error>> {
        let [high, low] = value.to_be_bytes();
        self.i2c.write(self.address, &[register, high, low]).map_err(Error::Bus)
    }
}

/// The raw registers as volts, amperes and watts: I = U(shunt) / R(shunt), P = U(bus) × I.
pub fn convert(shunt: i16, bus: u16, shunt_milliohms: i32) -> Reading {
    let shunt_uv = i32::from(shunt) * 10;
    let bus_mv = i32::from(bus >> 3) * 4;
    let current_ua = shunt_uv * 1000 / shunt_milliohms;
    let power_mw = (i64::from(bus_mv) * i64::from(current_ua) / 1_000_000) as i32;
    Reading { bus_mv, shunt_uv, current_ua, power_mw }
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use embedded_hal::i2c::{ErrorKind, ErrorType, Operation};
    use std::vec::Vec;

    struct Chip {
        registers: [u16; 6],
        written: Vec<(u8, u16)>,
    }

    impl ErrorType for Chip {
        type Error = ErrorKind;
    }

    impl I2c for Chip {
        fn transaction(&mut self, address: u8, operations: &mut [Operation<'_>]) -> Result<(), ErrorKind> {
            assert_eq!(address, ADDRESS);
            let mut at = 0;
            for operation in operations {
                match operation {
                    Operation::Write(bytes) if bytes.len() == 3 => {
                        self.written.push((bytes[0], u16::from_be_bytes([bytes[1], bytes[2]])))
                    }
                    Operation::Write(bytes) => at = usize::from(bytes[0]),
                    Operation::Read(buffer) => buffer.copy_from_slice(&self.registers[at].to_be_bytes()),
                }
            }
            Ok(())
        }
    }

    #[test]
    fn the_datasheet_figures() {
        // 12 V bus: 3000 × 4 mV, shifted by 3; 50 mV across 0.1 Ω: 500 mA, 6 W.
        let r = convert(5_000, 3_000 << 3, SHUNT_MILLIOHMS);
        assert_eq!(r, Reading { bus_mv: 12_000, shunt_uv: 50_000, current_ua: 500_000, power_mw: 6_000 });
        // The most it can measure: −320 mV, −3.2 A.
        assert_eq!(convert(-32_000, 0, SHUNT_MILLIOHMS).current_ua, -3_200_000);
        // A 26 V bus at 3.2 A does not overflow.
        assert_eq!(convert(32_000, 6_500 << 3, SHUNT_MILLIOHMS).power_mw, 83_200);
    }

    #[test]
    fn init_resets_and_reads() {
        let mut ina = Ina219::new(Chip { registers: [0, 1_000, (5_000 << 3) | 0b10, 0, 0, 0], written: Vec::new() });
        ina.init().unwrap();
        assert_eq!(ina.i2c.written, [(REG_CONFIG, RESET), (REG_CONFIG, CONFIG)]);
        let r = ina.read().unwrap();
        assert_eq!((r.bus_mv, r.current_ua), (20_000, 100_000)); // the flag bits are not volts
    }
}
