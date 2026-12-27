from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import urllib.request
from pathlib import Path
from typing import Any, Callable

MANIFEST_PATH = Path(__file__).with_name("model_manifest.json")


class ModelError(RuntimeError):
    pass


class ModelCancelled(ModelError):
    pass


_STATUS_SHA_CACHE: dict[tuple[str, int, int], str] = {}


def cached_sha256(path: Path, *, fresh: bool = False) -> str:
    if not fresh:
        try:
            stat = path.stat()
        except OSError:
            stat = None
        if stat is not None:
            key = (str(path), stat.st_size, stat.st_mtime_ns)
            cached = _STATUS_SHA_CACHE.get(key)
            if cached is not None:
                return cached
    digest = sha256_file(path)
    try:
        stat = path.stat()
        _STATUS_SHA_CACHE[(str(path), stat.st_size, stat.st_mtime_ns)] = digest
    except OSError:
        pass
    return digest


def load_manifest() -> dict[str, Any]:
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ModelError(f"找不到模型清单：{MANIFEST_PATH}") from exc
    except json.JSONDecodeError as exc:
        raise ModelError(f"模型清单不是合法 JSON：{exc}") from exc


def manifest_hash() -> str:
    try:
        return hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest()
    except FileNotFoundError:
        return ""


def cache_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "pattern-sieve" / "models"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _select_models(manifest: dict[str, Any], only: str | None) -> dict[str, dict[str, Any]]:
    models = manifest.get("models", {})
    if not only or only in ("all", "ml"):
        return dict(models)
    keys: list[str] = []
    for token in [part.strip() for part in only.split(",") if part.strip()]:
        if token == "clip":
            keys.extend(name for name, entry in models.items() if entry.get("kind") == "clip")
        elif token == "ocr":
            keys.extend(name for name, entry in models.items() if str(entry.get("kind", "")).startswith("ocr"))
        elif token in models:
            keys.append(token)
        else:
            matched = [name for name in models if token in name]
            if not matched:
                raise ModelError(f"未知模型筛选：{token}")
            keys.extend(matched)
    return {name: models[name] for name in dict.fromkeys(keys)}


@contextlib.contextmanager
def _file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+")
    try:
        try:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        yield
    finally:
        try:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except (ImportError, OSError):
            pass
        handle.close()


def _candidate_urls(spec: dict[str, Any], mirror: str | None) -> list[str]:
    urls: list[str] = []
    if spec.get("mirror_url"):
        urls.append(spec["mirror_url"])
    if spec.get("url"):
        urls.append(spec["url"])
    if mirror:
        base = mirror.rstrip("/")
        rewritten = []
        for url in urls:
            if "://" in url:
                scheme, rest = url.split("://", 1)
                host, sep, path = rest.partition("/")
                if sep and host in ("huggingface.co", "www.huggingface.co", "hf-mirror.com"):
                    rewritten.append(f"{base}/{path}")
                else:
                    rewritten.append(url)
            else:
                rewritten.append(url)
        urls = list(dict.fromkeys(rewritten + urls))
    return urls


def _download(
    url: str,
    target: Path,
    expected_sha: str,
    expected_size: int | None,
    timeout: float = 120.0,
    progress: Callable[[int, int, str], None] | None = None,
    label: str = "",
    should_cancel: Callable[[], bool] | None = None,
) -> None:
    if should_cancel and should_cancel():
        raise ModelCancelled("模型下载已取消")
    request = urllib.request.Request(url, headers={"User-Agent": "pattern-sieve/0.1"})
    tmp = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, tmp.open("wb") as handle:
            total_size = expected_size
            content_length = response.headers.get("Content-Length") if response.headers else None
            if total_size is None and content_length and content_length.isdigit():
                total_size = int(content_length)
            done = 0
            while True:
                if should_cancel and should_cancel():
                    raise ModelCancelled("模型下载已取消")
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                handle.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total_size or done, label)
        if expected_size is not None and tmp.stat().st_size != expected_size:
            raise ModelError(f"文件大小不符：{target.name}，期望 {expected_size}，实际 {tmp.stat().st_size}")
        actual = sha256_file(tmp)
        if actual != expected_sha:
            raise ModelError(f"文件哈希不符：{target.name}，期望 {expected_sha}，实际 {actual}")
        os.replace(tmp, target)
    except (ModelError, ModelCancelled):
        tmp.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001 - network and OS errors surface as ModelError
        tmp.unlink(missing_ok=True)
        raise ModelError(f"下载失败 {url}：{exc}") from exc


def _bundled_ocr_path(spec: dict[str, Any]) -> Path:
    try:
        import rapidocr_onnxruntime  # type: ignore
    except ImportError as exc:
        raise ModelError("缺少 OCR 依赖，请安装 `pip install 'pattern-sieve[ocr]'`") from exc
    package_dir = Path(rapidocr_onnxruntime.__file__).resolve().parent
    return package_dir / spec["filename"]


def fetch_models(
    only: str | None = None,
    mirror: str | None = None,
    model_dir: str | None = None,
    force: bool = False,
    quiet: bool = False,
    progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, str]:
    manifest = load_manifest()
    selected = _select_models(manifest, only)
    cache = cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    total_bytes = sum(
        int(spec.get("size") or 0)
        for entry in selected.values()
        for spec in entry.get("files", [])
        if not (entry.get("kind", "").startswith("ocr") and spec.get("package_path"))
    )
    done_bytes = 0
    if progress:
        progress(0, total_bytes, "")
    for name, entry in selected.items():
        if should_cancel and should_cancel():
            raise ModelCancelled("模型下载已取消")
        for spec in entry.get("files", []):
            if should_cancel and should_cancel():
                raise ModelCancelled("模型下载已取消")
            size = int(spec.get("size") or 0)
            if entry.get("kind", "").startswith("ocr") and spec.get("package_path"):
                path = _bundled_ocr_path(spec)
                if not path.is_file():
                    raise ModelError(f"OCR 包内模型缺失：{path}")
                if sha256_file(path) != spec["sha256"]:
                    raise ModelError(f"OCR 包内模型哈希不符：{path}")
                results[spec["filename"]] = "bundled"
                continue
            target = cache / spec["filename"]
            if not force and target.is_file() and sha256_file(target) == spec["sha256"]:
                results[spec["filename"]] = "cached"
                done_bytes += size
                if progress:
                    progress(done_bytes, total_bytes, spec["filename"])
                continue
            if force:
                target.unlink(missing_ok=True)
            lock = cache / (spec["filename"] + ".lock")
            with _file_lock(lock):
                if not force and target.is_file() and sha256_file(target) == spec["sha256"]:
                    results[spec["filename"]] = "cached"
                    done_bytes += size
                    if progress:
                        progress(done_bytes, total_bytes, spec["filename"])
                    continue
                if model_dir:
                    source = Path(model_dir) / spec["filename"]
                    if not source.is_file():
                        raise ModelError(f"本地模型文件不存在：{source}")
                    actual = sha256_file(source)
                    if actual != spec["sha256"]:
                        raise ModelError(f"本地模型哈希不符：{source}")
                    tmp = target.with_name(target.name + ".part")
                    shutil.copyfile(source, tmp)
                    os.replace(tmp, target)
                    results[spec["filename"]] = "copied"
                    done_bytes += size
                    if progress:
                        progress(done_bytes, total_bytes, spec["filename"])
                    continue
                last_error: Exception | None = None
                base_done = done_bytes

                def _progress(local_done: int, _local_total: int, label: str) -> None:
                    if progress:
                        progress(base_done + local_done, total_bytes, label)

                for url in _candidate_urls(spec, mirror):
                    try:
                        if not quiet:
                            print(f"下载 {spec['filename']} <- {url}")
                        _download(
                            url,
                            target,
                            spec["sha256"],
                            spec.get("size"),
                            progress=_progress if progress else None,
                            label=spec["filename"],
                            should_cancel=should_cancel,
                        )
                        results[spec["filename"]] = "downloaded"
                        last_error = None
                        break
                    except ModelError as exc:
                        last_error = exc
                if last_error is not None:
                    raise last_error
                done_bytes += size
                if progress:
                    progress(done_bytes, total_bytes, spec["filename"])
    return results


def _specs_for(entry: dict[str, Any]) -> list[dict[str, Any]]:
    return list(entry.get("files", []))


def model_status(
    only: str | None = None,
    model_dir: str | None = None,
    *,
    fresh: bool = False,
) -> list[dict[str, Any]]:
    manifest = load_manifest()
    selected = _select_models(manifest, only)
    rows: list[dict[str, Any]] = []
    for name, entry in selected.items():
        for spec in _specs_for(entry):
            row = {
                "model": name,
                "kind": entry.get("kind"),
                "role": spec.get("role"),
                "filename": spec["filename"],
                "size": spec.get("size"),
                "status": "missing",
                "path": "",
            }
            if entry.get("kind", "").startswith("ocr") and spec.get("package_path"):
                try:
                    path = _bundled_ocr_path(spec)
                    row["path"] = str(path)
                    row["status"] = "bundled" if path.is_file() and cached_sha256(path, fresh=fresh) == spec["sha256"] else "bad"
                except ModelError:
                    row["status"] = "missing_extra"
            else:
                base = Path(model_dir) if model_dir else cache_dir()
                path = base / spec["filename"]
                row["path"] = str(path)
                if path.is_file():
                    row["status"] = "ok" if cached_sha256(path, fresh=fresh) == spec["sha256"] else "bad"
            rows.append(row)
    return rows


def verify_models(only: str | None = None, model_dir: str | None = None) -> list[str]:
    errors: list[str] = []
    for row in model_status(only=only, model_dir=model_dir, fresh=True):
        if row["status"] not in ("ok", "bundled"):
            errors.append(f"{row['model']}/{row['role']} {row['filename']}: {row['status']} ({row['path']})")
    return errors


def model_file_path(model_name: str) -> dict[str, Path]:
    manifest = load_manifest()
    entry = manifest.get("models", {}).get(model_name)
    if entry is None:
        raise ModelError(f"未知模型：{model_name}")
    paths: dict[str, Path] = {}
    for spec in _specs_for(entry):
        if entry.get("kind", "").startswith("ocr") and spec.get("package_path"):
            path = _bundled_ocr_path(spec)
        else:
            path = cache_dir() / spec["filename"]
        if not path.is_file():
            raise ModelError(
                f"模型文件不存在：{path}。请先运行 `sieve models fetch` 或安装对应 extra。"
            )
        if sha256_file(path) != spec["sha256"]:
            raise ModelError(f"模型文件哈希不符：{path}。请运行 `sieve models verify` 或重新 `sieve models fetch`。")
        paths[spec.get("role", spec["filename"])] = path
    return paths


def manifest_models() -> dict[str, Any]:
    return load_manifest().get("models", {})
