"""Build the 3D model of the existing roads, with the ramps of the interchanges, for the app.

Heights are worked out from the map data (see station_toolkit/road_model.py).

Usage:  python 00_context/build_roads.py
Output: data/roads/roads.json (summary), roads.mesh (3D view of the app), road_profiles.json (height along every road)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths, road_model


def main():
    site_key = project_paths.load_site_config()["study_site_key"]
    ways, summary = road_model.solve_road_heights(project_paths.load_site_layers(site_key))
    road_directory = project_paths.DATA_DIRECTORY / "roads"
    road_directory.mkdir(parents=True, exist_ok=True)
    triangles_by_material = road_model.build_road_triangles(ways)
    summary["triangle_count"] = int(sum(len(triangles) for triangles in triangles_by_material.values()))
    (road_directory / "roads.mesh").write_bytes(road_model.encode_road_mesh(triangles_by_material, summary))
    project_paths.save_json(road_directory / "road_profiles.json", {"site_key": site_key, "roads": road_model.road_profiles(ways)})
    project_paths.save_json(road_directory / "roads.json", {"site_key": site_key, "mesh_file": "roads.mesh", "summary": summary}, indent=2)
    for name, value in summary.items():
        print(f"{name}: {value}", flush=True)


if __name__ == "__main__":
    main()
