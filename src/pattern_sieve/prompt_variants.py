from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from .prompt_analysis import PromptAnalysisError, atomic_write_text
from .prompt_meta import split_segments

TRANSFORM_ORDER = (
    "baseline",
    "drop_repeat_pattern",
    "negatives_to_negative",
    "drop_dense_motifs",
    "keep_good_fields",
)
REPEAT_PHRASES = {
    "repeating graphic pattern",
    "repeatable",
    "flat textile print",
    "seamless repeat",
}
DENSE_TOKENS = ("tiny", "micro", "dots", "plaid", "checkerboard")
NEGATIVE_RE = re.compile(r"^(no|without|not)\b")
DENSE_RE = re.compile(r"\b(" + "|".join(DENSE_TOKENS) + r")\b")
LOW_GOOD_MARGIN = 0.15


def _is_negative(segment: str) -> bool:
    return bool(NEGATIVE_RE.match(segment)) or segment == "border-free"


def _has_dense_token(segment: str) -> bool:
    return bool(DENSE_RE.search(segment))


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            output.append(value)
    return output


def parse_base_line(line: str) -> tuple[str, str]:
    text = line.strip()
    if "||" in text:
        positive, negative = text.split("||", 1)
        return positive.strip(), negative.strip()
    return text, ""


def load_prompt_report(path: Path | str) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        raise PromptAnalysisError(f"找不到 prompt-report.json：{path}", code="missing_prompt_report")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PromptAnalysisError(f"无法读取 prompt-report.json：{exc}", code="invalid_prompt_report") from exc
    if not isinstance(report, dict) or "groups" not in report or "baseline" not in report:
        raise PromptAnalysisError("prompt-report.json 缺少 groups 或 baseline", code="invalid_prompt_report")
    return report


def select_bases(
    report: dict[str, Any],
    *,
    base_prompt: str | None = None,
    base_file: Path | str | None = None,
    max_base: int = 3,
) -> list[dict[str, str]]:
    if max_base < 1:
        raise PromptAnalysisError("max-base 必须 >= 1", code="invalid_max_base")
    if sum(1 for value in (base_prompt, base_file) if value) > 1:
        raise PromptAnalysisError("--base-prompt 与 --base-file 只能提供一个", code="invalid_base_source")
    bases: list[dict[str, str]] = []
    if base_prompt:
        positive, negative = parse_base_line(base_prompt)
        if not split_segments(positive):
            raise PromptAnalysisError("base prompt 为空", code="invalid_base_prompt")
        bases.append({"positive": positive, "negative": negative, "source": "base-prompt"})
    elif base_file:
        path = Path(base_file)
        if not path.is_file():
            raise PromptAnalysisError(f"找不到 base-file：{path}", code="missing_base_file")
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise PromptAnalysisError(f"无法读取 base-file：{exc}", code="invalid_base_file") from exc
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            positive, negative = parse_base_line(stripped)
            if split_segments(positive):
                bases.append({"positive": positive, "negative": negative, "source": f"base-file:{path}"})
        if not bases:
            raise PromptAnalysisError("base-file 中没有可用 prompt", code="empty_base_file")
    else:
        candidates = report.get("base_prompt_candidates") or []
        for candidate in candidates[:max_base]:
            if isinstance(candidate, dict):
                prompt = str(candidate.get("prompt", "") or "")
            else:
                prompt = str(candidate or "")
            if prompt and split_segments(prompt):
                bases.append({"positive": prompt, "negative": "", "source": "prompt-report"})
        if not bases:
            raise PromptAnalysisError("prompt-report 中没有可用的 good prompt，可用 --base-prompt 或 --base-file 指定", code="no_base_prompt")
    return bases


def low_good_targets(report: dict[str, Any]) -> set[str]:
    baseline = (report.get("baseline") or {}).get("good_rate")
    targets: set[str] = set()
    for kind in ("fields", "phrases"):
        for group in (report.get("groups") or {}).get(kind, []):
            if not isinstance(group, dict):
                continue
            if not group.get("support_ok"):
                continue
            rate = group.get("good_rate")
            if baseline is None or rate is None:
                continue
            if rate <= baseline - LOW_GOOD_MARGIN:
                key = str(group.get("key", ""))
                value = key.split(":", 1)[1] if kind == "fields" and ":" in key else key
                if value:
                    targets.add(value)
    for suggestion in report.get("rewrite_suggestions") or []:
        if isinstance(suggestion, dict) and suggestion.get("kind") == "remove_phrase":
            target = str(suggestion.get("target", "") or "")
            if target:
                targets.add(target)
    return targets


def apply_transform(
    name: str,
    positive_segments: list[str],
    negative_segments: list[str],
    *,
    low_targets: set[str],
    baseline_rate: float | None,
) -> tuple[list[str], list[str], list[dict[str, Any]], str | None]:
    if name == "baseline":
        return list(positive_segments), list(negative_segments), [], None
    edits: list[dict[str, Any]] = []
    remaining = list(positive_segments)
    negative = list(negative_segments)
    if name == "drop_repeat_pattern":
        removed = [segment for segment in remaining if segment in REPEAT_PHRASES]
        if not removed:
            return remaining, negative, edits, "no_matching_segments"
        remaining = [segment for segment in remaining if segment not in REPEAT_PHRASES]
        edits.append({"action": "remove", "segments": removed, "reason": "repeat pattern phrase"})
    elif name == "negatives_to_negative":
        moved = [segment for segment in remaining if _is_negative(segment)]
        if not moved:
            return remaining, negative, edits, "no_negative_segments"
        remaining = [segment for segment in remaining if not _is_negative(segment)]
        negative = _dedupe(moved + negative)
        edits.append({"action": "move_to_negative", "segments": moved, "reason": "negative constraint in positive prompt"})
    elif name == "drop_dense_motifs":
        removed = [segment for segment in remaining if _has_dense_token(segment)]
        if not removed:
            return remaining, negative, edits, "no_dense_motif_segments"
        remaining = [segment for segment in remaining if not _has_dense_token(segment)]
        edits.append({"action": "remove", "segments": removed, "reason": "dense/micro motif phrase"})
    elif name == "keep_good_fields":
        if baseline_rate is None:
            return remaining, negative, edits, "no_baseline_rate"
        removed = [segment for segment in remaining if segment in low_targets]
        if not removed:
            return remaining, negative, edits, "no_low_good_segments"
        remaining = [segment for segment in remaining if segment not in low_targets]
        edits.append({"action": "remove", "segments": removed, "reason": "low good-rate evidence"})
    else:
        raise PromptAnalysisError(f"未知变体：{name}", code="invalid_variant")
    return remaining, negative, edits, None


def _variant_readme() -> str:
    return "\n".join(
        [
            "# 提示词变体实验组",
            "",
            "由 `sieve prompt-variants` 基于 prompt-report 生成，只生成提示词文件，不自动生成图片。",
            "",
            "## 组别",
            "",
            "- `baseline`：原始提示词。",
            "- `drop_repeat_pattern`：删除 `repeating graphic pattern` / `repeatable` / `flat textile print` / `seamless repeat`。",
            "- `negatives_to_negative`：把 `no ...` / `without ...` / `not ...` / `border-free` 从正向移到反向提示。",
            "- `drop_dense_motifs`：删除含 `tiny` / `micro` / `dots` / `plaid` / `checkerboard` 的片段。",
            "- `keep_good_fields`：按分析结果删除明确低 good 率的片段。",
            "",
            "## 使用",
            "",
            "- 每个 `prompts/<base_id>/<nn>_<variant>.txt` 是一行 `正向 || 反向`，供 `image-creator --prompt-file` 读取。",
            "- 按变体分目录生成图片，并在后续人工标注时记录 variant 归属（例如在 source 或工作目录名中体现）。",
            "- 用 `sieve scan` 扫描新图、T12 工作台标注，再用 `sieve compare --before-labels ... --after-labels ...` 对比人工 good 率。",
            "- `variants.jsonl` / `variants.tsv` 记录每个变体的编辑明细与输出文件；跳过项也有记录。",
            "- 这只是探索性实验，需 3 到 4 组、每组 30 到 50 张的受控批次和人工标注验证。",
            "",
        ]
    )


def _suggested_commands(out: Path, manifest: list[dict[str, Any]]) -> str:
    lines = ["# 建议命令模板，不自动执行；输出目录/seed 等参数由用户填写"]
    for entry in manifest:
        if entry["status"] != "written":
            continue
        prompt_file = out.resolve() / entry["output_file"]
        lines.append(f'image-creator --prompt-file "{prompt_file}"  # {entry["base_id"]}/{entry["variant"]}')
    lines.append("")
    return "\n".join(lines)


def generate_variants(
    report_path: Path | str,
    out_dir: Path | str,
    *,
    base_prompt: str | None = None,
    base_file: Path | str | None = None,
    max_base: int = 3,
    overwrite: bool = False,
) -> dict[str, Any]:
    report = load_prompt_report(report_path)
    bases = select_bases(report, base_prompt=base_prompt, base_file=base_file, max_base=max_base)
    baseline_rate = (report.get("baseline") or {}).get("good_rate")
    low_targets = low_good_targets(report)
    out = Path(out_dir)
    if out.exists():
        if not out.is_dir():
            raise PromptAnalysisError(f"输出路径不是目录：{out}", code="output_not_directory")
        existing = list(out.iterdir())
        if existing and not overwrite:
            raise PromptAnalysisError(
                f"输出目录非空：{out}；如需只覆盖已生成文件请加 --overwrite",
                code="output_not_empty",
            )
    manifest: list[dict[str, Any]] = []
    seen_pairs: dict[tuple[tuple[str, ...], tuple[str, ...]], str] = {}
    files_to_write: dict[str, str] = {}
    for base_index, base in enumerate(bases, start=1):
        base_id = f"{base_index:02d}"
        base_hash = hashlib.sha256(f"{base['positive']}\n{base['negative']}".encode("utf-8")).hexdigest()[:10]
        positive_segments = split_segments(base["positive"])
        negative_segments = split_segments(base["negative"]) if base["negative"] else []
        for transform_index, transform in enumerate(TRANSFORM_ORDER, start=1):
            new_positive, new_negative, edits, reason = apply_transform(
                transform,
                positive_segments,
                negative_segments,
                low_targets=low_targets,
                baseline_rate=baseline_rate,
            )
            if reason is None and not new_positive:
                reason = "empty_positive"
            pair = (tuple(new_positive), tuple(new_negative))
            entry_id = f"{base_id}/{transform_index:02d}_{transform}"
            variant_id = f"v1-{base_hash}-{transform}"
            if reason is None and pair in seen_pairs:
                reason = f"duplicate_of:{seen_pairs[pair]}"
            output_file = ""
            if reason is None:
                seen_pairs[pair] = entry_id
                output_rel = f"prompts/{base_id}/{transform_index:02d}_{transform}.txt"
                output_file = output_rel
                files_to_write[output_rel] = ", ".join(new_positive) + " || " + ", ".join(new_negative) + "\n"
            prompt_text = ", ".join(new_positive) + " || " + ", ".join(new_negative)
            prompt_hash = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
            manifest.append(
                {
                    "schema_version": 1,
                    "variant_id": variant_id,
                    "base_id": base_id,
                    "variant": transform,
                    "prompt_hash": prompt_hash,
                    "prompt_file_sha256": hashlib.sha256(files_to_write[output_rel].encode("utf-8")).hexdigest() if output_file else "",
                    "status": "written" if reason is None else "skipped",
                    "reason": reason or "",
                    "source_report": str(Path(report_path).resolve()),
                    "source_prompt": base["positive"],
                    "positive": ", ".join(new_positive),
                    "negative": ", ".join(new_negative),
                    "edits": edits,
                    "output_file": output_file,
                }
            )

    def write_tree(target: Path) -> None:
        target.mkdir(parents=True, exist_ok=True)
        for relative, content in files_to_write.items():
            atomic_write_text(target / relative, content)
        manifest_text = "\n".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in manifest) + "\n"
        atomic_write_text(target / "variants.jsonl", manifest_text)
        variant_map = []
        for item in manifest:
            if item["status"] != "written":
                continue
            variant_map.append(
                {
                    "schema_version": 1,
                    "variant_id": item["variant_id"],
                    "prompt_file": item["output_file"],
                    "prompt_file_sha256": item["prompt_file_sha256"],
                    "prompt_hash": item["prompt_hash"],
                    "positive": item["positive"],
                    "negative": item["negative"],
                    "filename": "",
                    "sha256": "",
                    "source": "",
                }
            )
        atomic_write_text(
            target / "variant-map.jsonl",
            "\n".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in variant_map) + ("\n" if variant_map else ""),
        )
        tsv_lines = ["base_id\tvariant\tstatus\treason\tpositive\tnegative\tedits_json\toutput_file"]
        for item in manifest:
            tsv_lines.append(
                "\t".join(
                    [
                        item["base_id"],
                        item["variant"],
                        item["status"],
                        item["reason"],
                        item["positive"].replace("\t", " "),
                        item["negative"].replace("\t", " "),
                        json.dumps(item["edits"], ensure_ascii=False, separators=(",", ":")),
                        item["output_file"],
                    ]
                )
            )
        atomic_write_text(target / "variants.tsv", "\n".join(tsv_lines) + "\n")
        atomic_write_text(target / "README.md", _variant_readme())
        atomic_write_text(target / "suggested-commands.txt", _suggested_commands(out, manifest))

    if out.exists() and overwrite:
        write_tree(out)
    else:
        if out.exists():
            out.rmdir()
        out.parent.mkdir(parents=True, exist_ok=True)
        temp = out.parent / f".{out.name}.tmp-{uuid.uuid4().hex[:8]}"
        temp.mkdir(parents=True)
        try:
            write_tree(temp)
            temp.rename(out)
        except Exception:
            shutil.rmtree(temp, ignore_errors=True)
            raise
    written = [item for item in manifest if item["status"] == "written"]
    skipped = [item for item in manifest if item["status"] != "written"]
    return {
        "out_dir": str(out),
        "bases": len(bases),
        "written": len(written),
        "skipped": len(skipped),
        "files": [str(out / item["output_file"]) for item in written],
        "manifest": str(out / "variants.jsonl"),
        "variant_map": str(out / "variant-map.jsonl"),
        "variants_tsv": str(out / "variants.tsv"),
        "readme": str(out / "README.md"),
        "suggested_commands": str(out / "suggested-commands.txt"),
        "entries": manifest,
    }
