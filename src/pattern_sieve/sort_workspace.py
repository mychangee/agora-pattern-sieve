from __future__ import annotations

import csv
import io
import os
import uuid
from pathlib import Path
from typing import Any

from .errors import ServiceError
from .labels import LABEL_COLUMNS
from .scanner import DEFAULT_EXTENSIONS, file_sha256
from .triage import TriageStore, is_annotation_root


def sort_workspace_payload(store: TriageStore) -> dict[str, Any]:
    return {"ok": True, "configured": True, "root": str(store.root.resolve()), "frozen": bool(store.frozen)}


def ensure_sort_workspace(root: Path | str, *, forbidden_roots: list[Path] | None = None) -> TriageStore:
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise ServiceError(f"分拣工作区不存在或不是目录：{root}", code="invalid_path", http_status=404)
    if is_annotation_root(root):
        raise ServiceError("annotation 是冻结标注目录，不能作为分拣工作区；请选择普通目录或 triage 工作区", code="sort_workspace_annotation", http_status=409)
    if forbidden_roots:
        for forbidden in forbidden_roots:
            forbidden = Path(forbidden).resolve()
            if root == forbidden or forbidden in root.parents:
                raise ServiceError(f"不能把标注目录设为分拣工作区：{root}", code="sort_workspace_annotation", http_status=409)
    labels = root / "labels.tsv"
    if labels.is_file():
        return TriageStore(root)
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        try:
            if path.is_symlink() or not path.is_file():
                continue
        except OSError:
            continue
        rel = path.relative_to(root)
        if any(part in (".git", "__pycache__", ".triage-cache", "meta") for part in rel.parts):
            continue
        if rel.parts and rel.parts[0] in ("keep", "review", "reject"):
            continue
        if "Zone.Identifier" in path.name:
            continue
        if path.suffix.lower().lstrip(".") not in DEFAULT_EXTENSIONS:
            continue
        files.append(path)
    seen_names: set[str] = set()
    rows: list[dict[str, str]] = []
    for path in files:
        rel = path.relative_to(root)
        sha = file_sha256(path)
        name = path.name
        if name in seen_names:
            name = f"{path.stem}-{sha[:8]}{path.suffix}"
            counter = 1
            while name in seen_names:
                name = f"{path.stem}-{sha[:8]}-{counter}{path.suffix}"
                counter += 1
        seen_names.add(name)
        row = {column: "" for column in LABEL_COLUMNS}
        row.update(
            {
                "filename": name,
                "label": "",
                "note": "",
                "source": "sort-workspace",
                "location": rel.as_posix(),
                "split": f"work-{root.name}",
                "sieve_verdict": "",
                "sha256": sha,
            }
        )
        rows.append(row)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(LABEL_COLUMNS), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    temp = root / f".labels.tsv.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        temp.write_text(buffer.getvalue(), encoding="utf-8")
        os.replace(temp, labels)
    finally:
        temp.unlink(missing_ok=True)
    return TriageStore(root)
