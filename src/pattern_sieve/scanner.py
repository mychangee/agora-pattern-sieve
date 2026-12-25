from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .model import PromptMeta
from .prompt_meta import parse_prompt

DEFAULT_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif"}


@dataclass
class RawMeta:
    prompt: str | None
    prompt_full: str | None
    prompt_source: str
    seed: str | None
    style: str | None
    timestamp: str | None
    content_sha256: str | None
    file_sha256: str
    width: int
    height: int
    decode_ok: bool


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_images(
    root: Path,
    extensions: set[str] | None = None,
    recursive: bool = True,
) -> list[Path]:
    root = Path(root)
    allowed = {e.lower().lstrip(".") for e in (extensions or DEFAULT_EXTENSIONS)}
    iterator = root.rglob("*") if recursive else root.iterdir()
    found: list[Path] = []
    for path in iterator:
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower().lstrip(".") not in allowed:
            continue
        found.append(path)
    found.sort(key=lambda p: p.relative_to(root).as_posix())
    return found


def load_image(path: Path) -> Image.Image | None:
    try:
        with Image.open(path) as opened:
            opened.load()
            if opened.mode in ("RGBA", "LA") or (opened.mode == "P" and "transparency" in opened.info):
                rgba = opened.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, "white")
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                return canvas
            return opened.convert("RGB")
    except Exception as exc:  # noqa: BLE001 - corrupt files are data, not crashes
        print(f"warning: cannot decode {path}: {exc}", file=sys.stderr)
        return None


def _parse_log(log_path: Path) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    if not log_path.is_file():
        return rows
    try:
        with log_path.open(encoding="utf-8") as handle:
            for line in handle:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 2:
                    continue
                name = parts[0]
                rows[name] = {
                    "prompt": parts[1],
                    "seed": parts[2] if len(parts) > 2 else "",
                    "style": parts[3] if len(parts) > 3 else "",
                    "timestamp": parts[4] if len(parts) > 4 else "",
                }
    except (OSError, UnicodeDecodeError):
        return {}
    return rows


def read_metadata(path: Path, log_cache: dict[Path, dict[str, dict[str, str]]] | None = None) -> RawMeta:
    path = Path(path)
    prompt = seed = style = timestamp = content_sha = None
    width = height = 0
    decode_ok = False
    try:
        with Image.open(path) as image:
            width, height = image.size
            info = image.info or {}
            prompt = info.get("prompt")
            seed = str(info["seed"]) if "seed" in info else None
            style = info.get("style")
            timestamp = info.get("timestamp")
            content_sha = info.get("sha256")
            image.verify()
            decode_ok = True
    except Exception:  # noqa: BLE001 - corrupt files become records with decode_ok=False
        decode_ok = False

    log_path = path.parent / "generations.log"
    cache = log_cache if log_cache is not None else {}
    if log_path not in cache:
        cache[log_path] = _parse_log(log_path)
    row = cache[log_path].get(path.name)

    prompt_full = row["prompt"] if row else None
    if prompt_full is not None:
        prompt_source = "log"
        if seed is None:
            seed = row.get("seed") or None
        if style is None:
            style = row.get("style") or None
        if timestamp is None:
            timestamp = row.get("timestamp") or None
    elif prompt:
        prompt_source = "png"
    else:
        prompt_source = "none"

    return RawMeta(
        prompt=prompt,
        prompt_full=prompt_full,
        prompt_source=prompt_source,
        seed=seed,
        style=style,
        timestamp=timestamp,
        content_sha256=content_sha,
        file_sha256=file_sha256(path),
        width=width,
        height=height,
        decode_ok=decode_ok,
    )


def build_prompt_meta(raw: RawMeta) -> PromptMeta:
    effective_text = raw.prompt_full or raw.prompt
    return PromptMeta(
        prompt_base=raw.prompt,
        prompt_full=raw.prompt_full,
        prompt_source=raw.prompt_source,  # type: ignore[arg-type]
        fields=parse_prompt(effective_text),
        seed=raw.seed,
        style=raw.style,
        timestamp=raw.timestamp,
        content_sha256=raw.content_sha256,
    )
