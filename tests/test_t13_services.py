from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from pattern_sieve.errors import ServiceError
from pattern_sieve.service_apply import ApplyRequest, execute_apply, preview_apply
from pattern_sieve.service_common import parse_request
from pattern_sieve.service_models import (
    ModelsFetchRequest,
    ModelsRequest,
    fetch_models_service,
    list_models_service,
    verify_models_service,
    validate_mirror,
)
from pattern_sieve.service_prompt import CompareRequest, PromptReportRequest, PromptVariantsRequest, run_compare, run_prompt_report, run_prompt_variants
from pattern_sieve.service_scan import ScanRequest, run_scan, scan_config_preview
from pattern_sieve.workspace import ArtifactRegistry, OperationLock

from . import fixtures as fx


def make_report(tmp_path: Path, images: list[tuple[Path, str, str]]) -> Path:
    payload = {
        "schema_version": 1,
        "images": [
            {
                "path": str(path),
                "rel_path": path.name,
                "sha256": sha,
                "verdict": verdict,
                "meta": {"prompt_full": f"flat print, sparse layout, {path.stem}", "prompt_base": None, "fields": {}},
                "results": [{"dimension": "layout", "measures": {"edge_density": 2.0}, "flags": []}],
            }
            for path, sha, verdict in images
        ],
    }
    report = tmp_path / "report.json"
    report.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return report


def test_parse_request_coercion_and_field_errors():
    request = parse_request(
        ScanRequest,
        {"root": "/tmp/images", "out": "/tmp/out", "only_failed": "true", "quiet": "0"},
    )
    assert isinstance(request.root, Path)
    assert request.only_failed is True and request.quiet is False
    with pytest.raises(ServiceError) as info:
        parse_request(ScanRequest, {"root": "", "out": 3})
    assert info.value.code == "validation_error"
    assert "root" in info.value.field_errors and "out" in info.value.field_errors
    with pytest.raises(ServiceError) as info:
        parse_request(ScanRequest, {"root": "/tmp/images", "unknown": 1})
    assert info.value.code == "validation_error"


def test_operation_lock_shared_exclusive_busy(tmp_path: Path):
    root = tmp_path / "workspace"
    (root / "meta").mkdir(parents=True)
    with OperationLock(root, mode="exclusive", blocking=False):
        with pytest.raises(ServiceError) as info:
            with OperationLock(root, mode="shared", blocking=False):
                pass
        assert info.value.code == "workspace_busy"
        assert info.value.http_status == 409
    with OperationLock(root, mode="shared", blocking=False):
        with OperationLock(root, mode="shared", blocking=False):
            pass


def test_artifact_registry_register_get_missing_modified_and_retention(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "meta").mkdir(parents=True)
    out = root / "out"
    out.mkdir()
    first = out / "report.json"
    first.write_text('{"a":1}', encoding="utf-8")
    nested = out / "prompts" / "01"
    nested.mkdir(parents=True)
    prompt = nested / "01_baseline.txt"
    prompt.write_text("flat print || \n", encoding="utf-8")
    registry = ArtifactRegistry(root, allow_roots=[root], max_entries=2, max_jobs=10)
    entries = registry.register_files([first, prompt], kind="test", name_resolver=lambda path: path.relative_to(out).as_posix())
    assert len(entries) == 2
    loaded = registry.get(entries[0]["id"], "report.json")
    assert loaded["path_obj"] == first.resolve()
    assert registry.get(entries[1]["id"], "prompts/01/01_baseline.txt")["name"] == "prompts/01/01_baseline.txt"
    with pytest.raises(ServiceError) as info:
        registry.get(entries[0]["id"], "wrong-name")
    assert info.value.code == "artifact_missing"
    first.write_text('{"a":2}', encoding="utf-8")
    with pytest.raises(ServiceError) as info:
        registry.get(entries[0]["id"])
    assert info.value.code == "artifact_missing"
    first.unlink()
    with pytest.raises(ServiceError):
        registry.get(entries[1]["id"]) if False else registry.get(entries[0]["id"])
    # corrupt registry tolerated and rewritten
    (root / "meta" / "artifacts.json").write_text("{broken", encoding="utf-8")
    assert registry._load()["artifacts"] == []
    extra = out / "other.txt"
    extra.write_text("x", encoding="utf-8")
    new_entries = registry.register_files([extra], kind="test")
    assert len(new_entries) == 1


def test_scan_service_config_preview_and_scan(tmp_path: Path):
    root = tmp_path / "images"
    root.mkdir()
    fx.save_png(fx.patterned_with_two_colors(), root / "a.png")
    preview = scan_config_preview(config_text="[semantic]\nenabled = true\n", allow_roots=[tmp_path])
    assert preview["source"] == "text" and len(preview["config_hash"]) == 64
    default_preview = scan_config_preview(allow_roots=[tmp_path])
    assert default_preview["source"] == "default"
    out = tmp_path / "out"
    print_only = run_scan(ScanRequest(root=root, out=out, print_config=True))
    assert print_only["print_config"] is True
    assert not out.exists()
    with pytest.raises(ServiceError) as info:
        scan_config_preview(config_text="[bad]\nx=1", allow_roots=[tmp_path])
    assert info.value.code == "invalid_config"
    result = run_scan(ScanRequest(root=root, out=out), allow_roots=[tmp_path])
    assert result["exit_code"] == 0 and result["total"] == 1
    assert (out / "report.json").is_file() and (out / "review.html").is_file()
    with pytest.raises(ServiceError) as info:
        run_scan(ScanRequest(root=root, out=root / "inside"), allow_roots=[tmp_path])
    assert info.value.code == "invalid_path"
    with pytest.raises(ServiceError) as info:
        run_scan(ScanRequest(root=root, out=tmp_path / "outside"), allow_roots=[tmp_path / "other"])
    assert info.value.code == "path_not_allowed"


def test_apply_service_preview_commit_drift_and_source_validation(tmp_path: Path):
    src = tmp_path / "images"
    src.mkdir()
    img = fx.save_png(fx.solid(), src / "bad.png")
    import hashlib

    sha = hashlib.sha256(img.read_bytes()).hexdigest()
    report = make_report(tmp_path, [(img, sha, "reject")])
    dest = tmp_path / "dest"
    request = ApplyRequest(report=report, dest=dest, verdict="both", yes=False)
    preview = preview_apply(request, allow_roots=[tmp_path])
    assert preview["dry_run"] is True and len(preview["moves"]) == 1
    assert not dest.exists() and img.is_file()
    # No yes -> execute returns preview
    dry = execute_apply(request, allow_roots=[tmp_path])
    assert dry["dry_run"] is True and not dest.exists()
    # Commit with plan_hash
    commit_request = ApplyRequest(
        report=report,
        dest=dest,
        verdict="both",
        yes=True,
        plan_hash=preview["plan_hash"],
        timestamp=preview["timestamp"],
    )
    committed = execute_apply(commit_request, allow_roots=[tmp_path])
    assert committed["moved"] == 1 and not img.exists()
    assert Path(committed["mapping"]).is_file()
    # Plan drift: preview then alter report before commit
    src2 = tmp_path / "images2"
    src2.mkdir()
    img2 = fx.save_png(fx.solid(), src2 / "bad2.png")
    sha2 = hashlib.sha256(img2.read_bytes()).hexdigest()
    report2 = make_report(tmp_path / "r2", [(img2, sha2, "reject")]) if False else None
    # make_report uses tmp_path/report.json; use separate directory
    sub = tmp_path / "r2dir"
    sub.mkdir()
    report2 = make_report(sub, [(img2, sha2, "reject")])
    dest2 = tmp_path / "dest2"
    p2 = preview_apply(ApplyRequest(report=report2, dest=dest2, verdict="both"), allow_roots=[tmp_path])
    report2.write_text(report2.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ServiceError) as info:
        execute_apply(
            ApplyRequest(report=report2, dest=dest2, verdict="both", yes=True, plan_hash=p2["plan_hash"], timestamp=p2["timestamp"]),
            allow_roots=[tmp_path],
        )
    assert info.value.code == "plan_drift"
    # source outside allowed root rejected
    with pytest.raises(ServiceError) as info:
        preview_apply(ApplyRequest(report=report2, dest=dest2, verdict="both"), allow_roots=[sub])
    assert info.value.code == "path_not_allowed"


def test_models_service_validation_and_filtered_list(tmp_path: Path):
    assert validate_mirror("https://hf-mirror.com") == "https://hf-mirror.com"
    assert validate_mirror("http://127.0.0.1:8080/mirror") == "http://127.0.0.1:8080/mirror"
    for bad in ("ftp://example.com", "https://user:pass@example.com", "http://169.254.169.254/x", "http://metadata.google.internal/x"):
        with pytest.raises(ServiceError) as info:
            validate_mirror(bad)
        assert info.value.code == "invalid_request"
    empty = tmp_path / "models"
    empty.mkdir()
    result = list_models_service(ModelsRequest(only="clip_vit_b32_quantized", model_dir=empty), allow_roots=[tmp_path])
    assert result["exit_code"] == 0 and result["models"]
    assert all(row["status"] == "missing" for row in result["models"])
    verified = verify_models_service(ModelsRequest(only="clip_vit_b32_quantized", model_dir=empty), allow_roots=[tmp_path])
    assert verified["exit_code"] == 1 and verified["errors"]
    with pytest.raises(ServiceError) as info:
        list_models_service(ModelsRequest(model_dir=tmp_path / "outside"), allow_roots=[empty])
    assert info.value.code == "path_not_allowed"
    with pytest.raises(ServiceError) as info:
        fetch_models_service(ModelsFetchRequest(model_dir=empty), require_confirm=True, allow_roots=[tmp_path])
    assert info.value.code == "confirmation_required"


def test_prompt_services_and_artifact_registration(tmp_path: Path):
    root = tmp_path / "annotation"
    (root / "images").mkdir(parents=True)
    fx.save_png(fx.patterned_with_two_colors(), root / "images" / "a.png")
    fx.save_png(fx.gradient(), root / "images" / "b.png")
    import hashlib

    rows = []
    images = []
    for name, label in (("a.png", "good"), ("b.png", "bad")):
        path = root / "images" / name
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(f"{name}\t{label}\t\tsrc\timages/{name}\tbaseline-161\treview\t{sha}")
        images.append((path, sha, "keep" if label == "good" else "reject"))
    (root / "labels.tsv").write_text(
        "filename\tlabel\tnote\tsource\tlocation\tsplit\tsieve_verdict\tsha256\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )
    report_dir = tmp_path / "r"
    report_dir.mkdir()
    report = make_report(report_dir, images)
    registry = ArtifactRegistry(root, allow_roots=[tmp_path])
    out = tmp_path / "prompt-out"
    result = run_prompt_report(
        PromptReportRequest(reports=[report], labels=root / "labels.tsv", out=out, min_support=1),
        allow_roots=[tmp_path],
        artifacts=registry,
        register_artifacts=True,
    )
    assert result["exit_code"] == 0 and len(result["artifacts"]) == 3
    assert all(registry.get(item["id"])["kind"] == "prompt-report" for item in result["artifacts"])
    # variants
    vout = tmp_path / "variants"
    variants = run_prompt_variants(
        PromptVariantsRequest(
            prompt_report=out / "prompt-report.json",
            out=vout,
            max_base=1,
            base_prompt="flat print, no shadow, repeating graphic pattern",
        ),
        allow_roots=[tmp_path],
        artifacts=registry,
        register_artifacts=True,
    )
    assert variants["exit_code"] == 0 and variants["written"] >= 2
    assert variants["artifacts"]
    # compare
    cmp = run_compare(
        CompareRequest(before=report, after=report, out=tmp_path / "cmp"),
        allow_roots=[tmp_path],
        artifacts=registry,
        register_artifacts=True,
    )
    assert cmp["exit_code"] == 0 and len(cmp["artifacts"]) == 3
    with pytest.raises(ServiceError):
        run_compare(CompareRequest(before=report, after=tmp_path / "missing.json", out=tmp_path / "cmp2"), allow_roots=[tmp_path])
