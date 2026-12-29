import re

from api.measurement_service.postprocess.measurements import (
    fraction_to_decimal,
    normalize_measurement_unit,
    prepare_width_height,
)


def normalize_reference_texts(parsed: dict) -> dict:
    for room in parsed.get("rooms", []):
        for area in room.get("areas", []):
            ref = area.get("reference_text")
            if not isinstance(ref, str):
                continue
            cleaned = ref.strip().strip("()[]").strip()
            if len(cleaned) == 1 and cleaned.isalpha():
                if not (area.get("note") or "").strip():
                    area["note"] = cleaned.upper()
                area["reference_text"] = ""
            else:
                area["reference_text"] = cleaned
    return parsed


def normalize_remarks(parsed: dict, *, is_table: bool) -> dict:
    for room in parsed.get("rooms", []):
        for area in room.get("areas", []):
            note = area.get("note")
            if not isinstance(note, str):
                continue
            note = note.strip().strip("()[]").strip()
            if note in ("-", "—", "--"):
                area["note"] = ""
                continue
            if is_table:
                area["note"] = note
                continue
            upper = note.upper()
            if len(upper) == 1 and upper.isalpha():
                area["note"] = upper
                continue
            code = re.fullmatch(r"\d*([A-Z])", upper)
            area["note"] = code.group(1) if code else upper
    return parsed


def normalize_quantity(qty) -> int:
    if isinstance(qty, bool):
        return int(qty)
    if isinstance(qty, int):
        return qty
    if isinstance(qty, float):
        return int(qty)
    if isinstance(qty, str) and qty.strip():
        try:
            return int(float(qty.strip()))
        except ValueError:
            pass
    return 1


def normalize_measurements(parsed: dict) -> dict:
    for room in parsed.get("rooms", []):
        for area in room.get("areas", []):
            w, h = prepare_width_height(area.get("width", ""), area.get("height", ""))
            area["width"] = fraction_to_decimal(w)
            area["height"] = fraction_to_decimal(h)
            area["quantity"] = normalize_quantity(area.get("quantity", 1))
            unit = area.get("measurement_unit")
            if isinstance(unit, str):
                area["measurement_unit"] = normalize_measurement_unit(unit)
    return parsed


AREA_FIELD_ORDER = (
    "reference_text",
    "measurement_unit",
    "width",
    "height",
    "quantity",
    "note",
)


def _order_area(area: dict) -> dict:
    return {
        "reference_text": area.get("reference_text", ""),
        "measurement_unit": area.get("measurement_unit", ""),
        "width": area.get("width", ""),
        "height": area.get("height", ""),
        "quantity": normalize_quantity(area.get("quantity", 1)),
        "note": area.get("note", ""),
    }


def normalize_output(parsed: dict) -> dict:
    """Ensure every area has all fields in consistent order."""
    for room in parsed.get("rooms", []) or []:
        room["areas"] = [_order_area(a) for a in room.get("areas", []) or []]
    return parsed


def propagate_dominant_unit(parsed: dict) -> dict:
    """Use the most common unit when one room got a wrong guess (e.g. ft vs in)."""
    counts: dict[str, int] = {}
    for room in parsed.get("rooms", []) or []:
        for area in room.get("areas", []) or []:
            u = str(area.get("measurement_unit") or "").strip()
            if u:
                counts[u] = counts.get(u, 0) + 1
    if not counts:
        return parsed
    dominant = max(counts, key=counts.get)
    for room in parsed.get("rooms", []) or []:
        for area in room.get("areas", []) or []:
            if not str(area.get("measurement_unit") or "").strip():
                area["measurement_unit"] = dominant
            elif len(counts) > 1 and area.get("measurement_unit") != dominant:
                area["measurement_unit"] = dominant
    return parsed
