#!/usr/bin/env python3
"""Wrap assets/top-langs-commits.svg into a centered 1200x630 OG SVG for PNG export."""
import os
import re
import sys

IN_PATH = os.environ.get("SVG_IN", "assets/top-langs-commits.svg")
OUT_PATH = os.environ.get("SVG_OUT", "/tmp/top-langs-og.svg")
CANVAS_W = 1200
CANVAS_H = 630
SCALE = 2.25

with open(IN_PATH, "r", encoding="utf-8") as f:
    svg = f.read().strip()

m_w = re.search(r'width="(\d+(?:\.\d+)?)"', svg)
m_h = re.search(r'height="(\d+(?:\.\d+)?)"', svg)
if not (m_w and m_h):
    sys.exit(f"Could not parse width/height from {IN_PATH}")

card_w = float(m_w.group(1))
card_h = float(m_h.group(1))
scaled_w = card_w * SCALE
scaled_h = card_h * SCALE
tx = (CANVAS_W - scaled_w) / 2.0
ty = (CANVAS_H - scaled_h) / 2.0

# Extract inner contents of the outer <svg> tag so we can embed cleanly.
inner = re.sub(r'^<svg[^>]*>', '', svg, count=1)
inner = re.sub(r'</svg>\s*$', '', inner, count=1)

og_svg = f'''<svg width="{CANVAS_W}" height="{CANVAS_H}" viewBox="0 0 {CANVAS_W} {CANVAS_H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <rect width="{CANVAS_W}" height="{CANVAS_H}" fill="#0E0E10"/>
  <g transform="translate({tx:.2f}, {ty:.2f}) scale({SCALE})">
    {inner}
  </g>
</svg>
'''

os.makedirs(os.path.dirname(OUT_PATH) or ".", exist_ok=True)
with open(OUT_PATH, "w", encoding="utf-8") as f:
    f.write(og_svg)
print(f"Wrote {OUT_PATH} ({CANVAS_W}x{CANVAS_H}, card scaled {SCALE}x)")
