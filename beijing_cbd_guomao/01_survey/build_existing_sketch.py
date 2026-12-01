"""Survey sketch of the Beijing CBD for the sketch board.

Writes 04_sketchboard/sketches/existing.json with one element: the outline of
the CBD (Dongdaqiao Road, Chaoyang Road, Xidawang Road, Tonghui River) as the
site boundary. The buildings, streets and metro of the district are not copied
into the sketch: the app shows them from the map data (data/sites/beijing_cbd.json)
and shows the signature buildings from data/landmarks/.

A proposal can draw its own, smaller site boundary; floor-area ratio and site
coverage are then measured against that one.

Usage:  python 01_survey/build_existing_sketch.py   (after 02_scale_comparison/build_scale_comparison.py)
"""

import pathlib
import sys

from shapely.geometry import Polygon

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths  # noqa: E402

BOUNDARY_FILE = project_paths.COMPARISON_DIRECTORY / "beijing_cbd_boundary.json"
OUTLINE_SIMPLIFICATION_TOLERANCE_METERS = 3.0


def main():
    protocol = project_paths.load_sketch_protocol()
    boundary = project_paths.load_json(BOUNDARY_FILE)
    outline = Polygon(boundary["exterior"]).simplify(OUTLINE_SIMPLIFICATION_TOLERANCE_METERS)
    sketch = {
        "protocol_version": protocol["protocol_version"],
        "sketch_name": "existing",
        "sketch_role": "existing_survey",
        "description": "Beijing CBD as it is now: the outline of the district. Buildings and streets come from the map data.",
        "site_key": project_paths.STUDY_SITE_KEY,
        "coordinate_frame": protocol["coordinate_frame"],
        "levels": protocol["default_levels"],
        "elements": [{
            "id": "existing_site_boundary_001",
            "element_type": "site_boundary",
            "level_key": "G",
            "applies_to_all_levels": True,
            "name": "Beijing CBD outline (road centre lines)",
            "status": "existing",
            "source": "OpenStreetMap centre lines of Dongdaqiao Road, Chaoyang Road, Xidawang Road and the Tonghui River",
            "note": f"Measures {outline.area / 1e6:.2f} km²; the official figure is 3.99 km². Not a planning red line.",
            "points": [[round(x_meters, 1), round(y_meters, 1)] for x_meters, y_meters in outline.exterior.coords[:-1]],
        }],
    }
    output_file = project_paths.SKETCHES_DIRECTORY / "existing.json"
    project_paths.save_json(output_file, sketch, indent=1)
    print(f"wrote {output_file} ({len(sketch['elements'][0]['points'])} outline points, {outline.area / 1e6:.2f} square kilometres)")


if __name__ == "__main__":
    main()
