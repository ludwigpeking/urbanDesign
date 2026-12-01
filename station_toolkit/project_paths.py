"""Folder layout of one project and small JSON loaders.

The toolkit is shared by every project listed in ``projects.json`` in the root folder.
All path constants below belong to the project chosen with ``use_project``. On import
the project is detected from the running script (a script inside a project folder works
on that project); otherwise the default project of the registry is used.

Other modules must read the constants as ``project_paths.NAME`` (never ``from
project_paths import NAME``) so that they follow a later ``use_project`` call.
"""

import json
import pathlib
import sys

ROOT_DIRECTORY = pathlib.Path(__file__).resolve().parent.parent
PROJECT_REGISTRY_FILE = ROOT_DIRECTORY / "projects.json"
SITE_CONFIG_FILE_NAME = "site_config.json"


def load_json(json_file):
    return json.loads(pathlib.Path(json_file).read_text(encoding="utf-8"))


def save_json(json_file, payload, indent=None):
    json_file = pathlib.Path(json_file)
    json_file.parent.mkdir(parents=True, exist_ok=True)
    json_file.write_text(json.dumps(payload, ensure_ascii=False, indent=indent), encoding="utf-8")


def load_project_registry():
    """List of projects: project_key, display_name, directory (absolute path), site_key."""
    registry = load_json(PROJECT_REGISTRY_FILE)
    projects = []
    for entry in registry["projects"]:
        project_directory = (ROOT_DIRECTORY / entry["directory"]).resolve()
        site_key = None
        site_config_file = project_directory / SITE_CONFIG_FILE_NAME
        if site_config_file.exists():
            site_key = load_json(site_config_file).get("study_site_key")
        projects.append({
            "project_key": entry["project_key"],
            "display_name": entry.get("display_name", entry["project_key"]),
            "directory": project_directory,
            "site_key": site_key,
        })
    return projects, registry.get("default_project_key")


def project_directory_for(project_key):
    projects, _ = load_project_registry()
    for project in projects:
        if project["project_key"] == project_key:
            return project["directory"]
    raise KeyError(f"no project named {project_key} in {PROJECT_REGISTRY_FILE.name}")


def use_project(project_directory):
    """Point every path constant of this module at one project folder."""
    global PROJECT_DIRECTORY, SITE_CONFIG_FILE, DATA_DIRECTORY, OSM_RAW_DIRECTORY, SITE_LAYERS_DIRECTORY
    global AERIAL_DIRECTORY, SURVEY_DIRECTORY, COMPARISON_DIRECTORY, PROGRAM_DIRECTORY, SKETCHBOARD_DIRECTORY
    global SKETCHES_DIRECTORY, MODEL_DIRECTORY, MODEL_OUTPUT_DIRECTORY, USD_DIRECTORY, SKETCH_PROTOCOL_FILE
    global EXISTING_LEVELS_FILE, PROGRAM_WORKBOOK_FILE, STUDY_SITE_KEY, ROOT_STAGE_FILE_NAME

    PROJECT_DIRECTORY = pathlib.Path(project_directory).resolve()
    SITE_CONFIG_FILE = PROJECT_DIRECTORY / SITE_CONFIG_FILE_NAME
    DATA_DIRECTORY = PROJECT_DIRECTORY / "data"
    OSM_RAW_DIRECTORY = DATA_DIRECTORY / "osm_raw"
    SITE_LAYERS_DIRECTORY = DATA_DIRECTORY / "sites"
    AERIAL_DIRECTORY = DATA_DIRECTORY / "aerial"

    SURVEY_DIRECTORY = PROJECT_DIRECTORY / "01_survey"
    COMPARISON_DIRECTORY = PROJECT_DIRECTORY / "02_scale_comparison"
    PROGRAM_DIRECTORY = PROJECT_DIRECTORY / "03_program"
    SKETCHBOARD_DIRECTORY = PROJECT_DIRECTORY / "04_sketchboard"
    SKETCHES_DIRECTORY = SKETCHBOARD_DIRECTORY / "sketches"
    MODEL_DIRECTORY = PROJECT_DIRECTORY / "05_model"
    MODEL_OUTPUT_DIRECTORY = MODEL_DIRECTORY / "output"
    USD_DIRECTORY = PROJECT_DIRECTORY / "usd"

    SKETCH_PROTOCOL_FILE = SKETCHBOARD_DIRECTORY / "sketch_protocol.json"
    EXISTING_LEVELS_FILE = SURVEY_DIRECTORY / "existing_levels.json"
    PROGRAM_WORKBOOK_FILE = PROGRAM_DIRECTORY / "program_plan.xlsx"

    STUDY_SITE_KEY = load_json(SITE_CONFIG_FILE).get("study_site_key") if SITE_CONFIG_FILE.exists() else None
    ROOT_STAGE_FILE_NAME = f"{PROJECT_DIRECTORY.name}.usda"


def detect_project_directory():
    """The project folder that contains the running script, else the registry default."""
    script_file = pathlib.Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else None
    if script_file is not None:
        for candidate_directory in script_file.parents:
            if candidate_directory == ROOT_DIRECTORY:
                break
            if (candidate_directory / SITE_CONFIG_FILE_NAME).exists():
                return candidate_directory
    projects, default_project_key = load_project_registry()
    for project in projects:
        if project["project_key"] == default_project_key:
            return project["directory"]
    return projects[0]["directory"]


def load_site_config():
    return load_json(SITE_CONFIG_FILE)


def load_site_layers(site_key):
    return load_json(SITE_LAYERS_DIRECTORY / f"{site_key}.json")


def load_sketch_protocol():
    return load_json(SKETCH_PROTOCOL_FILE)


use_project(detect_project_directory())
