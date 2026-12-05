//! BH1750 light sensor over I2C (the GY-302 module, pins VCC, GND, SCL, SDA, ADDR). Added to the
//! project by NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c`. The chip measures on its own, every 120 ms
//! (continuous high-resolution mode, 1 lx steps); a reading fetches the latest result.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::I2c;

/// ADDR at GND or open (most modules).
pub const ADDRESS: u8 = 0x23;
/// ADDR at 3.3 V.
pub const ADDRESS_ADDR_HIGH: u8 = 0x5C;

const POWER_ON: u8 = 0x01;
const RESET: u8 = 0x07; // clears the result
const CONTINUOUS_HIGH_RESOLUTION: u8 = 0x10;

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at 0x23 or 0x5C (wiring, power) or a bus error.
    Bus(E),
}

pub struct Bh1750<I> {
    i2c: I,
    address: u8,
}

impl<I: I2c> Bh1750<I> {
    pub fn new(i2c: I) -> Self {
        Bh1750 { i2c, address: ADDRESS }
    }

    /// Find the chip (0x23, then 0x5C) and start measuring; the first result comes after
    /// about 180 ms (until then `read_decilux` gives 0). Returns the address.
    pub fn init(&mut self) -> Result<u8, Error<I::Error>> {
        let mut answer = Ok(());
        for address in [ADDRESS, ADDRESS_ADDR_HIGH] {
            self.address = address;
            answer = self.command(POWER_ON);
            if answer.is_ok() {
                break;
            }
        }
        answer?;
        self.command(RESET)?;
        self.command(CONTINUOUS_HIGH_RESOLUTION)?;
        Ok(self.address)
    }

    /// The latest illuminance in tenths of a lux (a room: 1000..5000, daylight outside:
    /// 100 000 and more, up to 546 125 = 54 612.5 lx).
    pub fn read_decilux(&mut self) -> Result<u32, Error<I::Error>> {
        let mut raw = [0u8; 2];
        self.i2c.read(self.address, &mut raw).map_err(Error::Bus)?;
        Ok(decilux(u16::from_be_bytes(raw)))
    }

    /// The address the chip was found at (0x23 or 0x5C).
    pub fn address(&self) -> u8 {
        self.address
    }

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    fn command(&mut self, command: u8) -> Result<(), Error<I::Error>> {
        self.i2c.write(self.address, &[command]).map_err(Error::Bus)
    }
}

/// The datasheet's formula: lx = count / 1.2.
pub fn decilux(count: u16) -> u32 {
    u32::from(count) * 100 / 12
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use embedded_hal::i2c::{ErrorKind, ErrorType, NoAcknowledgeSource, Operation};
    use std::vec::Vec;

    struct Chip {
        address: u8,
        commands: Vec<u8>,
        count: u16,
    }

    impl ErrorType for Chip {
        type Error = ErrorKind;
    }

    impl I2c for Chip {
        fn transaction(&mut self, address: u8, operations: &mut [Operation<'_>]) -> Result<(), ErrorKind> {
            if address != self.address {
                return Err(ErrorKind::NoAcknowledge(NoAcknowledgeSource::Address));
            }
            for operation in operations {
                match operation {
                    Operation::Write(bytes) => self.commands.extend_from_slice(bytes),
                    Operation::Read(buffer) => buffer.copy_from_slice(&self.count.to_be_bytes()),
                }
            }
            Ok(())
        }
    }

    #[test]
    fn the_datasheet_example() {
        // 0x83 0x90 = 33680 counts = 28 067 lx.
        assert_eq!(decilux(0x8390), 280_666);
        assert_eq!(decilux(u16::MAX), 546_125);
    }

    #[test]
    fn init_finds_the_chip_and_starts_measuring() {
        let mut light = Bh1750::new(Chip { address: ADDRESS_ADDR_HIGH, commands: Vec::new(), count: 600 });
        assert_eq!(light.init().unwrap(), ADDRESS_ADDR_HIGH);
        assert_eq!(light.i2c.commands, [POWER_ON, RESET, CONTINUOUS_HIGH_RESOLUTION]);
        assert_eq!(light.read_decilux().unwrap(), 5_000);
        let mut missing = Bh1750::new(Chip { address: 0x10, commands: Vec::new(), count: 0 });
        assert!(missing.init().is_err());
    }
}
