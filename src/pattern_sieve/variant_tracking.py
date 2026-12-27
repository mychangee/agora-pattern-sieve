from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def variant_map_path(meta_dir: Path) -> Path:
    return Path(meta_dir) / "variant-map.jsonl"


def load_variant_map(path: Path | str | None) -> list[dict[str, Any]]:
    if not path:
        return []
    path = Path(path)
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            if isinstance(item, dict) and item.get("variant_id"):
                entries.append(item)
    except (OSError, json.JSONDecodeError):
        return []
    return entries


def resolve_variant(entries: list[dict[str, Any]], *, sha256: str = "", filename: str = "") -> str | None:
    if sha256:
        for entry in entries:
            if entry.get("sha256") == sha256 and entry.get("variant_id"):
                return str(entry["variant_id"])
    if filename:
        for entry in entries:
            if entry.get("filename") == filename and entry.get("variant_id"):
                return str(entry["variant_id"])
    return None


def write_entries_atomic(path: Path, entries: list[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in entries]
    text = "\n".join(lines) + ("\n" if lines else "")
    temp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def merge_variant_map(path: Path, new_entries: list[dict[str, Any]]) -> Path:
    path = Path(path)
    merged: list[dict[str, Any]] = []
    index: dict[tuple[str, str], int] = {}
    for entry in load_variant_map(path):
        key = (str(entry.get("variant_id", "")), str(entry.get("sha256") or entry.get("filename") or ""))
        index[key] = len(merged)
        merged.append(entry)
    for entry in new_entries:
        if not entry.get("variant_id"):
            continue
        key = (str(entry.get("variant_id", "")), str(entry.get("sha256") or entry.get("filename") or ""))
        if key in index:
            merged[index[key]] = {**merged[index[key]], **entry}
        else:
            index[key] = len(merged)
            merged.append(entry)
    write_entries_atomic(path, merged)
    return path


def auto_variant_map_for_labels(labels_path: Path | str | None) -> Path | None:
    if not labels_path:
        return None
    labels = Path(labels_path)
    primary = labels.parent / "meta" / "variant-map.jsonl"
    if primary.is_file():
        return primary
    fallback = labels.parent / "variant-map.jsonl"
    if fallback.is_file():
        return fallback
    return None


def template_by_variant_id(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for entry in entries:
        variant_id = str(entry.get("variant_id", "") or "")
        if variant_id and variant_id not in result:
            result[variant_id] = entry
    return result
