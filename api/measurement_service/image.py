import tempfile
from typing import Optional

from PIL import Image, ImageOps


def preprocess_image(image_path: str, max_dim: Optional[int] = None) -> tuple[str, bool]:
    """Normalize orientation and optionally downscale for the vision model.

    Phone camera JPEGs often store pixels sideways with EXIF Orientation.
    We bake that into the pixel buffer before any resize/save so Ollama always
    sees an upright page. Large camera shots target 1600px on the long edge
    (not 1200) so handwritten fractions stay readable.
    """
    try:
        with Image.open(image_path) as opened:
            orientation = opened.getexif().get(274, 1) or 1
            img = ImageOps.exif_transpose(opened).copy()

        w, h = img.size
        if max_dim is None:
            longest = max(w, h)
            # Phone photos are often 3000–4000px; keep more detail than 1200.
            max_dim = 1600 if longest >= 1600 else 1200

        changed = orientation not in (1,)
        if max(w, h) > max_dim * 1.1:
            scale = max_dim / float(max(w, h))
            img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
            changed = True

        if changed:
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            path = tmp.name
            tmp.close()
            img.save(path)
            return path, True
    except Exception as e:
        print(f"Warning: Image preprocessing failed ({e}). Using original image.")
    return image_path, False
