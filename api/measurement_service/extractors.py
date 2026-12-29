import json
import os
import time

from api.measurement_service.config import DocType
from api.measurement_service.image import preprocess_image
from api.measurement_service.ollama_client import ollama_vision_json
from api.measurement_service.postprocess import postprocess
from api.measurement_service.prompts import notebook_prompt, tablesheet_prompt
from api.measurement_service.schemas.notebook import NotebookSheet
from api.measurement_service.schemas.table import TableRows


def _area_count(rooms: list) -> int:
    return sum(len(r.get("areas") or []) for r in rooms or [])


def extract_table_sheet(image_path: str) -> list:
    parsed = ollama_vision_json(image_path, tablesheet_prompt(), TableRows)
    result = postprocess(parsed, is_table=True)
    rooms = result.get("rooms") or []
    print(f"Extracted {len(rooms)} rooms, {_area_count(rooms)} areas")
    return rooms


def extract_notebook(image_path: str) -> list:
    parsed = ollama_vision_json(image_path, notebook_prompt(), NotebookSheet)
    result = postprocess(parsed, is_table=False)
    rooms = result.get("rooms") or []
    print(f"Extracted {len(rooms)} rooms, {_area_count(rooms)} areas")
    return rooms


def analyze_document(image_path: str, doc_type: DocType) -> list | None:
    start = time.time()
    processed, is_temp = preprocess_image(image_path)
    try:
        if doc_type == "NOTEBOOK":
            result = extract_notebook(processed)
        else:
            result = extract_table_sheet(processed)
    except json.JSONDecodeError as e:
        print(f"Model did not return valid JSON: {e}")
        return None
    finally:
        if is_temp and os.path.exists(processed):
            os.remove(processed)

    print(f"Done in {time.time() - start:.2f}s")
    return result
