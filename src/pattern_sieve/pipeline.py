from __future__ import annotations

from pathlib import Path
from typing import Any

from .dimensions import discover_dimensions
from .model import ImageRecord, aggregate_verdict
from .scanner import build_prompt_meta, load_image, read_metadata, scan_images


def run_pipeline(root: Path, config: dict[str, dict[str, Any]]) -> list[ImageRecord]:
    root = Path(root)
    paths = scan_images(root)
    dims = discover_dimensions()
    enabled = {
        name: dim
        for name, dim in dims.items()
        if config.get(name, {}).get("enabled", True)
    }
    records: list[ImageRecord] = []
    log_cache: dict[Path, dict[str, dict[str, str]]] = {}
    for path in paths:
        raw = read_metadata(path, log_cache)
        meta = build_prompt_meta(raw)
        record = ImageRecord(
            path=path,
            rel_path=path.relative_to(root),
            sha256=raw.file_sha256,
            width=raw.width,
            height=raw.height,
            meta=meta,
            decode_ok=raw.decode_ok,
        )
        image = load_image(path) if raw.decode_ok else None
        for name in sorted(enabled):
            record.results.append(enabled[name].measure(path, image, meta, config[name]))
        records.append(record)

    for name in sorted(enabled):
        dim = enabled[name]
        finish = getattr(dim, "finish_batch", None)
        if finish is None:
            continue
        extra_flags = finish(records, config[name]) or {}
        for record in records:
            flags = extra_flags.get(record.path)
            if not flags:
                continue
            target = next((r for r in record.results if r.dimension == name), None)
            if target is None:
                target = next(r for r in record.results if r.dimension == "duplicates")
            target.flags.extend(flags)

    for record in records:
        record.verdict = aggregate_verdict(record.results)
    return records
