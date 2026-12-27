from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .config import ConfigError, config_hash, load_config
from .errors import ServiceError
from .labels import normalize_label
from .prompt_analysis import (
    PromptAnalysisError,
    atomic_write_text,
    join_report_labels,
    load_labels_for_analysis,
    load_report_images,
    wilson_ci,
)
from .service_common import ensure_within, opt
from .workspace import ArtifactRegistry

SCHEMA_VERSION = 1
VERDICTS = ("keep", "review", "reject")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def opt_eval(default: Any = None, **kwargs: Any):
    return opt(default, **kwargs)


THRESHOLD_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("semantic", "aesthetic_threshold", "aesthetic_score", "lt"),
    ("semantic", "aesthetic_fail_threshold", "aesthetic_score", "lt"),
    ("semantic", "clip_threshold", "clip_similarity", "lt"),
    ("technical", "luma_std_fail", "luma_std", "lt"),
    ("technical", "low_contrast_warn", "luma_std", "lt"),
    ("technical", "hist_peak_fail", "hist_peak", "gt"),
    ("technical", "dark_clip_warn", "dark_clip_ratio", "gt"),
    ("technical", "bright_clip_warn", "bright_clip_ratio", "gt"),
    ("technical", "blur_p99_warn", "laplacian_p99", "lt"),
    ("technical", "noise_warn", "noise_mad", "gt"),
    ("technical", "min_side", "min_side", "lt"),
    ("technical", "aspect_min", "aspect", "lt"),
    ("technical", "aspect_max", "aspect", "gt"),
    ("layout", "frame_strength_min", "frame_strength", "lt"),
    ("layout", "frame_strong_min", "frame_strength", "lt"),
    ("layout", "ring_max", "ring_ratio", "gt"),
    ("layout", "thin_border_ring_max", "ring_ratio", "gt"),
    ("layout", "sparse_coverage_warn", "content_coverage", "gt"),
    ("layout", "center_min_warn", "center_ratio", "lt"),
    ("layout", "corner_min_warn", "corner_ratio", "lt"),
    ("layout", "scatter_entropy_warn", "quadrant_entropy", "lt"),
    ("layout", "gradient_warn", "gradient_energy", "gt"),
    ("layout", "seamless_warn", "seam_max", "gt"),
)


def _rate(num: int, den: int) -> float | None:
    return (num / den) if den else None


def _ci(num: int, den: int) -> dict[str, float | None]:
    low, high = wilson_ci(num, den)
    return {"wilson_low": low, "wilson_high": high}


def _measure(record: dict[str, Any], name: str) -> float | None:
    measures = record.get("measures") or {}
    if name == "seam_max":
        values = [measures.get("seam_lr"), measures.get("seam_tb")]
        numbers = [float(v) for v in values if isinstance(v, (int, float))]
        return max(numbers) if numbers else None
    value = measures.get(name)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _flag_keys(record: dict[str, Any]) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for flag in record.get("flags") or []:
        if not isinstance(flag, dict):
            continue
        code = str(flag.get("code", "") or "")
        if not code:
            continue
        dimension = str(flag.get("dimension", "") or "")
        keys.add((dimension, code))
    return keys


def _verdict_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    counts = {verdict: 0 for verdict in VERDICTS}
    for record in records:
        verdict = str(record.get("verdict", "") or "")
        if verdict in counts:
            counts[verdict] += 1
    return counts


def _binary_metrics(records: list[dict[str, Any]], positive_verdicts: set[str]) -> dict[str, Any]:
    binary = [record for record in records if record.get("label") in ("good", "bad")]
    tp = sum(1 for r in binary if r["label"] == "bad" and r.get("verdict") in positive_verdicts)
    fp = sum(1 for r in binary if r["label"] == "good" and r.get("verdict") in positive_verdicts)
    fn = sum(1 for r in binary if r["label"] == "bad" and r.get("verdict") not in positive_verdicts)
    tn = sum(1 for r in binary if r["label"] == "good" and r.get("verdict") not in positive_verdicts)
    n_good = sum(1 for r in binary if r["label"] == "good")
    n_bad = sum(1 for r in binary if r["label"] == "bad")
    return {
        "n": len(binary),
        "n_good": n_good,
        "n_bad": n_bad,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "bad_recall": _rate(tp, tp + fn),
        "bad_precision": _rate(tp, tp + fp),
        "good_false_positive_rate": _rate(fp, fp + tn),
        "good_retention": _rate(tn, tn + fp),
        "bad_recall_ci": _ci(tp, tp + fn),
        "bad_precision_ci": _ci(tp, tp + fp),
    }


def _summary(records: list[dict[str, Any]], joined: dict[str, Any], splits: list[str] | None, min_support: int) -> dict[str, Any]:
    labels = [r.get("label", "") for r in records]
    return {
        "records": len(records),
        "selected_labels": len(joined.get("selected_labels", [])),
        "human_good": sum(1 for label in labels if label == "good"),
        "human_bad": sum(1 for label in labels if label == "bad"),
        "human_review": sum(1 for label in labels if label == "review"),
        "human_unlabeled": sum(1 for label in labels if not label),
        "sha_mismatch": len(joined.get("sha_mismatch", [])),
        "ambiguous": len(joined.get("ambiguous", [])),
        "labels_without_report": len(joined.get("labels_without_report", [])),
        "unlabeled_report_images": len(joined.get("unlabeled_report_images", [])),
        "excluded_by_split": int(joined.get("excluded_by_split", 0)),
        "splits": splits or [],
        "min_support": min_support,
    }


def _confusion(records: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for label in ("good", "bad", "review", "unlabeled"):
        rows = [r for r in records if (r.get("label") or "unlabeled") == label]
        counts = _verdict_counts(rows)
        result[f"human_{label}"] = {**counts, "total": len(rows)}
    return result


def _flag_diagnostics(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    good = [r for r in records if r.get("label") == "good"]
    bad = [r for r in records if r.get("label") == "bad"]
    review = [r for r in records if r.get("label") == "review"]
    keys: set[tuple[str, str]] = set()
    for record in records:
        keys.update(_flag_keys(record))
    rows: list[dict[str, Any]] = []
    for dimension, code in sorted(keys):
        hits_good = sum(1 for r in good if (dimension, code) in _flag_keys(r))
        hits_bad = sum(1 for r in bad if (dimension, code) in _flag_keys(r))
        hits_review = sum(1 for r in review if (dimension, code) in _flag_keys(r))
        good_rate = _rate(hits_good, len(good))
        bad_rate = _rate(hits_bad, len(bad))
        precision = _rate(hits_bad, hits_bad + hits_good)
        rows.append(
            {
                "dimension": dimension,
                "code": code,
                "hits_good": hits_good,
                "hits_bad": hits_bad,
                "hits_review": hits_review,
                "n_good": len(good),
                "n_bad": len(bad),
                "good_false_positive_rate": good_rate,
                "bad_hit_rate": bad_rate,
                "precision": precision,
                "conflict": bool(good_rate is not None and bad_rate is not None and good_rate >= bad_rate),
            }
        )
    return rows


def _strata(records: list[dict[str, Any]], min_support: int, key: str) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        name = str(record.get(key, "") or "unknown")
        groups.setdefault(name, []).append(record)
    rows: list[dict[str, Any]] = []
    for name in sorted(groups):
        subset = groups[name]
        good = sum(1 for r in subset if r.get("label") == "good")
        bad = sum(1 for r in subset if r.get("label") == "bad")
        rows.append(
            {
                "key": name,
                "n": len(subset),
                "n_good": good,
                "n_bad": bad,
                "support_ok": (good + bad) >= min_support,
                "metrics": _binary_metrics(subset, {"reject"}),
            }
        )
    return rows


def _quantile_values(values: list[float], limit: int = 21) -> list[float]:
    ordered = sorted(set(values))
    if len(ordered) <= limit:
        return ordered
    result: list[float] = []
    for index in range(limit):
        pos = round(index * (len(ordered) - 1) / (limit - 1))
        result.append(ordered[pos])
    return result


def _threshold_sweep(records: list[dict[str, Any]], config: dict[str, dict[str, Any]], min_support: int) -> list[dict[str, Any]]:
    binary = [r for r in records if r.get("label") in ("good", "bad")]
    good = [r for r in binary if r["label"] == "good"]
    bad = [r for r in binary if r["label"] == "bad"]
    sweep: list[dict[str, Any]] = []
    for dimension, key, measure_name, direction in THRESHOLD_SPECS:
        default = (config.get(dimension) or {}).get(key)
        measured = [_measure(r, measure_name) for r in binary]
        values = [value for value in measured if value is not None]
        if not values:
            sweep.append(
                {
                    "dimension": dimension,
                    "threshold": key,
                    "measure": measure_name,
                    "direction": "below" if direction == "lt" else "above",
                    "default": default,
                    "supported": False,
                    "reason": "measure_missing",
                    "candidates": [],
                }
            )
            continue
        candidates = _quantile_values(values + ([float(default)] if isinstance(default, (int, float)) else []))
        rows = []
        for threshold in candidates:
            def triggered(record: dict[str, Any]) -> bool:
                value = _measure(record, measure_name)
                if value is None:
                    return False
                return value < threshold if direction == "lt" else value > threshold

            good_hit = sum(1 for r in good if triggered(r))
            bad_hit = sum(1 for r in bad if triggered(r))
            rows.append(
                {
                    "threshold": round(float(threshold), 6),
                    "good_triggered": good_hit,
                    "bad_triggered": bad_hit,
                    "good_trigger_rate": _rate(good_hit, len(good)),
                    "bad_trigger_rate": _rate(bad_hit, len(bad)),
                    "bad_recall": _rate(bad_hit, len(bad)),
                    "precision": _rate(bad_hit, good_hit + bad_hit),
                }
            )
        sweep.append(
            {
                "dimension": dimension,
                "threshold": key,
                "measure": measure_name,
                "direction": "below" if direction == "lt" else "above",
                "default": default,
                "supported": True,
                "candidates": rows,
            }
        )
    return sweep


def evaluate_reports(
    reports: list[Path],
    labels_path: Path,
    *,
    config_path: Path | None = None,
    splits: str | None = None,
    min_support: int = 5,
) -> dict[str, Any]:
    if not reports:
        raise ServiceError("至少需要一个 report.json", code="validation_error")
    if len(reports) > 100:
        raise ServiceError("report 数量超过上限 100", code="payload_too_large")
    if min_support < 1:
        raise ServiceError("min-support 必须 >= 1", code="validation_error")
    split_list = [part.strip() for part in (splits or "").split(",") if part.strip()]
    try:
        report_data = load_report_images(reports, require_nonempty=True)
        table, manifest_verified = load_labels_for_analysis(labels_path)
        joined = join_report_labels(table.rows, report_data, splits=split_list or None)
        config = load_config(config_path) if config_path else load_config(None)
    except ConfigError as exc:
        raise ServiceError(f"配置错误：{exc}", code="invalid_config") from exc
    except PromptAnalysisError as exc:
        code = exc.code if exc.code in (
            "empty_report", "missing_report", "invalid_report", "invalid_manifest",
            "missing_labels", "invalid_label", "read_error",
        ) else "validation_error"
        raise ServiceError(str(exc), code=code) from exc
    except Exception as exc:
        raise ServiceError(str(exc), code="validation_error") from exc

    records = []
    for record in joined["records"]:
        item = dict(record)
        item["label"] = normalize_label(record.get("label", ""))
        records.append(item)
    good = [r for r in records if r["label"] == "good"]
    bad = [r for r in records if r["label"] == "bad"]
    summary = _summary(records, joined, split_list or None, min_support)
    warnings: list[str] = list(report_data.get("warnings", []))
    if summary["sha_mismatch"]:
        warnings.append(f"标签与 report sha256 不一致：{summary['sha_mismatch']}")
    if summary["ambiguous"]:
        warnings.append(f"同名图片歧义：{summary['ambiguous']}")
    if len(good) + len(bad) < min_support:
        warnings.append(f"二分类样本不足：{len(good) + len(bad)} < {min_support}")
    source_rows = _strata(records, min_support, "source")
    split_rows = _strata(records, min_support, "split")
    for row in source_rows:
        if not row["support_ok"]:
            warnings.append(f"source 样本不足：{row['key']} n={row['n_good'] + row['n_bad']}")
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now(),
        "tool_version": __version__,
        "inputs": {
            "reports": [str(Path(path).resolve()) for path in reports],
            "labels": str(Path(labels_path).resolve()),
            "labels_manifest_verified": manifest_verified,
            "labels_revision": table.revision,
            "splits": split_list or None,
            "min_support": min_support,
            "config": str(Path(config_path).resolve()) if config_path else "",
            "config_hash": config_hash(config),
        },
        "summary": summary,
        "confusion": _confusion(records),
        "metrics": {
            "bad_detection_reject": _binary_metrics(records, {"reject"}),
            "bad_detection_reject_or_review": _binary_metrics(records, {"reject", "review"}),
            "good_keep": {
                "n_good": len(good),
                "kept": sum(1 for r in good if r.get("verdict") == "keep"),
                "rate": _rate(sum(1 for r in good if r.get("verdict") == "keep"), len(good)),
                "ci": _ci(sum(1 for r in good if r.get("verdict") == "keep"), len(good)),
            },
            "verdict_distribution": {
                verdict: {"count": count, "n": len(records), "rate": _rate(count, len(records)), **_ci(count, len(records))}
                for verdict, count in _verdict_counts(records).items()
            },
        },
        "flags": _flag_diagnostics(records),
        "strata": {"source": source_rows, "split": split_rows},
        "threshold_sweep": _threshold_sweep(records, config, min_support),
        "warnings": sorted(set(warnings)),
        "records": [
            {
                "filename": r["filename"],
                "label": r["label"],
                "source": r.get("source", ""),
                "split": r.get("split", ""),
                "verdict": r.get("verdict", ""),
                "flag_codes": r.get("flag_codes", []),
            }
            for r in records
        ],
    }


def _render_eval_tsv(result: dict[str, Any]) -> str:
    lines = ["section\tkey\tlabel\tverdict\tvalue\tn\twilson_low\twilson_high"]
    for label, counts in result["confusion"].items():
        for verdict in (*VERDICTS, "total"):
            lines.append(f"confusion\t{label}\t\t{verdict}\t{counts.get(verdict, 0)}\t{counts.get('total', 0)}\t\t")
    for name in ("bad_detection_reject", "bad_detection_reject_or_review"):
        metric = result["metrics"][name]
        lines.append(f"metric\t{name}\tbad_recall\t\t{metric['bad_recall']}\t{metric['n']}\t{metric['bad_recall_ci']['wilson_low']}\t{metric['bad_recall_ci']['wilson_high']}")
        lines.append(f"metric\t{name}\tbad_precision\t\t{metric['bad_precision']}\t{metric['n']}\t{metric['bad_precision_ci']['wilson_low']}\t{metric['bad_precision_ci']['wilson_high']}")
    good_keep = result["metrics"]["good_keep"]
    lines.append(f"metric\tgood_keep\trate\t\t{good_keep['rate']}\t{good_keep['n_good']}\t{good_keep['ci']['wilson_low']}\t{good_keep['ci']['wilson_high']}")
    for key, row in result["metrics"]["verdict_distribution"].items():
        lines.append(f"metric\tverdict_distribution\t{key}\t\t{row['rate']}\t{row['n']}\t{row['wilson_low']}\t{row['wilson_high']}")
    for row in result["flags"]:
        lines.append(f"flag\t{row['dimension']}.{row['code']}\tbad_hit_rate\t\t{row['bad_hit_rate']}\t{row['n_bad']}\t\t")
        lines.append(f"flag\t{row['dimension']}.{row['code']}\tgood_false_positive_rate\t\t{row['good_false_positive_rate']}\t{row['n_good']}\t\t")
        lines.append(f"flag\t{row['dimension']}.{row['code']}\tprecision\t\t{row['precision']}\t{row['hits_good'] + row['hits_bad']}\t\t")
    for group_key, rows in result["strata"].items():
        for row in rows:
            lines.append(f"stratum\t{group_key}:{row['key']}\tn_good\t\t{row['n_good']}\t{row['n']}\t\t")
            lines.append(f"stratum\t{group_key}:{row['key']}\tn_bad\t\t{row['n_bad']}\t{row['n']}\t\t")
    for sweep in result["threshold_sweep"]:
        if not sweep.get("supported"):
            continue
        for cand in sweep["candidates"]:
            lines.append(
                f"threshold\t{sweep['dimension']}.{sweep['threshold']}\tthreshold\t\t{cand['threshold']}\t{cand['good_triggered'] + cand['bad_triggered']}\t\t"
            )
            lines.append(
                f"threshold\t{sweep['dimension']}.{sweep['threshold']}\tprecision\t\t{cand['precision']}\t{cand['good_triggered'] + cand['bad_triggered']}\t\t"
            )
    return "\n".join(lines) + "\n"


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value) if value is not None else ""


def _render_eval_md(result: dict[str, Any]) -> str:
    summary = result["summary"]
    lines = [
        "# pattern-sieve 人工标签评估",
        "",
        f"- 样本：记录 {summary['records']}，good {summary['human_good']}，bad {summary['human_bad']}，review {summary['human_review']}，未标注 {summary['human_unlabeled']}",
        f"- 标签 manifest 校验：{result['inputs']['labels_manifest_verified']}",
        f"- config_hash：{result['inputs']['config_hash']}",
        "",
        "## 混淆矩阵（人工 × 机器）",
        "",
        "| 人工 | keep | review | reject | total |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for label in ("human_good", "human_bad", "human_review", "human_unlabeled"):
        row = result["confusion"][label]
        lines.append(f"| {label} | {row['keep']} | {row['review']} | {row['reject']} | {row['total']} |")
    metrics = result["metrics"]
    lines += [
        "",
        "## 指标",
        "",
        "| 指标 | 值 | n | Wilson 95% CI |",
        "| --- | ---: | ---: | --- |",
    ]
    for name in ("bad_detection_reject", "bad_detection_reject_or_review"):
        row = metrics[name]
        lines.append(f"| {name}.bad_recall | {_fmt(row['bad_recall'])} | {row['n']} | {_fmt(row['bad_recall_ci']['wilson_low'])} - {_fmt(row['bad_recall_ci']['wilson_high'])} |")
        lines.append(f"| {name}.bad_precision | {_fmt(row['bad_precision'])} | {row['n']} | {_fmt(row['bad_precision_ci']['wilson_low'])} - {_fmt(row['bad_precision_ci']['wilson_high'])} |")
    keep = metrics["good_keep"]
    lines.append(f"| good_keep.rate | {_fmt(keep['rate'])} | {keep['n_good']} | {_fmt(keep['ci']['wilson_low'])} - {_fmt(keep['ci']['wilson_high'])} |")
    lines += ["", "## 阈值 sweep", ""]
    for sweep in result["threshold_sweep"]:
        if not sweep.get("supported"):
            lines.append(f"- `{sweep['dimension']}.{sweep['threshold']}`：跳过（{sweep.get('reason', 'missing')}）")
            continue
        lines.append(f"- `{sweep['dimension']}.{sweep['threshold']}`（{sweep['measure']}，默认 {sweep['default']}）：候选 {len(sweep['candidates'])} 个")
    if result["warnings"]:
        lines += ["", "## 警告", ""] + [f"- {warning}" for warning in result["warnings"]]
    lines.append("")
    return "\n".join(lines)


def write_eval_outputs(result: dict[str, Any], out_dir: Path) -> dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out / "eval.json",
        "tsv": out / "eval.tsv",
        "md": out / "eval.md",
    }
    atomic_write_text(paths["json"], json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    atomic_write_text(paths["tsv"], _render_eval_tsv(result))
    atomic_write_text(paths["md"], _render_eval_md(result))
    return {key: str(value) for key, value in paths.items()}


@dataclass
class EvalRequest:
    reports: list[Path] = opt(cli="reports", help="一个或多个 report.json 路径。", path=True)
    labels: Path = opt(Path("annotation/labels.tsv"), cli="--labels", help="标签 TSV 路径。", path=True)
    config: Path | None = opt(None, cli="--config", help="可选 TOML 配置。", path=True)
    splits: str | None = opt(None, cli="--splits", help="逗号分隔 split 过滤。")
    min_support: int = opt(5, cli="--min-support", help="最小样本数。")
    out: Path = opt(Path("sieve-eval-out"), cli=("-o", "--out"), help="输出目录。", path=True, write=True)



def run_eval(
    request: EvalRequest,
    *,
    allow_roots: list[Path] | None = None,
    artifacts: ArtifactRegistry | None = None,
    register_artifacts: bool = False,
    job_id: str = "",
) -> dict[str, Any]:
    if len(request.reports) > 100:
        raise ServiceError("report 数量超过上限 100", code="payload_too_large")
    if request.min_support < 1:
        raise ServiceError("min-support 必须 >= 1", code="validation_error")
    reports = [ensure_within(path, allow_roots, label="报告路径") for path in request.reports]
    labels = ensure_within(request.labels, allow_roots, label="标签路径")
    config = ensure_within(request.config, allow_roots, label="配置文件") if request.config else None
    out = ensure_within(request.out, allow_roots, label="输出目录")
    result = evaluate_reports(reports, labels, config_path=config, splits=request.splits, min_support=request.min_support)
    paths = write_eval_outputs(result, out)
    registered: list[dict[str, Any]] = []
    if register_artifacts and artifacts is not None:
        registered = artifacts.register_files(
            [Path(paths["json"]), Path(paths["tsv"]), Path(paths["md"])],
            kind="eval-report",
            job_id=job_id,
            command="eval",
        )
    return {"exit_code": 0, "result": result, "files": paths, "artifacts": registered}
