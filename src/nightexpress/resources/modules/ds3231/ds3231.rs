//! DS3231 real-time clock over I2C (the ZS-042 module with a coin cell, pins 32K, SQW, SCL, SDA,
//! VCC, GND; also the small "DS3231 for Pi" boards). Added to the project by NightExpress ("Add
//! module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::i2c::I2c`. The clock keeps the date and time while the coin
//! cell holds, to about a minute a year, and has a thermometer of its own (±3 °C, it is there to
//! correct the crystal). Years 2000..=2199.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::i2c::I2c;

/// The address of every DS3231 (the AT24C32 memory of a ZS-042 is at 0x57).
pub const ADDRESS: u8 = 0x68;

const REG_TIME: u8 = 0x00; // 7 bytes: seconds..year, BCD
const REG_STATUS: u8 = 0x0F;
const REG_TEMPERATURE: u8 = 0x11; // 2 bytes
const OSF: u8 = 1 << 7; // "oscillator stop flag": the clock stopped, the time is not right
const TWELVE_HOURS: u8 = 1 << 6;
const PM: u8 = 1 << 5;
const CENTURY: u8 = 1 << 7;

#[derive(Debug)]
pub enum Error<E> {
    /// The bus failed: nothing answers at 0x68 (wiring, power) or a bus error.
    Bus(E),
    /// A date or time that does not exist (13th month, 25 o'clock…) or outside 2000..=2199.
    InvalidTime,
}

/// A date and time, 24-hour clock. `weekday`: 1 is Monday, 7 Sunday.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct DateTime {
    pub year: u16,
    pub month: u8,
    pub day: u8,
    pub weekday: u8,
    pub hours: u8,
    pub minutes: u8,
    pub seconds: u8,
}

impl DateTime {
    /// A date and time; the day of the week is worked out.
    pub fn new(year: u16, month: u8, day: u8, hours: u8, minutes: u8, seconds: u8) -> Self {
        DateTime { year, month, day, weekday: weekday(year, month, day), hours, minutes, seconds }
    }

    fn is_valid(&self) -> bool {
        (2000..=2199).contains(&self.year)
            && (1..=12).contains(&self.month)
            && (1..=days_in_month(self.year, self.month)).contains(&self.day)
            && self.hours < 24
            && self.minutes < 60
            && self.seconds < 60
    }
}

pub struct Ds3231<I> {
    i2c: I,
}

impl<I: I2c> Ds3231<I> {
    pub fn new(i2c: I) -> Self {
        Ds3231 { i2c }
    }

    /// Whether the clock stopped since its time was last set (first power-up, a flat or
    /// missing coin cell): then what `read` returns is not the real time. Also tells whether
    /// the clock answers at all.
    pub fn lost_power(&mut self) -> Result<bool, Error<I::Error>> {
        Ok(self.read_register(REG_STATUS)? & OSF != 0)
    }

    /// The date and time now.
    pub fn read(&mut self) -> Result<DateTime, Error<I::Error>> {
        let mut raw = [0u8; 7];
        self.i2c.write_read(ADDRESS, &[REG_TIME], &mut raw).map_err(Error::Bus)?;
        Ok(decode(&raw))
    }

    /// Set the date and time (the day of the week is worked out) and clear `lost_power`.
    pub fn set(&mut self, time: &DateTime) -> Result<(), Error<I::Error>> {
        if !time.is_valid() {
            return Err(Error::InvalidTime);
        }
        let mut out = [0u8; 8];
        out[0] = REG_TIME;
        out[1..].copy_from_slice(&encode(time));
        self.i2c.write(ADDRESS, &out).map_err(Error::Bus)?;
        let status = self.read_register(REG_STATUS)?;
        self.i2c.write(ADDRESS, &[REG_STATUS, status & !OSF]).map_err(Error::Bus)
    }

    /// The chip's temperature in hundredths of a degree Celsius, in steps of 0.25 °C; it is
    /// measured every 64 s.
    pub fn temperature_centi_c(&mut self) -> Result<i32, Error<I::Error>> {
        let mut raw = [0u8; 2];
        self.i2c.write_read(ADDRESS, &[REG_TEMPERATURE], &mut raw).map_err(Error::Bus)?;
        Ok(i32::from(raw[0] as i8) * 100 + i32::from(raw[1] >> 6) * 25)
    }

    /// Give the bus back.
    pub fn release(self) -> I {
        self.i2c
    }

    fn read_register(&mut self, register: u8) -> Result<u8, Error<I::Error>> {
        let mut value = [0u8];
        self.i2c.write_read(ADDRESS, &[register], &mut value).map_err(Error::Bus)?;
        Ok(value[0])
    }
}

/// The time registers, in either clock mode, as a date and time.
fn decode(raw: &[u8; 7]) -> DateTime {
    let hours = if raw[2] & TWELVE_HOURS != 0 {
        let hour = from_bcd(raw[2] & 0x1F) % 12; // 12 AM is 0 o'clock
        if raw[2] & PM != 0 {
            hour + 12
        } else {
            hour
        }
    } else {
        from_bcd(raw[2] & 0x3F)
    };
    let century = if raw[5] & CENTURY != 0 { 100 } else { 0 };
    DateTime {
        seconds: from_bcd(raw[0] & 0x7F),
        minutes: from_bcd(raw[1] & 0x7F),
        hours,
        weekday: raw[3] & 0x07,
        day: from_bcd(raw[4] & 0x3F),
        month: from_bcd(raw[5] & 0x1F),
        year: 2000 + century + u16::from(from_bcd(raw[6])),
    }
}

/// A date and time as the time registers, 24-hour clock.
fn encode(time: &DateTime) -> [u8; 7] {
    let century = if time.year >= 2100 { CENTURY } else { 0 };
    [
        to_bcd(time.seconds),
        to_bcd(time.minutes),
        to_bcd(time.hours),
        weekday(time.year, time.month, time.day),
        to_bcd(time.day),
        to_bcd(time.month) | century,
        to_bcd((time.year % 100) as u8),
    ]
}

fn from_bcd(value: u8) -> u8 {
    (value >> 4) * 10 + (value & 0x0F)
}

fn to_bcd(value: u8) -> u8 {
    ((value / 10) << 4) | (value % 10)
}

/// The day of the week, 1 (Monday) to 7 (Sunday), of a date in the Gregorian calendar.
pub fn weekday(year: u16, month: u8, day: u8) -> u8 {
    const OFFSETS: [u16; 12] = [0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4];
    let month = month.clamp(1, 12);
    let year = if month < 3 { year.saturating_sub(1) } else { year };
    let sunday_first = (year + year / 4 - year / 100 + year / 400
        + OFFSETS[usize::from(month - 1)]
        + u16::from(day))
        % 7;
    if sunday_first == 0 {
        7
    } else {
        sunday_first as u8
    }
}

fn days_in_month(year: u16, month: u8) -> u8 {
    match month {
        2 if (year.is_multiple_of(4) && !year.is_multiple_of(100)) || year.is_multiple_of(400) => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use embedded_hal::i2c::{ErrorKind, ErrorType, Operation};

    /// The chip's registers.
    struct Chip {
        registers: [u8; 0x13],
    }

    impl ErrorType for Chip {
        type Error = ErrorKind;
    }

    impl I2c for Chip {
        fn transaction(&mut self, address: u8, operations: &mut [Operation<'_>]) -> Result<(), ErrorKind> {
            assert_eq!(address, ADDRESS);
            let mut at = 0usize;
            for operation in operations {
                match operation {
                    Operation::Write(bytes) => {
                        at = usize::from(bytes[0]);
                        for (i, &byte) in bytes[1..].iter().enumerate() {
                            self.registers[at + i] = byte;
                        }
                    }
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
    fn days_of_the_week() {
        assert_eq!(weekday(2026, 11, 27), 5); // a Friday
        assert_eq!(weekday(2000, 1, 1), 6); // a Saturday
        assert_eq!(weekday(2024, 2, 29), 4); // a Thursday
        assert_eq!(weekday(2023, 1, 1), 7); // a Sunday
    }

    #[test]
    fn setting_and_reading_the_time() {
        let mut rtc = Ds3231::new(Chip { registers: [0; 0x13] });
        rtc.i2c.registers[usize::from(REG_STATUS)] = OSF | 0x08;
        assert!(rtc.lost_power().unwrap());
        let time = DateTime::new(2026, 11, 27, 23, 59, 58);
        rtc.set(&time).unwrap();
        assert_eq!(rtc.i2c.registers[..7], [0x58, 0x59, 0x23, 5, 0x27, 0x11, 0x26]);
        assert!(!rtc.lost_power().unwrap());
        assert_eq!(rtc.i2c.registers[usize::from(REG_STATUS)], 0x08); // the other bits stay
        assert_eq!(rtc.read().unwrap(), time);
        let next_century = DateTime::new(2101, 3, 1, 0, 0, 0);
        rtc.set(&next_century).unwrap();
        assert_eq!(rtc.i2c.registers[5], 0x83);
        assert_eq!(rtc.read().unwrap(), next_century);
    }

    #[test]
    fn a_time_that_does_not_exist_is_refused() {
        let mut rtc = Ds3231::new(Chip { registers: [0; 0x13] });
        for bad in [
            DateTime::new(2026, 2, 29, 0, 0, 0),
            DateTime::new(2026, 13, 1, 0, 0, 0),
            DateTime::new(2026, 1, 1, 24, 0, 0),
            DateTime::new(1999, 1, 1, 0, 0, 0),
        ] {
            assert!(matches!(rtc.set(&bad), Err(Error::InvalidTime)));
        }
        assert!(rtc.set(&DateTime::new(2024, 2, 29, 0, 0, 0)).is_ok());
    }

    #[test]
    fn the_twelve_hour_clock_is_read_too() {
        let raw = |hour: u8| [0, 0, hour, 1, 0x01, 0x01, 0x26];
        assert_eq!(decode(&raw(TWELVE_HOURS | 0x12)).hours, 0); // 12 AM
        assert_eq!(decode(&raw(TWELVE_HOURS | PM | 0x12)).hours, 12); // 12 PM
        assert_eq!(decode(&raw(TWELVE_HOURS | PM | 0x03)).hours, 15);
        assert_eq!(decode(&raw(0x21)).hours, 21);
    }

    #[test]
    fn temperature_in_quarter_degrees() {
        let mut rtc = Ds3231::new(Chip { registers: [0; 0x13] });
        rtc.i2c.registers[0x11] = 25;
        rtc.i2c.registers[0x12] = 0b11 << 6;
        assert_eq!(rtc.temperature_centi_c().unwrap(), 2_575);
        rtc.i2c.registers[0x11] = (-3i8) as u8;
        rtc.i2c.registers[0x12] = 0;
        assert_eq!(rtc.temperature_centi_c().unwrap(), -300);
    }
}
