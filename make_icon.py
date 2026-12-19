"""Draw the Lighthouse icon (assets/lighthouse.ico, plus a 256 px preview PNG).

Run once: python make_icon.py   (uses Playwright to render the SVG; nothing else needed)
"""
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

INK, PAPER = "#1a1a1a", "#ffffff"
SIZES = (256, 128, 64, 48, 32, 24, 16)
SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="SIZE" height="SIZE">
  <defs>
    <linearGradient id="l" x1="1" x2="0"><stop offset="0" stop-color="{PAPER}" stop-opacity=".55"/><stop offset="1" stop-color="{PAPER}" stop-opacity="0"/></linearGradient>
    <linearGradient id="r" x1="0" x2="1"><stop offset="0" stop-color="{PAPER}" stop-opacity=".55"/><stop offset="1" stop-color="{PAPER}" stop-opacity="0"/></linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="54" fill="{INK}"/>
  <polygon points="118,84 14,50 14,118" fill="url(#l)"/>
  <polygon points="138,84 242,50 242,118" fill="url(#r)"/>
  <polygon points="128,34 150,60 106,60" fill="{PAPER}"/>
  <rect x="108" y="60" width="40" height="30" rx="3" fill="{PAPER}"/>
  <rect x="116" y="68" width="24" height="14" rx="2" fill="{INK}"/>
  <rect x="100" y="90" width="56" height="9" rx="2" fill="{PAPER}"/>
  <polygon points="106,99 150,99 164,206 92,206" fill="{PAPER}"/>
  <polygon points="102.5,138 153.5,138 156.5,158 99.5,158" fill="{INK}"/>
  <rect x="78" y="206" width="100" height="12" rx="3" fill="{PAPER}"/>
</svg>"""


def ico(pngs):
    """An .ico holding one PNG per size."""
    head = struct.pack("<HHH", 0, 1, len(pngs))
    entries, data, offset = b"", b"", 6 + 16 * len(pngs)
    for size, png in pngs:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    return head + entries + data


def main():
    out = Path(__file__).parent / "assets"
    pngs = []
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)
        for size in SIZES:                                   # each size drawn at its own size, so the small ones stay crisp
            page = browser.new_page(viewport={"width": size, "height": size})
            page.set_content(f"<body style='margin:0;background:transparent'>{SVG.replace('SIZE', str(size))}</body>")
            pngs.append((size, page.screenshot(omit_background=True)))
            page.close()
        browser.close()
    (out / "lighthouse.ico").write_bytes(ico(pngs))
    (out / "lighthouse-icon.png").write_bytes(pngs[0][1])
    print("wrote", out / "lighthouse.ico", [s for s, _ in pngs])


if __name__ == "__main__":
    main()
