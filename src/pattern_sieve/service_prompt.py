from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .errors import ServiceError
from .prompt_analysis import (
    PromptAnalysisError,
    build_prompt_report,
    compare_reports,
    write_compare_outputs,
    write_prompt_report_outputs,
)
from .prompt_variants import generate_variants
from .service_common import ensure_within, opt
from .workspace import ArtifactRegistry


@dataclass
class PromptReportRequest:
    reports: list[Path] = opt(cli="reports", help="一个或多个 report.json 路径。", path=True)
    labels: Path = opt(Path("annotation/labels.tsv"), cli="--labels", help="标签 TSV 路径。", path=True)
    out: Path = opt(Path("sieve-prompt-out"), cli=("-o", "--out"), help="输出目录。", path=True, write=True)
    min_support: int = opt(5, cli="--min-support", help="support 阈值。")
    splits: str | None = opt(None, cli="--splits", help="逗号分隔的 split 过滤。")


@dataclass
class PromptVariantsRequest:
    prompt_report: Path = opt(cli="--prompt-report", help="prompt-report.json 路径。", path=True)
    out: Path = opt(Path("sieve-variants-out"), cli=("-o", "--out"), help="输出目录。", path=True, write=True)
    base_prompt: str | None = opt(None, cli="--base-prompt", help="单条 base prompt。")
    base_file: Path | None = opt(None, cli="--base-file", help="每行一条 base prompt 文件。", path=True)
    max_base: int = opt(3, cli="--max-base", help="默认从报告中取前几个 good prompt。")
    overwrite: bool = opt(False, cli="--overwrite", help="允许覆盖已生成文件。", danger=True)


@dataclass
class CompareRequest:
    before: Path = opt(cli="before", help="before report.json。", path=True)
    after: Path = opt(cli="after", help="after report.json。", path=True)
    before_labels: Path | None = opt(None, cli="--before-labels", help="before 标签 TSV。", path=True)
    after_labels: Path | None = opt(None, cli="--after-labels", help="after 标签 TSV。", path=True)
    before_variants: Path | None = opt(None, cli="--before-variants", help="before variant-map.jsonl。", path=True)
    after_variants: Path | None = opt(None, cli="--after-variants", help="after variant-map.jsonl。", path=True)
    out: Path = opt(Path("sieve-compare-out"), cli=("-o", "--out"), help="输出目录。", path=True, write=True)


def _register_tree(registry: ArtifactRegistry | None, paths: list[Path], out: Path, *, kind: str, job_id: str = "", command: str = "") -> list[dict[str, Any]]:
    if registry is None:
        return []
    return registry.register_files(
        paths,
        kind=kind,
        job_id=job_id,
        command=command,
        name_resolver=lambda path: path.resolve().relative_to(out.resolve()).as_posix() if out.resolve() in path.resolve().parents else path.name,
    )


def run_prompt_report(
    request: PromptReportRequest,
    *,
    allow_roots: list[Path] | None = None,
    artifacts: ArtifactRegistry | None = None,
    register_artifacts: bool = False,
    job_id: str = "",
    progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    if len(request.reports) > 100:
        raise ServiceError("report 数量超过上限 100", code="payload_too_large")
    reports = [ensure_within(path, allow_roots, label="报告路径") for path in request.reports]
    labels = ensure_within(request.labels, allow_roots, label="标签路径")
    out = ensure_within(request.out, allow_roots, label="输出目录")
    try:
        result = build_prompt_report(
            reports,
            labels,
            min_support=request.min_support,
            splits=request.splits,
            progress=progress,
            should_cancel=should_cancel,
        )
        if should_cancel and should_cancel():
            raise ServiceError("分析已取消", code="service_failed")
        paths = write_prompt_report_outputs(result, out)
    except PromptAnalysisError as exc:
        raise ServiceError(str(exc), code=exc.code if exc.code in ("invalid_manifest", "missing_labels", "missing_report", "invalid_report", "empty_report") else "validation_error") from exc
    registered = _register_tree(
        artifacts if register_artifacts else None,
        [Path(paths["json"]), Path(paths["tsv"]), Path(paths["md"])],
        out,
        kind="prompt-report",
        job_id=job_id,
        command="prompt-report",
    ) if register_artifacts else []
    return {
        "exit_code": 0,
        "summary": result["summary"],
        "baseline": result["baseline"],
        "report": result,
        "files": paths,
        "artifacts": registered,
    }


def run_prompt_variants(
    request: PromptVariantsRequest,
    *,
    allow_roots: list[Path] | None = None,
    artifacts: ArtifactRegistry | None = None,
    register_artifacts: bool = False,
) -> dict[str, Any]:
    if request.base_prompt and len(request.base_prompt) > 20000:
        raise ServiceError("base-prompt 过长（上限 20000 字符）", code="payload_too_large")
    report_path = ensure_within(request.prompt_report, allow_roots, label="prompt-report 路径")
    out = ensure_within(request.out, allow_roots, label="输出目录")
    base_file = ensure_within(request.base_file, allow_roots, label="base-file 路径") if request.base_file else None
    try:
        result = generate_variants(
            report_path,
            out,
            base_prompt=request.base_prompt,
            base_file=base_file,
            max_base=request.max_base,
            overwrite=request.overwrite,
        )
    except PromptAnalysisError as exc:
        raise ServiceError(str(exc), code=exc.code if exc.code in ("output_not_empty", "missing_prompt_report", "invalid_prompt_report", "missing_base_file", "empty_base_file", "no_base_prompt") else "validation_error") from exc
    files = [Path(result["manifest"]), Path(result.get("variant_map", result["manifest"]).replace("variants.jsonl", "variant-map.jsonl")), Path(result["variants_tsv"]), Path(result["readme"]), Path(result["suggested_commands"])] + [Path(path) for path in result["files"]]
    registered = _register_tree(
        artifacts if register_artifacts else None,
        files,
        out,
        kind="prompt-variant",
        command="prompt-variants",
    ) if register_artifacts else []
    return {"exit_code": 0, **{key: value for key, value in result.items() if key != "entries"}, "artifacts": registered}


def run_compare(
    request: CompareRequest,
    *,
    allow_roots: list[Path] | None = None,
    artifacts: ArtifactRegistry | None = None,
    register_artifacts: bool = False,
) -> dict[str, Any]:
    before = ensure_within(request.before, allow_roots, label="before 报告")
    after = ensure_within(request.after, allow_roots, label="after 报告")
    before_labels = ensure_within(request.before_labels, allow_roots, label="before 标签") if request.before_labels else None
    after_labels = ensure_within(request.after_labels, allow_roots, label="after 标签") if request.after_labels else None
    before_variants = ensure_within(request.before_variants, allow_roots, label="before variant-map") if request.before_variants else None
    after_variants = ensure_within(request.after_variants, allow_roots, label="after variant-map") if request.after_variants else None
    out = ensure_within(request.out, allow_roots, label="输出目录")
    try:
        result = compare_reports(before, after, before_labels=before_labels, after_labels=after_labels, before_variants=before_variants, after_variants=after_variants)
        paths = write_compare_outputs(result, out)
    except PromptAnalysisError as exc:
        raise ServiceError(str(exc), code=exc.code if exc.code in ("empty_report", "missing_report", "invalid_report", "invalid_manifest", "missing_labels") else "validation_error") from exc
    registered = _register_tree(
        artifacts if register_artifacts else None,
        [Path(paths["json"]), Path(paths["tsv"]), Path(paths["md"])],
        out,
        kind="compare",
        command="compare",
    ) if register_artifacts else []
    return {"exit_code": 0, "result": result, "files": paths, "artifacts": registered}
