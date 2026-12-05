# NightExpress — macOS installer artwork

The look of the DMG window where the app is dragged into Applications.

## Files

- `background.tiff`: the background with the English caption, 720 × 460 points, both resolutions (1× and 2×) in one TIFF.
- `background-uk.tiff`: the same with the Ukrainian caption (`DMG_LANG=uk scripts/build_macos_app.sh`).
- `scene.png`: the decorative backdrop without text, arrow or icons.
- `volume-icon.icns`: the icon of the mounted disk, Retina sizes included.
- `volume-icon.svg`: its source.
- `layout.json`: the Finder window layout; read by `../dmg_settings.py`.
- `build_artwork.py`: writes `background.svg`, `background-uk.svg` (not in git), `volume-icon.svg` and `layout.json`.

## Layout in the DMG

The background has no drawn app or Applications icons: those stay real Finder items.

1. Finder content area: **720 × 460 points**; toolbar, sidebar and status bar hidden.
2. Icon view, no automatic arrangement; icon size **112**, text size **13**.
3. Centre of the `NightExpress.app` icon: **(200, 246)**.
4. Centre of the `Applications` symlink icon: **(520, 246)**.
5. The disk icon is `volume-icon.icns`.

`scripts/build_macos_app.sh` makes the DMG with `dmgbuild` and `../dmg_settings.py`, which takes the sizes and positions from `layout.json`.

Finder draws icon labels in black on any window with a background picture, whatever the system appearance, and the colour cannot be changed; on this dark background the labels are barely visible.

## Regenerating

`python3 packaging/macos/artwork/build_artwork.py` updates the SVG sources and `layout.json` from the current app icon (`src/nightexpress/resources/icons/app/nightexpress.svg`). The raster exports were made with `@resvg/resvg-js`, the ICNS with `iconutil`, the multi-resolution TIFFs with `sips` and `tiffutil -cathidpicheck`.

The decorative backdrop was made with the built-in imagegen tool; the exact prompt is in `imagegen-prompt.txt`. The typography, the arrow and the disk icon were drawn separately as vectors.
