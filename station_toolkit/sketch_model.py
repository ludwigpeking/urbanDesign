"""Read a sketch (the JSON the sketch board saves) and understand it.

A sketch is a list of typed elements on levels (see 04_sketchboard/
sketch_protocol.json). This module turns each element into:
  * a plan footprint (shapely geometry),
  * a vertical extent (base elevation, display height),
  * areas (footprint, gross floor area),
and combines the surveyed existing scheme with a proposal sketch, applying the
proposal's "demolish" outlines to the existing elements.

The USD builder, the technical specification sheet, the plan renderings and the
sketch-board server all use this one interpretation.
"""

import copy
import math

from shapely.geometry import Point
from shapely.ops import unary_union

from station_toolkit import project_paths, solid_geometry

SLAB_DISPLAY_THICKNESS_METERS = 0.6
VERTICAL_CIRCULATION_RADIUS_METERS = 5.0
ENTRANCE_MARKER_RADIUS_METERS = 3.5
ENTRANCE_MARKER_HEIGHT_METERS = 4.5
PARKING_AREA_PER_CAR_SQUARE_METERS = 35.0
MINIMUM_REMAINING_AREA_SQUARE_METERS = 1.0
EXISTING_SKETCH_NAME = "existing"


class ResolvedElement:
    """One sketch element with its geometry and quantities worked out."""

    def __init__(self, element, element_type, level, origin):
        self.element = element
        self.element_type = element_type
        self.level = level
        self.origin = origin                      # "existing" or "proposal"
        self.scheme_status = "new" if origin == "proposal" else "existing_kept"
        self.footprint = None                     # shapely geometry, None for removed / empty
        self.original_footprint_area_square_meters = 0.0
        self.original_footprint = None
        self.center_line_length_meters = 0.0
        self.base_elevation_meters = 0.0
        self.display_height_meters = 0.0
        self.floor_count = 1
        self.floor_height_meters = None
        self.program_key = None
        self.color = element_type["color"]
        self.opacity = 1.0

    @property
    def identifier(self):
        return self.element["id"]

    @property
    def type_key(self):
        return self.element_type["key"]

    @property
    def level_key(self):
        return self.level["key"] if self.level else None

    @property
    def applies_to_all_levels(self):
        return bool(
            self.element.get("applies_to_all_levels", self.element_type.get("applies_to_all_levels", False))
        )

    @property
    def footprint_area_square_meters(self):
        return self.footprint.area if self.footprint is not None else 0.0

    @property
    def remaining_fraction(self):
        if self.original_footprint_area_square_meters <= 0:
            return 1.0
        return self.footprint_area_square_meters / self.original_footprint_area_square_meters

    @property
    def gross_floor_area_square_meters(self):
        if not self.element_type.get("counts_as_floor_area"):
            return 0.0
        return self.footprint_area_square_meters * self.floor_count

    @property
    def top_elevation_meters(self):
        return self.base_elevation_meters + self.display_height_meters

    @property
    def display_name(self):
        return self.element.get("name") or self.element_type["label"]


def load_sketch(sketch_name):
    return project_paths.load_json(project_paths.SKETCHES_DIRECTORY / f"{sketch_name}.json")


def levels_of_sketch(sketch, protocol):
    return sketch.get("levels") or protocol["default_levels"]


def _long_side_length_meters(geometry):
    rectangle = geometry.minimum_rotated_rectangle
    if rectangle.geom_type != "Polygon":
        return 0.0
    corner_points = list(rectangle.exterior.coords)
    side_lengths = [
        math.dist(corner_points[corner_index], corner_points[corner_index + 1]) for corner_index in range(2)
    ]
    return max(side_lengths)


def resolve_elements(sketch, protocol, origin):
    """Sketch dict -> list of ResolvedElement (unknown types are skipped)."""
    element_types_by_key = {element_type["key"]: element_type for element_type in protocol["element_types"]}
    programs_by_key = {program["key"]: program for program in protocol["programs"]}
    levels = levels_of_sketch(sketch, protocol)
    levels_by_key = {level["key"]: level for level in levels}
    ground_level = levels_by_key.get("G") or min(levels, key=lambda level: abs(level["elevation_meters"]))

    resolved_elements = []
    for element in sketch.get("elements", []):
        element_type = element_types_by_key.get(element.get("element_type"))
        if element_type is None:
            continue
        level = levels_by_key.get(element.get("level_key"), ground_level)
        resolved = ResolvedElement(element, element_type, level, origin)
        if element.get("status") == "existing":
            resolved.origin = "existing"
            resolved.scheme_status = "existing_kept"
        points = element.get("points") or []
        geometry_kind = element_type["geometry"]

        if geometry_kind == "polygon":
            resolved.footprint = solid_geometry.polygon_from_points(points)
        elif geometry_kind == "polyline":
            width_meters = float(element.get("width_meters") or element_type.get("default_width_meters") or 1.0)
            resolved.footprint = solid_geometry.ribbon_from_center_line(points, width_meters)
            resolved.center_line_length_meters = sum(
                math.dist(points[point_index], points[point_index + 1]) for point_index in range(len(points) - 1)
            )
        elif geometry_kind == "point" and points:
            marker_radius_meters = (
                VERTICAL_CIRCULATION_RADIUS_METERS
                if element_type["key"] == "vertical_circulation" else ENTRANCE_MARKER_RADIUS_METERS
            )
            resolved.footprint = solid_geometry.marker_disc(points[0], marker_radius_meters)
        if resolved.footprint is None:
            continue
        resolved.original_footprint_area_square_meters = resolved.footprint.area
        resolved.original_footprint = resolved.footprint

        if element_type.get("has_program"):
            resolved.program_key = element.get("program") or element_type.get("default_program")
            if resolved.program_key not in programs_by_key:
                resolved.program_key = element_type.get("default_program")
        program = programs_by_key.get(resolved.program_key)
        if element_type.get("color_by_program") and program:
            resolved.color = program["color"]
        resolved.opacity = 1.0 if element_type["fill_opacity"] >= 0.5 else 0.45

        base_offset_meters = element.get("base_offset_meters")
        if base_offset_meters is None:
            base_offset_meters = element_type.get("default_base_offset_meters", 0.0)
        resolved.base_elevation_meters = level["elevation_meters"] + float(base_offset_meters)

        if element_type.get("has_floor_count"):
            resolved.floor_count = max(1, int(element.get("floor_count") or 1))
        resolved.floor_height_meters = float(
            element.get("floor_height_meters")
            or (program["default_floor_height_meters"] if program and element_type.get("has_floor_count") else 0)
            or level.get("floor_height_meters")
            or 4.0
        )

        explicit_height_meters = element.get("height_meters")
        type_height_meters = element_type.get("default_height_meters")
        if explicit_height_meters:
            resolved.display_height_meters = float(explicit_height_meters)
        elif element_type["key"] == "vertical_circulation":
            connected_levels = [
                levels_by_key[level_key.strip()]
                for level_key in str(element.get("connects_levels") or "").split(",")
                if level_key.strip() in levels_by_key
            ]
            if len(connected_levels) >= 2:
                lowest_elevation = min(connected["elevation_meters"] for connected in connected_levels)
                highest_elevation = max(connected["elevation_meters"] for connected in connected_levels)
                resolved.base_elevation_meters = lowest_elevation
                resolved.display_height_meters = highest_elevation - lowest_elevation + 1.0
            else:
                resolved.display_height_meters = resolved.floor_height_meters
        elif element_type["key"] == "entrance":
            resolved.display_height_meters = ENTRANCE_MARKER_HEIGHT_METERS
        elif type_height_meters is not None:
            resolved.display_height_meters = float(type_height_meters)
        elif element_type.get("has_floor_count"):
            resolved.display_height_meters = resolved.floor_count * resolved.floor_height_meters
        else:
            resolved.display_height_meters = SLAB_DISPLAY_THICKNESS_METERS

        resolved_elements.append(resolved)
    return resolved_elements


def apply_demolition(existing_elements, proposal_elements):
    """Cut the proposal's demolish outlines out of the existing elements (in place)."""
    demolition_by_level_key = {}
    demolition_on_all_levels = []
    for proposal_element in proposal_elements:
        if proposal_element.type_key != "demolish" or proposal_element.footprint is None:
            continue
        if proposal_element.applies_to_all_levels:
            demolition_on_all_levels.append(proposal_element.footprint)
        else:
            demolition_by_level_key.setdefault(proposal_element.level_key, []).append(proposal_element.footprint)

    for existing_element in existing_elements:
        if existing_element.type_key in ("site_boundary", "demolish", "note"):
            continue
        cutting_shapes = list(demolition_on_all_levels)
        cutting_shapes.extend(demolition_by_level_key.get(existing_element.level_key, []))
        if not cutting_shapes:
            continue
        cutting_area = unary_union(cutting_shapes)
        if not existing_element.footprint.intersects(cutting_area):
            continue
        remaining_footprint = existing_element.footprint.difference(cutting_area)
        remaining_parts = [
            part for part in solid_geometry.iterate_polygons(remaining_footprint)
            if part.area >= MINIMUM_REMAINING_AREA_SQUARE_METERS
        ]
        is_point_marker = existing_element.element_type["geometry"] == "point"
        if not remaining_parts or (is_point_marker and existing_element.remaining_fraction < 0.5):
            existing_element.footprint = None
            existing_element.scheme_status = "existing_removed"
            continue
        remaining_area = sum(part.area for part in remaining_parts)
        if remaining_area < existing_element.original_footprint_area_square_meters - MINIMUM_REMAINING_AREA_SQUARE_METERS:
            existing_element.footprint = unary_union(remaining_parts)
            existing_element.scheme_status = "existing_trimmed"


def apply_marked_demolition(existing_elements, demolished_element_ids):
    """Remove the existing elements that the proposal marks as demolished one by one (in place)."""
    demolished_element_ids = set(demolished_element_ids or [])
    for existing_element in existing_elements:
        if existing_element.identifier in demolished_element_ids and existing_element.footprint is not None:
            existing_element.footprint = None
            existing_element.scheme_status = "existing_removed"


def demolition_area_for_context(proposal_elements):
    """Union of the demolish outlines that reach street level (G or all levels)."""
    shapes = [
        element.footprint for element in proposal_elements
        if element.type_key == "demolish" and element.footprint is not None
        and (element.applies_to_all_levels or element.level_key == "G")
    ]
    return unary_union(shapes) if shapes else None


def resolve_scheme(proposal_sketch, protocol, existing_sketch=None):
    """Return (existing_elements, proposal_elements) with demolition applied.

    When the proposal sketch is itself the survey of the existing station, the
    existing list is empty and every element is reported as existing.
    """
    proposal_origin = "existing" if proposal_sketch.get("sketch_role") == "existing_survey" else "proposal"
    proposal_elements = resolve_elements(proposal_sketch, protocol, proposal_origin)
    existing_elements = []
    if existing_sketch is not None and proposal_origin == "proposal":
        existing_elements = resolve_elements(copy.deepcopy(existing_sketch), protocol, "existing")
        apply_demolition(existing_elements, proposal_elements)
        apply_marked_demolition(existing_elements, proposal_sketch.get("demolished_existing_element_ids"))
    return existing_elements, proposal_elements


def _empty_quantities():
    return {
        "gross_floor_area_square_meters": 0.0,
        "gross_floor_area_by_program": {},
        "floor_area_by_level": {},
        "plan_area_by_element_type": {},
        "element_count_by_type": {},
        "platform_count": 0,
        "platform_total_length_meters": 0.0,
        "track_total_length_meters": 0.0,
        "driveway_total_length_meters": 0.0,
        "passage_total_length_meters": 0.0,
        "dropoff_kerb_length_meters": 0.0,
        "parking_floor_area_square_meters": 0.0,
        "estimated_car_spaces": 0,
        "open_space_area_square_meters": 0.0,
        "entrance_count": 0,
        "vertical_circulation_count": 0,
        "tallest_top_elevation_meters": 0.0,
    }


def _accumulate(quantities, resolved, use_original_footprint=False):
    """Add one element to a quantity record (original footprint = before demolition)."""
    if use_original_footprint:
        area_fraction = 1.0
        footprint_area = resolved.original_footprint_area_square_meters
        long_side_length = _long_side_length_meters(resolved.original_footprint)
    else:
        if resolved.footprint is None:
            return
        area_fraction = resolved.remaining_fraction
        footprint_area = resolved.footprint_area_square_meters
        long_side_length = _long_side_length_meters(resolved.footprint)
    type_key = resolved.type_key
    if type_key in ("demolish", "note", "site_boundary"):
        return
    quantities["element_count_by_type"][type_key] = quantities["element_count_by_type"].get(type_key, 0) + 1
    if resolved.element_type["geometry"] != "point":
        quantities["plan_area_by_element_type"][type_key] = (
            quantities["plan_area_by_element_type"].get(type_key, 0.0) + footprint_area
        )
    if resolved.element_type.get("counts_as_floor_area"):
        floor_area = footprint_area * resolved.floor_count
        quantities["gross_floor_area_square_meters"] += floor_area
        program_key = resolved.program_key or "unassigned"
        quantities["gross_floor_area_by_program"][program_key] = (
            quantities["gross_floor_area_by_program"].get(program_key, 0.0) + floor_area
        )
        quantities["floor_area_by_level"][resolved.level_key] = (
            quantities["floor_area_by_level"].get(resolved.level_key, 0.0) + floor_area
        )
        if program_key == "parking":
            quantities["parking_floor_area_square_meters"] += floor_area
    center_line_length = resolved.center_line_length_meters * area_fraction
    if type_key == "platform":
        quantities["platform_count"] += 1
        quantities["platform_total_length_meters"] += long_side_length
    elif type_key == "track":
        quantities["track_total_length_meters"] += center_line_length
    elif type_key == "driveway":
        quantities["driveway_total_length_meters"] += center_line_length
    elif type_key == "passage":
        quantities["passage_total_length_meters"] += center_line_length
    elif type_key == "dropoff":
        quantities["dropoff_kerb_length_meters"] += long_side_length
    elif type_key in ("plaza", "green"):
        quantities["open_space_area_square_meters"] += footprint_area
    elif type_key == "entrance":
        quantities["entrance_count"] += 1
    elif type_key == "vertical_circulation":
        quantities["vertical_circulation_count"] += 1
    if type_key in ("building", "canopy", "parking", "concourse", "floor_zone"):
        quantities["tallest_top_elevation_meters"] = max(
            quantities["tallest_top_elevation_meters"], resolved.top_elevation_meters
        )


def _finish(quantities):
    quantities["estimated_car_spaces"] = int(
        quantities["parking_floor_area_square_meters"] / PARKING_AREA_PER_CAR_SQUARE_METERS
    )

    def round_values(value):
        if isinstance(value, float):
            return round(value, 1)
        if isinstance(value, dict):
            return {key: round_values(member) for key, member in value.items()}
        return value

    return round_values(quantities)


def compute_specifications(existing_elements, proposal_elements):
    """Technical quantities for: existing as surveyed, removed, new, and the resulting scheme."""
    surveyed = _empty_quantities()
    kept = _empty_quantities()
    new = _empty_quantities()
    resulting = _empty_quantities()
    for existing_element in existing_elements:
        _accumulate(surveyed, existing_element, use_original_footprint=True)
        _accumulate(kept, existing_element)
        _accumulate(resulting, existing_element)
    for proposal_element in proposal_elements:
        target_record = new if proposal_element.origin == "proposal" else surveyed
        _accumulate(target_record, proposal_element)
        _accumulate(resulting, proposal_element)

    all_elements = existing_elements + proposal_elements
    site_shapes = [
        element.footprint for element in proposal_elements
        if element.type_key == "site_boundary" and element.footprint is not None
    ] or [
        element.footprint for element in existing_elements
        if element.type_key == "site_boundary" and element.footprint is not None
    ]
    site_area_square_meters = unary_union(site_shapes).area if site_shapes else 0.0

    ground_cover_shapes = [
        element.footprint for element in all_elements
        if element.footprint is not None
        and element.type_key in ("building", "canopy", "concourse", "floor_zone", "parking")
        and element.level["elevation_meters"] >= -0.01
    ]
    covered_area_square_meters = unary_union(ground_cover_shapes).area if ground_cover_shapes else 0.0
    above_ground_floor_area = sum(
        element.gross_floor_area_square_meters for element in all_elements
        if element.footprint is not None and element.base_elevation_meters >= -0.01
    )

    removed_floor_area = sum(
        (element.original_footprint_area_square_meters - element.footprint_area_square_meters) * element.floor_count
        for element in existing_elements if element.element_type.get("counts_as_floor_area")
    )
    summary = {
        "site_area_square_meters": round(site_area_square_meters, 1),
        "gross_floor_area_square_meters": round(resulting["gross_floor_area_square_meters"], 1),
        "above_ground_floor_area_square_meters": round(above_ground_floor_area, 1),
        "below_ground_floor_area_square_meters": round(
            resulting["gross_floor_area_square_meters"] - above_ground_floor_area, 1
        ),
        "floor_area_ratio": round(above_ground_floor_area / site_area_square_meters, 2) if site_area_square_meters else None,
        "building_coverage_ratio": round(covered_area_square_meters / site_area_square_meters, 3) if site_area_square_meters else None,
        "ground_covered_area_square_meters": round(covered_area_square_meters, 1),
        "removed_floor_area_square_meters": round(removed_floor_area, 1),
        "new_floor_area_square_meters": round(new["gross_floor_area_square_meters"], 1),
        "removed_element_count": sum(1 for element in existing_elements if element.scheme_status == "existing_removed"),
        "trimmed_element_count": sum(1 for element in existing_elements if element.scheme_status == "existing_trimmed"),
    }
    return {
        "summary": summary,
        "existing_as_surveyed": _finish(surveyed),
        "existing_kept": _finish(kept),
        "new": _finish(new),
        "resulting_scheme": _finish(resulting),
    }


def element_table(existing_elements, proposal_elements):
    """Flat per-element rows for the specification sheet."""
    rows = []
    for resolved in existing_elements + proposal_elements:
        rows.append({
            "id": resolved.identifier,
            "origin": resolved.origin,
            "scheme_status": resolved.scheme_status,
            "element_type": resolved.type_key,
            "name": resolved.element.get("name") or "",
            "level": "all" if resolved.applies_to_all_levels else resolved.level_key,
            "program": resolved.program_key or "",
            "base_elevation_meters": round(resolved.base_elevation_meters, 2),
            "top_elevation_meters": round(resolved.top_elevation_meters, 2),
            "floor_count": resolved.floor_count,
            "footprint_area_square_meters": round(resolved.footprint_area_square_meters, 1),
            "gross_floor_area_square_meters": round(resolved.gross_floor_area_square_meters, 1),
            "center_line_length_meters": round(resolved.center_line_length_meters * resolved.remaining_fraction, 1),
            "note": resolved.element.get("note") or resolved.element.get("text") or "",
        })
    return rows


def _rings_of(geometry):
    rings = []
    for polygon in solid_geometry.iterate_polygons(geometry):
        rings.append({
            "exterior": [[round(x, 2), round(y, 2)] for x, y in polygon.exterior.coords[:-1]],
            "interiors": [
                [[round(x, 2), round(y, 2)] for x, y in interior.coords[:-1]] for interior in polygon.interiors
            ],
        })
    return rings


def display_solids(existing_elements, proposal_elements):
    """Extrusion recipes for the browser 3D view (same shapes the USD builder writes)."""
    from station_toolkit.building_templates import placement

    solids = []
    for resolved in existing_elements + proposal_elements:
        if resolved.footprint is None or resolved.type_key in ("demolish", "note", "site_boundary"):
            continue
        solids.append({
            "template": placement.placement_for(resolved),
            "id": resolved.identifier,
            "name": resolved.display_name,
            "element_type": resolved.type_key,
            "level_key": resolved.level_key,
            "origin": resolved.origin,
            "scheme_status": resolved.scheme_status,
            "program": resolved.program_key,
            "color": resolved.color,
            "opacity": resolved.opacity,
            "bottom_elevation_meters": round(resolved.base_elevation_meters, 2),
            "top_elevation_meters": round(resolved.top_elevation_meters, 2),
            "polygons": _rings_of(resolved.footprint),
            # Name of a special literal 3D model for this element (station_toolkit/site_details.py), or None.
            "literal_model": resolved.element.get("literal_model"),
            # Drawn centre line and width of the elements that are drawn as lines (the literal 3D models follow it).
            "center_line": (
                [[round(point[0], 2), round(point[1], 2)] for point in resolved.element.get("points") or []]
                if resolved.element_type["geometry"] == "polyline" else None
            ),
            "width_meters": (
                float(resolved.element.get("width_meters") or resolved.element_type.get("default_width_meters") or 1.0)
                if resolved.element_type["geometry"] == "polyline" else None
            ),
        })
    return solids


def describe_scheme(sketch, protocol, existing_elements, proposal_elements, specifications):
    """Plain-language reading of the sketch, level by level (for people and for Claude)."""
    levels = sorted(levels_of_sketch(sketch, protocol), key=lambda level: level["elevation_meters"])
    lines = [f"Sketch '{sketch.get('sketch_name', '?')}' — {len(proposal_elements)} drawn elements."]
    summary = specifications["summary"]
    if summary["site_area_square_meters"]:
        lines.append(
            f"Site {summary['site_area_square_meters']:,.0f} m², resulting GFA "
            f"{summary['gross_floor_area_square_meters']:,.0f} m², FAR {summary['floor_area_ratio']}."
        )
    all_level_elements = [element for element in proposal_elements if element.applies_to_all_levels]
    for resolved in all_level_elements:
        lines.append(f"[all levels] {resolved.type_key}: {resolved.display_name}, {resolved.footprint_area_square_meters:,.0f} m²")
    for level in levels:
        level_elements = [
            element for element in proposal_elements
            if element.level_key == level["key"] and not element.applies_to_all_levels
        ]
        if not level_elements:
            continue
        lines.append(f"\n{level['label']} (elevation {level['elevation_meters']:+.1f} m)")
        for resolved in level_elements:
            centroid = resolved.footprint.centroid
            details = [] if resolved.element_type["geometry"] == "point" else [f"{resolved.footprint_area_square_meters:,.0f} m²"]
            if resolved.center_line_length_meters:
                details = [
                    f"{resolved.center_line_length_meters:,.0f} m long",
                    f"{resolved.element.get('width_meters') or resolved.element_type.get('default_width_meters')} m wide",
                ]
            if resolved.program_key:
                details.append(resolved.program_key)
            if resolved.element_type.get("has_floor_count"):
                details.append(f"{resolved.floor_count} floors = {resolved.gross_floor_area_square_meters:,.0f} m² GFA")
            note = resolved.element.get("note") or resolved.element.get("text")
            lines.append(
                f"  - {resolved.type_key} '{resolved.display_name}' at ({centroid.x:+.0f}, {centroid.y:+.0f}): "
                + ", ".join(details) + (f" — note: {note}" if note else "")
            )
    removed = [element for element in existing_elements if element.scheme_status == "existing_removed"]
    trimmed = [element for element in existing_elements if element.scheme_status == "existing_trimmed"]
    if removed or trimmed:
        lines.append(f"\nExisting elements removed: {len(removed)}, partly cut: {len(trimmed)}")
        for resolved in (removed + trimmed)[:40]:
            lines.append(f"  - {resolved.scheme_status}: {resolved.type_key} '{resolved.display_name}' on {resolved.level_key}")
    return "\n".join(lines)
