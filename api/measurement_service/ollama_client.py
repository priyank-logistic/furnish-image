import json

from pydantic import BaseModel

from api.measurement_service.config import MODEL, client


def ollama_vision_json(
    image_path: str, prompt: str, schema: type[BaseModel], *, seed: int | None = 42
) -> dict:
    options: dict = {"num_ctx": 16384, "temperature": 0}
    if seed is not None:
        options["seed"] = seed
    response = client.chat(
        model=MODEL,
        messages=[{"role": "user", "content": prompt, "images": [image_path]}],
        options=options,
        format=schema.model_json_schema(),
    )
    return json.loads(response["message"]["content"])
