from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from .scanner import file_sha256

BUCKET_NAMES = ("reject", "review")


def unique_path(path: Path, occupied: set[Path]) -> Path:
    candidate = path
    index = 1
    while candidate.exists() or candidate in occupied:
        candidate = path.with_name(f"{path.stem}-{index}{path.suffix}")
        index += 1
    return candidate


def unique_batch_dir(dest: Path, timestamp: str) -> Path:
    base = Path(dest) / f"待筛选_{timestamp}"
    candidate = base
    index = 2
    while candidate.exists():
        candidate = Path(dest) / f"待筛选_{timestamp}_{index}"
        index += 1
    return candidate


def select_buckets(verdict_filter: str) -> set[str]:
    if verdict_filter == "both":
        return set(BUCKET_NAMES)
    if verdict_filter in BUCKET_NAMES:
        return {verdict_filter}
    raise ValueError(f"未知 verdict: {verdict_filter}")


def plan_moves(
    report: dict[str, Any],
    dest: Path,
    verdict_filter: str = "both",
    timestamp: str = "batch",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    buckets = select_buckets(verdict_filter)
    batch_dir = unique_batch_dir(dest, timestamp)
    moves: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    occupied: set[Path] = set()
    for image in report.get("images", []):
        verdict = image.get("verdict")
        if verdict not in buckets:
            continue
        source = Path(image["path"])
        if not source.exists():
            skipped.append({"source": str(source), "reason": "missing"})
            continue
        expected = image.get("sha256", "")
        actual = file_sha256(source)
        if expected and actual != expected:
            skipped.append(
                {
                    "source": str(source),
                    "reason": "drift",
                    "expected_sha256": expected,
                    "actual_sha256": actual,
                }
            )
            continue
        target_dir = batch_dir / verdict
        target = unique_path(target_dir / source.name, occupied)
        occupied.add(target)
        flags = image.get("flags", [])
        dims = sorted({f.get("dimension", "") for f in flags})
        codes = sorted({f.get("code", "") for f in flags})
        reasons = sorted({f.get("reason", "") for f in flags if f.get("reason")})
        moves.append(
            {
                "source": source,
                "target": target,
                "verdict": verdict,
                "dimensions": dims,
                "codes": codes,
                "reasons": reasons,
                "sha256": actual,
            }
        )
    return moves, skipped


def write_mapping(batch_dir: Path, moves: list[dict[str, Any]]) -> Path:
    path = batch_dir / "mapping.tsv"
    lines = ["source\ttarget\tverdict\tdimensions\tcodes\treasons\tsha256"]
    for move in moves:
        row = [
            str(move["source"]),
            str(move["target"]),
            move["verdict"],
            ",".join(move["dimensions"]),
            ",".join(move["codes"]),
            " | ".join(move["reasons"]),
            str(move.get("sha256", "")),
        ]
        cleaned = [cell.replace("\t", " ").replace("\n", " ").replace("\r", " ") for cell in row]
        lines.append("\t".join(cleaned))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def execute_moves(moves: list[dict[str, Any]], batch_dir: Path) -> Path | None:
    if not moves:
        return None
    batch_dir.mkdir(parents=True, exist_ok=True)
    for move in moves:
        target: Path = move["target"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(move["source"]), str(target))
    return write_mapping(batch_dir, moves)
