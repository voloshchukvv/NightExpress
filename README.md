# NightExpress

A simple IDE for comfortable work with Rust on STM32: pick the board and the device, press **Build and flash**.

Status: beta. Create a Cargo project for one of almost 40 boards (STM32 F1, F4, G0, G4, C0, H5, H7, U5, WB and L4: Blue Pill, Black Pill, Nucleo, WeAct core boards and more), from scratch or from an example; edit it, build it and flash it in one click through an ST-Link, a USB-TTL adapter (the chip's UART bootloader) or straight over USB (DFU, on F4 boards); debug it step by step through the ST-Link (breakpoints, steps, the call stack and the variables, with probe-rs); add modules with their driver and wiring: sensors on I2C (MPU-6050, BMP180, BMP280/BME280, AHT20, SHT3x, BH1750, INA219, QMC5883L/HMC5883L compass, DS3231 clock), a DS1302 clock on any three free pins, an HC-SR04 ultrasonic rangefinder on any two, displays on I2C (SSD1306/SH1106 OLED, LCD1602/2004) and on SPI (ILI9341, ST7735, ST7789, PCD8544 Nokia 5110, MAX7219 LED matrices), WS2812B RGB LEDs on one MOSI pin, an RC522 RFID card reader on SPI; see what the board prints in the UART monitor, or its defmt log through the ST-Link in the RTT tab (no UART adapter needed), and work in the built-in terminal. Four colour themes; Ukrainian, English, Spanish, French, German, Brazilian Portuguese, Polish and Simplified Chinese interface.

![The start screen: new or recent project, examples, the state of the Rust tools](docs/images/welcome.png)

![The editor: project files, the code, the target board and its memory, the build log](docs/images/editor.png)

Project search and replacement: **Edit → Find in project** (`Cmd/Ctrl+Shift+F`) and
**Replace in project** (`Cmd/Ctrl+Shift+H`). Search includes unsaved buffers, supports
case/whole-word matching and comma-separated file globs, and previews matches by file.
Replacements in open tabs are undoable; closed files are saved after checking for conflicts.

Open a Cargo workspace root to edit all its members and choose the package to build and
flash. **Build → Workspace package** changes that choice; it is remembered per workspace.
See [working with larger projects](docs/large-projects.md) for behavior, limits and editor
benchmark results.

## Development

### Setup

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python scripts/fetch_monaco.py   # code editor (Monaco), ~6 MB, checked by sha512
.venv/bin/python scripts/fetch_xterm.py    # terminal tab (xterm.js), ~0.5 MB, checked by sha512
```

### Run

```sh
.venv/bin/python -m nightexpress         # the app
.venv/bin/python scripts/preview_ui.py   # the main window with fake data
```

The screenshots above come from `scripts/preview_ui.py --screenshot out --lang en --workspace /tmp/Projects`, scaled to half size.

### Checks and tests

```sh
scripts/check.sh                         # ruff + pytest + build of the reference firmware
```

### macOS app

```sh
scripts/build_macos_app.sh               # dist/NightExpress.app and dist/NightExpress-<version>.dmg
```

PyInstaller (`packaging/macos/NightExpress.spec`); the `.icns` is made from `src/nightexpress/resources/icons/app/nightexpress.svg`. The DMG window (background, icon layout, disk icon) is made by dmgbuild from `packaging/macos/dmg_settings.py` and `packaging/macos/artwork/`; `DMG_LANG=uk` uses the Ukrainian background. The build is for the architecture of the Mac it runs on.

### Windows installer

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows_app.ps1   # dist\NightExpress-<version>-setup.exe
```

Needs Windows, `pip install -e ".[dev]"` and Inno Setup 6 (`winget install JRSoftware.InnoSetup`). PyInstaller (`packaging/windows/NightExpress.spec`) makes `dist\NightExpress\`, Inno Setup (`packaging/windows/NightExpress.iss`) packs it into an x64 installer in the app's languages; the `.ico` is made from the same SVG by `packaging/windows/make_icon.py`. It installs per user without admin rights. The GitHub Actions workflow `.github/workflows/windows.yml` builds the installer on a `v*` tag or by hand (Actions → Windows installer → Run workflow) and attaches it as the run's artifact.

## Structure (MVC)

```text
src/nightexpress/
├── app.py          # composition root: creates and connects models, views, controllers, services
├── i18n.py         # interface translations (gettext)
├── models/         # Model: entities (dataclass), state (QObject), qt_models
├── views/          # View: widgets, panels, dialogs, editor, theme; only display and intent signals
├── controllers/    # Controller: user scenarios
├── services/       # Cargo, probe-rs (flashing, RTT, the debugger over DAP), dfu-util, UART bootloader,
│                   # serial, terminal, files, settings
└── resources/      # board and chip catalog, templates, modules, themes, icons, translations,
                    # the editor (Monaco) and terminal (xterm.js) pages
reference/          # reference firmware, verified on hardware
scripts/            # setup, checks, UI preview, macOS and Windows builds, catalog / icon / translation updates
packaging/macos/    # PyInstaller spec of NightExpress.app, DMG settings and artwork
packaging/windows/  # PyInstaller spec, Inno Setup script and icon maker of the Windows installer
docs/images/        # screenshots for this README
tests/              # unit, ui (pytest-qt), hardware, drivers (cargo test of the module drivers)
```

The dependency rules between the layers are checked by `tests/unit/test_architecture.py`.

## License

NightExpress is released under the MIT License. The project templates, the code generated from them for your projects and the reference firmware are under 0BSD: use them in your own projects under any license, without keeping our copyright notice. See `LICENSE`.

## Third-party components

- [Monaco Editor](https://github.com/microsoft/monaco-editor) (MIT): the code editor; its license is in `src/nightexpress/resources/editor/monaco/LICENSE` after `fetch_monaco.py`.
- [xterm.js](https://github.com/xtermjs/xterm.js) (MIT): the "Terminal" tab; the licenses are in `src/nightexpress/resources/terminal/xterm/` after `fetch_xterm.py`.
- [Lucide](https://lucide.dev) icons (ISC): shipped in `src/nightexpress/resources/icons/lucide/`.
- PySide6 / Qt, including QtWebEngine (LGPL-3.0).

The full list, with the other Python packages, the tools NightExpress calls (probe-rs, dfu-util, the Rust toolchain) and the crates of the generated projects, is in `THIRD-PARTY-NOTICES.md`.
