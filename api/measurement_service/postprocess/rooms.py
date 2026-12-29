def _area_dict(row: dict) -> dict:
    return {
        "reference_text": row.get("reference_text", ""),
        "measurement_unit": row.get("measurement_unit", ""),
        "width": row.get("width", ""),
        "height": row.get("height", ""),
        "quantity": row.get("quantity", 1),
        "note": row.get("note") or "",
    }


def rows_to_rooms(parsed: dict) -> dict:
    merged: dict[str, dict] = {}
    order: list[str] = []
    for row in parsed.get("rows", []) or []:
        display = " ".join(str(row.get("area_name") or "").split())
        if not display and not (
            str(row.get("reference_text") or "").strip()
            or str(row.get("width") or "").strip()
            or str(row.get("height") or "").strip()
            or str(row.get("note") or "").strip()
        ):
            continue
        key = display.casefold() if display else ""
        if key not in merged:
            merged[key] = {"area_name": display, "areas": []}
            order.append(key)
        merged[key]["areas"].append(_area_dict(row))
    return {"rooms": [merged[k] for k in order]}


def merge_rooms(parsed: dict) -> dict:
    merged: dict[str, dict] = {}
    order: list[str] = []
    for room in parsed.get("rooms", []) or []:
        display = " ".join(str(room.get("area_name") or "").split())
        key = display.casefold()
        if key not in merged:
            merged[key] = {"area_name": display, "areas": []}
            order.append(key)
        merged[key]["areas"].extend(room.get("areas") or [])
    parsed["rooms"] = [merged[k] for k in order]
    return parsed


def _header_is_width(label: str) -> bool:
    t = label.lower().strip()
    return "width" in t or t.startswith("w") or t.startswith("w(")


def _header_is_height(label: str) -> bool:
    t = label.lower().strip()
    return "height" in t or t.startswith("h") or t.startswith("h(")


def column_order_from_headers(left: str, right: str) -> str:
    left, right = (left or "").strip(), (right or "").strip()
    if _header_is_height(left) and _header_is_width(right):
        return "height_width"
    if _header_is_width(left) and _header_is_height(right):
        return "width_height"
    return "width_height"


def _unit_from_headers(left: str, right: str) -> str:
    text = f"{left} {right}".lower()
    if "(ft)" in text or "feet" in text:
        return "ft"
    if "(m)" in text or "meter" in text:
        return "m"
    if '"' in text or "inch" in text:
        return "in"
    return ""


def apply_notebook_columns(parsed: dict) -> dict:
    """Map first/second + room headers -> width/height."""
    for room in parsed.get("rooms", []):
        left_h = str(room.pop("left_header", "") or "")
        right_h = str(room.pop("right_header", "") or "")
        col_order = column_order_from_headers(left_h, right_h)
        header_unit = _unit_from_headers(left_h, right_h)
        room.pop("column_order", None)
        for area in room.get("areas", []):
            if header_unit and not str(area.get("measurement_unit") or "").strip():
                area["measurement_unit"] = header_unit
            first = str(area.pop("first", "") or "").strip()
            second = str(area.pop("second", "") or "").strip()
            if not first and not second:
                continue
            if col_order == "height_width":
                area["width"] = second
                area["height"] = first
            else:
                area["width"] = first
                area["height"] = second
    return parsed
