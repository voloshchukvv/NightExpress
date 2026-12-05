# resources

Data shipped with the application:

- `catalog/`: `chips.json`, `boards.json`, `pins.json`, `examples.json`;
- `templates/`: Jinja2 templates of the examples;
- `modules/`: sensor and display modules for "Add module" (description and Rust driver);
- `themes/`: colour themes (TOML);
- `icons/`: interface icons; `icons/app/nightexpress.svg` is the application icon (the macOS `.icns` is generated from it by `scripts/build_macos_app.sh`);
- `locales/`: interface translations (gettext `.po` / `.mo`);
- `editor/`: the page of the code editor; Monaco itself is fetched into `editor/monaco/` by `scripts/fetch_monaco.py`;
- `terminal/`: the page of the terminal tab; xterm.js is fetched into `terminal/xterm/` by `scripts/fetch_xterm.py`.
