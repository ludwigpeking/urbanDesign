"""Make a Blender-friendly drape texture from the full-res aerial JPEG.

The full-res aerial decodes to ~5 GB and exceeds the 16,384 px texture size
most GPUs can display, so Blender chokes on it. This resamples it to a
16,384 px JPEG (~1 GB decoded) that still gives ~2 m/px on the terrain drape.

Usage: make_blender_drape_texture.py <input.jpg> <output.jpg>
"""

import pathlib
import sys

from PIL import Image

Image.MAX_IMAGE_PIXELS = None

INPUT_JPG_PATH = pathlib.Path(sys.argv[1])
OUTPUT_JPG_PATH = pathlib.Path(sys.argv[2])

TARGET_LONG_SIDE_PIXELS = 16384

source_image = Image.open(INPUT_JPG_PATH)
print(f"source: {source_image.size}", flush=True)
# Ask the JPEG decoder for a half-scale decode first: much faster and it
# halves peak memory before the high-quality resample.
source_image.draft("RGB", (source_image.width // 2, source_image.height // 2))
source_image = source_image.convert("RGB")
print(f"decoded at: {source_image.size}", flush=True)

scale_factor = TARGET_LONG_SIDE_PIXELS / max(source_image.size)
target_size = (
    round(source_image.width * scale_factor),
    round(source_image.height * scale_factor),
)
resized_image = source_image.resize(target_size, Image.LANCZOS)
resized_image.save(OUTPUT_JPG_PATH, quality=90, optimize=True)
print(f"saved {target_size} -> {OUTPUT_JPG_PATH}", flush=True)
print(f"file size: {OUTPUT_JPG_PATH.stat().st_size / 2**20:.1f} MB", flush=True)
print("DRAPE TEXTURE DONE", flush=True)
