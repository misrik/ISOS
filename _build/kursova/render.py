"""Render every kursova/fig/*.svg to PNG (Chrome, 2x) next to it."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

FIG = Path(__file__).parent / "fig"


def render(names=None):
    files = sorted(FIG.glob("*.svg"))
    if names:
        files = [f for f in files if f.stem in names]
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        for f in files:
            txt = f.read_text(encoding="utf-8")
            w = int(float(txt.split('width="', 1)[1].split('"', 1)[0]))
            h = int(float(txt.split('height="', 1)[1].split('"', 1)[0]))
            pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2)
            pg.goto(f.as_uri())
            pg.screenshot(path=str(f.with_suffix(".png")), clip={"x": 0, "y": 0, "width": w, "height": h})
            pg.close()
            print("png", f.stem, w, h)
        b.close()


if __name__ == "__main__":
    render(sys.argv[1:] or None)
