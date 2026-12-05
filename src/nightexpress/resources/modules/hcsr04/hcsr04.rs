//! HC-SR04 ultrasonic distance sensor (2 cm to 4 m; pins VCC, TRIG, ECHO, GND). Added to the
//! project by NightExpress ("Add module"); it is yours to change (0BSD).
//!
//! A 10 µs pulse on TRIG sends a burst of ultrasound; ECHO then stays high for as long as the
//! sound took to come back. The driver times ECHO with a counter of core cycles that counts down
//! and wraps every 2^24 cycles, as the Cortex-M SysTick does (`cycles` reads it, `core_hz` is its
//! rate): exact whatever the clock, and on every Cortex-M, M0+ included. The counter may wrap any
//! number of times during a measurement: it is read often enough.
//!
//! ECHO gives 5 V on the 5 V HC-SR04: wire it through a divider (1 kΩ from ECHO, 2 kΩ to GND) or
//! use a 3.3 V HC-SR04P / RCWL-1601. Leave at least 60 ms between measurements.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::digital::{InputPin, OutputPin};

const COUNTER_MASK: u32 = 0x00FF_FFFF; // SysTick: 24 bits
const TRIGGER_US: u32 = 10;
const ECHO_START_TIMEOUT_US: u32 = 10_000; // the burst takes ~0.5 ms; clones up to a few ms
const ECHO_TIMEOUT_US: u32 = 30_000; // 4 m and back is 23.3 ms
const SETTLE_TIMEOUT_US: u32 = 100_000; // some clones keep ECHO high long after a miss
/// The farthest distance the sensor measures, in millimetres.
pub const MAX_MM: u32 = 4_000;

#[derive(Debug)]
pub enum Error<P> {
    /// Setting TRIG or reading ECHO failed.
    Pin(P),
    /// ECHO never went high after the trigger: TRIG, ECHO or 5 V not wired.
    NoEcho,
    /// No echo came back in time: nothing within 4 m (or something soft or slanted).
    OutOfRange,
    /// ECHO stayed high from the last measurement: measured too soon after it.
    Busy,
}

pub struct HcSr04<TRIG, ECHO, C> {
    trig: TRIG,
    echo: ECHO,
    cycles: C,
    core_hz: u32,
    speed_mm_per_s: u32,
}

/// Elapsed cycles of the down-counting, wrapping counter, summed read by read.
struct Stopwatch {
    last: u32,
    total: u64,
}

impl Stopwatch {
    fn lap(&mut self, now: u32) -> u64 {
        self.total += u64::from(self.last.wrapping_sub(now) & COUNTER_MASK);
        self.last = now;
        self.total
    }
}

impl<TRIG, ECHO, C, P> HcSr04<TRIG, ECHO, C>
where
    TRIG: OutputPin<Error = P>,
    ECHO: InputPin<Error = P>,
    C: FnMut() -> u32,
{
    /// The sensor on ``trig`` (an output, low) and ``echo`` (an input); ``cycles`` reads the
    /// counter (SysTick's current value), which runs at ``core_hz``.
    pub fn new(trig: TRIG, echo: ECHO, cycles: C, core_hz: u32) -> Self {
        let mut sensor = HcSr04 { trig, echo, cycles, core_hz, speed_mm_per_s: 0 };
        sensor.set_temperature(20);
        sensor
    }

    /// The air temperature, for the speed of sound: 331.3 m/s + 0.606 m/s per °C (343.4 at
    /// 20 °C, the default). 10 °C off changes the distance by under 2 %.
    pub fn set_temperature(&mut self, celsius: i16) {
        let speed = 331_300 + 606 * i32::from(celsius.clamp(-40, 80));
        self.speed_mm_per_s = speed as u32;
    }

    /// One measurement, in millimetres.
    pub fn distance_mm(&mut self) -> Result<u32, Error<P>> {
        let us = self.echo_us()?;
        let mm = (u64::from(us) * u64::from(self.speed_mm_per_s) / 2_000_000) as u32;
        if mm > MAX_MM {
            return Err(Error::OutOfRange);
        }
        Ok(mm)
    }

    /// One measurement: how long ECHO stayed high, in microseconds (there and back).
    pub fn echo_us(&mut self) -> Result<u32, Error<P>> {
        // ECHO must be low before the trigger.
        let mut watch = self.start();
        while self.echo.is_high().map_err(Error::Pin)? {
            if self.elapsed_us(&mut watch) > SETTLE_TIMEOUT_US {
                return Err(Error::Busy);
            }
        }
        self.trig.set_high().map_err(Error::Pin)?;
        let mut watch = self.start();
        while self.elapsed_us(&mut watch) < TRIGGER_US {}
        self.trig.set_low().map_err(Error::Pin)?;

        let mut watch = self.start();
        while !self.echo.is_high().map_err(Error::Pin)? {
            if self.elapsed_us(&mut watch) > ECHO_START_TIMEOUT_US {
                return Err(Error::NoEcho);
            }
        }
        let mut watch = self.start();
        loop {
            let high = self.elapsed_us(&mut watch);
            if !self.echo.is_high().map_err(Error::Pin)? {
                return Ok(high);
            }
            if high > ECHO_TIMEOUT_US {
                return Err(Error::OutOfRange);
            }
        }
    }

    fn start(&mut self) -> Stopwatch {
        Stopwatch { last: (self.cycles)(), total: 0 }
    }

    /// Microseconds since ``watch`` started.
    fn elapsed_us(&mut self, watch: &mut Stopwatch) -> u32 {
        let cycles = watch.lap((self.cycles)());
        (cycles * 1_000_000 / u64::from(self.core_hz.max(1))) as u32
    }
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use core::convert::Infallible;
    use std::cell::RefCell;
    use std::rc::Rc;

    /// Time in core cycles, moved on by every read; the sensor answers a trigger after `delay`
    /// cycles with an echo `width` cycles long.
    struct World {
        now: u64,
        step: u64, // cycles a read of the counter or of ECHO takes
        trig_high_at: Option<u64>,
        trig_width: u64,
        echo_from: Option<u64>,
        delay: u64,
        width: u64,
        present: bool,
        stuck_until: u64,
    }

    impl World {
        fn new(hz: u64, delay_us: u64, width_us: u64) -> Self {
            World {
                now: 0x00F0_0000, // close to a wrap of the counter
                step: 5,
                trig_high_at: None,
                trig_width: 0,
                echo_from: None,
                delay: delay_us * hz / 1_000_000,
                width: width_us * hz / 1_000_000,
                present: true,
                stuck_until: 0,
            }
        }

        fn echo(&mut self) -> bool {
            self.now += self.step;
            if self.now < self.stuck_until {
                return true;
            }
            match self.echo_from {
                Some(from) => self.now >= from && self.now < from + self.width,
                None => false,
            }
        }
    }

    type Shared = Rc<RefCell<World>>;
    struct Trig(Shared);
    struct Echo(Shared);

    impl embedded_hal::digital::ErrorType for Trig {
        type Error = Infallible;
    }
    impl embedded_hal::digital::ErrorType for Echo {
        type Error = Infallible;
    }
    impl OutputPin for Trig {
        fn set_high(&mut self) -> Result<(), Infallible> {
            let mut world = self.0.borrow_mut();
            world.trig_high_at = Some(world.now);
            Ok(())
        }
        fn set_low(&mut self) -> Result<(), Infallible> {
            let mut world = self.0.borrow_mut();
            if let Some(at) = world.trig_high_at.take() {
                world.trig_width = world.now - at;
                if world.present {
                    world.echo_from = Some(world.now + world.delay);
                }
            }
            Ok(())
        }
    }
    impl InputPin for Echo {
        fn is_high(&mut self) -> Result<bool, Infallible> {
            Ok(self.0.borrow_mut().echo())
        }
        fn is_low(&mut self) -> Result<bool, Infallible> {
            self.is_high().map(|high| !high)
        }
    }

    fn sensor(world: World, hz: u32) -> (HcSr04<Trig, Echo, impl FnMut() -> u32>, Shared) {
        let shared = Rc::new(RefCell::new(world));
        let clock = shared.clone();
        let cycles = move || {
            let mut world = clock.borrow_mut();
            world.now += world.step;
            // SysTick counts down from 0xFF_FFFF and wraps.
            (COUNTER_MASK - (world.now as u32 & COUNTER_MASK)) & COUNTER_MASK
        };
        (HcSr04::new(Trig(shared.clone()), Echo(shared.clone()), cycles, hz), shared)
    }

    #[test]
    fn one_metre_at_the_default_clock() {
        // 1 m at 343.4 m/s: 2 m there and back in 5824 µs.
        let (mut sonar, world) = sensor(World::new(8_000_000, 500, 5_824), 8_000_000);
        let mm = sonar.distance_mm().unwrap();
        assert!((995..=1_005).contains(&mm), "{mm}");
        assert!(world.borrow().trig_width >= 80, "TRIG high for 10 µs at 8 MHz");
    }

    #[test]
    fn the_counter_may_wrap_many_times() {
        // 480 MHz: the 24-bit counter wraps every 35 ms; 3.5 m takes 20.4 ms.
        let hz = 480_000_000;
        let (mut sonar, _world) = sensor(World::new(hz as u64, 500, 20_384), hz);
        let mm = sonar.distance_mm().unwrap();
        assert!((3_490..=3_510).contains(&mm), "{mm}");
    }

    #[test]
    fn no_sensor_is_no_echo() {
        let mut world = World::new(8_000_000, 500, 5_824);
        world.present = false;
        let (mut sonar, _world) = sensor(world, 8_000_000);
        assert!(matches!(sonar.distance_mm(), Err(Error::NoEcho)));
    }

    #[test]
    fn nothing_in_front_is_out_of_range() {
        // A miss: ECHO high for 38 ms.
        let (mut sonar, _world) = sensor(World::new(16_000_000, 500, 38_000), 16_000_000);
        assert!(matches!(sonar.distance_mm(), Err(Error::OutOfRange)));
    }

    #[test]
    fn echo_still_high_is_busy() {
        let mut world = World::new(8_000_000, 500, 5_824);
        world.stuck_until = u64::MAX;
        let (mut sonar, _world) = sensor(world, 8_000_000);
        assert!(matches!(sonar.distance_mm(), Err(Error::Busy)));
    }

    #[test]
    fn the_temperature_changes_the_speed_of_sound() {
        let (mut sonar, _world) = sensor(World::new(8_000_000, 500, 5_824), 8_000_000);
        sonar.set_temperature(0);
        let cold = sonar.distance_mm().unwrap();
        assert!((960..=970).contains(&cold), "{cold}"); // 331.3 m/s: 965 mm
    }
}
