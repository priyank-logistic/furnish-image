import os
from functools import lru_cache

from api.db import PROMPTS_DIR

_MEASUREMENT_PROMPTS = os.path.join(PROMPTS_DIR, "measurement")


@lru_cache(maxsize=2)
def load_prompt(name: str) -> str:
    path = os.path.join(_MEASUREMENT_PROMPTS, f"{name}.txt")
    with open(path, encoding="utf-8") as f:
        return f.read()


def notebook_prompt() -> str:
    return load_prompt("notebook")


def tablesheet_prompt() -> str:
    return load_prompt("tablesheet")
