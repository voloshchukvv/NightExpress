//! QMC5883L / HMC5883L three-axis magnetometer (a compass) over I2C: the GY-271 module (pins
//! VCC, GND, SCL, SDA, DRDY) and the compass of a GY-87. Added to the project by NightExpress
//! ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c`. Most GY-271 sold now carry a QMC5883L (at 0x0D)
//! although they are labelled HMC5883L; the real HMC5883L (at 0x1E) is found too. Both measure
//! on their own all the time; a reading fetches the latest result. Integer maths, no floating
//! point, the heading included.
//!
//! The heading points along the X arrow printed on the module, measured from magnetic north;
//! the module must lie flat, away from magnets, motors and iron. Add your place's magnetic
//! declination for true north.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::I2c;

pub const QMC5883L_ADDRESS: u8 = 0x0D;
pub const HMC5883L_ADDRESS: u8 = 0x1E;

// QMC5883L (datasheet, section 9).
const QMC_DATA: u8 = 0x00; // X, Y, Z, little-endian
const QMC_CONTROL_1: u8 = 0x09;
const QMC_SET_RESET: u8 = 0x0B;
const QMC_CHIP_ID: u8 = 0x0D;
const QMC_ID: u8 = 0xFF;
/// 512 samples averaged, ±8 G, 200 Hz, continuous: 3000 counts a gauss.
const QMC_CONTINUOUS_8_GAUSS: u8 = 0x1D;
const QMC_COUNTS_PER_GAUSS: i32 = 3000;

// HMC5883L (datasheet, table 2).
const HMC_CONFIG_A: u8 = 0x00;
const HMC_CONFIG_B: u8 = 0x01;
const HMC_MODE: u8 = 0x02;
const HMC_DATA: u8 = 0x03; // X, Z, Y, big-endian
const HMC_ID: u8 = 0x0A; // "H43"
/// 8 samples averaged, 15 Hz, no bias.
const HMC_AVERAGE_8_15_HZ: u8 = 0x70;
/// ±1.3 G: 1090 counts a gauss.
const HMC_GAIN_1_3_GAUSS: u8 = 0x20;
const HMC_COUNTS_PER_GAUSS: i32 = 1090;
const HMC_CONTINUOUS: u8 = 0x00;
/// What the HMC5883L reports for an axis out of range.
const HMC_OVERFLOW: i16 = -4096;

/// Which chip was found.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Chip {
    Qmc5883l,
    Hmc5883l,
}

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at 0x0D or 0x1E (wiring, power) or a bus error.
    Bus(E),
    /// Something answered, but it is neither chip (a QMC5883P, at another address, is not
    /// supported).
    UnknownDevice,
    /// An axis is out of range: a magnet too close.
    Overflow,
}

/// One reading: the magnetic field along X, Y and Z in milligauss (the Earth's is 250..650 mG).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Reading {
    pub field_mg: [i32; 3],
}

impl Reading {
    /// The heading in tenths of a degree, 0..3600: 0 with the X arrow to magnetic north, 900
    /// to the east.
    pub fn heading_decidegrees(&self) -> u16 {
        heading_decidegrees(self.field_mg[0], self.field_mg[1])
    }
}

pub struct Compass<I> {
    i2c: I,
    chip: Chip,
}

impl<I: I2c> Compass<I> {
    pub fn new(i2c: I) -> Self {
        Compass { i2c, chip: Chip::Qmc5883l }
    }

    /// Find the chip (a QMC5883L at 0x0D, else an HMC5883L at 0x1E) and start measuring.
    pub fn init(&mut self) -> Result<Chip, Error<I::Error>> {
        if let Ok(QMC_ID) = self.read_register(QMC5883L_ADDRESS, QMC_CHIP_ID) {
            self.chip = Chip::Qmc5883l;
            self.write_register(QMC5883L_ADDRESS, QMC_SET_RESET, 0x01)?; // as the datasheet asks
            self.write_register(QMC5883L_ADDRESS, QMC_CONTROL_1, QMC_CONTINUOUS_8_GAUSS)?;
            return Ok(self.chip);
        }
        let mut id = [0u8; 3];
        self.i2c.write_read(HMC5883L_ADDRESS, &[HMC_ID], &mut id).map_err(Error::Bus)?;
        if &id != b"H43" {
            return Err(Error::UnknownDevice);
        }
        self.chip = Chip::Hmc5883l;
        self.write_register(HMC5883L_ADDRESS, HMC_CONFIG_A, HMC_AVERAGE_8_15_HZ)?;
        self.write_register(HMC5883L_ADDRESS, HMC_CONFIG_B, HMC_GAIN_1_3_GAUSS)?;
        self.write_register(HMC5883L_ADDRESS, HMC_MODE, HMC_CONTINUOUS)?;
        Ok(self.chip)
    }

    /// The chip `init` found.
    pub fn chip(&self) -> Chip {
        self.chip
    }

    /// The latest field.
    pub fn read(&mut self) -> Result<Reading, Error<I::Error>> {
        let mut raw = [0u8; 6];
        let counts = match self.chip {
            Chip::Qmc5883l => {
                self.i2c.write_read(QMC5883L_ADDRESS, &[QMC_DATA], &mut raw).map_err(Error::Bus)?;
                let axis = |i: usize| i16::from_le_bytes([raw[2 * i], raw[2 * i + 1]]);
                [axis(0), axis(1), axis(2)]
            }
            Chip::Hmc5883l => {
                self.i2c.write_read(HMC5883L_ADDRESS, &[HMC_DATA], &mut raw).map_err(Error::Bus)?;
                let axis = |i: usize| i16::from_be_bytes([raw[2 * i], raw[2 * i + 1]]);
                let xyz = [axis(0), axis(2), axis(1)]; // it sends X, Z, Y
                if xyz.contains(&HMC_OVERFLOW) {
                    return Err(Error::Overflow);
                }
                xyz
            }
        };
        let per_gauss = match self.chip {
            Chip::Qmc5883l => QMC_COUNTS_PER_GAUSS,
            Chip::Hmc5883l => HMC_COUNTS_PER_GAUSS,
        };
        Ok(Reading { field_mg: counts.map(|c| i32::from(c) * 1000 / per_gauss) })
    }

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    fn read_register(&mut self, address: u8, register: u8) -> Result<u8, Error<I::Error>> {
        let mut value = [0u8];
        self.i2c.write_read(address, &[register], &mut value).map_err(Error::Bus)?;
        Ok(value[0])
    }

    fn write_register(&mut self, address: u8, register: u8, value: u8) -> Result<(), Error<I::Error>> {
        self.i2c.write(address, &[register, value]).map_err(Error::Bus)
    }
}

/// The direction of the field in the X-Y plane, atan2(y, x), in tenths of a degree 0..3600.
pub fn heading_decidegrees(x: i32, y: i32) -> u16 {
    ((atan2_decidegrees(y, x) + 3600) % 3600) as u16
}

/// atan2(y, x) in tenths of a degree, −1800..=1800, in integers: the first octant by
/// atan(z) ≈ 45 z + z (1 − z) (14.02 + 3.80 z) degrees (Rajan et al.; with the rounding within 0.15°), the rest by
/// symmetry.
fn atan2_decidegrees(y: i32, x: i32) -> i32 {
    if x == 0 && y == 0 {
        return 0;
    }
    let (ax, ay) = (i64::from(x).abs(), i64::from(y).abs());
    let (small, big) = if ay <= ax { (ay, ax) } else { (ax, ay) };
    let z = small * 65_536 / big; // 0..=1 in 1/65536
    let curve = (z * (65_536 - z)) >> 16;
    let correction = curve * (14_020 + ((3_799 * z) >> 16)) / 100;
    let mut angle = ((450 * z + correction + 32_768) >> 16) as i32; // 0..=450
    if ay > ax {
        angle = 900 - angle;
    }
    if x < 0 {
        angle = 1800 - angle;
    }
    if y < 0 {
        -angle
    } else {
        angle
    }
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use embedded_hal::i2c::{ErrorKind, ErrorType, NoAcknowledgeSource, Operation};
    use std::vec::Vec;

    /// One chip at its address with its registers.
    struct Bus {
        address: u8,
        registers: [u8; 0x10],
        written: Vec<(u8, u8)>,
    }

    impl ErrorType for Bus {
        type Error = ErrorKind;
    }

    impl I2c for Bus {
        fn transaction(&mut self, address: u8, operations: &mut [Operation<'_>]) -> Result<(), ErrorKind> {
            if address != self.address {
                return Err(ErrorKind::NoAcknowledge(NoAcknowledgeSource::Address));
            }
            let mut at = 0;
            for operation in operations {
                match operation {
                    Operation::Write(bytes) if bytes.len() == 2 => self.written.push((bytes[0], bytes[1])),
                    Operation::Write(bytes) => at = usize::from(bytes[0]),
                    Operation::Read(buffer) => {
                        let n = buffer.len();
                        buffer.copy_from_slice(&self.registers[at..at + n]);
                    }
                }
            }
            Ok(())
        }
    }

    #[test]
    fn the_heading_is_within_0_15_degrees() {
        for degree in 0..3600 {
            let radians = f64::from(degree) / 10.0 * core::f64::consts::PI / 180.0;
            let (x, y) = ((radians.cos() * 500.0) as i32, (radians.sin() * 500.0) as i32);
            let exact = (f64::from(y).atan2(f64::from(x)).to_degrees() * 10.0 + 3600.0) % 3600.0;
            let ours = f64::from(heading_decidegrees(x, y));
            let error = (ours - exact).abs().min(3600.0 - (ours - exact).abs());
            assert!(error <= 1.5, "{x} {y}: {ours} vs {exact}");
        }
        assert_eq!(heading_decidegrees(0, 0), 0);
        assert_eq!(heading_decidegrees(300, 0), 0);
        assert_eq!(heading_decidegrees(0, 300), 900);
        assert_eq!(heading_decidegrees(-300, 0), 1800);
        assert_eq!(heading_decidegrees(0, -300), 2700);
    }

    #[test]
    fn a_qmc5883l_is_found_first() {
        let mut registers = [0u8; 0x10];
        registers[usize::from(QMC_CHIP_ID)] = QMC_ID;
        registers[..6].copy_from_slice(&[0xB8, 0x0B, 0x48, 0xF4, 0x00, 0x00]); // 3000, −3000, 0
        let mut compass = Compass::new(Bus { address: QMC5883L_ADDRESS, registers, written: Vec::new() });
        assert_eq!(compass.init().unwrap(), Chip::Qmc5883l);
        assert_eq!(compass.i2c.written, [(QMC_SET_RESET, 0x01), (QMC_CONTROL_1, QMC_CONTINUOUS_8_GAUSS)]);
        let r = compass.read().unwrap();
        assert_eq!(r.field_mg, [1000, -1000, 0]);
        assert_eq!(r.heading_decidegrees(), 3150);
    }

    #[test]
    fn an_hmc5883l_sends_x_z_y() {
        let mut registers = [0u8; 0x10];
        registers[0x0A..0x0D].copy_from_slice(b"H43");
        registers[3..9].copy_from_slice(&[0x01, 0xB4, 0x00, 0x00, 0xFE, 0x4C]); // X 436, Z 0, Y −436
        let mut compass = Compass::new(Bus { address: HMC5883L_ADDRESS, registers, written: Vec::new() });
        assert_eq!(compass.init().unwrap(), Chip::Hmc5883l);
        assert_eq!(compass.i2c.written[2], (HMC_MODE, HMC_CONTINUOUS));
        assert_eq!(compass.read().unwrap().field_mg, [400, -400, 0]);
        compass.i2c.registers[3..5].copy_from_slice(&HMC_OVERFLOW.to_be_bytes());
        assert!(matches!(compass.read(), Err(Error::Overflow)));
    }

    #[test]
    fn something_else_is_not_a_compass() {
        let mut compass = Compass::new(Bus { address: HMC5883L_ADDRESS, registers: [0; 0x10], written: Vec::new() });
        assert!(matches!(compass.init(), Err(Error::UnknownDevice)));
        let mut nothing = Compass::new(Bus { address: 0x50, registers: [0; 0x10], written: Vec::new() });
        assert!(matches!(nothing.init(), Err(Error::Bus(_))));
    }
}
