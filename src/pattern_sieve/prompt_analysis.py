from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from . import __version__
from .labels import LabelError, LabelTable, normalize_label, read_labels
from .model import PromptFields
from .pipeline import PipelineCancelled
from .prompt_meta import normalize_prompt, parse_prompt, split_segments
from .variant_tracking import auto_variant_map_for_labels, load_variant_map, resolve_variant

SCHEMA_VERSION = 1
PARSER_VERSION = "prompt_meta.v1"
Z95 = 1.96
DEFAULT_MIN_SUPPORT = 5
SOURCE_INCONSISTENT_DIFF = 0.2
NEGATIVE_RE = re.compile(r"^(no|without|not)\b")
DENSE_TOKENS = ("tiny", "micro", "dots", "plaid", "checkerboard")
FIELD_ORDER = ("motif", "colors", "base", "layout", "style", "raw_extra")


class PromptAnalysisError(RuntimeError):
    def __init__(self, message: str, *, code: str = "prompt_analysis_error", status: int = 2):
        super().__init__(message)
        self.code = code
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------- statistics
def wilson_ci(good: int, n: int, z: float = Z95) -> tuple[float | None, float | None]:
    if n <= 0:
        return None, None
    p = good / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def newcombe_diff_ci(
    good_before: int, n_before: int, good_after: int, n_after: int, z: float = Z95
) -> tuple[float | None, float | None, float | None]:
    if n_before <= 0 or n_after <= 0:
        return None, None, None
    l1, u1 = wilson_ci(good_before, n_before, z)
    l2, u2 = wilson_ci(good_after, n_after, z)
    assert l1 is not None and u1 is not None and l2 is not None and u2 is not None
    p1 = good_before / n_before
    p2 = good_after / n_after
    diff = p2 - p1
    low = diff - math.sqrt((p2 - l2) ** 2 + (u1 - p1) ** 2)
    high = diff + math.sqrt((u2 - p2) ** 2 + (p1 - l1) ** 2)
    return max(-1.0, low), min(1.0, high), diff


def _quantile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        raise ValueError("empty values")
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * q
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return sorted_values[lower]
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def _stats(values: Iterable[float]) -> dict[str, Any]:
    numbers = sorted(float(value) for value in values if value is not None and math.isfinite(float(value)))
    if not numbers:
        return {"count": 0, "median": None, "q1": None, "q3": None, "iqr": None, "mean": None}
    q1 = _quantile(numbers, 0.25)
    q3 = _quantile(numbers, 0.75)
    return {
        "count": len(numbers),
        "median": statistics.median(numbers),
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
        "mean": statistics.fmean(numbers),
    }


# ------------------------------------------------------------------- loading
def load_labels_for_analysis(path: Path | str) -> tuple[LabelTable, bool]:
    path = Path(path)
    if not path.is_file():
        raise PromptAnalysisError(f"找不到标签文件：{path}", code="missing_labels")
    manifest_verified = False
    manifest_path = path.parent / "manifest.json"
    if manifest_path.is_file():
        from .triage import TriageError, verify_validation_version

        try:
            verify_validation_version(path.parent)
            manifest_verified = True
        except (TriageError, OSError, ValueError) as exc:
            raise PromptAnalysisError(f"验证集 manifest 校验失败：{exc}", code="invalid_manifest") from exc
    try:
        table = read_labels(path)
    except LabelError as exc:
        raise PromptAnalysisError(str(exc), code=exc.code) from exc
    except OSError as exc:
        raise PromptAnalysisError(f"无法读取标签文件：{exc}", code="read_error") from exc
    return table, manifest_verified


def _flag_codes(flags: list[dict[str, Any]]) -> list[str]:
    codes = {str(flag.get("code")) for flag in flags if isinstance(flag, dict) and flag.get("code")}
    return sorted(codes)


def load_report_images(
    paths: Iterable[Path | str], *, require_nonempty: bool = False
) -> dict[str, Any]:
    paths = [Path(path) for path in paths]
    if not paths:
        raise PromptAnalysisError("至少需要一个 report.json", code="missing_report")
    warnings: list[str] = []
    images: list[dict[str, Any]] = []
    sources: list[str] = []
    for path in paths:
        if not path.is_file():
            raise PromptAnalysisError(f"找不到报告：{path}", code="missing_report")
        sources.append(str(path))
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PromptAnalysisError(f"无法读取报告 {path}：{exc}", code="invalid_report") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("images"), list):
            raise PromptAnalysisError(f"报告缺少 images 列表：{path}", code="invalid_report")
        if not payload["images"] and require_nonempty:
            raise PromptAnalysisError(f"报告 images 为空：{path}", code="empty_report")
        if not payload["images"]:
            warnings.append(f"报告 images 为空：{path}")
        for raw in payload["images"]:
            if not isinstance(raw, dict):
                continue
            path_text = str(raw.get("path", "") or "")
            rel_text = str(raw.get("rel_path", "") or "")
            filename = Path(path_text.replace("\\", "/")).name or Path(rel_text.replace("\\", "/")).name
            if not filename:
                warnings.append(f"{path}: 图片缺少 path/rel_path")
                continue
            meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
            flags: list[dict[str, Any]] = []
            raw_flags = raw.get("flags")
            if isinstance(raw_flags, list):
                flags = [flag for flag in raw_flags if isinstance(flag, dict)]
            measures: dict[str, float] = {}
            dimensions: set[str] = set()
            for result in raw.get("results", []) or []:
                if not isinstance(result, dict):
                    continue
                dimension = str(result.get("dimension", "") or "")
                if dimension:
                    dimensions.add(dimension)
                for key, value in (result.get("measures") or {}).items():
                    try:
                        measures[str(key)] = float(value)
                    except (TypeError, ValueError):
                        continue
                if not isinstance(raw_flags, list):
                    for flag in result.get("flags", []) or []:
                        if isinstance(flag, dict):
                            if "dimension" not in flag and dimension:
                                flag = {**flag, "dimension": dimension}
                            flags.append(flag)
            images.append(
                {
                    "filename": filename,
                    "path": path_text,
                    "rel_path": rel_text,
                    "sha256": str(raw.get("sha256", "") or ""),
                    "verdict": str(raw.get("verdict", "") or ""),
                    "meta": meta,
                    "flags": flags,
                    "flag_codes": _flag_codes(flags),
                    "measures": measures,
                    "dimensions": sorted(dimensions),
                    "source_report": str(path),
                }
            )
    deduped: list[dict[str, Any]] = []
    seen_sha: set[str] = set()
    duplicate_sha = 0
    for image in images:
        sha = image["sha256"]
        if sha and sha in seen_sha:
            duplicate_sha += 1
            continue
        if sha:
            seen_sha.add(sha)
        deduped.append(image)
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for image in deduped:
        by_name[image["filename"]].append(image)
    ambiguous: set[str] = set()
    for filename, items in sorted(by_name.items()):
        shas = {item["sha256"] for item in items if item["sha256"]}
        if len(items) > 1 and (len(shas) > 1 or not shas):
            ambiguous.add(filename)
            warnings.append(f"报告中同名图片歧义：{filename}（{len(items)} 条）")
    return {
        "images": deduped,
        "ambiguous_filenames": sorted(ambiguous),
        "duplicate_sha": duplicate_sha,
        "warnings": warnings,
        "sources": sources,
    }


def _normalized(value: Any) -> str:
    if value is None:
        return ""
    return normalize_prompt(str(value))


def _fields_from_meta(meta: dict[str, Any]) -> PromptFields:
    raw = meta.get("fields") if isinstance(meta.get("fields"), dict) else {}
    fields = PromptFields()
    for key in ("motif", "colors", "layout", "style", "raw_extra"):
        values = raw.get(key) or []
        if isinstance(values, str):
            values = [values]
        setattr(fields, key, [value for value in (_normalized(item) for item in values) if value])
    base = raw.get("base")
    if base:
        fields.base = _normalized(base) or None
    return fields


def _fields_from_meta_available(fields: PromptFields) -> bool:
    return bool(
        fields.motif or fields.colors or fields.base or fields.layout or fields.style or fields.raw_extra
    )


def _fields_segments(fields: PromptFields) -> list[str]:
    segments: list[str] = []
    for key in ("motif", "colors", "layout", "style", "raw_extra"):
        segments.extend(getattr(fields, key))
    if fields.base:
        segments.append(f"{fields.base} base")
    return [segment for segment in segments if segment]


def extract_prompt(image: dict[str, Any]) -> dict[str, Any]:
    meta = image.get("meta") if isinstance(image.get("meta"), dict) else {}
    text = meta.get("prompt_full") or meta.get("prompt_base") or ""
    if str(text).strip():
        fields = parse_prompt(str(text))
        segments = split_segments(str(text))
        normalized_text = normalize_prompt(str(text))
        return {
            "available": True,
            "text": normalized_text,
            "fields": fields,
            "segments": segments,
        }
    fields = _fields_from_meta(meta)
    if _fields_from_meta_available(fields):
        segments = _fields_segments(fields)
        return {
            "available": True,
            "text": ", ".join(segments),
            "fields": fields,
            "segments": segments,
        }
    return {"available": False, "text": "", "fields": PromptFields(), "segments": []}


def fields_to_dict(fields: PromptFields) -> dict[str, Any]:
    return {
        "motif": list(fields.motif),
        "colors": list(fields.colors),
        "base": fields.base,
        "layout": list(fields.layout),
        "style": list(fields.style),
        "raw_extra": list(fields.raw_extra),
    }


def _field_entries(fields: PromptFields) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for category in FIELD_ORDER:
        if category == "base":
            if fields.base:
                entries.append(("base", fields.base))
            continue
        for value in sorted(set(getattr(fields, category))):
            if value:
                entries.append((category, value))
    return entries


def _template_signature(fields: PromptFields) -> str | None:
    style = sorted(set(fields.style))
    layout = sorted(set(fields.layout))
    if not style and not layout:
        return None
    return f"style=[{','.join(style)}];layout=[{','.join(layout)}]"


def _group_memberships(extracted: dict[str, Any]) -> dict[str, set[str]]:
    fields: PromptFields = extracted["fields"]
    field_keys = {f"{category}:{value}" for category, value in _field_entries(fields)}
    phrase_keys = {segment for segment in extracted["segments"] if segment}
    template = _template_signature(fields)
    return {
        "fields": field_keys,
        "phrases": phrase_keys,
        "templates": {template} if template else set(),
    }


def join_report_labels(
    label_rows: list[dict[str, str]],
    report_data: dict[str, Any],
    *,
    splits: list[str] | None = None,
) -> dict[str, Any]:
    selected_rows = [
        row for row in label_rows if not splits or row.get("split", "") in set(splits)
    ]
    excluded_by_split = len(label_rows) - len(selected_rows)
    rows_by_sha: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    rows_by_name: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for index, row in enumerate(selected_rows):
        if row.get("sha256"):
            rows_by_sha[row["sha256"]].append((index, row))
        rows_by_name[row.get("filename", "")].append((index, row))
    matched_indices: set[int] = set()
    mismatch_indices: set[int] = set()
    joined: list[dict[str, Any]] = []
    unlabeled: list[dict[str, Any]] = []
    sha_mismatch: list[dict[str, Any]] = []
    ambiguous: list[str] = []
    ambiguous_names = set(report_data.get("ambiguous_filenames", []))
    for image in report_data["images"]:
        filename = image["filename"]
        if filename in ambiguous_names:
            ambiguous.append(filename)
            continue
        matched: tuple[int, dict[str, str]] | None = None
        method = ""
        if image.get("sha256"):
            candidates = rows_by_sha.get(image["sha256"], [])
            if len(candidates) == 1:
                matched = candidates[0]
                method = "sha256"
            elif len(candidates) > 1:
                ambiguous.append(f"label_sha:{image['sha256']}")
                continue
        if matched is None:
            candidates = rows_by_name.get(filename, [])
            if len(candidates) == 1:
                index, row = candidates[0]
                if row.get("sha256") and image.get("sha256") and row["sha256"] != image["sha256"]:
                    sha_mismatch.append(
                        {
                            "filename": filename,
                            "label_sha256": row["sha256"],
                            "report_sha256": image["sha256"],
                        }
                    )
                    mismatch_indices.add(index)
                    continue
                matched = (index, row)
                method = "filename"
            elif len(candidates) > 1:
                ambiguous.append(filename)
                continue
        if matched is None:
            unlabeled.append(
                {
                    "filename": filename,
                    "sha256": image.get("sha256", ""),
                    "verdict": image.get("verdict", ""),
                }
            )
            continue
        index, row = matched
        matched_indices.add(index)
        extracted = extract_prompt(image)
        joined.append(
            {
                "filename": row.get("filename", filename),
                "report_filename": filename,
                "label": normalize_label(row.get("label", "")),
                "note": row.get("note", ""),
                "source": row.get("source", "") or "unknown",
                "split": row.get("split", ""),
                "label_sha256": row.get("sha256", ""),
                "report_sha256": image.get("sha256", ""),
                "join_method": method,
                "prompt_available": extracted["available"],
                "prompt_text": extracted["text"],
                "fields": extracted["fields"],
                "segments": extracted["segments"],
                "verdict": image.get("verdict", ""),
                "flags": image.get("flags", []),
                "flag_codes": image.get("flag_codes", []),
                "measures": image.get("measures", {}),
                "dimensions": image.get("dimensions", []),
                "source_report": image.get("source_report", ""),
            }
        )
    labels_without_report = [
        {"filename": row.get("filename", ""), "label": row.get("label", "")}
        for index, row in enumerate(selected_rows)
        if index not in matched_indices and index not in mismatch_indices
    ]
    return {
        "records": joined,
        "selected_labels": selected_rows,
        "unlabeled_report_images": unlabeled,
        "sha_mismatch": sha_mismatch,
        "ambiguous": sorted(set(ambiguous)),
        "labels_without_report": labels_without_report,
        "excluded_by_split": excluded_by_split,
    }


# --------------------------------------------------------------- statistics
def _new_bucket() -> dict[str, Any]:
    return {"good": 0, "bad": 0, "review": 0, "sources": {}}


def _add_to_bucket(bucket: dict[str, Any], label: str, source: str) -> None:
    if label == "review":
        bucket["review"] += 1
    elif label in ("good", "bad"):
        bucket[label] += 1
    else:
        return
    source_bucket = bucket["sources"].setdefault(source, {"good": 0, "bad": 0, "review": 0})
    if label == "review":
        source_bucket["review"] += 1
    else:
        source_bucket[label] += 1


def _finalize_group(
    key: str, bucket: dict[str, Any], *, min_support: int
) -> dict[str, Any]:
    good, bad, review = bucket["good"], bucket["bad"], bucket["review"]
    n = good + bad
    good_rate = (good / n) if n else None
    low, high = wilson_ci(good, n)
    sources: dict[str, dict[str, Any]] = {}
    active_rates: list[float] = []
    for source_name, counts in sorted(bucket["sources"].items()):
        sn = counts["good"] + counts["bad"]
        s_rate = (counts["good"] / sn) if sn else None
        slow, shigh = wilson_ci(counts["good"], sn)
        if sn > 0 and s_rate is not None:
            active_rates.append(s_rate)
        sources[source_name] = {
            "n": sn,
            "good": counts["good"],
            "bad": counts["bad"],
            "review": counts["review"],
            "good_rate": s_rate,
            "wilson_low": slow,
            "wilson_high": shigh,
        }
    source_confounded = len(active_rates) == 1 and n >= min_support
    source_inconsistent = False
    if len(active_rates) >= 2 and good_rate is not None:
        if max(active_rates) - min(active_rates) >= SOURCE_INCONSISTENT_DIFF:
            if min(active_rates) < good_rate < max(active_rates):
                source_inconsistent = True
    return {
        "key": key,
        "n": n,
        "review": review,
        "good": good,
        "bad": bad,
        "good_rate": good_rate,
        "wilson_low": low,
        "wilson_high": high,
        "support_ok": n >= min_support,
        "sources": sources,
        "source_confounded": source_confounded,
        "source_inconsistent": source_inconsistent,
    }


def _is_negative_segment(segment: str) -> bool:
    return bool(NEGATIVE_RE.match(segment)) or segment == "border-free"


def _has_any_token(segment: str, tokens: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(token)}\b", segment) for token in tokens)


def _build_conflict_rules(records: list[dict[str, Any]], baseline_rate: float | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    binary_prompt = [
        record for record in records if record["label"] in ("good", "bad") and record["prompt_available"]
    ]
    rules: list[dict[str, Any]] = []
    suggestions: list[dict[str, Any]] = []

    def collect(rule_id: str, kind: str, suggestion: str, matcher, target: str) -> None:
        matched = [record for record in binary_prompt if matcher(record["segments"])]
        if not matched:
            return
        good = sum(1 for record in matched if record["label"] == "good")
        bad = sum(1 for record in matched if record["label"] == "bad")
        n = good + bad
        rate = good / n if n else None
        delta_pp = ((rate - baseline_rate) * 100) if rate is not None and baseline_rate is not None else None
        entry = {
            "rule_id": rule_id,
            "kind": kind,
            "target": target,
            "affected_n": n,
            "good": good,
            "bad": bad,
            "good_rate": rate,
            "baseline_delta_pp": delta_pp,
            "sample_filenames": [record["filename"] for record in matched[:5]],
            "suggestion": suggestion,
        }
        rules.append(entry)
        suggestions.append(entry)

    collect(
        "negative_in_positive",
        "move_negative",
        "把正向提示中的否定约束移到反向提示",
        lambda segments: any(_is_negative_segment(segment) for segment in segments),
        "negative constraints",
    )
    collect(
        "sparse_vs_dense",
        "resolve_conflict_pair",
        "避免同时要求 sparse 与 dense/busy 布局",
        lambda segments: ("sparse layout" in segments and any(_has_any_token(segment, ("dense", "busy")) for segment in segments)),
        "sparse layout + dense/busy",
    )
    collect(
        "bold_vs_micro",
        "resolve_conflict_pair",
        "避免同时要求 bold oversized motifs 与微密母题",
        lambda segments: ("bold oversized motifs" in segments and any(_has_any_token(segment, DENSE_TOKENS) for segment in segments)),
        "bold oversized motifs + tiny/micro/dots/plaid/checkerboard",
    )
    collect(
        "border_free_vs_border",
        "resolve_conflict_pair",
        "border-free 与边框短语互斥，二选一",
        lambda segments: ("border-free" in segments and any("border" in segment and segment != "border-free" for segment in segments)),
        "border-free + border",
    )
    collect(
        "duplicate_segment",
        "dedupe_prompt",
        "删除重复的提示词片段",
        lambda segments: len(segments) != len(set(segments)),
        "duplicate segments",
    )
    return rules, suggestions


def build_prompt_report(
    report_paths: Iterable[Path | str],
    labels_path: Path | str = "annotation/labels.tsv",
    *,
    min_support: int = DEFAULT_MIN_SUPPORT,
    splits: Iterable[str] | str | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    if should_cancel and should_cancel():
        raise PipelineCancelled("分析已取消")
    if min_support < 1:
        raise PromptAnalysisError("min-support 必须 >= 1", code="invalid_min_support")
    split_list = None
    if splits is not None:
        if isinstance(splits, str):
            split_list = [part.strip() for part in splits.split(",") if part.strip()]
        else:
            split_list = [str(part).strip() for part in splits if str(part).strip()]
        if not split_list:
            raise PromptAnalysisError("splits 不能为空", code="invalid_splits")
    labels_path = Path(labels_path)
    if progress:
        progress(0, 1, "读取标签与报告")
    table, manifest_verified = load_labels_for_analysis(labels_path)
    if should_cancel and should_cancel():
        raise PipelineCancelled("分析已取消")
    report_data = load_report_images(report_paths)
    joined = join_report_labels(table.rows, report_data, splits=split_list)
    records = joined["records"]
    selected_rows = joined["selected_labels"]
    label_counts = Counter(row.get("label") or "unlabeled" for row in selected_rows)
    binary = [record for record in records if record["label"] in ("good", "bad")]
    good_n = sum(1 for record in binary if record["label"] == "good")
    bad_n = len(binary) - good_n
    baseline_rate = (good_n / (good_n + bad_n)) if (good_n + bad_n) else None
    baseline_low, baseline_high = wilson_ci(good_n, good_n + bad_n)
    group_buckets: dict[str, dict[str, dict[str, Any]]] = {
        "fields": defaultdict(_new_bucket),
        "phrases": defaultdict(_new_bucket),
        "templates": defaultdict(_new_bucket),
    }
    total_records = max(1, len(records))
    for record_index, record in enumerate(records, start=1):
        if should_cancel and should_cancel():
            raise PipelineCancelled("分析已取消")
        if progress and (record_index == 1 or record_index % 25 == 0 or record_index == total_records):
            progress(record_index, total_records, record.get("filename", ""))
        if record["label"] not in ("good", "bad", "review") or not record["prompt_available"]:
            continue
        memberships = _group_memberships(
            {"fields": record["fields"], "segments": record["segments"]}
        )
        for kind, keys in memberships.items():
            for key in keys:
                _add_to_bucket(group_buckets[kind][key], record["label"], record["source"])
    groups: dict[str, list[dict[str, Any]]] = {}
    for kind in ("fields", "phrases", "templates"):
        finalized = [
            _finalize_group(key, bucket, min_support=min_support)
            for key, bucket in group_buckets[kind].items()
        ]
        finalized.sort(
            key=lambda item: (
                -(item["wilson_low"] if item["wilson_low"] is not None else -1),
                -item["n"],
                item["key"],
            )
        )
        groups[kind] = finalized

    flag_totals: dict[str, dict[str, int]] = {}
    for record in binary:
        for code in record["flag_codes"]:
            counts = flag_totals.setdefault(code, {"good_hits": 0, "bad_hits": 0})
            if record["label"] == "good":
                counts["good_hits"] += 1
            else:
                counts["bad_hits"] += 1
    flag_diagnostics: list[dict[str, Any]] = []
    for code, counts in sorted(flag_totals.items()):
        good_hits, bad_hits = counts["good_hits"], counts["bad_hits"]
        good_rate = good_hits / good_n if good_n else None
        bad_rate = bad_hits / bad_n if bad_n else None
        diff_pp = (good_rate - bad_rate) * 100 if good_rate is not None and bad_rate is not None else None
        precision = good_hits / (good_hits + bad_hits) if (good_hits + bad_hits) else None
        flag_conflict = False
        if good_rate is not None and bad_rate is not None:
            flag_conflict = good_rate >= bad_rate or (good_rate >= 0.2 and (good_rate - bad_rate) < 0.05)
        flag_diagnostics.append(
            {
                "code": code,
                "good_hits": good_hits,
                "good_n": good_n,
                "good_hit_rate": good_rate,
                "bad_hits": bad_hits,
                "bad_n": bad_n,
                "bad_hit_rate": bad_rate,
                "diff_pp": diff_pp,
                "precision": precision,
                "flag_conflict": flag_conflict,
            }
        )

    measure_values: dict[str, dict[str, list[float]]] = defaultdict(lambda: {"good": [], "bad": []})
    for record in binary:
        for name, value in record["measures"].items():
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                measure_values[name][record["label"]].append(number)
    feature_profiles: list[dict[str, Any]] = []
    for name, values in sorted(measure_values.items()):
        good_stats = _stats(values["good"])
        bad_stats = _stats(values["bad"])
        separation = None
        if good_stats["median"] is not None and bad_stats["median"] is not None:
            pooled_iqr = 0.0
            iqrs = [value for value in (good_stats["iqr"], bad_stats["iqr"]) if value is not None]
            if iqrs:
                pooled_iqr = sum(iqrs) / len(iqrs)
            separation = abs(good_stats["median"] - bad_stats["median"]) / max(pooled_iqr, 1e-9)
        feature_profiles.append(
            {
                "measure": name,
                "good": good_stats,
                "bad": bad_stats,
                "separation": separation,
                "low_separation": separation is not None and separation < 0.2,
            }
        )

    conflict_rules, rewrite_suggestions = _build_conflict_rules(records, baseline_rate)
    for kind in ("phrases", "fields"):
        for group in groups[kind]:
            if (
                group["support_ok"]
                and group["good_rate"] is not None
                and baseline_rate is not None
                and group["good_rate"] <= baseline_rate - 0.15
            ):
                target = group["key"].split(":", 1)[1] if kind == "fields" and ":" in group["key"] else group["key"]
                rewrite_suggestions.append(
                    {
                        "rule_id": f"low_good_{kind}",
                        "kind": "remove_phrase",
                        "target": target,
                        "affected_n": group["n"],
                        "good": group["good"],
                        "bad": group["bad"],
                        "good_rate": group["good_rate"],
                        "baseline_delta_pp": (group["good_rate"] - baseline_rate) * 100,
                        "sample_filenames": [],
                        "suggestion": f"考虑删除或改写低 good 率{('字段' if kind == 'fields' else '短语')}：{target}",
                    }
                )
            if (
                group["support_ok"]
                and group["good_rate"] is not None
                and baseline_rate is not None
                and group["good_rate"] >= baseline_rate + 0.15
            ):
                target = group["key"].split(":", 1)[1] if kind == "fields" and ":" in group["key"] else group["key"]
                rewrite_suggestions.append(
                    {
                        "rule_id": f"high_good_{kind}",
                        "kind": "keep_phrase",
                        "target": target,
                        "affected_n": group["n"],
                        "good": group["good"],
                        "bad": group["bad"],
                        "good_rate": group["good_rate"],
                        "baseline_delta_pp": (group["good_rate"] - baseline_rate) * 100,
                        "sample_filenames": [],
                        "suggestion": f"保留高 good 率{('字段' if kind == 'fields' else '短语')}：{target}",
                    }
                )
    rule_order = {"resolve_conflict_pair": 0, "move_negative": 1, "dedupe_prompt": 2, "remove_phrase": 3, "keep_phrase": 4}
    rewrite_suggestions.sort(
        key=lambda item: (rule_order.get(item["kind"], 9), -(item["affected_n"]), item["target"])
    )

    good_prompts = Counter(
        record["prompt_text"]
        for record in binary
        if record["label"] == "good" and record["prompt_available"] and record["prompt_text"]
    )
    base_candidates = [
        {"prompt": prompt, "count": count}
        for prompt, count in sorted(good_prompts.items(), key=lambda pair: (-pair[1], pair[0]))
    ]
    no_prompt = sum(1 for record in binary if not record["prompt_available"])
    summary = {
        "labels_total": len(selected_rows),
        "labels_good": label_counts.get("good", 0),
        "labels_bad": label_counts.get("bad", 0),
        "labels_review": label_counts.get("review", 0),
        "labels_unlabeled": label_counts.get("", 0) + label_counts.get("unlabeled", 0),
        "joined": len(records),
        "joined_good": sum(1 for record in records if record["label"] == "good"),
        "joined_bad": sum(1 for record in records if record["label"] == "bad"),
        "joined_review": sum(1 for record in records if record["label"] == "review"),
        "unlabeled_report_images": len(joined["unlabeled_report_images"]),
        "labels_without_report": len(joined["labels_without_report"]),
        "sha_mismatch": len(joined["sha_mismatch"]),
        "ambiguous": len(joined["ambiguous"]),
        "duplicate_report_images": report_data["duplicate_sha"],
        "excluded_by_split": joined["excluded_by_split"],
        "no_prompt": no_prompt,
    }
    warnings = list(report_data["warnings"])
    if split_list:
        for split in split_list:
            if not any(row.get("split") == split for row in table.rows):
                warnings.append(f"没有标签属于 split：{split}")
    if not binary:
        warnings.append("没有可用的 good/bad 二分类样本")
    if should_cancel and should_cancel():
        raise PipelineCancelled("分析已取消")
    if progress:
        progress(total_records, total_records, "完成")
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "tool_version": __version__,
        "parser_version": PARSER_VERSION,
        "inputs": {
            "reports": [str(Path(path).resolve()) for path in report_paths],
            "labels_path": str(labels_path.resolve()),
            "labels_revision": table.revision,
            "labels_sha256": table.revision,
            "labels_encoding": table.encoding,
            "manifest_verified": manifest_verified,
            "splits": split_list,
            "min_support": min_support,
        },
        "summary": summary,
        "baseline": {
            "good": good_n,
            "bad": bad_n,
            "n": good_n + bad_n,
            "good_rate": baseline_rate,
            "wilson_low": baseline_low,
            "wilson_high": baseline_high,
        },
        "groups": groups,
        "flag_diagnostics": flag_diagnostics,
        "feature_profiles": feature_profiles,
        "conflict_rules": conflict_rules,
        "rewrite_suggestions": rewrite_suggestions,
        "base_prompt_candidates": base_candidates,
        "warnings": warnings,
        "excluded": {
            "sha_mismatch": joined["sha_mismatch"],
            "ambiguous": joined["ambiguous"],
            "unlabeled_report_images": joined["unlabeled_report_images"],
            "labels_without_report": joined["labels_without_report"],
        },
    }


# ---------------------------------------------------------------- rendering
def _fmt_rate(value: float | None) -> str:
    return "" if value is None else f"{value:.4f}"


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _ci_text(low: float | None, high: float | None) -> str:
    if low is None or high is None:
        return "n/a"
    return f"[{low:.3f}, {high:.3f}]"


def render_prompt_report_tsv(result: dict[str, Any]) -> str:
    output = io.StringIO()
    columns = [
        "kind",
        "key",
        "n",
        "review",
        "good",
        "bad",
        "good_rate",
        "wilson_low",
        "wilson_high",
        "support_ok",
        "source_confounded",
        "source_inconsistent",
        "sources_json",
    ]
    writer = csv.DictWriter(output, fieldnames=columns, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    kind_names = {"fields": "field", "phrases": "phrase", "templates": "template"}
    for kind in ("fields", "phrases", "templates"):
        for group in result["groups"][kind]:
            writer.writerow(
                {
                    "kind": kind_names[kind],
                    "key": group["key"],
                    "n": group["n"],
                    "review": group["review"],
                    "good": group["good"],
                    "bad": group["bad"],
                    "good_rate": _fmt_rate(group["good_rate"]),
                    "wilson_low": _fmt_rate(group["wilson_low"]),
                    "wilson_high": _fmt_rate(group["wilson_high"]),
                    "support_ok": "true" if group["support_ok"] else "false",
                    "source_confounded": "true" if group["source_confounded"] else "false",
                    "source_inconsistent": "true" if group["source_inconsistent"] else "false",
                    "sources_json": json.dumps(group["sources"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                }
            )
    return output.getvalue()


def render_prompt_report_md(result: dict[str, Any]) -> str:
    summary = result["summary"]
    baseline = result["baseline"]
    lines = [
        "# 提示词分析报告",
        "",
        "> 探索性分析：样本量不足（support_ok=false）或来源混杂（source_confounded=true）的条目不能直接当作结论；主指标是人工 good/bad，不是 flag。",
        "",
        "## 概要",
        "",
        f"- 生成时间：{result['generated_at']}",
        f"- 标签：共 {summary['labels_total']}（good {summary['labels_good']}, bad {summary['labels_bad']}, review {summary['labels_review']}, 未标注 {summary['labels_unlabeled']}）",
        f"- joined：{summary['joined']}；unlabeled report：{summary['unlabeled_report_images']}；labels without report：{summary['labels_without_report']}；sha_mismatch：{summary['sha_mismatch']}；ambiguous：{summary['ambiguous']}；no_prompt：{summary['no_prompt']}",
        f"- 二分类基线：good {baseline['good']} / bad {baseline['bad']}，good_rate {_pct(baseline['good_rate'])}，95% Wilson {_ci_text(baseline['wilson_low'], baseline['wilson_high'])}",
        f"- min_support：{result['inputs']['min_support']}；splits：{result['inputs']['splits'] or '全部'}",
        "",
    ]
    labels = {"fields": "字段", "phrases": "短语", "templates": "模板"}
    for kind in ("fields", "phrases", "templates"):
        groups = result["groups"][kind]
        supported = [group for group in groups if group["support_ok"]]
        low_support = [group for group in groups if not group["support_ok"]]
        lines += [f"## {labels[kind]}分组（support_ok）", ""]
        if supported:
            lines += [
                "| key | n | good | bad | good_rate | Wilson 95% | sources 标记 |",
                "| --- | ---: | ---: | ---: | ---: | --- | --- |",
            ]
            for group in supported:
                marks = []
                if group["source_confounded"]:
                    marks.append("source_confounded")
                if group["source_inconsistent"]:
                    marks.append("source_inconsistent")
                lines.append(
                    f"| {group['key']} | {group['n']} | {group['good']} | {group['bad']} | {_pct(group['good_rate'])} | {_ci_text(group['wilson_low'], group['wilson_high'])} | {', '.join(marks) or '-'} |"
                )
        else:
            lines.append("没有满足 support_ok 的分组。")
        lines += ["", f"### {labels[kind]}低样本（support_ok=false）", ""]
        if low_support:
            lines += ["| key | n | good | bad | good_rate |", "| --- | ---: | ---: | ---: | ---: |"]
            for group in low_support:
                lines.append(
                    f"| {group['key']} | {group['n']} | {group['good']} | {group['bad']} | {_pct(group['good_rate'])} |"
                )
        else:
            lines.append("无低样本分组。")
        lines.append("")
    lines += ["## flag 诊断（人工标签对照）", ""]
    if result["flag_diagnostics"]:
        lines += [
            "| code | good 命中 | good 率 | bad 命中 | bad 率 | 差值(pp) | precision | flag_conflict |",
            "| --- | --- | ---: | --- | ---: | ---: | ---: | --- |",
        ]
        for item in result["flag_diagnostics"]:
            lines.append(
                f"| {item['code']} | {item['good_hits']}/{item['good_n']} | {_pct(item['good_hit_rate'])} | {item['bad_hits']}/{item['bad_n']} | {_pct(item['bad_hit_rate'])} | {item['diff_pp']:.1f} | {_pct(item['precision'])} | {'是' if item['flag_conflict'] else '否'} |"
            )
    else:
        lines.append("没有 flag 数据。")
    lines += ["", "## 图像特征画像", ""]
    if result["feature_profiles"]:
        lines += [
            "| measure | good n | good 中位 | bad n | bad 中位 | good IQR | bad IQR | separation | low_separation |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
        for item in result["feature_profiles"]:
            good, bad = item["good"], item["bad"]
            sep = "" if item["separation"] is None else f"{item['separation']:.2f}"
            lines.append(
                f"| {item['measure']} | {good['count']} | {good['median']:.3f} | {bad['count']} | {bad['median']:.3f} | {good['iqr']:.3f} | {bad['iqr']:.3f} | {sep} | {'是' if item['low_separation'] else '否'} |"
                if good["count"] and bad["count"]
                else f"| {item['measure']} | {good['count']} | n/a | {bad['count']} | n/a | n/a | n/a |  | {'是' if item['low_separation'] else '否'} |"
            )
    else:
        lines.append("没有 measures 数据。")
    lines += ["", "## 冲突规则与改写建议", ""]
    if result["rewrite_suggestions"]:
        lines += [
            "| kind | target | n | good_rate | Δpp | suggestion |",
            "| --- | --- | ---: | ---: | ---: | --- |",
        ]
        for item in result["rewrite_suggestions"]:
            delta = "" if item["baseline_delta_pp"] is None else f"{item['baseline_delta_pp']:.1f}"
            lines.append(
                f"| {item['kind']} | {item['target']} | {item['affected_n']} | {_pct(item['good_rate'])} | {delta} | {item['suggestion']} |"
            )
    else:
        lines.append("没有命中冲突规则或高低 good 率建议。")
    lines += ["", "## 排除与警告", ""]
    if result["warnings"]:
        lines += [f"- 警告：{warning}" for warning in result["warnings"]]
    lines.append(f"- sha_mismatch：{len(result['excluded']['sha_mismatch'])}")
    lines.append(f"- ambiguous：{len(result['excluded']['ambiguous'])}")
    lines.append(f"- unlabeled_report_images：{len(result['excluded']['unlabeled_report_images'])}")
    lines.append(f"- labels_without_report：{len(result['excluded']['labels_without_report'])}")
    lines += [
        "",
        "## 方法说明",
        "",
        "- 标签读取与 T12 共用 `labels.py`；主指标是人工 good/bad，review 与空标签不进入二分类。",
        "- 报告按 sha256 优先、filename 兜底 join；sha 不一致与歧义项被排除并列出。",
        "- Wilson 95% CI，z=1.96；组 n 为图片数，同图同 key 只计一次。",
        "- 结果仅为探索性提示，需要受控生成批次与人工标注确认。",
        "",
    ]
    return "\n".join(lines)


def write_prompt_report_outputs(result: dict[str, Any], out_dir: Path | str) -> dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out / "prompt-report.json",
        "tsv": out / "prompt-report.tsv",
        "md": out / "prompt-report.md",
    }
    atomic_write_text(paths["json"], json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    atomic_write_text(paths["tsv"], render_prompt_report_tsv(result))
    atomic_write_text(paths["md"], render_prompt_report_md(result))
    return {key: str(value) for key, value in paths.items()}


# ------------------------------------------------------------------ compare
def _report_metrics(images: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(images)
    verdict_counts = Counter(image.get("verdict", "") or "unknown" for image in images)
    verdicts: dict[str, Any] = {}
    for verdict in ("keep", "review", "reject", "unknown"):
        count = verdict_counts.get(verdict, 0)
        if verdict == "unknown" and count == 0:
            continue
        low, high = wilson_ci(count, total)
        verdicts[verdict] = {
            "count": count,
            "n": total,
            "rate": (count / total) if total else None,
            "wilson_low": low,
            "wilson_high": high,
        }
    flag_counts: Counter[str] = Counter()
    dimensions: set[str] = set()
    measure_values: dict[str, list[float]] = defaultdict(list)
    for image in images:
        for code in image.get("flag_codes", []):
            flag_counts[code] += 1
        dimensions.update(image.get("dimensions", []))
        for name, value in image.get("measures", {}).items():
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                measure_values[name].append(number)
    flags = []
    for code in sorted(flag_counts):
        hits = flag_counts[code]
        low, high = wilson_ci(hits, total)
        flags.append(
            {
                "code": code,
                "hits": hits,
                "n": total,
                "rate": (hits / total) if total else None,
                "wilson_low": low,
                "wilson_high": high,
            }
        )
    measures = []
    for name in sorted(measure_values):
        stats = _stats(measure_values[name])
        measures.append({"measure": name, **stats})
    return {
        "total": total,
        "verdicts": verdicts,
        "flags": flags,
        "dimensions": sorted(dimensions),
        "measures": measures,
    }


def compare_reports(
    before_report: Path | str,
    after_report: Path | str,
    *,
    before_labels: Path | str | None = None,
    after_labels: Path | str | None = None,
    before_variants: Path | str | None = None,
    after_variants: Path | str | None = None,
) -> dict[str, Any]:
    before_data = load_report_images([before_report], require_nonempty=True)
    after_data = load_report_images([after_report], require_nonempty=True)
    before_metrics = _report_metrics(before_data["images"])
    after_metrics = _report_metrics(after_data["images"])
    warnings = list(before_data["warnings"]) + list(after_data["warnings"])
    missing_dimensions = sorted(set(before_metrics["dimensions"]) ^ set(after_metrics["dimensions"]))
    if missing_dimensions:
        warnings.append("两边维度集合不一致：" + ", ".join(missing_dimensions))

    def verdict_delta(
        before: dict[str, Any], after: dict[str, Any], before_total: int, after_total: int
    ) -> dict[str, Any]:
        delta: dict[str, Any] = {}
        for verdict in sorted(set(before) | set(after)):
            b = before.get(verdict, {"count": 0, "n": before_total, "rate": None})
            a = after.get(verdict, {"count": 0, "n": after_total, "rate": None})
            b_rate, a_rate = b.get("rate"), a.get("rate")
            delta[verdict] = {
                "before_rate": b_rate,
                "after_rate": a_rate,
                "delta": (a_rate - b_rate) if b_rate is not None and a_rate is not None else None,
                "delta_pp": ((a_rate - b_rate) * 100) if b_rate is not None and a_rate is not None else None,
                "before_count": b.get("count", 0),
                "after_count": a.get("count", 0),
            }
        return delta

    def flag_delta(before_flags: list[dict[str, Any]], after_flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
        b_by = {item["code"]: item for item in before_flags}
        a_by = {item["code"]: item for item in after_flags}
        rows = []
        for code in sorted(set(b_by) | set(a_by)):
            b = b_by.get(code, {"hits": 0, "n": before_metrics["total"], "rate": None})
            a = a_by.get(code, {"hits": 0, "n": after_metrics["total"], "rate": None})
            b_rate, a_rate = b.get("rate"), a.get("rate")
            rows.append(
                {
                    "code": code,
                    "before_hits": b.get("hits", 0),
                    "before_n": b.get("n", before_metrics["total"]),
                    "before_rate": b_rate,
                    "after_hits": a.get("hits", 0),
                    "after_n": a.get("n", after_metrics["total"]),
                    "after_rate": a_rate,
                    "delta_pp": ((a_rate - b_rate) * 100) if b_rate is not None and a_rate is not None else None,
                }
            )
        return rows

    def measure_delta(before_measures: list[dict[str, Any]], after_measures: list[dict[str, Any]]) -> list[dict[str, Any]]:
        b_by = {item["measure"]: item for item in before_measures}
        a_by = {item["measure"]: item for item in after_measures}
        rows = []
        for name in sorted(set(b_by) | set(a_by)):
            b = b_by.get(name, {"median": None, "count": 0})
            a = a_by.get(name, {"median": None, "count": 0})
            delta = (a["median"] - b["median"]) if a["median"] is not None and b["median"] is not None else None
            rows.append(
                {
                    "measure": name,
                    "before_count": b.get("count", 0),
                    "before_median": b.get("median"),
                    "after_count": a.get("count", 0),
                    "after_median": a.get("median"),
                    "delta_median": delta,
                }
            )
        return rows

    labels_section: dict[str, Any] | None = None
    if before_labels or after_labels:
        def side(report_data: dict[str, Any], label_path: Path | str | None, variant_path: Path | str | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
            if not label_path:
                return None, None, None
            table, verified = load_labels_for_analysis(label_path)
            joined = join_report_labels(table.rows, report_data)
            variant_map_file = Path(variant_path) if variant_path else auto_variant_map_for_labels(label_path)
            variant_entries = load_variant_map(variant_map_file)
            variant_rows: dict[str, dict[str, Any]] = {}
            for record in joined["records"]:
                if record.get("label") not in ("good", "bad"):
                    continue
                variant_id = resolve_variant(
                    variant_entries,
                    sha256=str(record.get("report_sha256") or record.get("label_sha256") or ""),
                    filename=str(record.get("filename") or ""),
                )
                if not variant_id:
                    continue
                bucket = variant_rows.setdefault(variant_id, {"good": 0, "bad": 0, "n": 0})
                if record["label"] == "good":
                    bucket["good"] += 1
                else:
                    bucket["bad"] += 1
                bucket["n"] += 1
            variants_summary: dict[str, Any] = {}
            for variant_id in sorted(variant_rows):
                bucket = variant_rows[variant_id]
                low, high = wilson_ci(bucket["good"], bucket["n"])
                variants_summary[variant_id] = {
                    **bucket,
                    "good_rate": (bucket["good"] / bucket["n"]) if bucket["n"] else None,
                    "wilson_low": low,
                    "wilson_high": high,
                }
            variant_side = variants_summary if variants_summary else None
            if variant_path and not variant_entries:
                warnings.append(f"variant mapping 缺失或为空：{variant_path}")
            binary = [record for record in joined["records"] if record["label"] in ("good", "bad")]
            good = sum(1 for record in binary if record["label"] == "good")
            n = len(binary)
            low, high = wilson_ci(good, n)
            return {
                "labels_path": str(Path(label_path).resolve()),
                "manifest_verified": verified,
                "labels_revision": table.revision,
                "good": good,
                "bad": n - good,
                "n": n,
                "good_rate": (good / n) if n else None,
                "wilson_low": low,
                "wilson_high": high,
                "sha_mismatch": len(joined["sha_mismatch"]),
                "ambiguous": len(joined["ambiguous"]),
                "variants": variant_side,
            }, joined, variant_side

        before_label_metrics, _before_joined, before_variant_summary = side(before_data, before_labels, before_variants)
        after_label_metrics, _after_joined, after_variant_summary = side(after_data, after_labels, after_variants)
        labels_section = {"before": before_label_metrics, "after": after_label_metrics, "delta": None, "ci_method": "newcombe"}
        if before_label_metrics and after_label_metrics:
            low, high, diff = newcombe_diff_ci(
                before_label_metrics["good"],
                before_label_metrics["n"],
                after_label_metrics["good"],
                after_label_metrics["n"],
            )
            labels_section["delta"] = {
                "good_rate": diff,
                "wilson_low": low,
                "wilson_high": high,
            }
        elif before_label_metrics or after_label_metrics:
            warnings.append("只提供了一边标签，无法计算前后差值")

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "tool_version": __version__,
        "inputs": {
            "before_report": str(Path(before_report).resolve()),
            "after_report": str(Path(after_report).resolve()),
            "before_labels": str(Path(before_labels).resolve()) if before_labels else "",
            "after_labels": str(Path(after_labels).resolve()) if after_labels else "",
            "before_variants": str(Path(before_variants).resolve()) if before_variants else "",
            "after_variants": str(Path(after_variants).resolve()) if after_variants else "",
        },
        "reports": {
            "before": before_metrics,
            "after": after_metrics,
            "delta": {
                "verdicts": verdict_delta(
                    before_metrics["verdicts"],
                    after_metrics["verdicts"],
                    before_metrics["total"],
                    after_metrics["total"],
                ),
                "flags": flag_delta(before_metrics["flags"], after_metrics["flags"]),
                "measures": measure_delta(before_metrics["measures"], after_metrics["measures"]),
            },
        },
        "labels": labels_section,
        "warnings": warnings,
        "extra": {"missing_dimensions": missing_dimensions},
    }


def render_compare_tsv(result: dict[str, Any]) -> str:
    output = io.StringIO()
    columns = [
        "section",
        "metric",
        "before_n",
        "before_value",
        "after_n",
        "after_value",
        "delta",
        "delta_ci_low",
        "delta_ci_high",
        "note",
    ]
    writer = csv.DictWriter(output, fieldnames=columns, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    before, after, delta = result["reports"]["before"], result["reports"]["after"], result["reports"]["delta"]
    for verdict in ("keep", "review", "reject", "unknown"):
        if verdict not in before["verdicts"] and verdict not in after["verdicts"]:
            continue
        b = before["verdicts"].get(verdict, {"count": 0, "rate": None})
        a = after["verdicts"].get(verdict, {"count": 0, "rate": None})
        d = delta["verdicts"].get(verdict, {})
        writer.writerow(
            {
                "section": "verdict",
                "metric": verdict,
                "before_n": before["total"],
                "before_value": _fmt_rate(b.get("rate")),
                "after_n": after["total"],
                "after_value": _fmt_rate(a.get("rate")),
                "delta": _fmt_rate(d.get("delta")),
                "delta_ci_low": "",
                "delta_ci_high": "",
                "note": f"counts {b.get('count', 0)} -> {a.get('count', 0)}",
            }
        )
    for row in delta["flags"]:
        writer.writerow(
            {
                "section": "flag",
                "metric": row["code"],
                "before_n": row["before_n"],
                "before_value": _fmt_rate(row["before_rate"]),
                "after_n": row["after_n"],
                "after_value": _fmt_rate(row["after_rate"]),
                "delta": "" if row["delta_pp"] is None else f"{row['delta_pp']:.4f}",
                "delta_ci_low": "",
                "delta_ci_high": "",
                "note": f"hits {row['before_hits']} -> {row['after_hits']}",
            }
        )
    for row in delta["measures"]:
        writer.writerow(
            {
                "section": "measure",
                "metric": row["measure"],
                "before_n": row["before_count"],
                "before_value": "" if row["before_median"] is None else f"{row['before_median']:.4f}",
                "after_n": row["after_count"],
                "after_value": "" if row["after_median"] is None else f"{row['after_median']:.4f}",
                "delta": "" if row["delta_median"] is None else f"{row['delta_median']:.4f}",
                "delta_ci_low": "",
                "delta_ci_high": "",
                "note": "median",
            }
        )
    labels = result.get("labels")
    if labels:
        for side_name in ("before", "after"):
            side = labels.get(side_name)
            if not side:
                continue
            writer.writerow(
                {
                    "section": "label",
                    "metric": f"good_rate_{side_name}",
                    "before_n": side["n"],
                    "before_value": _fmt_rate(side["good_rate"]),
                    "after_n": "",
                    "after_value": "",
                    "delta": "",
                    "delta_ci_low": _fmt_rate(side["wilson_low"]),
                    "delta_ci_high": _fmt_rate(side["wilson_high"]),
                    "note": f"good {side['good']} bad {side['bad']}",
                }
            )
        d = labels.get("delta")
        if d:
            writer.writerow(
                {
                    "section": "label",
                    "metric": "good_rate_delta",
                    "before_n": labels["before"]["n"],
                    "before_value": _fmt_rate(labels["before"]["good_rate"]),
                    "after_n": labels["after"]["n"],
                    "after_value": _fmt_rate(labels["after"]["good_rate"]),
                    "delta": _fmt_rate(d["good_rate"]),
                    "delta_ci_low": _fmt_rate(d["wilson_low"]),
                    "delta_ci_high": _fmt_rate(d["wilson_high"]),
                    "note": labels["ci_method"],
                }
            )
        for side_name in ("before", "after"):
            side = labels.get(side_name) or {}
            for variant_id, row in (side.get("variants") or {}).items():
                writer.writerow(
                    {
                        "section": "variant",
                        "metric": f"{side_name}:{variant_id}",
                        "before_n": row["n"] if side_name == "before" else "",
                        "before_value": _fmt_rate(row["good_rate"]) if side_name == "before" else "",
                        "after_n": row["n"] if side_name == "after" else "",
                        "after_value": _fmt_rate(row["good_rate"]) if side_name == "after" else "",
                        "delta": "",
                        "delta_ci_low": _fmt_rate(row["wilson_low"]),
                        "delta_ci_high": _fmt_rate(row["wilson_high"]),
                        "note": f"good {row['good']} bad {row['bad']}",
                    }
                )
    return output.getvalue()


def render_compare_md(result: dict[str, Any]) -> str:
    before, after, delta = result["reports"]["before"], result["reports"]["after"], result["reports"]["delta"]
    lines = [
        "# 报告前后对比",
        "",
        f"- 生成时间：{result['generated_at']}",
        f"- before：{result['inputs']['before_report']}（{before['total']} 张）",
        f"- after：{result['inputs']['after_report']}（{after['total']} 张）",
        "",
        "## Verdict 对比",
        "",
        "| verdict | before | before 率 | after | after 率 | 差值(pp) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for verdict in sorted(delta["verdicts"]):
        d = delta["verdicts"][verdict]
        b = before["verdicts"].get(verdict, {"count": 0})
        a = after["verdicts"].get(verdict, {"count": 0})
        dpp = "" if d["delta_pp"] is None else f"{d['delta_pp']:.1f}"
        lines.append(
            f"| {verdict} | {b.get('count', 0)} | {_pct(d.get('before_rate'))} | {a.get('count', 0)} | {_pct(d.get('after_rate'))} | {dpp} |"
        )
    lines += [
        "",
        "## Flag 命中率对比",
        "",
        "| code | before 命中 | before 率 | after 命中 | after 率 | 差值(pp) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in delta["flags"]:
        dpp = "" if row["delta_pp"] is None else f"{row['delta_pp']:.1f}"
        lines.append(
            f"| {row['code']} | {row['before_hits']}/{row['before_n']} | {_pct(row['before_rate'])} | {row['after_hits']}/{row['after_n']} | {_pct(row['after_rate'])} | {dpp} |"
        )
    lines += [
        "",
        "## Measures 中位数对比",
        "",
        "| measure | before n | before 中位 | after n | after 中位 | 差值 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in delta["measures"]:
        bm = "" if row["before_median"] is None else f"{row['before_median']:.3f}"
        am = "" if row["after_median"] is None else f"{row['after_median']:.3f}"
        dm = "" if row["delta_median"] is None else f"{row['delta_median']:.3f}"
        lines.append(f"| {row['measure']} | {row['before_count']} | {bm} | {row['after_count']} | {am} | {dm} |")
    lines += ["", "## 标签对比（人工 good/bad）", ""]
    labels = result.get("labels")
    if labels:
        for side_name in ("before", "after"):
            side = labels.get(side_name)
            if not side:
                lines.append(f"- {side_name}：未提供标签")
                continue
            lines.append(
                f"- {side_name}：good {side['good']} / bad {side['bad']}，good_rate {_pct(side['good_rate'])}，95% Wilson {_ci_text(side['wilson_low'], side['wilson_high'])}（{side['labels_path']}）"
            )
        d = labels.get("delta")
        if d:
            lines.append(
                f"- 差值：{(d['good_rate'] or 0) * 100:+.1f}pp，95% Newcombe CI {_ci_text(d['wilson_low'], d['wilson_high'])}"
            )
        for side_name in ("before", "after"):
            variants = (labels.get(side_name) or {}).get("variants") or {}
            if variants:
                lines.append("")
                lines.append(f"### Variant 分组（{side_name}）")
                lines.append("")
                lines.append("| variant | good | bad | n | good_rate | 95% Wilson |")
                lines.append("| --- | ---: | ---: | ---: | ---: | --- |")
                for variant_id, row in variants.items():
                    lines.append(
                        f"| {variant_id} | {row['good']} | {row['bad']} | {row['n']} | {_pct(row['good_rate'])} | {_ci_text(row['wilson_low'], row['wilson_high'])} |"
                    )
    else:
        lines.append("- 未提供标签，仅比较报告指标。")
    lines += ["", "## 警告", ""]
    if result["warnings"]:
        lines += [f"- {warning}" for warning in result["warnings"]]
    else:
        lines.append("- 无")
    lines.append("")
    return "\n".join(lines)


def write_compare_outputs(result: dict[str, Any], out_dir: Path | str) -> dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out / "compare.json",
        "tsv": out / "compare.tsv",
        "md": out / "compare.md",
    }
    atomic_write_text(paths["json"], json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    atomic_write_text(paths["tsv"], render_compare_tsv(result))
    atomic_write_text(paths["md"], render_compare_md(result))
    return {key: str(value) for key, value in paths.items()}
