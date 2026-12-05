//! RC522 (MFRC522) RFID reader for 13.56 MHz cards and key fobs (MIFARE Classic, Ultralight,
//! NTAG…) over SPI: reads the card's UID, its unique number. Added to the project by NightExpress
//! ("Add module"); it is yours to change (0BSD).
//!
//! Works with any `embedded_hal::spi::SpiBus` (mode 0, up to 10 MHz) and two `OutputPin`s: SDA
//! (the chip select; the pin is named SDA on the module) and RST (low: the chip sleeps).
//! `read_card` finds a card that has just been brought to the reader, reads its UID and puts it
//! to sleep (HLTA): the same card is found again only after it has been taken away and brought
//! back, so a loop that calls `read_card` reports each touch once.
//!
//! The protocol is ISO/IEC 14443-3 type A: REQA wakes the cards in the field, ANTICOLLISION and
//! SELECT read the UID cascade level by level (4, 7 or 10 bytes). The CRC_A the card expects is
//! worked out here, not by the chip.

#![allow(dead_code)] // not every function is used by every program

use embedded_hal::digital::OutputPin;
use embedded_hal::spi::SpiBus;

// Registers (MFRC522 datasheet, 9.2).
const COMMAND: u8 = 0x01;
const COM_IRQ: u8 = 0x04;
const ERROR: u8 = 0x06;
const FIFO_DATA: u8 = 0x09;
const FIFO_LEVEL: u8 = 0x0A;
const CONTROL: u8 = 0x0C;
const BIT_FRAMING: u8 = 0x0D;
const COLL: u8 = 0x0E;
const MODE: u8 = 0x11;
const TX_MODE: u8 = 0x12;
const RX_MODE: u8 = 0x13;
const TX_CONTROL: u8 = 0x14;
const TX_ASK: u8 = 0x15;
const MOD_WIDTH: u8 = 0x24;
const T_MODE: u8 = 0x2A;
const T_PRESCALER: u8 = 0x2B;
const T_RELOAD_H: u8 = 0x2C;
const T_RELOAD_L: u8 = 0x2D;
const VERSION: u8 = 0x37;

// Commands (10.3).
const IDLE: u8 = 0x00;
const TRANSCEIVE: u8 = 0x0C;
const SOFT_RESET: u8 = 0x0F;
const POWER_DOWN: u8 = 0x10; // the bit of COMMAND that stays set while the chip starts

// ComIrqReg bits.
const TIMER_IRQ: u8 = 0x01;
const IDLE_IRQ: u8 = 0x10;
const RX_IRQ: u8 = 0x20;
// ErrorReg bits.
const PROTOCOL_ERR: u8 = 0x01;
const PARITY_ERR: u8 = 0x02;
const COLL_ERR: u8 = 0x08;
const BUFFER_OVFL: u8 = 0x10;

// ISO/IEC 14443-3 type A.
const REQA: u8 = 0x26;
const HLTA: u8 = 0x50;
const CASCADE_TAG: u8 = 0x88; // the first UID byte of a level that is not the last
const SELECT: [u8; 3] = [0x93, 0x95, 0x97]; // cascade levels 1, 2, 3
const SAK_UID_NOT_COMPLETE: u8 = 0x04;

/// How many times the end of a command is polled: far longer than the 25 ms timeout the chip
/// signals by itself, a guard against a chip that stopped answering.
const POLL_LIMIT: u32 = 20_000;

#[derive(Debug)]
pub enum Error<S, P> {
    /// The SPI bus failed.
    Spi(S),
    /// Setting SDA (CS) or RST failed.
    Pin(P),
    /// VersionReg read 0x00 or 0xFF: no chip answers on the bus (wires, 3.3 V).
    NoChip(u8),
    /// The card stopped answering half-way: taken away too soon.
    NoAnswer,
    /// Two or more cards answered at once.
    Collision,
    /// A garbled answer (parity, CRC, length): the card is at the edge of the field.
    BadFrame,
}

/// A card that was read: its UID (4, 7 or 10 bytes) and what it said it is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Card {
    uid: [u8; 10],
    len: u8,
    sak: u8,
    atqa: [u8; 2],
}

impl Card {
    /// The unique number of the card, the first byte first (as phone apps show it).
    pub fn uid(&self) -> &[u8] {
        &self.uid[..self.len as usize]
    }

    /// SAK, the byte that tells the type of the card.
    pub fn sak(&self) -> u8 {
        self.sak
    }

    /// ATQA, the answer to REQA (two bytes, the low one first).
    pub fn atqa(&self) -> [u8; 2] {
        self.atqa
    }

    /// The type of the card from its SAK (NXP AN10833).
    pub fn kind(&self) -> &'static str {
        match self.sak {
            0x09 => "MIFARE Mini",
            0x08 | 0x88 => "MIFARE Classic 1K",
            0x18 => "MIFARE Classic 4K",
            0x00 => "MIFARE Ultralight / NTAG",
            0x10 | 0x11 => "MIFARE Plus",
            0x20 | 0x28 | 0x38 => "ISO 14443-4 (DESFire, a bank card, a phone)",
            _ => "unknown",
        }
    }
}

pub struct Rc522<SPI, CS, RST> {
    spi: SPI,
    cs: CS,
    rst: RST,
}

impl<SPI, CS, RST, P> Rc522<SPI, CS, RST>
where
    SPI: SpiBus,
    CS: OutputPin<Error = P>,
    RST: OutputPin<Error = P>,
{
    /// The reader on its own SPI bus (SCK, MOSI, MISO wired), SDA and RST on GPIO outputs.
    /// Nothing is sent until `init`.
    pub fn new(spi: SPI, cs: CS, rst: RST) -> Self {
        Rc522 { spi, cs, rst }
    }

    /// Wake the chip (RST) and set it up for type A cards; `delay_ms` waits that many
    /// milliseconds. Returns VersionReg: 0x91 or 0x92 for an NXP MFRC522, 0x88, 0x89 or 0xB2
    /// for a clone (FM17522), which work the same.
    pub fn init(&mut self, mut delay_ms: impl FnMut(u32)) -> Result<u8, Error<SPI::Error, P>> {
        self.cs.set_high().map_err(Error::Pin)?;
        self.rst.set_low().map_err(Error::Pin)?;
        delay_ms(1);
        self.rst.set_high().map_err(Error::Pin)?;
        delay_ms(50); // the crystal starts
        self.write(COMMAND, SOFT_RESET)?;
        delay_ms(50);
        let mut tries = 0;
        while self.read(COMMAND)? & POWER_DOWN != 0 && tries < 100 {
            delay_ms(1);
            tries += 1;
        }
        let version = self.read(VERSION)?;
        if version == 0x00 || version == 0xFF {
            return Err(Error::NoChip(version));
        }
        self.write(TX_MODE, 0x00)?; // 106 kbit/s, no CRC added by the chip
        self.write(RX_MODE, 0x00)?;
        self.write(MOD_WIDTH, 0x26)?;
        // The timer: started at the end of each sending, 25 ms (13.56 MHz / (2·169 + 1) · 1000).
        self.write(T_MODE, 0x80)?;
        self.write(T_PRESCALER, 0xA9)?;
        self.write(T_RELOAD_H, 0x03)?;
        self.write(T_RELOAD_L, 0xE8)?;
        self.write(TX_ASK, 0x40)?; // 100 % ASK, as type A needs
        self.write(MODE, 0x3D)?; // CRC preset 0x6363 (CRC_A)
        self.antenna(true)?;
        Ok(version)
    }

    /// Switch the antenna (the field that powers the cards) on or off.
    pub fn antenna(&mut self, on: bool) -> Result<(), Error<SPI::Error, P>> {
        let value = self.read(TX_CONTROL)?;
        self.write(TX_CONTROL, if on { value | 0x03 } else { value & !0x03 })
    }

    /// The card just brought to the reader, or None. The card is put to sleep afterwards, so
    /// it is reported again only after it has been taken away and brought back.
    pub fn read_card(&mut self) -> Result<Option<Card>, Error<SPI::Error, P>> {
        let mut atqa = [0u8; 2];
        match self.transceive(&[REQA], 7, &mut atqa) {
            Ok((2, 0)) => {}
            Ok(_) => return Err(Error::BadFrame),
            Err(Error::NoAnswer) => return Ok(None),
            Err(error) => return Err(error),
        }
        let mut card = Card { uid: [0; 10], len: 0, sak: 0, atqa };
        for select in SELECT {
            let part = self.anticollision(select)?;
            card.sak = self.select(select, &part)?;
            let complete = card.sak & SAK_UID_NOT_COMPLETE == 0;
            let bytes = if complete {
                &part[..4]
            } else if part[0] == CASCADE_TAG {
                &part[1..4]
            } else {
                return Err(Error::BadFrame);
            };
            let len = card.len as usize;
            card.uid[len..len + bytes.len()].copy_from_slice(bytes);
            card.len += bytes.len() as u8;
            if complete {
                self.halt()?;
                return Ok(Some(card));
            }
        }
        Err(Error::BadFrame) // more than three cascade levels
    }

    /// ANTICOLLISION of one cascade level: four UID bytes and their check byte.
    fn anticollision(&mut self, select: u8) -> Result<[u8; 5], Error<SPI::Error, P>> {
        let coll = self.read(COLL)?;
        self.write(COLL, coll & !0x80)?; // ValuesAfterColl: clear the bits after a collision
        let mut part = [0u8; 5];
        match self.transceive(&[select, 0x20], 0, &mut part)? {
            (5, 0) if part[0] ^ part[1] ^ part[2] ^ part[3] == part[4] => Ok(part),
            _ => Err(Error::BadFrame),
        }
    }

    /// SELECT the card with ``part`` (from `anticollision`); its SAK.
    fn select(&mut self, select: u8, part: &[u8; 5]) -> Result<u8, Error<SPI::Error, P>> {
        let mut frame = [select, 0x70, part[0], part[1], part[2], part[3], part[4], 0, 0];
        let crc = crc_a(&frame[..7]);
        frame[7..].copy_from_slice(&crc);
        let mut answer = [0u8; 3];
        match self.transceive(&frame, 0, &mut answer)? {
            (3, 0) if crc_a(&answer[..1]) == [answer[1], answer[2]] => Ok(answer[0]),
            _ => Err(Error::BadFrame),
        }
    }

    /// HLTA: the selected card goes to sleep. It answers nothing, which is the success.
    fn halt(&mut self) -> Result<(), Error<SPI::Error, P>> {
        let mut frame = [HLTA, 0x00, 0, 0];
        let crc = crc_a(&frame[..2]);
        frame[2..].copy_from_slice(&crc);
        match self.transceive(&frame, 0, &mut [0u8; 1]) {
            Ok(_) | Err(Error::NoAnswer) => Ok(()),
            Err(error) => Err(error),
        }
    }

    /// Send ``data`` (the last byte with ``last_bits`` bits, 0: all 8) and receive the answer
    /// into ``answer``: (bytes received, valid bits of the last one, 0: all 8).
    fn transceive(
        &mut self,
        data: &[u8],
        last_bits: u8,
        answer: &mut [u8],
    ) -> Result<(usize, u8), Error<SPI::Error, P>> {
        self.write(COMMAND, IDLE)?;
        self.write(COM_IRQ, 0x7F)?; // clear every interrupt bit
        self.write(FIFO_LEVEL, 0x80)?; // empty the FIFO
        self.write_fifo(data)?;
        self.write(BIT_FRAMING, last_bits & 0x07)?;
        self.write(COMMAND, TRANSCEIVE)?;
        self.write(BIT_FRAMING, 0x80 | (last_bits & 0x07))?; // StartSend
        let mut polls = 0;
        loop {
            let irq = self.read(COM_IRQ)?;
            if irq & (RX_IRQ | IDLE_IRQ) != 0 {
                break;
            }
            polls += 1;
            if irq & TIMER_IRQ != 0 || polls >= POLL_LIMIT {
                self.write(COMMAND, IDLE)?;
                return Err(Error::NoAnswer);
            }
        }
        self.write(BIT_FRAMING, last_bits & 0x07)?;
        let error = self.read(ERROR)?;
        if error & COLL_ERR != 0 {
            return Err(Error::Collision);
        }
        if error & (BUFFER_OVFL | PARITY_ERR | PROTOCOL_ERR) != 0 {
            return Err(Error::BadFrame);
        }
        let received = self.read(FIFO_LEVEL)? as usize;
        if received > answer.len() {
            return Err(Error::BadFrame);
        }
        for byte in &mut answer[..received] {
            *byte = self.read(FIFO_DATA)?;
        }
        let valid_bits = self.read(CONTROL)? & 0x07;
        Ok((received, valid_bits))
    }

    // --- the SPI frames (8.1.2): address byte (bit 7: read), then the data ---------------------

    fn read(&mut self, register: u8) -> Result<u8, Error<SPI::Error, P>> {
        let mut frame = [0x80 | ((register << 1) & 0x7E), 0];
        self.selected(|spi| spi.transfer_in_place(&mut frame))?;
        Ok(frame[1])
    }

    fn write(&mut self, register: u8, value: u8) -> Result<(), Error<SPI::Error, P>> {
        self.selected(|spi| spi.write(&[(register << 1) & 0x7E, value]))
    }

    fn write_fifo(&mut self, data: &[u8]) -> Result<(), Error<SPI::Error, P>> {
        self.selected(|spi| {
            spi.write(&[(FIFO_DATA << 1) & 0x7E])?;
            spi.write(data)
        })
    }

    fn selected(
        &mut self,
        frame: impl FnOnce(&mut SPI) -> Result<(), SPI::Error>,
    ) -> Result<(), Error<SPI::Error, P>> {
        self.cs.set_low().map_err(Error::Pin)?;
        let sent = frame(&mut self.spi).and_then(|()| self.spi.flush());
        self.cs.set_high().map_err(Error::Pin)?;
        sent.map_err(Error::Spi)
    }
}

/// CRC_A of ISO/IEC 14443-3 (annex B), the low byte first, as it is sent.
pub fn crc_a(data: &[u8]) -> [u8; 2] {
    let mut crc: u16 = 0x6363;
    for &byte in data {
        let mut ch = byte ^ (crc as u8);
        ch ^= ch << 4;
        let ch = ch as u16;
        crc = (crc >> 8) ^ (ch << 8) ^ (ch << 3) ^ (ch >> 4);
    }
    [crc as u8, (crc >> 8) as u8]
}

#[cfg(test)]
mod tests {
    extern crate std;

    use super::*;
    use core::convert::Infallible;
    use std::cell::RefCell;
    use std::rc::Rc;
    use std::vec::Vec;

    #[test]
    fn crc_a_matches_the_standard() {
        assert_eq!(crc_a(&[0x00, 0x00]), [0xA0, 0x1E]); // ISO/IEC 14443-3, annex B
        assert_eq!(crc_a(&[HLTA, 0x00]), [0x57, 0xCD]); // the HLTA every reader sends
    }

    /// The card in the field, as the chip's FIFO sees it.
    #[derive(Clone, Copy, PartialEq)]
    enum CardState {
        Away,
        Idle,
        Ready(usize), // the cascade level being read
        Active,
        Halted,
    }

    /// A model of the MFRC522 with one card (or two, colliding): registers, FIFO, Transceive.
    struct Chip {
        registers: [u8; 64],
        fifo: Vec<u8>,
        uid: Vec<u8>, // 4, 7 or 10 bytes
        sak: u8,
        state: CardState,
        colliding: bool,
        cs_low: bool,
        frames: usize, // SPI frames sent
    }

    impl Chip {
        fn new(uid: &[u8], sak: u8) -> Self {
            let mut registers = [0u8; 64];
            registers[VERSION as usize] = 0x92;
            Chip {
                registers,
                fifo: Vec::new(),
                uid: uid.to_vec(),
                sak,
                state: CardState::Idle,
                colliding: false,
                cs_low: false,
                frames: 0,
            }
        }

        /// The UID part of a cascade level: CT + 3 bytes, or the last 4 bytes; its BCC.
        fn level(&self, level: usize) -> [u8; 5] {
            let last = level + 1 == self.levels();
            let mut part = [0u8; 5];
            if last {
                part[..4].copy_from_slice(&self.uid[level * 3..level * 3 + 4]);
            } else {
                part[0] = CASCADE_TAG;
                part[1..4].copy_from_slice(&self.uid[level * 3..level * 3 + 3]);
            }
            part[4] = part[0] ^ part[1] ^ part[2] ^ part[3];
            part
        }

        /// 4, 7, 10 bytes: 1, 2, 3 cascade levels.
        fn levels(&self) -> usize {
            (self.uid.len() - 1) / 3
        }

        /// What the card answers to ``frame``; None: silence (the timer runs out).
        fn answer(&mut self, frame: &[u8]) -> Option<Vec<u8>> {
            match (frame, self.state) {
                ([REQA], CardState::Idle) => {
                    self.state = CardState::Ready(0);
                    Some(std::vec![0x44, 0x00])
                }
                ([sel, 0x20], CardState::Ready(level)) if *sel == SELECT[level] => {
                    if self.colliding {
                        self.registers[ERROR as usize] |= COLL_ERR;
                    }
                    Some(self.level(level).to_vec())
                }
                ([sel, 0x70, rest @ ..], CardState::Ready(level))
                    if *sel == SELECT[level] && rest.len() == 7 =>
                {
                    assert_eq!(crc_a(&frame[..7]), [frame[7], frame[8]], "SELECT CRC");
                    assert_eq!(&rest[..5], &self.level(level), "SELECT with another UID");
                    let last = level + 1 == self.levels();
                    let sak = if last { self.sak } else { SAK_UID_NOT_COMPLETE };
                    self.state = if last { CardState::Active } else { CardState::Ready(level + 1) };
                    let crc = crc_a(&[sak]);
                    Some(std::vec![sak, crc[0], crc[1]])
                }
                ([HLTA, 0x00, ..], CardState::Active) => {
                    assert_eq!(crc_a(&frame[..2]), [frame[2], frame[3]], "HLTA CRC");
                    self.state = CardState::Halted;
                    None
                }
                _ => None,
            }
        }

        fn start_send(&mut self) {
            let frame: Vec<u8> = self.fifo.drain(..).collect();
            self.registers[ERROR as usize] = 0;
            match self.answer(&frame) {
                Some(answer) => {
                    self.fifo = answer;
                    self.registers[COM_IRQ as usize] |= RX_IRQ;
                }
                None => self.registers[COM_IRQ as usize] |= TIMER_IRQ,
            }
            self.registers[CONTROL as usize] = 0; // all 8 bits of the last byte valid
        }

        fn write(&mut self, register: u8, value: u8) {
            match register {
                COM_IRQ => self.registers[COM_IRQ as usize] &= !(value & 0x7F),
                FIFO_LEVEL if value & 0x80 != 0 => self.fifo.clear(),
                FIFO_DATA => self.fifo.push(value),
                // A soft reset is over at once (POWER_DOWN reads 0); Transceive waits for StartSend.
                COMMAND => self.registers[COMMAND as usize] = value & !POWER_DOWN,
                BIT_FRAMING => {
                    self.registers[BIT_FRAMING as usize] = value & 0x7F;
                    if value & 0x80 != 0 && self.registers[COMMAND as usize] == TRANSCEIVE {
                        self.start_send();
                    }
                }
                _ => self.registers[register as usize] = value,
            }
        }

        fn read(&mut self, register: u8) -> u8 {
            match register {
                FIFO_LEVEL => self.fifo.len() as u8,
                FIFO_DATA => {
                    if self.fifo.is_empty() {
                        0
                    } else {
                        self.fifo.remove(0)
                    }
                }
                _ => self.registers[register as usize],
            }
        }
    }

    type Shared = Rc<RefCell<Chip>>;
    struct Bus(Shared, Vec<u8>); // the bytes of the frame so far
    struct Pin(Shared, bool); // true: SDA (CS), false: RST

    impl embedded_hal::spi::ErrorType for Bus {
        type Error = Infallible;
    }
    impl embedded_hal::digital::ErrorType for Pin {
        type Error = Infallible;
    }

    impl Bus {
        /// One byte on the wire: the first of a frame is the address, the rest data.
        fn byte(&mut self, out: u8) -> u8 {
            let mut chip = self.0.borrow_mut();
            assert!(chip.cs_low, "a byte sent with SDA (CS) high");
            let Some(&address) = self.1.first() else {
                self.1.push(out);
                return 0;
            };
            self.1.push(out);
            let register = (address >> 1) & 0x3F;
            if address & 0x80 != 0 {
                chip.read(register)
            } else {
                chip.write(register, out);
                0
            }
        }
    }

    impl SpiBus for Bus {
        fn read(&mut self, words: &mut [u8]) -> Result<(), Infallible> {
            for word in words {
                *word = self.byte(0);
            }
            Ok(())
        }
        fn write(&mut self, words: &[u8]) -> Result<(), Infallible> {
            for &word in words {
                self.byte(word);
            }
            Ok(())
        }
        fn transfer(&mut self, read: &mut [u8], write: &[u8]) -> Result<(), Infallible> {
            for (i, &out) in write.iter().enumerate() {
                let answer = self.byte(out);
                if let Some(slot) = read.get_mut(i) {
                    *slot = answer;
                }
            }
            Ok(())
        }
        fn transfer_in_place(&mut self, words: &mut [u8]) -> Result<(), Infallible> {
            // A read frame: the answer to the address comes with the next byte.
            let mut answers = Vec::new();
            for &out in words.iter() {
                answers.push(self.byte(out));
            }
            for (i, word) in words.iter_mut().enumerate() {
                *word = if i == 0 { 0 } else { answers[i] };
            }
            Ok(())
        }
        fn flush(&mut self) -> Result<(), Infallible> {
            Ok(())
        }
    }

    impl OutputPin for Pin {
        fn set_low(&mut self) -> Result<(), Infallible> {
            if self.1 {
                self.0.borrow_mut().cs_low = true;
            }
            Ok(())
        }
        fn set_high(&mut self) -> Result<(), Infallible> {
            if self.1 {
                let mut chip = self.0.borrow_mut();
                chip.cs_low = false;
                chip.frames += 1;
            }
            Ok(())
        }
    }

    impl Bus {
        fn end_frame(&mut self) {
            self.1.clear();
        }
    }

    /// The driver on the model chip; the frame of the bus restarts when SDA goes high.
    fn reader(chip: Chip) -> (Rc522<FrameBus, Pin, Pin>, Shared) {
        let shared = Rc::new(RefCell::new(chip));
        let bus = FrameBus { bus: Bus(shared.clone(), Vec::new()), frames: 0 };
        (Rc522::new(bus, Pin(shared.clone(), true), Pin(shared.clone(), false)), shared)
    }

    /// The bus, told by the chip select when a frame ends (counted in the shared model).
    struct FrameBus {
        bus: Bus,
        frames: usize,
    }

    impl FrameBus {
        fn sync(&mut self) {
            let frames = self.bus.0.borrow().frames;
            if frames != self.frames {
                self.frames = frames;
                self.bus.end_frame();
            }
        }
    }

    impl embedded_hal::spi::ErrorType for FrameBus {
        type Error = Infallible;
    }

    impl SpiBus for FrameBus {
        fn read(&mut self, words: &mut [u8]) -> Result<(), Infallible> {
            self.sync();
            self.bus.read(words)
        }
        fn write(&mut self, words: &[u8]) -> Result<(), Infallible> {
            self.sync();
            self.bus.write(words)
        }
        fn transfer(&mut self, read: &mut [u8], write: &[u8]) -> Result<(), Infallible> {
            self.sync();
            self.bus.transfer(read, write)
        }
        fn transfer_in_place(&mut self, words: &mut [u8]) -> Result<(), Infallible> {
            self.sync();
            self.bus.transfer_in_place(words)
        }
        fn flush(&mut self) -> Result<(), Infallible> {
            Ok(())
        }
    }

    #[test]
    fn init_reads_the_version_and_switches_the_antenna_on() {
        let (mut rc, chip) = reader(Chip::new(&[1, 2, 3, 4], 0x08));
        assert_eq!(rc.init(|_| {}).unwrap(), 0x92);
        let chip = chip.borrow();
        assert_eq!(chip.registers[TX_CONTROL as usize] & 0x03, 0x03);
        assert_eq!(chip.registers[MODE as usize], 0x3D);
        assert_eq!(chip.registers[TX_ASK as usize], 0x40);
    }

    #[test]
    fn no_chip_on_the_bus_is_reported() {
        let mut chip = Chip::new(&[1, 2, 3, 4], 0x08);
        chip.registers[VERSION as usize] = 0x00;
        let (mut rc, _chip) = reader(chip);
        assert!(matches!(rc.init(|_| {}), Err(Error::NoChip(0x00))));
    }

    #[test]
    fn a_card_with_a_4_byte_uid_is_read_once() {
        let (mut rc, chip) = reader(Chip::new(&[0xDE, 0xAD, 0xBE, 0xEF], 0x08));
        rc.init(|_| {}).unwrap();
        let card = rc.read_card().unwrap().unwrap();
        assert_eq!(card.uid(), &[0xDE, 0xAD, 0xBE, 0xEF]);
        assert_eq!(card.kind(), "MIFARE Classic 1K");
        assert_eq!(card.atqa(), [0x44, 0x00]);
        assert!(chip.borrow().state == CardState::Halted);
        // Asleep while it stays at the reader: not reported again.
        assert_eq!(rc.read_card().unwrap(), None);
        // Taken away and brought back: reported again.
        chip.borrow_mut().state = CardState::Idle;
        assert!(rc.read_card().unwrap().is_some());
    }

    #[test]
    fn a_7_byte_uid_takes_two_cascade_levels() {
        let uid = [0x04, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66];
        let (mut rc, _chip) = reader(Chip::new(&uid, 0x00));
        rc.init(|_| {}).unwrap();
        let card = rc.read_card().unwrap().unwrap();
        assert_eq!(card.uid(), &uid);
        assert_eq!(card.kind(), "MIFARE Ultralight / NTAG");
    }

    #[test]
    fn a_10_byte_uid_takes_three_cascade_levels() {
        let uid = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
        let (mut rc, _chip) = reader(Chip::new(&uid, 0x20));
        rc.init(|_| {}).unwrap();
        assert_eq!(rc.read_card().unwrap().unwrap().uid(), &uid);
    }

    #[test]
    fn no_card_is_none() {
        let mut chip = Chip::new(&[1, 2, 3, 4], 0x08);
        chip.state = CardState::Away;
        let (mut rc, _chip) = reader(chip);
        rc.init(|_| {}).unwrap();
        assert_eq!(rc.read_card().unwrap(), None);
    }

    #[test]
    fn two_cards_at_once_are_a_collision() {
        let mut chip = Chip::new(&[1, 2, 3, 4], 0x08);
        chip.colliding = true;
        let (mut rc, _chip) = reader(chip);
        rc.init(|_| {}).unwrap();
        assert!(matches!(rc.read_card(), Err(Error::Collision)));
    }

    #[test]
    fn register_addresses_follow_the_spi_frame_format() {
        // Read: 1aaaaaa0; write: 0aaaaaa0 (datasheet 8.1.2.3).
        let (mut rc, chip) = reader(Chip::new(&[1, 2, 3, 4], 0x08));
        rc.write(T_RELOAD_L, 0x5A).unwrap();
        assert_eq!(chip.borrow().registers[T_RELOAD_L as usize], 0x5A);
        assert_eq!(rc.read(VERSION).unwrap(), 0x92);
    }
}
