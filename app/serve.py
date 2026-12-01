"""Local server for the station design app (sketch board, 3D view, scale comparison).

Serves the root folder as static files and offers a small JSON API. Projects are
listed in projects.json in the root folder.

  GET  /api/projects                              list of projects
  GET  /api/projects/<project>/sketches           list of saved sketches
  GET  /api/projects/<project>/sketches/<name>    one sketch
  PUT  /api/projects/<project>/sketches/<name>    save (the previous version goes to sketches/history/)
  POST /api/projects/<project>/evaluate           {sketch} -> quantities, 3D solids, text reading
  POST /api/projects/<project>/build              {sketch_name} -> USD files, specification sheet, plan drawings
  GET  /api/projects/<project>/comparison         scale-comparison drawings and measured table
  GET  /api/templates                             building template types
  GET  /api/template_mesh?template_key=&width_meters=&depth_meters=&floor_count=&random_seed=&outline=   one template as a binary mesh
  POST /api/site_detail_mesh                      {element_type, id, polygons, center_line, width_meters, height_meters,
                                                   literal_model, base_elevation_meters, is_under_roof, hall_polygons,
                                                   track_direction_degrees}
                                                  -> literal model of a platform, drop-off, passage, park or station shell
                                                     as a binary mesh

Usage:  python app/serve.py        then open http://127.0.0.1:8765/
"""

import csv
import datetime
import http.server
import json
import pathlib
import re
import shutil
import sys
import threading
import traceback
import urllib.parse
import webbrowser

ROOT_DIRECTORY = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIRECTORY))

from station_toolkit import project_paths, scheme_build, site_details, sketch_model  # noqa: E402
from station_toolkit.building_templates import placement as template_placement  # noqa: E402

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8765
START_PAGE = "/app/web/index.html"
SKETCH_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,60}$")
HISTORY_VERSIONS_KEPT_PER_SKETCH = 30
COMPARISON_TABLE_FILE_NAME = "scale_comparison.csv"
COMPARISON_DRAWINGS = [
    {"file_name": "scale_comparison_figure_ground.png", "label": "Figure-ground"},
    {"file_name": "scale_overlay.png", "label": "Overlay on the study site"},
    {"file_name": "scale_comparison_aerial.png", "label": "Aerial photo"},
]

# The toolkit keeps the active project in module globals, so one request at a time uses it.
project_lock = threading.Lock()
TEMPLATE_MESH_CACHE_SIZE = 24
template_mesh_cache = {}
template_mesh_lock = threading.Lock()


def template_mesh_payload(query_text):
    """Binary mesh of one template at the requested size (built once, then kept)."""
    query = urllib.parse.parse_qs(query_text)
    placement = {
        "template_key": query["template_key"][0],
        "width_meters": float(query["width_meters"][0]),
        "depth_meters": float(query["depth_meters"][0]),
        "floor_count": int(query["floor_count"][0]),
        "random_seed": int(query.get("random_seed", ["1"])[0]),
        "local_outline": template_placement.outline_from_text(query.get("outline", [""])[0]) or None,
    }
    cache_key = template_placement.template_file_name(placement)
    with template_mesh_lock:
        if cache_key not in template_mesh_cache:
            while len(template_mesh_cache) >= TEMPLATE_MESH_CACHE_SIZE:
                template_mesh_cache.pop(next(iter(template_mesh_cache)))
            template_mesh_cache[cache_key] = template_placement.encode_mesh_payload(template_placement.build_placed_model(placement))
        return template_mesh_cache[cache_key]


SITE_DETAIL_MESH_CACHE_SIZE = 400
site_detail_mesh_cache = {}
site_detail_mesh_lock = threading.Lock()


def site_detail_mesh_payload(request):
    """Binary mesh of the literal model of one platform, drop-off, passage or park (built once, then kept)."""
    cache_key = json.dumps(request, sort_keys=True)
    with site_detail_mesh_lock:
        if cache_key not in site_detail_mesh_cache:
            while len(site_detail_mesh_cache) >= SITE_DETAIL_MESH_CACHE_SIZE:
                site_detail_mesh_cache.pop(next(iter(site_detail_mesh_cache)))
            site_detail_mesh_cache[cache_key] = site_details.detail_mesh_payload(request)
        return site_detail_mesh_cache[cache_key]


def url_for_file(file_path):
    return "/" + pathlib.Path(file_path).resolve().relative_to(ROOT_DIRECTORY).as_posix()


def list_projects():
    projects, default_project_key = project_paths.load_project_registry()
    return {
        "default_project_key": default_project_key,
        "projects": [
            {
                "project_key": project["project_key"],
                "display_name": project["display_name"],
                "site_key": project["site_key"],
                "base_url": url_for_file(project["directory"]),
            }
            for project in projects
        ],
    }


def sketch_file_for(sketch_name):
    if not SKETCH_NAME_PATTERN.match(str(sketch_name)):
        raise ValueError("sketch names may only contain letters, digits, '_' and '-'")
    return project_paths.SKETCHES_DIRECTORY / f"{sketch_name}.json"


def list_sketches():
    sketches = []
    for sketch_file in sorted(project_paths.SKETCHES_DIRECTORY.glob("*.json")):
        try:
            sketch = project_paths.load_json(sketch_file)
        except ValueError:
            continue
        sketches.append({
            "sketch_name": sketch_file.stem,
            "sketch_role": sketch.get("sketch_role", "proposal"),
            "element_count": len(sketch.get("elements", [])),
            "modified_time": datetime.datetime.fromtimestamp(sketch_file.stat().st_mtime).isoformat(timespec="seconds"),
        })
    return sketches


def save_sketch(sketch_name, sketch):
    sketch_file = sketch_file_for(sketch_name)
    if sketch_file.exists():
        history_directory = project_paths.SKETCHES_DIRECTORY / "history"
        history_directory.mkdir(parents=True, exist_ok=True)
        time_stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(sketch_file, history_directory / f"{sketch_name}_{time_stamp}.json")
        previous_versions = sorted(history_directory.glob(f"{sketch_name}_*.json"))
        for outdated_version in previous_versions[:-HISTORY_VERSIONS_KEPT_PER_SKETCH]:
            outdated_version.unlink()
    sketch["sketch_name"] = sketch_name
    sketch["modified_time"] = datetime.datetime.now().isoformat(timespec="seconds")
    project_paths.save_json(sketch_file, sketch, indent=1)
    return {"saved": True, "file": str(sketch_file), "modified_time": sketch["modified_time"]}


def load_existing_sketch_or_none():
    existing_file = project_paths.SKETCHES_DIRECTORY / f"{sketch_model.EXISTING_SKETCH_NAME}.json"
    return project_paths.load_json(existing_file) if existing_file.exists() else None


def load_comparison():
    """Scale-comparison drawings and the measured table of the active project."""
    comparison_directory = project_paths.COMPARISON_DIRECTORY
    drawings = []
    for drawing in COMPARISON_DRAWINGS:
        drawing_file = comparison_directory / drawing["file_name"]
        if drawing_file.exists():
            drawings.append({
                "label": drawing["label"],
                "url": url_for_file(drawing_file),
                "modified_time": datetime.datetime.fromtimestamp(drawing_file.stat().st_mtime).isoformat(timespec="seconds"),
            })
    column_names = []
    rows = []
    table_file = comparison_directory / COMPARISON_TABLE_FILE_NAME
    if table_file.exists():
        with open(table_file, newline="", encoding="utf-8-sig") as table_stream:
            reader = csv.DictReader(table_stream)
            column_names = list(reader.fieldnames or [])
            rows = list(reader)
    return {"drawings": drawings, "column_names": column_names, "rows": rows}


class AppRequestHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *arguments, **keyword_arguments):
        super().__init__(*arguments, directory=str(ROOT_DIRECTORY), **keyword_arguments)

    def log_message(self, message_format, *arguments):
        if "/api/" in str(arguments[0] if arguments else ""):
            super().log_message(message_format, *arguments)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, payload, status_code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, content_type="application/octet-stream"):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self):
        content_length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(content_length).decode("utf-8")) if content_length else {}

    def handle_project_route(self, method, route_parts):
        """route_parts: the path pieces after /api/projects/<project>/."""
        resource = route_parts[0] if route_parts else ""
        if resource == "sketches" and len(route_parts) == 1 and method == "GET":
            return self.send_json({"sketches": list_sketches()})
        if resource == "sketches" and len(route_parts) == 2:
            sketch_name = route_parts[1]
            if method == "GET":
                sketch_file = sketch_file_for(sketch_name)
                if not sketch_file.exists():
                    return self.send_json({"error": f"no sketch named {sketch_name}"}, 404)
                return self.send_json(project_paths.load_json(sketch_file))
            if method == "PUT":
                return self.send_json(save_sketch(sketch_name, self.read_json_body()))
        if resource == "evaluate" and method == "POST":
            sketch = self.read_json_body()["sketch"]
            existing_sketch = None
            if sketch.get("sketch_role") != "existing_survey":
                existing_sketch = load_existing_sketch_or_none()
            return self.send_json(scheme_build.evaluate_sketch(sketch, existing_sketch))
        if resource == "build" and method == "POST":
            sketch_name = self.read_json_body().get("sketch_name")
            sketch_file_for(sketch_name)
            return self.send_json(scheme_build.build_scheme(sketch_name))
        if resource == "comparison" and method == "GET":
            return self.send_json(load_comparison())
        return self.send_json({"error": "unknown API route"}, 404)

    def handle_api(self, method):
        path_parts = [part for part in self.path.split("?")[0].split("/") if part]
        try:
            if path_parts == ["api", "templates"] and method == "GET":
                return self.send_json({"templates": template_placement.catalogue_listing()})
            if path_parts == ["api", "template_mesh"] and method == "GET":
                return self.send_bytes(template_mesh_payload(self.path.split("?", 1)[1] if "?" in self.path else ""))
            if path_parts == ["api", "site_detail_mesh"] and method == "POST":
                return self.send_bytes(site_detail_mesh_payload(self.read_json_body()))
            if path_parts[:2] != ["api", "projects"]:
                return self.send_json({"error": "unknown API route"}, 404)
            if len(path_parts) == 2 and method == "GET":
                return self.send_json(list_projects())
            if len(path_parts) < 4:
                return self.send_json({"error": "unknown API route"}, 404)
            try:
                project_directory = project_paths.project_directory_for(path_parts[2])
            except KeyError as unknown_project_error:
                return self.send_json({"error": str(unknown_project_error)}, 404)
            with project_lock:
                project_paths.use_project(project_directory)
                project_paths.SKETCHES_DIRECTORY.mkdir(parents=True, exist_ok=True)
                return self.handle_project_route(method, path_parts[3:])
        except Exception as request_error:
            traceback.print_exc()
            return self.send_json({"error": str(request_error)}, 500)

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self.handle_api("GET")
        if self.path.split("?")[0] in ("/", "/index.html"):
            query = "?" + self.path.split("?", 1)[1] if "?" in self.path else ""
            self.send_response(302)
            self.send_header("Location", START_PAGE + query)
            self.end_headers()
            return None
        return super().do_GET()

    def do_PUT(self):
        return self.handle_api("PUT")

    def do_POST(self):
        return self.handle_api("POST")


def main():
    server = http.server.ThreadingHTTPServer((SERVER_HOST, SERVER_PORT), AppRequestHandler)
    address = f"http://{SERVER_HOST}:{SERVER_PORT}/"
    print(f"App running at {address}  (Ctrl+C to stop)", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
