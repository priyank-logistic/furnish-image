from api.measurement_service.postprocess.normalize import (
    normalize_measurements,
    normalize_output,
    normalize_reference_texts,
    normalize_remarks,
    propagate_dominant_unit,
)
from api.measurement_service.postprocess.rooms import (
    apply_notebook_columns,
    merge_rooms,
    rows_to_rooms,
)


def postprocess(parsed: dict, *, is_table: bool) -> dict:
    if is_table:
        parsed = rows_to_rooms(parsed)
    else:
        parsed = apply_notebook_columns(parsed)
    parsed = normalize_reference_texts(parsed)
    parsed = normalize_measurements(parsed)
    parsed = normalize_remarks(parsed, is_table=is_table)
    parsed = merge_rooms(parsed)
    if not is_table:
        parsed = propagate_dominant_unit(parsed)
    return normalize_output(parsed)
