"""Catalogue of the building templates: prototype, default size, size limits, size variants."""

import collections
import random

from station_toolkit.building_templates import (
    department_store, office, office_polygon, residential, retail, stadium, upscale_commercial, upscale_towers,
)

TemplateDefinition = collections.namedtuple("TemplateDefinition", [
    "template_key", "category", "display_name", "japanese_name", "prototype", "build_function",
    "default_size", "size_limits", "size_variants",
])
# Sizes are (width_meters, depth_meters, floor_count); limits are (minimum, maximum) per value.

TEMPLATE_DEFINITIONS = [
    TemplateDefinition(
        "office_center_core_tower", "office", "Office tower, centre core", "センターコア型 超高層オフィス",
        "High-rise tenant office with elevators, stairs and services in the middle and a column-free ring of office space; "
        "finned glass curtain wall, tall glazed lobby, rooftop plant behind a crown and a rescue heliport mark.",
        office.build_center_core_tower, (48, 48, 32), ((36, 80), (36, 70), (15, 60)), {"small": (38, 38, 18), "large": (64, 52, 45)}),
    TemplateDefinition(
        "office_side_core_midrise", "office", "Office mid-rise, side core", "片寄せコア型 中規模オフィス",
        "Mid-size tenant office on a street lot: core strip along the back, open office floor to the street, "
        "tiled piers with ribbon windows, shop or lobby glazing at ground level, penthouse and plant on the roof.",
        office.build_side_core_midrise, (36, 24, 10), ((14, 60), (16, 32), (4, 14)), {"small": (18, 18, 6), "large": (54, 28, 13)}),
    TemplateDefinition(
        "office_double_core_slab", "office", "Office slab, double core", "ダブルコア型 板状オフィス",
        "Long office slab with a stone-faced core at each end and one wide column-free floor between them, glazed on both long sides.",
        office.build_double_core_slab, (72, 26, 18), ((45, 120), (20, 32), (8, 30)), {"small": (48, 22, 10), "large": (100, 30, 26)}),
    TemplateDefinition(
        "office_separated_core", "office", "Office block, separated core", "分離コア型 オフィス",
        "Fully open office block with the core in a detached tower reached over glazed bridges; deep concrete eaves at every floor "
        "and rainwater pipes standing outside the glass, in the manner of Japanese post-war modern offices.",
        office.build_separated_core, (42, 34, 12), ((26, 80), (28, 45), (5, 20)), {"small": (28, 28, 7), "large": (70, 40, 18)}),
    TemplateDefinition(
        "office_mixed_use_supertall", "office", "Mixed-use super-tall tower", "複合超高層タワー",
        "Mixed-use super-tall of a large redevelopment: planted retail podium, a rounded tower that swells and then tapers, a bronze-banded sky lobby, a darker upper zone for hotel or residences and a glass crown.",
        upscale_towers.build_mixed_use_supertall, (58, 52, 52), ((44, 80), (40, 70), (30, 64)), {'small': (46, 42, 34), 'large': (72, 62, 62)}),
    TemplateDefinition(
        "office_setback_terrace_tower", "office", "Office tower on a stone podium with terraces", "基壇型セットバックタワー",
        "Stone-faced podium kept at the historic 31 m street line, a glass tower with stone piers set back behind a roof garden, a second setback near the top and a bronze-framed glass lantern.",
        upscale_towers.build_setback_terrace_tower, (70, 50, 38), ((50, 110), (40, 70), (20, 50)), {'small': (52, 42, 24), 'large': (100, 64, 48)}),
    TemplateDefinition(
        "office_polygon_curtain_tower", "office", "Office tower, shaped to the plot", "敷地形状型 超高層オフィス",
        "Glass office tower whose floor plate is the drawn outline: finned curtain wall on every edge, columns along the outline, "
        "a centre core in the largest rectangle inside the plan, tall glazed lobby and a louvred crown.",
        office_polygon.build_polygon_curtain_tower, (52, 46, 28), ((8, 400), (8, 400), (8, 60)), {"small": (36, 30, 14), "large": (80, 60, 42)}),
    TemplateDefinition(
        "office_polygon_ribbon_block", "office", "Office block with ribbon windows, shaped to the plot", "敷地形状型 中規模オフィス",
        "Tiled tenant office that fills the drawn outline: ribbon windows and piers on every edge, shop glazing on the front, "
        "the core toward the back, parapet and roof plant.",
        office_polygon.build_polygon_ribbon_block, (44, 30, 9), ((8, 400), (8, 400), (3, 14)), {"small": (26, 20, 5), "large": (70, 44, 12)}),
    TemplateDefinition(
        "office_polygon_setback_tower", "office", "Office tower on a podium, shaped to the plot", "敷地形状型 基壇付きタワー",
        "Stone podium on the full outline with shop glazing and punched windows; above it a glass tower set back on every side "
        "behind a planted roof terrace, so the tower keeps the shape of the plot at a smaller size.",
        office_polygon.build_polygon_setback_tower, (70, 56, 30), ((8, 400), (8, 400), (8, 55)), {"small": (50, 40, 16), "large": (100, 76, 44)}),
    TemplateDefinition(
        "office_polygon_courtyard_block", "office", "Office block around a courtyard, shaped to the plot", "敷地形状型 中庭オフィス",
        "Office wings 15 m deep along every edge of the drawn outline around a planted courtyard: stone walls with punched windows "
        "to the street, glass to the courtyard, one core for about every 2,500 m2 of floor plate.",
        office_polygon.build_polygon_courtyard_block, (84, 68, 8), ((8, 400), (8, 400), (3, 14)), {"small": (60, 50, 5), "large": (120, 90, 11)}),
    TemplateDefinition(
        "residential_tower_mansion", "residential", "Residential tower (tower mansion)", "タワーマンション",
        "Residential high-rise with a central core and inner corridor, flats around the perimeter, continuous balconies with "
        "glass balustrades and partition boards, expressed corner piers and a crown frame.",
        residential.build_tower_mansion, (36, 36, 35), ((28, 48), (28, 48), (20, 55)), {"small": (30, 30, 22), "large": (44, 40, 50)}),
    TemplateDefinition(
        "residential_gallery_slab", "residential", "Residential slab block, gallery access", "片廊下型 板状マンション",
        "Slab block of flats with an open access gallery on the north side and balconies on the south, an elevator and stair tower "
        "at the gallery, an outside steel escape stair and an elevated water tank.",
        residential.build_gallery_slab, (62, 12, 11), ((25, 110), (10.5, 14), (5, 15)), {"small": (32, 11, 6), "large": (96, 13, 14)}),
    TemplateDefinition(
        "residential_danchi_walkup", "residential", "Residential walk-up block (danchi)", "階段室型 団地住棟",
        "Public-housing walk-up block: each staircase serves two flats per floor, half landings open to the north facade, "
        "balconies with steel railings to the south, block number painted on the gable.",
        residential.build_danchi_walkup, (64, 9, 5), ((16, 96), (8, 10.5), (3, 5)), {"small": (32, 8.5, 4), "large": (95, 9.5, 5)}),
    TemplateDefinition(
        "residential_luxury_tower", "residential", "Luxury residential tower with flowing balconies", "高級タワーレジデンス",
        "Premium residential tower with a rounded plan: white balcony bands whose depth flows around the tower and shifts floor by floor, a glazed sky lounge under a thin roof plate, and a round porte-cochere canopy.",
        upscale_towers.build_luxury_residential_tower, (40, 40, 44), ((30, 52), (30, 52), (25, 58)), {'small': (32, 32, 28), 'large': (48, 46, 56)}),
    TemplateDefinition(
        "residential_terraced_court", "residential", "Low-rise courtyard residence with terraces", "低層テラスレジデンス",
        "Low-rise premium residence: three wings around a garden court open to the south, wings stepping back into planted terraces, deep white eaves, timber louver screens, stone base and green roofs.",
        upscale_towers.build_terraced_court_residence, (56, 44, 5), ((40, 90), (34, 60), (3, 6)), {'small': (42, 36, 3), 'large': (84, 56, 6)}),
    TemplateDefinition(
        "department_store_terminal", "department_store", "Terminal department store", "ターミナルデパート",
        "Railway-terminal department store: a public concourse passes through the ground floor, show windows on the second floor, "
        "blank tiled sales floors with hanging banners, restaurant floors with ribbon windows on top, roof garden.",
        department_store.build_terminal_department_store, (90, 60, 10), ((60, 160), (40, 90), (6, 14)), {"small": (64, 44, 7), "large": (140, 75, 13)}),
    TemplateDefinition(
        "department_store_classic", "department_store", "Classic city department store", "百貨店（近代建築型）",
        "Stone-faced city department store in the pre-war tradition: show-window base with awnings, pilasters and cornice, "
        "central atrium with grand stair under a roof lantern, rooftop tower and garden.",
        department_store.build_classic_department_store, (72, 52, 8), ((50, 110), (40, 80), (6, 10)), {"small": (54, 42, 6), "large": (100, 64, 9)}),
    TemplateDefinition(
        "department_store_fashion_building", "department_store", "Fashion building with corner drum", "ファッションビル",
        "Fashion building of a shopping district: blank panel walls carrying tenant signs and a video screen, a glazed drum at the "
        "street corner, escalators shown behind a glass slot, see-through elevators on the side.",
        department_store.build_fashion_building, (42, 36, 9), ((30, 70), (26, 55), (6, 12)), {"small": (32, 28, 7), "large": (62, 48, 11)}),
    TemplateDefinition(
        "department_store_luxury_flagship", "department_store", "Luxury store with brand fronts and layered eaves", "ラグジュアリーモール型百貨店",
        "Luxury store of a main shopping street: the base is a row of individual brand fronts of different heights and materials, the upper floors sit behind stacked metal eaves, the roof is a garden.",
        upscale_commercial.build_luxury_flagship_store, (100, 70, 11), ((60, 140), (45, 90), (8, 13)), {'small': (64, 48, 8), 'large': (132, 84, 13)}),
    TemplateDefinition(
        "department_store_urban_core", "department_store", "Station complex with urban core and pedestrian deck", "駅前複合施設（アーバンコア）",
        "Station-front complex: shops on two levels along a pedestrian deck, a glazed drum with escalators that links street, deck and roof terrace, pleated glass floors above and an observation deck on the roof.",
        upscale_commercial.build_urban_core_station_complex, (80, 56, 12), ((60, 120), (44, 80), (8, 16)), {'small': (62, 46, 9), 'large': (112, 72, 16)}),
    TemplateDefinition(
        "retail_zakkyo_building", "retail", "Multi-tenant pencil building (zakkyo)", "雑居ビル",
        "Narrow multi-tenant building on a small lot: one bar, clinic or shop per floor, a sign on every floor and a projecting "
        "sign column, glazed street stair with one elevator, rooftop billboard, water tank and outdoor units.",
        retail.build_zakkyo_building, (8, 16, 8), ((6, 14), (11, 28), (4, 11)), {"small": (6.5, 12, 5), "large": (13, 24, 10)}),
    TemplateDefinition(
        "retail_shotengai_arcade", "retail", "Covered shopping street (shotengai arcade)", "アーケード商店街",
        "Shopping street under a translucent arched arcade roof: two rows of narrow two- and three-storey shophouses, each different, "
        "with awnings, noren, lanterns and entrance gates. width = street length.",
        retail.build_shotengai_arcade, (96, 30, 3), ((40, 240), (22, 40), (2, 3)), {"small": (48, 24, 2), "large": (180, 34, 3)}),
    TemplateDefinition(
        "retail_terrace_mall", "retail", "Terraced open-air mall", "テラス型 低層商業施設",
        "Low-rise mall that steps back floor by floor: every level of shops opens onto a planted wooden deck, decks linked by "
        "outdoor stairs, a see-through elevator and inner escalators.",
        retail.build_terrace_mall, (64, 40, 4), ((40, 120), (30, 60), (2, 5)), {"small": (44, 32, 3), "large": (104, 52, 5)}),
    TemplateDefinition(
        "retail_rooftop_park_mall", "retail", "Linear mall with rooftop park", "屋上公園型 低層モール",
        "Long low mall with open galleries to the street, outdoor stairs and escalators, a road passage through the ground floor and a public park with courts, lawns and pavilions on the roof under a row of steel arches. width = length.",
        upscale_commercial.build_rooftop_park_mall, (160, 30, 3), ((80, 330), (22, 40), (2, 4)), {'small': (90, 24, 2), 'large': (300, 36, 4)}),
    TemplateDefinition(
        "retail_flagship_boutique", "retail", "Flagship boutique with lattice glass facade", "旗艦店（ガラスファサード）",
        "Small flagship shop on a corner lot: clear glass on two sides behind a white diamond lattice, floors floating behind the glass, an open stair along the side wall and a sloped glass pavilion on the roof.",
        upscale_commercial.build_flagship_boutique, (14, 22, 7), ((9, 24), (12, 36), (4, 9)), {'small': (10, 16, 5), 'large': (22, 32, 9)}),
    TemplateDefinition(
        "stadium_round_arena", "stadium", "Round indoor arena (Madison Square Garden footprint)", "円形アリーナ",
        "Circular arena drum after Madison Square Garden in New York (about 130 m diameter, 46 m high): precast concrete panels with "
        "vertical ribs over a glazed base, two seating tiers around the event floor, ring concourses with escalators, stairs and "
        "elevators, a dished roof hung from a perimeter ring. The diameter is the smaller of width and depth.",
        stadium.build_round_arena,
        (stadium.MADISON_SQUARE_GARDEN_DIAMETER_METERS, stadium.MADISON_SQUARE_GARDEN_DIAMETER_METERS, 6),
        ((60, 260), (60, 260), (3, 10)), {"small": (90, 90, 5), "large": (200, 200, 7)}),
]
TEMPLATES_BY_KEY = {definition.template_key: definition for definition in TEMPLATE_DEFINITIONS}
# Types with a shape of their own: placed as an object at their own size and turned freely,
# not fitted into the drawn outline.
FREE_STANDING_TEMPLATE_KEYS = ("stadium_round_arena",)
# Types that take the drawn outline itself as their floor plate (no rectangle body, no infill modules).
OUTLINE_FOLLOWING_TEMPLATE_KEYS = (
    "office_polygon_curtain_tower", "office_polygon_ribbon_block", "office_polygon_setback_tower", "office_polygon_courtyard_block",
)
SIZE_NAMES = ("width_meters", "depth_meters", "floor_count")


def resolve_size(template_key, width_meters=None, depth_meters=None, floor_count=None):
    """The size a template is built at: defaults for missing values, limits of the type applied. Returns (size, notes)."""
    definition = TEMPLATES_BY_KEY[template_key]
    requested_size = (width_meters, depth_meters, floor_count)
    used_size = []
    clamp_notes = []
    for size_name, requested_value, default_value, (minimum_value, maximum_value) in zip(
            SIZE_NAMES, requested_size, definition.default_size, definition.size_limits):
        value = default_value if requested_value is None else requested_value
        if size_name == "floor_count":
            # Any floor count is built; the range of the type only says what is usual for it.
            minimum_value, maximum_value = 1, max(maximum_value, value)
        clamped_value = max(minimum_value, min(maximum_value, value))
        if clamped_value != value:
            clamp_notes.append(f"{size_name} {value} is outside {minimum_value}-{maximum_value} for this type; {clamped_value} was used.")
        used_size.append(clamped_value)
    return (float(used_size[0]), float(used_size[1]), int(round(used_size[2]))), clamp_notes


def build_template(template_key, width_meters=None, depth_meters=None, floor_count=None, random_seed=1, is_complete=True,
                   local_outline=None):
    """Builds one template at the requested size. Values outside the limits of the type are clamped, with a note.

    local_outline is the drawn outline in the frame of the template, for the types that follow the outline.

    is_complete=False is for a caller that still adds parts; it then calls model.separate_coplanar_faces() itself."""
    definition = TEMPLATES_BY_KEY[template_key]
    (used_width, used_depth, used_floor_count), clamp_notes = resolve_size(template_key, width_meters, depth_meters, floor_count)
    if template_key in OUTLINE_FOLLOWING_TEMPLATE_KEYS:
        model = definition.build_function(used_width, used_depth, used_floor_count, random.Random(random_seed), local_outline)
    else:
        model = definition.build_function(used_width, used_depth, used_floor_count, random.Random(random_seed))
    model.display_name = definition.display_name
    model.parameters = {
        "category": definition.category,
        "japanese_name": definition.japanese_name,
        "width_meters": used_width,
        "depth_meters": used_depth,
        "random_seed": int(random_seed),
    }
    model.notes = clamp_notes + model.notes
    if is_complete:
        model.separate_coplanar_faces()
    return model
