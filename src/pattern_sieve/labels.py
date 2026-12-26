from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

LABEL_COLUMNS = [
    "filename",
    "label",
    "note",
    "source",
    "location",
    "split",
    "sieve_verdict",
    "sha256",
]
VALID_LABELS = {"", "good", "bad", "review"}


class LabelError(RuntimeError):
    def __init__(self, message: str, *, code: str = "invalid_label"):
        super().__init__(message)
        self.code = code


def normalize_label(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in ("reviwe", "review"):
        return "review"
    if raw in ("good", "bad"):
        return raw
    if raw == "":
        return ""
    raise LabelError(f"未知标签：{value!r}", code="invalid_label")


def decode_text(raw: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise LabelError("标签文件编码无法识别（支持 UTF-8 / UTF-8 BOM / GB18030）", code="invalid_encoding")


def revision_of(path: Path) -> str:
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class LabelTable:
    columns: list[str]
    rows: list[dict[str, str]]
    revision: str
    encoding: str


def read_labels(path: Path | str) -> LabelTable:
    path = Path(path)
    raw = path.read_bytes()
    text, encoding = decode_text(raw)
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    columns = list(reader.fieldnames or LABEL_COLUMNS)
    rows: list[dict[str, str]] = []
    for source_row in reader:
        row = {column: (source_row.get(column) or "").strip() for column in columns}
        if not row.get("filename") or "Zone.Identifier" in row["filename"]:
            continue
        if "label" in row:
            row["label"] = normalize_label(row.get("label"))
        for standard in LABEL_COLUMNS:
            row.setdefault(standard, "")
        rows.append(row)
    return LabelTable(columns=columns, rows=rows, revision=hashlib.sha256(raw).hexdigest(), encoding=encoding)
