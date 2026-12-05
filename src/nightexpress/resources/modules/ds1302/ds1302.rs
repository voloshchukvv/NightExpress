//! DS1302 real-time clock with a coin cell (the small modules with pins VCC, GND, CLK, DAT, RST):
//! the date and time keep going while the board is off. Added to the project by NightExpress
//! ("Add module"); it is yours to change (0BSD).
//!
//! The DS1302 has no I2C or SPI: three lines are worked bit by bit. RST (CE) high starts a
//! transfer, the data goes on DAT (I/O) with each rising edge of CLK (SCLK), the lowest bit
//! first. DAT goes both ways: the driver drives it while the chip listens and lets go of it while
//! the chip answers, through the `direction` function given to `new` (with embassy: a `Flex` pin
//! switched by `set_as_output` / `set_as_input`). `wait` pauses about a microsecond: the chip takes
//! at most 0.5 MHz at 2 V.
//!
//! Besides the clock the chip keeps 31 bytes of RAM while the battery lasts (`read_ram`,
//! `write_ram`). The trickle charger is left as the chip starts (off): a CR2032 is not
//! rechargeable.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::digital::{InputPin, OutputPin};

// Command bytes (datasheet, figure 3): bit 7 always 1, bit 6 RAM, bits 5..1 the address, bit 0
// read. The clock registers in a burst: seconds, minutes, hours, date, month, weekday, year,
// control (write protect).
const CLOCK_BURST_WRITE: u8 = 0xBE;
const CLOCK_BURST_READ: u8 = 0xBF;
const CONTROL_WRITE: u8 = 0x8E;
const RAM_WRITE: u8 = 0xC0;
const CLOCK_HALT: u8 = 0x80; // bit 7 of the seconds: the oscillator is stopped
const HOURS_12: u8 = 0x80; // bit 7 of the hours: 12-hour mode
const HOURS_PM: u8 = 0x20; // bit 5 in 12-hour mode
/// The bytes of RAM.
pub const RAM_SIZE: u8 = 31;

/// Which way DAT goes next.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Direction {
    /// The driver sends: push-pull output.
    Output,
    /// The chip answers: input.
    Input,
}

#[derive(Debug)]
pub enum Error<P> {
    /// Setting or reading a pin failed.
    Pin(P),
    /// Only zeros or only ones came back: no chip on the wires (or no power).
    NoAnswer,
    /// The time read is not a time (a clock never set), or the one to set is not.
    InvalidTime,
    /// A RAM byte past `RAM_SIZE`.
    BadAddress,
}

/// A date and time, 2000..=2099, 24-hour.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DateTime {
    pub year: u16,
    pub month: u8,
    pub day: u8,
    /// 1 = Monday .. 7 = Sunday.
    pub weekday: u8,
    pub hours: u8,
    pub minutes: u8,
    pub seconds: u8,
}

impl DateTime {
    /// The weekday is worked out from the date.
    pub fn new(year: u16, month: u8, day: u8, hours: u8, minutes: u8, seconds: u8) -> Self {
        DateTime { year, month, day, weekday: weekday(year, month, day), hours, minutes, seconds }
    }

    fn is_valid(&self) -> bool {
        (2000..=2099).contains(&self.year)
            && (1..=12).contains(&self.month)
            && self.day >= 1
            && self.day <= days_in_month(self.year, self.month)
            && (1..=7).contains(&self.weekday)
            && self.hours < 24
            && self.minutes < 60
            && self.seconds < 60
    }
}

pub struct Ds1302<CE, CLK, IO, F, W> {
    ce: CE,
    clk: CLK,
    io: IO,
    direction: F,
    wait: W,
}

impl<CE, CLK, IO, F, W, P> Ds1302<CE, CLK, IO, F, W>
where
    CE: OutputPin<Error = P>,
    CLK: OutputPin<Error = P>,
    IO: InputPin<Error = P> + OutputPin<Error = P>,
    F: FnMut(&mut IO, Direction),
    W: FnMut(),
{
    /// The clock on RST (``ce``), CLK and DAT (``io``); ``direction`` turns DAT around, ``wait``
    /// pauses about a microsecond. Nothing is sent until `init`.
    pub fn new(ce: CE, clk: CLK, io: IO, direction: F, wait: W) -> Self {
        Ds1302 { ce, clk, io, direction, wait }
    }

    /// Check that the chip answers and allow writing to it (write protect off). True: the clock
    /// runs and holds a time; false: it is stopped or was never set (first power-up, a flat
    /// battery), so `set` it.
    pub fn init(&mut self) -> Result<bool, Error<P>> {
        self.ce.set_low().map_err(Error::Pin)?;
        self.clk.set_low().map_err(Error::Pin)?;
        let registers = self.clock_registers()?;
        self.transfer_out(CONTROL_WRITE, &[0x00])?; // allowed even while write protect is on
        Ok(registers[0] & CLOCK_HALT == 0 && decode(&registers).is_some())
    }

    /// Whether the oscillator runs.
    pub fn is_running(&mut self) -> Result<bool, Error<P>> {
        Ok(self.clock_registers()?[0] & CLOCK_HALT == 0)
    }

    /// The date and time, all registers read at once (they cannot roll over half-way).
    pub fn read(&mut self) -> Result<DateTime, Error<P>> {
        decode(&self.clock_registers()?).ok_or(Error::InvalidTime)
    }

    /// Set the date and time and start the clock (24-hour mode, write protect off).
    pub fn set(&mut self, time: &DateTime) -> Result<(), Error<P>> {
        if !time.is_valid() {
            return Err(Error::InvalidTime);
        }
        self.transfer_out(CONTROL_WRITE, &[0x00])?;
        let registers = [
            bcd(time.seconds), // CLOCK_HALT clear: the clock runs
            bcd(time.minutes),
            bcd(time.hours), // HOURS_12 clear: 24-hour mode
            bcd(time.day),
            bcd(time.month),
            time.weekday,
            bcd((time.year - 2000) as u8),
            0x00, // control: write protect off
        ];
        self.transfer_out(CLOCK_BURST_WRITE, &registers) // a clock burst must write all eight
    }

    /// A byte of the RAM the battery keeps, 0..`RAM_SIZE`.
    pub fn read_ram(&mut self, address: u8) -> Result<u8, Error<P>> {
        if address >= RAM_SIZE {
            return Err(Error::BadAddress);
        }
        let mut value = [0u8];
        self.transfer_in(RAM_WRITE | (address << 1) | 1, &mut value)?;
        Ok(value[0])
    }

    pub fn write_ram(&mut self, address: u8, value: u8) -> Result<(), Error<P>> {
        if address >= RAM_SIZE {
            return Err(Error::BadAddress);
        }
        self.transfer_out(RAM_WRITE | (address << 1), &[value])
    }

    fn clock_registers(&mut self) -> Result<[u8; 8], Error<P>> {
        let mut registers = [0u8; 8];
        self.transfer_in(CLOCK_BURST_READ, &mut registers)?;
        if registers.iter().all(|&b| b == 0x00) || registers.iter().all(|&b| b == 0xFF) {
            return Err(Error::NoAnswer);
        }
        Ok(registers)
    }

    // --- the three-wire transfer (datasheet, figure 4) ------------------------------------------

    fn transfer_out(&mut self, command: u8, data: &[u8]) -> Result<(), Error<P>> {
        self.begin()?;
        self.send(command, false)?;
        for &byte in data {
            self.send(byte, false)?;
        }
        self.end()
    }

    fn transfer_in(&mut self, command: u8, data: &mut [u8]) -> Result<(), Error<P>> {
        self.begin()?;
        self.send(command, true)?;
        for byte in data.iter_mut() {
            *byte = self.receive()?;
        }
        self.end()
    }

    fn begin(&mut self) -> Result<(), Error<P>> {
        self.clk.set_low().map_err(Error::Pin)?;
        (self.direction)(&mut self.io, Direction::Output);
        self.ce.set_high().map_err(Error::Pin)?;
        self.pause(4); // CE to CLK setup: 4 µs at 2 V
        Ok(())
    }

    fn end(&mut self) -> Result<(), Error<P>> {
        self.ce.set_low().map_err(Error::Pin)?;
        self.pause(4); // CE inactive time: 4 µs at 2 V
        Ok(())
    }

    /// One byte to the chip, the lowest bit first, each taken on a rising edge of CLK. With
    /// ``then_read``, DAT is let go after the last rising edge: the chip drives its first bit
    /// from the falling edge that follows.
    fn send(&mut self, byte: u8, then_read: bool) -> Result<(), Error<P>> {
        for bit in 0..8 {
            if byte & (1 << bit) != 0 {
                self.io.set_high().map_err(Error::Pin)?;
            } else {
                self.io.set_low().map_err(Error::Pin)?;
            }
            self.pause(1);
            self.clk.set_high().map_err(Error::Pin)?;
            self.pause(1);
            if bit == 7 && then_read {
                (self.direction)(&mut self.io, Direction::Input);
            }
            self.clk.set_low().map_err(Error::Pin)?;
        }
        Ok(())
    }

    /// One byte from the chip, the lowest bit first: each bit is there after a falling edge.
    fn receive(&mut self) -> Result<u8, Error<P>> {
        let mut byte = 0;
        for bit in 0..8 {
            self.pause(1);
            if self.io.is_high().map_err(Error::Pin)? {
                byte |= 1 << bit;
            }
            self.clk.set_high().map_err(Error::Pin)?;
            self.pause(1);
            self.clk.set_low().map_err(Error::Pin)?;
        }
        Ok(byte)
    }

    fn pause(&mut self, microseconds: u32) {
        for _ in 0..microseconds {
            (self.wait)();
        }
    }
}

/// The eight clock registers as a date and time; None if they do not hold one.
fn decode(registers: &[u8; 8]) -> Option<DateTime> {
    let hours = if registers[2] & HOURS_12 != 0 {
        let hour = unbcd(registers[2] & 0x1F)?; // 1..=12
        if !(1..=12).contains(&hour) {
            return None;
        }
        hour % 12 + if registers[2] & HOURS_PM != 0 { 12 } else { 0 }
    } else {
        unbcd(registers[2] & 0x3F)?
    };
    let time = DateTime {
        seconds: unbcd(registers[0] & 0x7F)?,
        minutes: unbcd(registers[1] & 0x7F)?,
        hours,
        day: unbcd(registers[3] & 0x3F)?,
        month: unbcd(registers[4] & 0x1F)?,
        weekday: registers[5] & 0x07,
        year: 2000 + unbcd(registers[6])? as u16,
    };
    time.is_valid().then_some(time)
}

fn bcd(value: u8) -> u8 {
    (value / 10) << 4 | value % 10
}

fn unbcd(value: u8) -> Option<u8> {
    let (tens, ones) = (value >> 4, value & 0x0F);
    (tens <= 9 && ones <= 9).then_some(tens * 10 + ones)
}

fn is_leap(year: u16) -> bool {
    year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)
}

fn days_in_month(year: u16, month: u8) -> u8 {
    match month {
        2 if is_leap(year) => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

/// 1 = Monday .. 7 = Sunday (Sakamoto's method).
fn weekday(year: u16, month: u8, day: u8) -> u8 {
    const T: [u16; 12] = [0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4];
    let y = if month < 3 { year - 1 } else { year };
    let sunday_first = (y + y / 4 - y / 100 + y / 400 + T[(month - 1) as usize] + day as u16) % 7;
    if sunday_first == 0 {
        7
    } else {
        sunday_first as u8
    }
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use core::convert::Infallible;
    use std::cell::RefCell;
    use std::rc::Rc;
    use std::vec::Vec;

    /// A model of the DS1302 at the level of its pins: it counts the edges of CLK while CE is
    /// high, takes a bit on each rising edge and drives DAT from the falling edges of a read.
    struct Chip {
        clock: [u8; 8],
        ram: [u8; 31],
        ce: bool,
        clk: bool,
        mcu_level: bool,          // what the MCU drives on DAT
        mcu_drives: bool,         // DAT is an output of the MCU
        chip_level: Option<bool>, // what the chip drives on DAT; None: let go
        bits: Vec<bool>,          // taken since CE went high
        reading: Option<u8>,      // the command of a read in progress
        out: Vec<u8>,             // the bytes the chip sends
        out_bit: usize,
        present: bool,
    }

    impl Chip {
        fn new() -> Self {
            Chip {
                clock: [0x80, 0, 0, 1, 1, 1, 0, 0x80], // as after power-up: halted, protected
                ram: [0; 31],
                ce: false,
                clk: false,
                mcu_level: false,
                mcu_drives: true,
                chip_level: None,
                bits: Vec::new(),
                reading: None,
                out: Vec::new(),
                out_bit: 0,
                present: true,
            }
        }

        fn byte(bits: &[bool]) -> u8 {
            bits.iter().enumerate().fold(0, |b, (i, &on)| b | ((on as u8) << i))
        }

        fn set_ce(&mut self, high: bool) {
            if high && !self.ce {
                assert!(!self.clk, "CE raised while CLK is high");
                self.bits.clear();
                self.reading = None;
            }
            if !high {
                self.chip_level = None;
                self.reading = None;
            }
            self.ce = high;
        }

        fn rising(&mut self) {
            if !self.ce || self.reading.is_some() {
                return;
            }
            assert!(self.mcu_drives, "a bit clocked in while DAT is an input");
            self.bits.push(self.mcu_level);
            if self.bits.len() % 8 != 0 {
                return;
            }
            let command = Self::byte(&self.bits[..8]);
            assert!(command & 0x80 != 0, "bit 7 of a command must be 1");
            let index = ((command >> 1) & 0x1F) as usize;
            let ram = command & 0x40 != 0;
            if command & 1 != 0 {
                self.reading = Some(command);
                self.out = if ram && index == 31 {
                    self.ram.to_vec()
                } else if ram {
                    std::vec![self.ram[index]]
                } else if index == 31 {
                    self.clock.to_vec()
                } else {
                    std::vec![self.clock[index]]
                };
                self.out_bit = 0;
                return;
            }
            let data = &self.bits[8..];
            if data.is_empty() {
                return;
            }
            let value = Self::byte(&data[data.len() - 8..]);
            let n = data.len() / 8 - 1; // the byte of the burst
            let protected = self.clock[7] & 0x80 != 0;
            match (ram, index) {
                (false, 7) => self.clock[7] = value, // control: always writable
                (false, 31) if !protected && n < 8 => self.clock[n] = value,
                (false, i) if !protected && i < 7 => self.clock[i] = value,
                (true, i) if !protected && i < 31 => self.ram[i] = value,
                _ => {}
            }
        }

        fn falling(&mut self) {
            if self.reading.is_none() || !self.present {
                return;
            }
            assert!(!self.mcu_drives, "the chip drives DAT while the MCU drives it too");
            let byte = self.out.get(self.out_bit / 8).copied().unwrap_or(0);
            self.chip_level = Some(byte & (1 << (self.out_bit % 8)) != 0);
            self.out_bit += 1;
        }

        fn set_clk(&mut self, high: bool) {
            if high && !self.clk {
                self.rising();
            } else if !high && self.clk {
                self.falling();
            }
            self.clk = high;
        }
    }

    type Shared = Rc<RefCell<Chip>>;
    #[derive(Clone, Copy)]
    enum Line {
        Ce,
        Clk,
    }
    struct Out(Shared, Line);
    struct Dat(Shared);

    impl embedded_hal::digital::ErrorType for Out {
        type Error = Infallible;
    }
    impl embedded_hal::digital::ErrorType for Dat {
        type Error = Infallible;
    }
    impl OutputPin for Out {
        fn set_low(&mut self) -> Result<(), Infallible> {
            self.set(false)
        }
        fn set_high(&mut self) -> Result<(), Infallible> {
            self.set(true)
        }
    }
    impl Out {
        fn set(&mut self, high: bool) -> Result<(), Infallible> {
            let mut chip = self.0.borrow_mut();
            match self.1 {
                Line::Ce => chip.set_ce(high),
                Line::Clk => chip.set_clk(high),
            }
            Ok(())
        }
    }
    impl OutputPin for Dat {
        fn set_low(&mut self) -> Result<(), Infallible> {
            self.0.borrow_mut().mcu_level = false;
            Ok(())
        }
        fn set_high(&mut self) -> Result<(), Infallible> {
            self.0.borrow_mut().mcu_level = true;
            Ok(())
        }
    }
    impl InputPin for Dat {
        fn is_high(&mut self) -> Result<bool, Infallible> {
            let chip = self.0.borrow();
            assert!(!chip.mcu_drives, "DAT read while it is an output");
            Ok(chip.chip_level.unwrap_or(false)) // the pull-down when nothing drives it
        }
        fn is_low(&mut self) -> Result<bool, Infallible> {
            self.is_high().map(|high| !high)
        }
    }

    type Clock = Ds1302<Out, Out, Dat, fn(&mut Dat, Direction), fn()>;

    fn direction(dat: &mut Dat, direction: Direction) {
        dat.0.borrow_mut().mcu_drives = direction == Direction::Output;
    }

    fn clock(chip: Chip) -> (Clock, Shared) {
        let shared = Rc::new(RefCell::new(chip));
        let rtc = Ds1302::new(
            Out(shared.clone(), Line::Ce),
            Out(shared.clone(), Line::Clk),
            Dat(shared.clone()),
            direction as fn(&mut Dat, Direction),
            (|| {}) as fn(),
        );
        (rtc, shared)
    }

    #[test]
    fn a_new_chip_is_stopped_until_it_is_set() {
        let (mut rtc, chip) = clock(Chip::new());
        assert!(!rtc.init().unwrap());
        assert_eq!(chip.borrow().clock[7], 0x00, "write protect off");
        let time = DateTime::new(2026, 12, 5, 21, 30, 15);
        rtc.set(&time).unwrap();
        assert!(rtc.is_running().unwrap());
        assert_eq!(rtc.read().unwrap(), time);
        assert!(rtc.init().unwrap());
        // Registers in BCD, 24-hour mode, the clock running.
        assert_eq!(&chip.borrow().clock[..7], &[0x15, 0x30, 0x21, 0x05, 0x12, 6, 0x26]);
    }

    #[test]
    fn no_chip_on_the_wires_is_no_answer() {
        let mut chip = Chip::new();
        chip.present = false;
        let (mut rtc, _chip) = clock(chip);
        assert!(matches!(rtc.init(), Err(Error::NoAnswer)));
    }

    #[test]
    fn a_12_hour_clock_is_read_as_24_hours() {
        let mut chip = Chip::new();
        // 2026-03-01, 11:05:09 PM in 12-hour mode.
        chip.clock = [0x09, 0x05, HOURS_12 | HOURS_PM | 0x11, 0x01, 0x03, 7, 0x26, 0];
        let (mut rtc, _chip) = clock(chip);
        let time = rtc.read().unwrap();
        assert_eq!((time.hours, time.minutes, time.seconds), (23, 5, 9));
        assert_eq!((time.year, time.month, time.day), (2026, 3, 1));
    }

    #[test]
    fn a_time_that_is_not_one_is_refused() {
        let (mut rtc, _chip) = clock(Chip::new());
        rtc.init().unwrap();
        assert!(matches!(rtc.set(&DateTime::new(2026, 2, 30, 0, 0, 0)), Err(Error::InvalidTime)));
        assert!(matches!(rtc.set(&DateTime::new(2026, 1, 1, 24, 0, 0)), Err(Error::InvalidTime)));
    }

    #[test]
    fn the_ram_keeps_bytes() {
        let (mut rtc, chip) = clock(Chip::new());
        rtc.init().unwrap();
        rtc.write_ram(0, 0xA5).unwrap();
        rtc.write_ram(30, 0x5A).unwrap();
        assert_eq!(rtc.read_ram(0).unwrap(), 0xA5);
        assert_eq!(rtc.read_ram(30).unwrap(), 0x5A);
        assert_eq!(chip.borrow().ram[30], 0x5A);
        assert!(matches!(rtc.read_ram(31), Err(Error::BadAddress)));
    }

    #[test]
    fn weekdays_and_bcd() {
        assert_eq!(weekday(2026, 12, 5), 6); // a Saturday
        assert_eq!(weekday(2024, 2, 29), 4); // a Thursday
        assert_eq!(weekday(2000, 1, 2), 7); // a Sunday
        assert_eq!(bcd(59), 0x59);
        assert_eq!(unbcd(0x59), Some(59));
        assert_eq!(unbcd(0x5A), None);
    }
}
