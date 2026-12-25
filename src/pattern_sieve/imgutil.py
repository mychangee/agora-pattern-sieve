from __future__ import annotations

import numpy as np
from PIL import Image


def fit_short_side(image: Image.Image, short: int = 512) -> Image.Image:
    width, height = image.size
    if min(width, height) == short:
        return image
    scale = short / max(1, min(width, height))
    return image.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.LANCZOS)


def ensure_rgb(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, "white")
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    return image.convert("RGB")


def luma_array(image: Image.Image, short: int = 512) -> np.ndarray:
    rgb = ensure_rgb(image)
    gray = rgb.convert("L")
    fitted = fit_short_side(gray, short)
    return np.asarray(fitted, dtype=np.float32)


def rgb_array(image: Image.Image, short: int = 512) -> np.ndarray:
    return np.asarray(fit_short_side(ensure_rgb(image), short), dtype=np.uint8)
