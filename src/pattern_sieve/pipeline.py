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
    cache: Any = None,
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
            if cache is not None:
                try:
                    cache.store(name, config[name], record.path, record.path.stat(), record.sha256, result)
                except OSError:
                    pass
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
        try:
            path_stat = record.path.stat()
        except OSError:
            path_stat = None
        single_pending: list[tuple[str, Any]] = []
        for name in sorted(single_dims):
            cached = cache.load(name, config[name], record.path, path_stat, record.sha256) if (cache is not None and path_stat is not None) else None
            if cached is not None:
                record.results.append(cached)
            else:
                single_pending.append((name, single_dims[name]))
        batch_pending: dict[str, Any] = {}
        for name in sorted(batch_dims):
            cached = cache.load(name, config[name], record.path, path_stat, record.sha256) if (cache is not None and path_stat is not None) else None
            if cached is not None:
                batch_results[name][record.path] = cached
            else:
                batch_pending[name] = batch_dims[name]
        image = load_image(record.path) if record.decode_ok and (single_pending or batch_pending) else None
        for name, dim in single_pending:
            result = dim.measure(record.path, image, record.meta, config[name])
            record.results.append(result)
            if cache is not None and path_stat is not None:
                try:
                    cache.store(name, config[name], record.path, path_stat, record.sha256, result)
                except OSError:
                    pass
        for name in sorted(batch_pending):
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
