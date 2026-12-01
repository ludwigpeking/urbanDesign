# Building templates

Twenty-six procedural building models after Japanese building prototypes, written as OpenUSD.
They are shared by all projects of the app (the code is in `station_toolkit/building_templates/`).

| Group | Types |
|---|---|
| Office (10) | centre-core tower, side-core mid-rise, double-core slab, separated-core block; mixed-use super-tall, stone-podium tower with terraces; four types shaped to the plot: glass tower, ribbon-window block, tower on a podium, courtyard block |
| Residential (5) | tower mansion, gallery-access slab block, danchi walk-up block; luxury tower with flowing balconies, terraced courtyard residence |
| Department store (5) | terminal department store, classic city department store, fashion building; luxury store with brand fronts, station complex with urban core |
| Retail (5) | zakkyo pencil building, shotengai arcade street, terraced open-air mall; rooftop-park mall, lattice-glass flagship boutique |

`catalogue.md` describes every type with its prototype, size limits, floor areas and circulation counts.
`previews/contact_sheet_sizes.jpg` and `previews/contact_sheet_street.jpg` show all of them.

## Use

```
python build_building_templates.py              rebuild the library (default size + small and large variant of each type)
python build_building_templates.py --render     the same, then preview images with Blender
python build_building_templates.py --list       types and size limits
python build_building_templates.py --template office_side_core_midrise --width 30 --depth 22 --floors 8 --output my_office.usdc
```

From Python:

```python
from station_toolkit.building_templates import catalogue, usd_export
model = catalogue.build_template("residential_tower_mansion", width_meters=34, depth_meters=32, floor_count=40)
usd_export.write_building_usd(model, "tower.usdc")
print(model.metrics)
```

## What adapts to the size

Width and depth are free within the limits of each type (values outside are clamped, with a note). The floor count
is not limited: the range given for a type only says what is usual for it.
From them the generator derives the number of structural bays and facade modules, the number of dwellings or shops,
the number of elevators (from floor area), the size and position of the cores, the number of escalator banks and
stair bays, and the rooftop plant. `--seed` changes the varied details (sign colours, the shophouses of the arcade).

## Conventions

- Metres, Z up. Origin at the centre of the footprint at ground level. The street front faces -Y.
- One mesh per component and material: `Structure`, `Core`, `VerticalCirculation`, `Facade`, `Glazing`, `Balconies`,
  `Roof`, `Entrance`, `Signage`, `Interior`. Materials are `UsdPreviewSurface` (see `materials.py`).
- Sizes, floor areas and elevator / stair / escalator counts are stored on the root prim as `building:*` attributes.
- Vertical circulation is modelled, not only counted: stairs with flights and landings in open slab shafts, elevator
  shafts with landing doors and a car, criss-cross escalator pairs in floor openings.
- Floors are open plates: there are no room partitions or furniture.
- No two materials share a plane: faces in one plane flicker ("z-fighting") in every renderer. Every solid is swollen
  by up to 9 mm, by a distance that belongs to its material (`coplanar_ranks.py`). After adding a template or a
  material, run `python building_templates/check_coplanar_faces.py --write-ranks`, then the same script without the
  option to see what is left.

## Files

- `usd/<type>.usdc` — default size. `usd/size_variants/<type>__small.usdc`, `__large.usdc`.
- `building_template_library.usda` — all default-size types referenced into one stage, one row per group.
- `catalogue.json` / `catalogue.md` — generated descriptions and figures.
- `render_previews.py` — the Blender script used by `--render` (Cycles; Blender is looked up at `D:\Blender 5.1`, or set `BLENDER_EXECUTABLE`).

## Using a template in a scheme

In the app, select a drawn element of type "building" and choose a type under **Template** in its properties.
The template is built as the largest rectangle that fits inside the drawn outline (along one of its edges, width and
depth brought into the limits of the type), with the floor count of the element. Whatever the rectangle leaves over of
the outline - usually triangles or wedges - becomes **infill modules** (`station_toolkit/building_templates/infill.py`):
floor slabs at the floor levels of the template, columns, a roof, and on the outer edges the same wall type the template
has on the side where the module joins it. The template wall is left open where a module joins, so the floors run
through. Core, stairs, elevators and escalators stay in the rectangle. "Template front" turns the front to another
side; the plan shows the template rectangle dashed and the front as a yellow arrow. The 3D view shows the template model, and
"Build USD + specs" writes the fitted template to `<project>/usd/building_templates/` and references it from the
proposal file in place of the plain block. Floor areas in the tech specs still come from the drawn outline and floor count.

## Types shaped to the plot

Types listed in `OUTLINE_FOLLOWING_TEMPLATE_KEYS` (`catalogue.py`, code in `office_polygon.py`) take the drawn outline
itself as their floor plate: no rectangle body and no infill modules. Every edge of the outline gets a wall, columns
follow the outline, and the core stands in the largest rectangle that fits inside the plan with office space around it.

- `office_polygon_curtain_tower` - glass tower with a centre core.
- `office_polygon_ribbon_block` - tiled block with ribbon windows, shop glazing on the front, core toward the back.
- `office_polygon_setback_tower` - stone podium on the full outline (a fifth of the floors), a glass tower above it set
  back up to 8 m on every side behind a planted terrace. Below 500 m2 of tower plan every floor has the full outline.
- `office_polygon_courtyard_block` - wings 15 m deep along every edge around a planted courtyard, one core for about
  every 2,500 m2 of floor plate. A plot too small for a courtyard of 250 m2 gives a solid block.

"Template front" chooses the side the entrance is on (the edge that faces the yellow arrow the most). An outline too
narrow for a core (under about 7 m) is built without stairs and elevators, with a note. In the template library these
types are shown on a sample plot with one corner cut off.

## Free-standing types (placed as objects)

Types listed in `FREE_STANDING_TEMPLATE_KEYS` (`catalogue.py`) have a shape of their own and are not fitted into an outline.
At present this is `stadium_round_arena`, a round arena on the footprint of Madison Square Garden in New York (about
130 m diameter, 46 m high). In the app, "Place an object" in the tools panel puts it in the middle of the view; drag it
to move it and turn it with "Rotation" in its properties (element field `building_template_rotation_degrees`).
It is built as wide as a circle of the drawn area, at the centre of the outline.
