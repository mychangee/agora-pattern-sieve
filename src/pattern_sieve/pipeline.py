from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from .dimensions import discover_dimensions
from .model import DimensionResult, ImageRecord, aggregate_verdict
from .scanner import build_prompt_meta, load_image, read_metadata, scan_images


class PipelineCancelled(RuntimeError):
    pass


def run_pipeline(
    root: Path,
    config: dict[str, dict[str, Any]],
    progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> list[ImageRecord]:
    root = Path(root)
    if should_cancel and should_cancel():
        raise PipelineCancelled("扫描已取消")
    paths = scan_images(root)
    dims = discover_dimensions()
    enabled = {
        name: dim
        for name, dim in dims.items()
        if config.get(name, {}).get("enabled", True)
    }
    records: list[ImageRecord] = []
    log_cache: dict[Path, dict[str, dict[str, str]]] = {}
    single_dims = {name: dim for name, dim in enabled.items() if not hasattr(dim, "measure_batch")}
    batch_dims = {name: dim for name, dim in enabled.items() if hasattr(dim, "measure_batch")}
    batch_results: dict[str, dict[Path, DimensionResult]] = {name: {} for name in batch_dims}
    buffers: dict[str, list[tuple[ImageRecord, Any]]] = {name: [] for name in batch_dims}

    def flush(name: str) -> None:
        buffer = buffers[name]
        if not buffer:
            return
        items = [(record.path, image, record.meta) for record, image in buffer]
        produced = batch_dims[name].measure_batch(items, config[name]) or {}
        for record, _image in buffer:
            result = produced.get(record.path)
            if result is None:
                result = DimensionResult(dimension=name)
            batch_results[name][record.path] = result
        buffer.clear()

    total = len(paths)
    if progress:
        progress(0, total, "")
    for index, path in enumerate(paths):
        if should_cancel and should_cancel():
            raise PipelineCancelled("扫描已取消")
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
        records.append(record)
        image = load_image(record.path) if record.decode_ok else None
        for name in sorted(single_dims):
            record.results.append(single_dims[name].measure(record.path, image, record.meta, config[name]))
        for name in sorted(batch_dims):
            buffers[name].append((record, image))
            size = int(config[name].get("batch_size", 4))
            if len(buffers[name]) >= max(1, size):
                flush(name)
        image = None
        if progress:
            progress(index + 1, total, path.relative_to(root).as_posix())

    for name in sorted(batch_dims):
        flush(name)
    for record in records:
        for name in sorted(batch_dims):
            record.results.append(batch_results[name][record.path])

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
                target = DimensionResult(dimension=name)
                record.results.append(target)
            target.flags.extend(flags)

    for record in records:
        record.verdict = aggregate_verdict(record.results)
    return records
