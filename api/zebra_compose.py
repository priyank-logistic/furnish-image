"""Compose two fabric images into a zebra/banded roller design."""

from __future__ import annotations

import os
from typing import BinaryIO

from PIL import Image


def _open_rgb(source: str | BinaryIO) -> Image.Image:
    if isinstance(source, str):
        return Image.open(source).convert("RGB")
    return Image.open(source).convert("RGB")


def compose_zebra_bands(
    image_a: str | BinaryIO,
    image_b: str | BinaryIO,
    out_path: str,
    *,
    width: int = 1024,
    height: int = 1024,
    bands: int = 8,
) -> str:
    """
    Alternate horizontal bands from image_a and image_b into one design image.
    Saves PNG (or whatever extension out_path uses) and returns out_path.
    """
    if bands < 2:
        raise ValueError("bands must be at least 2")

    img_a = _open_rgb(image_a).resize((width, height), Image.LANCZOS)
    img_b = _open_rgb(image_b).resize((width, height), Image.LANCZOS)

    band_height = height // bands
    result = Image.new("RGB", (width, height))

    for i in range(bands):
        y = i * band_height
        source = img_a if i % 2 == 0 else img_b
        y_end = height if i == bands - 1 else min(y + band_height, height)
        crop = source.crop((0, y, width, y_end))
        result.paste(crop, (0, y))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    result.save(out_path, quality=100)
    return out_path
