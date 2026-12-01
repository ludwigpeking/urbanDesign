"""Render PNG previews of a DXF map for visual verification.

Renders the full extent plus a close-up crop, using the ezdxf drawing add-on.
Usage: render_dxf_preview.py <input.dxf> <output_directory>
"""

import pathlib
import sys

import ezdxf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as pyplot
from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

INPUT_DXF_PATH = pathlib.Path(sys.argv[1])
OUTPUT_DIRECTORY = pathlib.Path(sys.argv[2])

CROP_CENTER_EASTING = 448800.0
CROP_CENTER_NORTHING = 4417500.0
CROP_HALF_WIDTH_METERS = 1500.0

print("loading DXF...", flush=True)
dxf_document = ezdxf.readfile(INPUT_DXF_PATH)
model_space = dxf_document.modelspace()
print(f"entities: {len(model_space)}", flush=True)

for preview_name, axis_limits, pixel_width in (
    ("dxf_preview_full", None, 2400),
    (
        "dxf_preview_crop",
        (
            CROP_CENTER_EASTING - CROP_HALF_WIDTH_METERS,
            CROP_CENTER_EASTING + CROP_HALF_WIDTH_METERS,
            CROP_CENTER_NORTHING - CROP_HALF_WIDTH_METERS,
            CROP_CENTER_NORTHING + CROP_HALF_WIDTH_METERS,
        ),
        2000,
    ),
):
    print(f"rendering {preview_name}...", flush=True)
    figure = pyplot.figure(figsize=(pixel_width / 100, pixel_width / 100), dpi=100)
    axes = figure.add_axes([0, 0, 1, 1])
    axes.set_facecolor("black")
    render_context = RenderContext(dxf_document)
    backend = MatplotlibBackend(axes)
    Frontend(render_context, backend).draw_layout(model_space, finalize=True)
    if axis_limits is not None:
        axes.set_xlim(axis_limits[0], axis_limits[1])
        axes.set_ylim(axis_limits[2], axis_limits[3])
    figure.savefig(OUTPUT_DIRECTORY / f"{preview_name}.png", dpi=100)
    pyplot.close(figure)
    print(f"{preview_name} saved", flush=True)

print("RENDER DONE", flush=True)
