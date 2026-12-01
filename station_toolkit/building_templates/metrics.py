"""Area and circulation figures stored with every generated building."""


def set_metrics(model, footprint_area_square_meters, floor_areas_square_meters, height_meters, elevator_count, stair_count,
                escalator_count=0, core_area_per_floor_square_meters=0.0, dwelling_unit_count=None, shop_unit_count=None):
    gross_floor_area = sum(floor_areas_square_meters)
    typical_floor_area = floor_areas_square_meters[len(floor_areas_square_meters) // 2]
    model.metrics = {
        "floor_count": len(floor_areas_square_meters),
        "height_meters": round(float(height_meters), 2),
        "footprint_area_square_meters": round(float(footprint_area_square_meters), 1),
        "gross_floor_area_square_meters": round(float(gross_floor_area), 1),
        "typical_floor_area_square_meters": round(float(typical_floor_area), 1),
        "core_area_ratio_of_typical_floor": round(float(core_area_per_floor_square_meters) / typical_floor_area, 3) if typical_floor_area else 0.0,
        "elevator_count": int(elevator_count),
        "stair_count": int(stair_count),
        "escalator_count": int(escalator_count),
        "dwelling_unit_count": dwelling_unit_count,
        "shop_unit_count": shop_unit_count,
    }
