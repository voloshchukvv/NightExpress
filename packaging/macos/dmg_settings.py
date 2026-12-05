# dmgbuild settings for NightExpress-<version>.dmg; run through scripts/build_macos_app.sh:
#   dmgbuild -s packaging/macos/dmg_settings.py -D app=dist/NightExpress.app NightExpress out.dmg
# The window layout comes from artwork/layout.json (see artwork/README.md).
# ruff: noqa: F821  (dmgbuild executes this file with `defines` in scope)
import json
from pathlib import Path

ARTWORK = Path("packaging/macos/artwork")
layout = json.loads((ARTWORK / "layout.json").read_text(encoding="utf-8"))

app = defines["app"]
app_name = Path(app).name
language = defines.get("lang", "en")

format = "UDZO"
files = [app]
symlinks = {"Applications": "/Applications"}
icon = str(ARTWORK / "volume-icon.icns")

suffix = "" if language == "en" else f"-{language}"
background = str(ARTWORK / f"background{suffix}.tiff")
width, height = layout["content_size"]
window_rect = ((200, 120), (width, height))
default_view = "icon-view"
show_status_bar = layout["show_statusbar"]
show_toolbar = layout["show_toolbar"]
show_sidebar = layout["show_sidebar"]
show_tab_view = False
show_pathbar = False
arrange_by = None
icon_size = layout["icon_size"]
text_size = layout["text_size"]
icon_locations = {
    app_name: tuple(layout["icon_centers"]["NightExpress.app"]),
    "Applications": tuple(layout["icon_centers"]["Applications"]),
}
