from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, PngImagePlugin


def save_png(image: Image.Image, path: Path, meta: dict[str, Any] | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pnginfo = None
    if meta:
        pnginfo = PngImagePlugin.PngInfo()
        for key, value in meta.items():
            pnginfo.add_text(key, str(value))
    image.save(path, "PNG", pnginfo=pnginfo)
    return path


def solid(size: tuple[int, int] = (128, 128), color: tuple[int, int, int] = (185, 175, 150)) -> Image.Image:
    return Image.new("RGB", size, color)


def checkerboard(
    size: tuple[int, int] = (128, 128),
    cell: int = 8,
    a: tuple[int, int, int] = (25, 25, 25),
    b: tuple[int, int, int] = (230, 230, 230),
) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    mask = ((xx // cell + yy // cell) % 2) == 0
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[mask] = a
    arr[~mask] = b
    return Image.fromarray(arr, "RGB")


def blurred(image: Image.Image, radius: float = 4.0) -> Image.Image:
    return image.filter(ImageFilter.GaussianBlur(radius))


def framed(
    inner: Image.Image,
    margin: int = 16,
    frame_color: tuple[int, int, int] = (70, 40, 30),
    outer_color: tuple[int, int, int] = (235, 225, 205),
) -> Image.Image:
    side = max(inner.size) + margin * 2
    canvas = Image.new("RGB", (side, side), outer_color)
    canvas.paste(inner, (margin, margin))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([margin - 4, margin - 4, side - margin + 3, side - margin + 3], outline=frame_color, width=8)
    return canvas


def gradient(size: tuple[int, int] = (128, 128), horizontal: bool = True) -> Image.Image:
    width, height = size
    if horizontal:
        ramp = np.linspace(0, 255, width, dtype=np.uint8)[None, :]
        arr = np.repeat(ramp, height, axis=0)
    else:
        ramp = np.linspace(0, 255, height, dtype=np.uint8)[:, None]
        arr = np.repeat(ramp, width, axis=1)
    rgb = np.stack([arr, arr, arr], axis=-1)
    return Image.fromarray(rgb, "RGB")


def seamless_stripes(size: tuple[int, int] = (128, 128), period: int = 16) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    mask = ((xx + yy) % period) < (period // 2)
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[mask] = (30, 80, 160)
    arr[~mask] = (235, 225, 200)
    return Image.fromarray(arr, "RGB")


def broken_seam(size: tuple[int, int] = (128, 128)) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[..., 0] = (xx * 255 // max(width - 1, 1)).astype(np.uint8)
    arr[..., 1] = (yy * 255 // max(height - 1, 1)).astype(np.uint8)
    arr[..., 2] = 128
    return Image.fromarray(arr, "RGB")


def sparse_motif(size: tuple[int, int] = (128, 128)) -> Image.Image:
    image = solid(size, (240, 235, 225))
    draw = ImageDraw.Draw(image)
    w, h = size
    draw.ellipse([w * 0.35, h * 0.35, w * 0.65, h * 0.65], fill=(180, 70, 50))
    return image


def dense_texture(size: tuple[int, int] = (128, 128)) -> Image.Image:
    rng = np.random.default_rng(7)
    arr = rng.integers(0, 256, size=(size[1], size[0], 3), dtype=np.uint8)
    return Image.fromarray(arr, "RGB")


def patterned_with_two_colors(size: tuple[int, int] = (128, 128)) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    mask = (xx // 16 + yy // 16) % 2 == 0
    arr[mask] = (120, 170, 210)
    arr[~mask] = (225, 210, 185)
    return Image.fromarray(arr, "RGB")


def metadata(
    prompt: str = "flat print, no shadow, no gradients, sparse composition, dusty blue base",
    seed: str = "12345",
    style: str = "sd-portrait",
    content_sha256: str = "abcdef1234567890",
    timestamp: str = "2026-01-01T00:00:00Z",
) -> dict[str, str]:
    return {
        "prompt": prompt,
        "seed": seed,
        "style": style,
        "sha256": content_sha256,
        "timestamp": timestamp,
    }


def write_log(directory: Path, rows: list[tuple[str, str, str, str, str]]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "generations.log"
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write("\t".join(row) + "\n")
    return path


def corners_motif(size: tuple[int, int] = (128, 128)) -> Image.Image:
    image = solid(size, (245, 240, 230))
    draw = ImageDraw.Draw(image)
    w, h = size
    r = max(4, w // 10)
    for cx, cy in ((r + 2, r + 2), (w - r - 2, r + 2), (r + 2, h - r - 2), (w - r - 2, h - r - 2)):
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(70, 90, 140))
    return image


def saturated_image(size: tuple[int, int] = (128, 128)) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    arr = np.zeros((height, width, 3), dtype=np.uint8)
    arr[..., 0] = 230
    arr[..., 1] = (40 + (xx * 180 // max(width - 1, 1))).astype(np.uint8)
    arr[..., 2] = (220 - (yy * 180 // max(height - 1, 1))).astype(np.uint8)
    return Image.fromarray(arr, "RGB")
