"""Render a DXF map to a transparent PNG that overlays a georeferenced image.

The output PNG has exactly the same pixel dimensions as the reference image,
and the DXF (in the same CRS as the world file, here UTM 50N meters) is drawn
so that every pixel lines up with the reference image pixel-for-pixel. A world
file (.pgw) with identical georeferencing is written next to the PNG.

Usage: render_dxf_overlay_png.py [--hide-text] <input.dxf> <reference_image> <output.png>

The reference image must have a world file (.jgw/.wld/.pgw) with the same
base name in the same folder. With --hide-text, TEXT/MTEXT entities (labels,
station names, title block text) are skipped; all linework is kept.
"""

import pathlib
import sys

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as pyplot
from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # the reference aerial is ~1.3 gigapixels

TEXT_ENTITY_TYPES = ("TEXT", "MTEXT")

command_line_arguments = [value for value in sys.argv[1:] if value != "--hide-text"]
HIDE_TEXT = "--hide-text" in sys.argv[1:]
INPUT_DXF_PATH = pathlib.Path(command_line_arguments[0])
REFERENCE_IMAGE_PATH = pathlib.Path(command_line_arguments[1])
OUTPUT_PNG_PATH = pathlib.Path(command_line_arguments[2])

RENDER_DPI = 100.0

WORLD_FILE_SUFFIXES = (".jgw", ".wld", ".pgw", ".tfw")


def read_world_file(reference_image_path):
    for suffix in WORLD_FILE_SUFFIXES:
        world_file_path = reference_image_path.with_suffix(suffix)
        if world_file_path.exists():
            lines = world_file_path.read_text().split()
            return [float(value) for value in lines[:6]]
    raise FileNotFoundError(f"no world file next to {reference_image_path}")


world_file_values = read_world_file(REFERENCE_IMAGE_PATH)
(
    pixel_width_meters,
    row_rotation,
    column_rotation,
    pixel_height_meters,  # negative: northing decreases down the image
    top_left_pixel_center_easting,
    top_left_pixel_center_northing,
) = world_file_values

if row_rotation != 0.0 or column_rotation != 0.0:
    raise ValueError("rotated world files are not supported")

with Image.open(REFERENCE_IMAGE_PATH) as reference_image:
    image_width_pixels, image_height_pixels = reference_image.size
print(f"reference image: {image_width_pixels} x {image_height_pixels} px", flush=True)

# World file coordinates refer to the CENTER of the top-left pixel;
# the drawing extent must span the outer EDGES of the pixel grid.
extent_west_edge = top_left_pixel_center_easting - pixel_width_meters / 2.0
extent_north_edge = top_left_pixel_center_northing - pixel_height_meters / 2.0
extent_east_edge = extent_west_edge + image_width_pixels * pixel_width_meters
extent_south_edge = extent_north_edge + image_height_pixels * pixel_height_meters
print(
    f"extent E {extent_west_edge:.3f}..{extent_east_edge:.3f} "
    f"N {extent_south_edge:.3f}..{extent_north_edge:.3f}",
    flush=True,
)

print("loading DXF...", flush=True)
dxf_document = ezdxf.readfile(INPUT_DXF_PATH)
model_space = dxf_document.modelspace()
print(f"entities: {len(model_space)}", flush=True)

print("drawing entities...", flush=True)
figure = pyplot.figure(
    figsize=(image_width_pixels / RENDER_DPI, image_height_pixels / RENDER_DPI),
    dpi=RENDER_DPI,
)
axes = figure.add_axes([0, 0, 1, 1])
render_context = RenderContext(dxf_document)
# adjust_figure=True (the default) would shrink the figure to the drawing
# content and destroy the exact pixel size, so it must stay off.
backend = MatplotlibBackend(axes, adjust_figure=False)
frontend = Frontend(render_context, backend)
if HIDE_TEXT:
    entities_to_draw = [
        entity for entity in model_space
        if entity.dxftype() not in TEXT_ENTITY_TYPES
    ]
    print(f"hiding text: drawing {len(entities_to_draw)} of {len(model_space)} entities", flush=True)
    frontend.draw_entities(entities_to_draw)
    backend.finalize()
else:
    frontend.draw_layout(model_space, finalize=True)

# Force the axes to the exact georeferenced extent AFTER drawing, because
# finalize() autoscales. Aspect must be "auto" so both limits are honored
# exactly (the extent and the figure already share the same aspect ratio).
axes.set_aspect("auto")
axes.set_xlim(extent_west_edge, extent_east_edge)
axes.set_ylim(extent_south_edge, extent_north_edge)
axes.set_axis_off()
figure.patch.set_alpha(0.0)
axes.patch.set_alpha(0.0)
figure.set_size_inches(
    image_width_pixels / RENDER_DPI, image_height_pixels / RENDER_DPI
)

print("rasterizing PNG (this is the slow part)...", flush=True)
figure.savefig(OUTPUT_PNG_PATH, dpi=RENDER_DPI, transparent=True)
pyplot.close(figure)

with Image.open(OUTPUT_PNG_PATH) as output_image:
    output_width_pixels, output_height_pixels = output_image.size
print(f"output PNG: {output_width_pixels} x {output_height_pixels} px", flush=True)
if (output_width_pixels, output_height_pixels) != (image_width_pixels, image_height_pixels):
    raise SystemExit("ERROR: output pixel size differs from the reference image")

output_world_file_path = OUTPUT_PNG_PATH.with_suffix(".pgw")
output_world_file_path.write_text(
    "\n".join(f"{value:.10f}" for value in world_file_values) + "\n"
)
print(f"world file written: {output_world_file_path}", flush=True)
print("OVERLAY RENDER DONE", flush=True)
