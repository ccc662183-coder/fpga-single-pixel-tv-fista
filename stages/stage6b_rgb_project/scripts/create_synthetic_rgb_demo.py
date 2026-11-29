#!/usr/bin/env python3
"""Original procedural RGB illustration (not physical camera measurements)."""
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
out = ROOT / 'examples' / 'synthetic_rgb64.png'
out.parent.mkdir(exist_ok=True, parents=True)
y, x = np.mgrid[0:64, 0:64]
# Smooth RGB sky; non-identical channels and a curved landscape.
red = np.clip(64 + 1.05*x + 0.65*y, 0, 255)
green = np.clip(102 + 0.65*x + 0.45*y, 0, 255)
blue = np.clip(145 + 0.25*x - 0.55*y, 0, 255)
a = np.stack([red,green,blue],axis=-1).astype(np.uint8)
im = Image.fromarray(a, 'RGB')
d = ImageDraw.Draw(im)
d.ellipse((41,5,54,18),fill=(241,207,96))
d.polygon([(0,47),(16,31),(30,48),(49,35),(63,43),(63,63),(0,63)],fill=(38,92,88))
d.polygon([(0,57),(20,45),(37,60),(50,49),(63,58),(63,63),(0,63)],fill=(78,120,75))
d.rectangle((9,34,19,52),fill=(186,87,68))
d.polygon([(7,35),(14,27),(21,35)], fill=(108,63,69))
d.rectangle((12,41,15,45),fill=(234,213,160))
d.rectangle((16,47,18,52),fill=(76,65,62))
im.save(out)
print(out)
