"""Build the editable DMG artwork sources (background SVGs, volume icon SVG, layout.json).

The raster exports (background*.tiff, volume-icon.icns) are made from them by hand, see README.md.
"""

# ruff: noqa: E501  (SVG markup)
import base64
import json
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[2]


def data_uri(path, mime):
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def document(width, height, content, title):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{title}">
{content}
</svg>'''


scene = data_uri(HERE / "scene.png", "image/png")
app = data_uri(ROOT / "src/nightexpress/resources/icons/app/nightexpress.svg", "image/svg+xml")


def background(instruction):
    return f'''
<image width="720" height="460" href="{scene}" preserveAspectRatio="xMidYMid slice"/>
<g font-family="Helvetica Neue, Arial, sans-serif">
  <text x="48" y="42" font-size="10" letter-spacing="2" fill="#9CB3B7">INSTALL FOR macOS</text>
  <text x="46" y="82" font-size="31" font-weight="600" letter-spacing="-1" fill="#F1F8F5">NightExpress</text>
  <text x="48" y="109" font-size="13" fill="#B1C3C5">{instruction}</text>
</g>
<path d="M48 136H672" stroke="#B7E8D9" stroke-opacity=".13"/>
<defs><linearGradient id="arrow" x1="324" y1="246" x2="396" y2="246" gradientUnits="userSpaceOnUse"><stop stop-color="#8CCCB9" stop-opacity=".45"/><stop offset="1" stop-color="#BCF0DA"/></linearGradient></defs>
<path d="M326 246H394M383 235 394 246 383 257" fill="none" stroke="url(#arrow)" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
'''


en = background("To install, drag NightExpress into Applications.")
uk = background("Щоб установити, перетягніть NightExpress у «Програми».")
for filename, artwork in [("background.svg", en), ("background-uk.svg", uk)]:
    (HERE / filename).write_text(document(720, 460, artwork, "NightExpress DMG background"))

volume = f'''
<defs>
<linearGradient id="metal" x1="224" y1="104" x2="800" y2="920" gradientUnits="userSpaceOnUse"><stop stop-color="#F2F7F6"/><stop offset=".42" stop-color="#CEDBD8"/><stop offset="1" stop-color="#8B9F9D"/></linearGradient>
<linearGradient id="edge" x1="512" y1="124" x2="512" y2="900" gradientUnits="userSpaceOnUse"><stop stop-color="#FFFFFF"/><stop offset="1" stop-color="#536B69"/></linearGradient>
</defs>
<rect x="224" y="118" width="576" height="802" rx="88" fill="#607775"/>
<rect x="224" y="104" width="576" height="794" rx="88" fill="url(#metal)"/>
<rect x="236" y="116" width="552" height="770" rx="78" fill="none" stroke="url(#edge)" stroke-width="3"/>
<image x="284" y="206" width="456" height="456" href="{app}"/>
<path d="M332 748H692" stroke="#617C79" stroke-width="9" stroke-linecap="round"/>
<path d="M332 764H692" stroke="#FFFFFF" stroke-opacity=".4" stroke-width="3" stroke-linecap="round"/>
<circle cx="670" cy="823" r="11" fill="#1B4D43"/>
<circle cx="670" cy="821" r="6" fill="#A9F6CD"/>
'''
(HERE / "volume-icon.svg").write_text(
    document(1024, 1024, volume, "NightExpress installer disk icon")
)

layout = {
    "content_size": [720, 460],
    "icon_size": 112,
    "icon_centers": {"NightExpress.app": [200, 246], "Applications": [520, 246]},
    "background": ".background/background.tiff",
    "view": "icon",
    "arrange_by": "none",
    "show_toolbar": False,
    "show_statusbar": False,
    "show_sidebar": False,
    "text_size": 13,
}
(HERE / "layout.json").write_text(json.dumps(layout, indent=2) + "\n")
print("Created backgrounds, editable sources, layout mockup, and volume icon.")
