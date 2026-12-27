from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import ConfigError, config_hash, load_config
from .errors import ServiceError
from .labels import LabelError, read_labels
from .models import ModelError, load_manifest, manifest_hash, model_status
from .service_common import ensure_within, opt
from .scanner import file_sha256


@dataclass
class DoctorRequest:
    root: Path = opt(Path("."), cli="--root", help="检查的根目录。", path=True)
    config: Path | None = opt(None, cli="--config", help="可选 TOML 配置。", path=True)
    strict: bool = opt(False, cli="--strict", help="warn 也返回非零退出码。")


def _check(name: str, status: str, message: str, suggestion: str = "", details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"name": name, "status": status, "message": message, "suggestion": suggestion, "details": details or {}}


def run_doctor(request: DoctorRequest, *, allow_roots: list[Path] | None = None) -> dict[str, Any]:
    root = ensure_within(request.root, allow_roots, label="检查目录")
    checks: list[dict[str, Any]] = []
    if sys.version_info >= (3, 10):
        checks.append(_check("python", "ok", f"Python {sys.version.split()[0]}"))
    else:
        checks.append(_check("python", "error", f"Python 版本过低：{sys.version.split()[0]}", "需要 Python 3.10+"))
    for module, label, required in (("PIL", "Pillow", True), ("numpy", "numpy", True), ("onnxruntime", "ML/OCR 运行时", False)):
        present = importlib.util.find_spec(module) is not None
        if present:
            checks.append(_check(label, "ok", f"已安装 {label}"))
        else:
            checks.append(_check(label, "error" if required else "warn", f"未安装 {label}", "pip install -e '.[dev]'" if required else "可选安装对应 extra"))

    config_path = request.config
    if config_path is None:
        candidate = root / "sieve.toml"
        if candidate.is_file():
            config_path = candidate
    try:
        if config_path:
            config_path = ensure_within(config_path, allow_roots, label="配置文件")
            cfg = load_config(config_path)
            checks.append(_check("config", "ok", f"配置合法：{config_path}，hash {config_hash(cfg)[:12]}", details={"path": str(config_path)}))
        else:
            cfg = load_config(None)
            checks.append(_check("config", "ok", "使用默认配置"))
    except (ConfigError, ServiceError) as exc:
        cfg = None
        checks.append(_check("config", "error", f"配置错误：{exc}", "检查 sieve.toml"))

    try:
        manifest = load_manifest()
        checks.append(_check("model_manifest", "ok", f"模型 manifest hash {manifest_hash()[:12]}", details={"models": len(manifest.get("models", {}))}))
        semantic_enabled = bool(cfg and (cfg.get("semantic") or {}).get("enabled"))
        if not semantic_enabled:
            checks.append(_check("models", "ok", "semantic 未启用，跳过模型文件哈希检查"))
        else:
            rows = model_status()
            missing = [row["model"] for row in rows if row["status"] == "missing"]
            bad = [row["model"] for row in rows if row["status"] == "bad"]
            if bad:
                checks.append(_check("models", "error", f"模型哈希校验失败：{', '.join(bad)}", "运行 sieve models verify 或重新 fetch"))
            elif missing:
                checks.append(_check("models", "warn", f"部分可选模型未下载：{', '.join(sorted(set(missing)))}", "需要时运行 sieve models fetch"))
            else:
                checks.append(_check("models", "ok", "模型文件齐全"))
    except (ModelError, OSError) as exc:
        checks.append(_check("models", "error", f"模型检查失败：{exc}", "运行 sieve models verify"))

    try:
        usage = shutil.disk_usage(root)
        free_mb = usage.free / (1024 * 1024)
        status = "ok" if free_mb >= 1024 else "warn"
        checks.append(_check("disk", status, f"剩余磁盘 {free_mb:.0f} MB", "清理磁盘空间" if status == "warn" else ""))
    except OSError as exc:
        checks.append(_check("disk", "warn", f"无法读取磁盘信息：{exc}"))

    labels_path = root / "annotation" / "labels.tsv"
    if not labels_path.is_file() and (root / "labels.tsv").is_file():
        labels_path = root / "labels.tsv"
    if labels_path.is_file():
        try:
            table = read_labels(labels_path)
            images_dir = labels_path.parent / "images"
            missing_images = []
            sha_mismatch = []
            for row in table.rows:
                filename = row.get("filename", "")
                if not filename:
                    continue
                image = images_dir / filename
                if not image.is_file():
                    missing_images.append(filename)
                    continue
                expected = row.get("sha256", "")
                if expected and file_sha256(image) != expected:
                    sha_mismatch.append(filename)
            if missing_images or sha_mismatch:
                checks.append(_check("annotation", "error", f"annotation 不一致：缺图 {len(missing_images)}，sha 不一致 {len(sha_mismatch)}", "运行 triage conflicts 检查并对账", details={"missing": missing_images[:20], "sha_mismatch": sha_mismatch[:20]}))
            else:
                checks.append(_check("annotation", "ok", f"labels {len(table.rows)} 行与 images sha 一致"))
        except (OSError, LabelError) as exc:
            checks.append(_check("annotation", "error", f"labels.tsv 检查失败：{exc}"))
    elif (root / "annotation").is_dir():
        checks.append(_check("annotation", "warn", "annotation 目录缺少 labels.tsv"))
    else:
        checks.append(_check("annotation", "ok", "未发现 annotation 工作区，跳过"))

    if os.access(root, os.R_OK):
        checks.append(_check("permissions", "ok", "根目录可读"))
    else:
        checks.append(_check("permissions", "error", f"根目录不可读：{root}"))
    try:
        import playwright  # noqa: F401

        browsers_path = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".local" / "share" / "playwright")))
        if browsers_path.is_dir():
            checks.append(_check("playwright", "ok", f"Playwright 可用，浏览器目录：{browsers_path}"))
        else:
            checks.append(_check("playwright", "warn", f"Playwright 已安装但浏览器目录缺失：{browsers_path}", "运行 python3 -m playwright install chromium"))
    except ImportError:
        checks.append(_check("playwright", "warn", "未安装 Playwright（可选，仅浏览器验收需要）", "pip install --user playwright"))

    errors = [item for item in checks if item["status"] == "error"]
    warnings = [item for item in checks if item["status"] == "warn"]
    status = "error" if errors else ("warn" if warnings else "ok")
    exit_code = 1 if errors or (request.strict and warnings) else 0
    return {"exit_code": exit_code, "status": status, "root": str(root), "config_hash": config_hash(cfg) if cfg else "", "checks": checks}
