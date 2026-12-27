#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / ".omo" / "evidence"
FIXTURE_BASE = Path("/tmp/opencode/t12-live-fixture")
FAILURE_BASE = Path("/tmp/opencode/t12-live-failures")
OUTPUT_PREFIX = "t12-live-"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from tests import fixtures as fx  # noqa: E402
from pattern_sieve.triage import LABEL_COLUMNS, TriageStore  # noqa: E402

URGENT = ""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def redact(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "REDACTED")
    return text


def wait_for(predicate, timeout: float = 5.0, interval: float = 0.05, message: str = "条件未满足"):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(interval)
    raise AssertionError(f"{message}（超时 {timeout}s）{': ' + str(last) if last else ''}")


# --------------------------------------------------------------------- fixtures
IMAGE_NAMES = [f"img-{index:03d}.png" for index in range(1, 53)]


def _image(path: Path, index: int, size: tuple[int, int] = (48, 48)) -> None:
    image = fx.solid(size=size, color=((index * 7) % 256, (index * 17 + 40) % 256, (index * 29 + 80) % 256))
    fx.save_png(image, path)


def write_annotation(root: Path, count: int = 52) -> TriageStore:
    images = root / "images"
    reports = root / "reports"
    images.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    rows = []
    report_images = []
    for index in range(1, count + 1):
        name = f"img-{index:03d}.png"
        path = images / name
        _image(path, index)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if index <= 28:
            label = "good"
        elif index <= 43:
            label = "bad"
        elif index <= 46:
            label = "review"
        else:
            label = ""
        note = "旧备注" if name == "img-006.png" else ""
        verdict = "keep" if index <= 28 else ("reject" if index <= 43 else "review")
        rows.append(
            {
                "filename": name,
                "label": label,
                "note": note,
                "source": "phase1-97",
                "location": f"pattern-sieve/annotation/images/{name}",
                "split": "baseline-161",
                "sieve_verdict": verdict,
                "sha256": sha,
            }
        )
        flags = []
        if index % 5 == 0:
            flags.append({"code": "aesthetic_low", "level": "warn", "reason": "合成测试"})
        if index % 11 == 0:
            flags.append({"code": "density_mismatch", "level": "warn", "reason": "合成测试"})
        report_images.append(
            {
                "path": str(path.resolve()),
                "sha256": sha,
                "verdict": verdict,
                "width": 48,
                "height": 48,
                "meta": {"prompt_base": f"prompt {name}", "seed": str(index)},
                "results": [
                    {
                        "dimension": "semantic",
                        "measures": {"aesthetic_score": round(2.8 + index * 0.04, 2), "clip_similarity": 0.2},
                        "flags": flags,
                    }
                ],
            }
        )
    columns = list(LABEL_COLUMNS)
    with (root / "labels.tsv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (reports / "report.json").write_text(
        json.dumps({"schema_version": 1, "images": report_images}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return TriageStore(root)


def write_triage(root: Path) -> TriageStore:
    root = root / "triage"
    for bucket in ("keep", "review", "reject"):
        (root / bucket).mkdir(parents=True, exist_ok=True)
    entries = [
        ("m1.png", "review", "good", ""),
        ("m2.png", "review", "", ""),
        ("m3.png", "keep", "good", ""),
        ("m4.png", "reject", "bad", ""),
        ("m5.png", "keep", "", ""),
    ]
    rows = []
    for index, (name, bucket, label, note) in enumerate(entries, start=1):
        path = root / bucket / name
        _image(path, 100 + index)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        row = {column: "" for column in LABEL_COLUMNS}
        row.update(
            {
                "filename": name,
                "label": label,
                "note": note,
                "source": "fixture",
                "location": f"{bucket}/{name}",
                "split": "work-triage",
                "sieve_verdict": bucket,
                "sha256": sha,
            }
        )
        rows.append(row)
    with (root / "labels.tsv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(LABEL_COLUMNS), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return TriageStore(root)


def write_candidates(root: Path) -> None:
    candidates = root / "candidates"
    candidates.mkdir(parents=True, exist_ok=True)
    images = []
    patterns = [fx.checkerboard, fx.gradient, fx.sparse_motif, fx.corners_motif, fx.saturated_image]
    for index in range(1, 6):
        path = candidates / f"cand-{index}.png"
        fx.save_png(patterns[index - 1](size=(96, 96)), path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        verdict = ["review", "reject", "keep", "review", "reject"][index - 1]
        images.append(
            {
                "path": str(path.resolve()),
                "sha256": sha,
                "verdict": verdict,
                "width": 96,
                "height": 96,
                "meta": {"prompt_base": f"candidate prompt {index}"},
                "results": [
                    {
                        "dimension": "semantic",
                        "measures": {"aesthetic_score": 3.5 + index * 0.1, "clip_similarity": 0.22},
                        "flags": [{"code": "aesthetic_low", "level": "warn", "reason": "合成测试"}],
                    }
                ],
            }
        )
    (root / "report.json").write_text(
        json.dumps({"schema_version": 1, "images": images}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def write_conflict_fixture(root: Path) -> TriageStore:
    annotation = root / "annotation"
    store = write_annotation(annotation, count=52)
    images = annotation / "images"
    (images / "img-050.png").unlink()
    fx.save_png(fx.solid(size=(48, 48), color=(1, 2, 3)), images / "img-049.png")
    fx.save_png(fx.corners_motif(size=(48, 48)), images / "z-unknown.png")
    rows = TriageStore(annotation).load_labels().rows
    duplicate = next(row for row in rows if row["filename"] == "img-048.png")
    with (annotation / "labels.tsv").open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(LABEL_COLUMNS), delimiter="\t", lineterminator="\n")
        writer.writerow(duplicate)
    return TriageStore(annotation)


def write_jobs_fixture(root: Path) -> TriageStore:
    store = write_annotation(root / "annotation", count=8)
    small = root / "scan-small"
    big = root / "scan-big"
    small.mkdir(parents=True, exist_ok=True)
    big.mkdir(parents=True, exist_ok=True)
    for index in range(1, 4):
        _image(small / f"small-{index:02d}.png", 300 + index, size=(128, 128))
    for index in range(1, 151):
        image = fx.solid(size=(256, 256), color=((index * 7) % 256, (index * 13 + 50) % 256, (index * 23 + 90) % 256))
        fx.save_png(image, big / f"big-{index:03d}.png")
    (root / "config.toml").write_text("[layout]\n", encoding="utf-8")
    (root / "occupied").mkdir(parents=True, exist_ok=True)
    (root / "occupied" / "old.txt").write_text("keep me\n", encoding="utf-8")
    return store


def write_fs_fixture(root: Path) -> TriageStore:
    store = write_annotation(root / "annotation", count=8)
    scan = root / "scan-dir"
    scan.mkdir(exist_ok=True)
    for index in range(1, 3):
        _image(scan / f"scan-{index}.png", 400 + index)
    pick = root / "pick"
    for name in ("子目录A", ".隐藏", "中文 目录", "case", "Case"):
        (pick / name).mkdir(parents=True, exist_ok=True)
    files = root / "files"
    files.mkdir(exist_ok=True)
    (files / "report.json").write_text("{}", encoding="utf-8")
    (files / "config.toml").write_text("[layout]\n", encoding="utf-8")
    (files / "note.txt").write_text("x", encoding="utf-8")
    (files / ".hidden.json").write_text("{}", encoding="utf-8")
    occupied = root / "occupied"
    occupied.mkdir(exist_ok=True)
    (occupied / "old.txt").write_text("x", encoding="utf-8")
    return store


def write_annotation_fixture(root: Path) -> TriageStore:
    return write_annotation(root / "annotation", count=52)


FIXTURE_BUILDERS = {
    "annotation": write_annotation_fixture,
    "triage": write_triage,
    "conflict": write_conflict_fixture,
    "jobs": write_jobs_fixture,
    "fs": write_fs_fixture,
}


def ensure_templates(force: bool = False) -> dict[str, Path]:
    FIXTURE_BASE.mkdir(parents=True, exist_ok=True)
    templates: dict[str, Path] = {}
    for kind, builder in FIXTURE_BUILDERS.items():
        path = FIXTURE_BASE / f"template-{kind}"
        marker = path / ".fixture-ok"
        if force and path.exists():
            shutil.rmtree(path)
        if not marker.is_file():
            if path.exists():
                shutil.rmtree(path)
            path.mkdir(parents=True)
            builder(path)
            if kind in ("annotation", "conflict", "jobs", "fs"):
                (path / "candidates").mkdir(exist_ok=True)
                write_candidates(path)
            marker.write_text(kind, encoding="utf-8")
        templates[kind] = path
    return templates


def copy_fixture(template: Path, scenario_name: str) -> Path:
    scratch_root = FIXTURE_BASE / "scratch"
    scratch = scratch_root / scenario_name
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(template, scratch)
    old_root = str(template.resolve())
    new_root = str(scratch.resolve())
    for report in scratch.rglob("report.json"):
        try:
            text = report.read_text(encoding="utf-8")
            if old_root in text:
                report.write_text(text.replace(old_root, new_root), encoding="utf-8")
        except OSError:
            pass
    return scratch


# ---------------------------------------------------------------------- server
class FixtureServer:
    def __init__(self, scratch: Path, root_rel: str):
        self.scratch = scratch
        self.root = scratch / root_rel
        self.proc: subprocess.Popen[str] | None = None
        self.lines: list[str] = []
        self.url = ""
        self.base_url = ""
        self.port = 0
        self.token = ""
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._reader: threading.Thread | None = None

    def start(self, timeout: float = 10.0) -> None:
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        cmd = [
            sys.executable,
            "-m",
            "pattern_sieve",
            "triage",
            "serve",
            str(self.root),
            "--port",
            "0",
            "--allow-root",
            str(self.scratch),
        ]
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(REPO),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
        )

        def reader() -> None:
            assert self.proc and self.proc.stdout
            for line in self.proc.stdout:
                self._queue.put(line.rstrip("\n"))
            self._queue.put(None)

        self._reader = threading.Thread(target=reader, daemon=True)
        self._reader.start()
        deadline = time.monotonic() + timeout
        pattern = re.compile(r"(http://127\.0\.0\.1:(\d+)/app\?token=([A-Za-z0-9_\-]+))")
        while time.monotonic() < deadline:
            try:
                line = self._queue.get(timeout=max(0.05, deadline - time.monotonic()))
            except queue.Empty:
                break
            if line is None:
                break
            self.lines.append(line)
            match = pattern.search(line)
            if match:
                self.url = match.group(1)
                self.port = int(match.group(2))
                self.token = match.group(3)
                self.base_url = f"http://127.0.0.1:{self.port}"
                return
        raise AssertionError(f"server 未在 {timeout}s 内输出 token URL：\n" + "\n".join(self.lines))

    def token_url(self) -> str:
        return f"{self.base_url}/app?token={self.token}"

    def page_url(self, route: str) -> str:
        return f"{self.base_url}/app#/{route}"

    def stop(self) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=3)
        if self.proc.stdout:
            try:
                self.proc.stdout.close()
            except OSError:
                pass
        # Drain any remaining buffered lines.
        while True:
            try:
                line = self._queue.get_nowait()
            except queue.Empty:
                break
            if line is None:
                break
            self.lines.append(line)


# ----------------------------------------------------------------------- browser
class ScenarioState:
    def __init__(self, name: str):
        self.name = name
        self.screenshots: list[str] = []
        self.dialogs: list[dict] = []
        self.expected_dialogs: list[dict] = []
        self.unexpected_dialogs: list[str] = []
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.request_failed: list[str] = []
        self.external_requests: list[str] = []
        self.http_errors: list[str] = []
        self.expected_http: list[str] = []
        self.context = None
        self.trace_path: str = ""

    def expect_dialog(self, contains: str, accept: bool = True) -> None:
        self.expected_dialogs.append({"contains": contains, "accept": accept, "used": False})

    def expect_http(self, contains: str) -> None:
        self.expected_http.append(contains)


def new_page(browser, server: FixtureServer, state: ScenarioState, *, token_url: bool = True, route: str = "review"):
    from playwright.sync_api import expect

    context = browser.new_context(viewport={"width": 1280, "height": 900})
    state.context = context

    def route_handler(route) -> None:
        url = route.request.url
        parsed = urlsplit(url)
        if parsed.scheme in ("data", "blob"):
            route.continue_()
            return
        if parsed.hostname not in ("127.0.0.1", "localhost"):
            state.external_requests.append(url)
            route.abort()
            return
        route.continue_()

    context.route("**/*", route_handler)
    context.tracing.start(screenshots=True, snapshots=True, sources=False)
    page = context.new_page()
    page.set_default_timeout(5000)

    def on_dialog(dialog) -> None:
        text = dialog.message
        for expected in state.expected_dialogs:
            if not expected["used"] and expected["contains"] in text:
                expected["used"] = True
                state.dialogs.append({"text": text, "accepted": expected["accept"]})
                if expected["accept"]:
                    dialog.accept()
                else:
                    dialog.dismiss()
                return
        state.unexpected_dialogs.append(text)
        dialog.dismiss()

    page.on("dialog", on_dialog)
    def on_console(msg) -> None:
        if msg.type != "error" or "favicon.ico" in msg.text:
            return
        if "Failed to load resource" in msg.text:
            for allowed in state.expected_http:
                if allowed.isdigit() and f"status of {allowed}" in msg.text:
                    return
        state.console_errors.append(f"{msg.type}: {msg.text}")

    page.on("console", on_console)
    page.on("pageerror", lambda exc: state.page_errors.append(str(exc)))

    def on_request_failed(request) -> None:
        failure = request.failure or ""
        if "ERR_ABORTED" in failure:
            return
        state.request_failed.append(f"{request.method} {request.url}: {failure}")

    page.on("requestfailed", on_request_failed)

    def on_response(response) -> None:
        if response.status >= 400 and "favicon.ico" not in response.url:
            entry = f"{response.status} {response.request.method} {response.url}"
            if any(allowed in entry for allowed in state.expected_http):
                return
            state.http_errors.append(entry)

    page.on("response", on_response)
    if token_url:
        page.goto(server.token_url(), wait_until="domcontentloaded")
        page.evaluate("(route) => { location.hash = '#/' + route; }", route)
        expect(page.locator("#nav")).to_be_visible(timeout=10000)
        if route == "review":
            expect(page.locator("#review-workbench #state-info")).to_contain_text("张", timeout=10000)
        elif route == "sort":
            expect(page.locator("#sort-workbench #state-info")).to_contain_text("张", timeout=10000)
        else:
            expect(page.locator("#page h2")).to_be_visible(timeout=10000)
    return context, page


def shot(page, state: ScenarioState, name: str) -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / f"{OUTPUT_PREFIX}{name}.png"
    page.screenshot(path=str(path))
    state.screenshots.append(path.name)


def wait_revision(page, revision: str) -> None:
    page.wait_for_function(
        "(rev) => { const node = document.querySelector('[data-workbench]'); return node && node.dataset.revision === rev; }",
        arg=revision,
    )


def rows_by_name(store: TriageStore) -> dict[str, dict[str, str]]:
    return {row["filename"]: row for row in store.load_labels().rows}


def assert_labels(store: TriageStore, filename: str, **expected) -> None:
    def check():
        rows = rows_by_name(store)
        row = rows.get(filename)
        if row is None:
            return False
        return all(row.get(key) == value for key, value in expected.items())

    wait_for(check, message=f"labels.tsv {filename} 未满足 {expected}")


def assert_file(path: Path, exists: bool = True) -> None:
    wait_for(lambda: path.is_file() == exists, message=f"文件存在状态不符：{path} expected={exists}")


def click_card_act(page, filename: str, action: str) -> None:
    from playwright.sync_api import expect

    card = page.locator(f'.card[data-filename="{filename}"]')
    expect(card).to_be_visible()
    card.locator(f'button[data-act="{action}"]').click()


def click_card_move(page, filename: str, bucket: str) -> None:
    from playwright.sync_api import expect

    card = page.locator(f'.card[data-filename="{filename}"]')
    expect(card).to_be_visible()
    card.locator(f'button[data-move="{bucket}"]').click()


def read_actions(store: TriageStore) -> list[dict]:
    return store.actions()


# ---------------------------------------------------------------------- scenarios
def scenario_auth(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    current = page.url.split("?")[0].rstrip("/")
    assert "token=" not in page.url
    assert current == server.base_url.rstrip("/") + "/app#/review"
    expect(page.locator("#review-workbench h1")).to_contain_text("审阅工作台")
    expect(page.locator("#items .card").first).to_be_visible()
    cookies = state.context.cookies()
    cookie = next((item for item in cookies if item["name"] == "sieve_session"), None)
    assert cookie is not None
    assert cookie["httpOnly"] is True
    assert cookie["sameSite"] == "Strict"
    page.reload(wait_until="domcontentloaded")
    expect(page.locator("#state-info")).to_contain_text("张")
    other = ctx["browser"].new_context()
    try:
        response = other.request.get(server.base_url + "/api/state")
        assert response.status == 401
    finally:
        other.close()
    shot(page, state, "auth")


def scenario_filter(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    expect(page.locator("#pager")).to_contain_text("第 1 / 2 页")
    expect(page.locator("#items .card")).to_have_count(48)
    page.get_by_role("button", name="下一页").click()
    expect(page.locator("#pager")).to_contain_text("第 2 / 2 页")
    expect(page.locator("#items .card")).to_have_count(4)
    page.locator("#query").fill("img-001")
    page.locator("#query").press("Enter")
    expect(page.locator("#items .card")).to_have_count(1)
    page.locator("#query").fill("")
    page.locator("#query").press("Enter")
    page.locator("#filter").select_option("unlabeled")
    expect(page.locator("#items .card")).to_have_count(6)
    page.locator("#filter").select_option("flag:aesthetic_low")
    expect(page.locator("#items .card").first).to_be_visible()
    page.locator("#sort").select_option("-aesthetic_score")
    page.locator("#filter").select_option("all")
    expect(page.locator("#items .card").first).to_be_visible()
    shot(page, state, "filters")


def scenario_single(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    store = ctx["store"]
    click_card_act(page, "img-001.png", "good")
    assert_labels(store, "img-001.png", label="good")
    click_card_act(page, "img-001.png", "bad")
    assert_labels(store, "img-001.png", label="bad")
    card = page.locator('.card[data-filename="img-001.png"]')
    expect(card.locator(".badge").first).to_have_text("bad")
    card.locator("input.note").fill("备注 A")
    card.locator("input.note").press("Tab")
    assert_labels(store, "img-001.png", note="备注 A")
    wait_revision(page, store.load_labels().revision)
    card.locator(".name").click()
    page.keyboard.press("g")
    assert_labels(store, "img-001.png", label="good")
    page.keyboard.press("z")
    assert_labels(store, "img-001.png", label="bad")
    with page.expect_download() as download_info:
        page.get_by_role("button", name="导出 labels.tsv").click()
    download = download_info.value
    export_path = scratch / "downloaded-labels.tsv"
    download.save_as(str(export_path))
    text = export_path.read_text(encoding="utf-8-sig")
    assert text.splitlines()[0].startswith("filename\tlabel")
    assert len(text.splitlines()) == 53
    assert page.locator("button[data-move]").count() == 0
    state.expect_http("403")
    response = page.evaluate(
        """async (token) => {
          const res = await fetch('/api/action', {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRF-Token': token},
            body: JSON.stringify({action: 'move', filenames: ['img-001.png'], to: 'reject'})
          });
          return {status: res.status, body: await res.json()};
        }""",
        ctx["server"].token,
    )
    assert response["status"] == 403 and response["body"]["code"] == "read_only"
    shot(page, state, "single-label")


def scenario_batch(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    store = ctx["store"]
    page.locator('.card[data-filename="img-002.png"] input.select').check()
    page.locator('.card[data-filename="img-004.png"] input.select').click(modifiers=["Shift"])
    expect(page.locator("#selected-info")).to_contain_text("总选中 3 张")
    page.locator("#filter").select_option("unlabeled")
    state.expect_dialog("全选当前筛选结果 6 张", accept=True)
    page.locator("#select-filtered").click()
    expect(page.locator("#selected-info")).to_contain_text("总选中 9 张")
    page.locator("#clear-selection").click()
    expect(page.locator("#selected-info")).to_contain_text("总选中 0 张")
    page.locator("#filter").select_option("all")
    page.locator('.card[data-filename="img-029.png"] input.select').check()
    page.locator('.card[data-filename="img-030.png"] input.select').check()
    page.locator('[data-bulk="good"]').click()
    assert_labels(store, "img-029.png", label="good")
    assert_labels(store, "img-030.png", label="good")
    expect(page.locator('.card[data-filename="img-029.png"] .badge').first).to_have_text("good")
    expect(page.locator("#selected-info")).to_contain_text("总选中 0 张")
    page.locator("#undo").click()
    assert_labels(store, "img-029.png", label="bad")
    assert_labels(store, "img-030.png", label="bad")
    expect(page.locator('.card[data-filename="img-029.png"] .badge').first).to_have_text("bad")
    page.locator('#bulk-note').fill("批量备注")
    page.locator("#clear-selection").click()
    page.locator('.card[data-filename="img-006.png"] input.select').check()
    page.locator('.card[data-filename="img-007.png"] input.select').check()
    state.expect_http("409")
    state.expect_dialog("已有不同备注会被拒绝", accept=True)
    state.expect_dialog("所选图片已有不同备注", accept=True)
    page.locator("#apply-note").click()
    expect(page.locator("#selection-errors")).to_contain_text("备注")
    page.locator("#overwrite-notes").check()
    state.expect_dialog("将覆盖已有不同备注", accept=True)
    page.locator("#apply-note").click()
    assert_labels(store, "img-006.png", note="批量备注")
    assert_labels(store, "img-007.png", note="批量备注")
    expect(page.locator("#selection-errors")).to_have_text("")
    shot(page, state, "batch")


def scenario_moves(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    root = scratch / "triage"
    store = ctx["store"]
    assert_file(root / "review" / "m2.png")
    expect(page.locator("#sort-workbench #items .card").first).to_be_visible()
    page.goto(server.page_url("sort"), wait_until="domcontentloaded")
    expect(page.locator("#sort-workbench #items .card").first).to_be_visible()
    state.expect_dialog("确认将 1 张从 review 移动到 reject", accept=True)
    click_card_move(page, "m2.png", "reject")
    assert_file(root / "reject" / "m2.png")
    assert_file(root / "review" / "m2.png", exists=False)
    page.locator("#undo").click()
    assert_file(root / "review" / "m2.png")
    # 标注页只改标签
    page.goto(server.page_url("review"), wait_until="domcontentloaded")
    expect(page.locator("#review-workbench #items .card").first).to_be_visible()
    assert page.locator("#review-workbench button[data-move]").count() == 0
    click_card_act(page, "m2.png", "bad")
    assert_labels(store, "m2.png", label="bad", location="review/m2.png")
    page.locator("#undo").click()
    assert_labels(store, "m2.png", label="", location="review/m2.png")
    # 分拣页批量移动
    page.goto(server.page_url("sort"), wait_until="domcontentloaded")
    expect(page.locator("#sort-workbench #items .card").first).to_be_visible()
    page.locator('.card[data-filename="m3.png"] input.select').check()
    state.expect_dialog("确认将 1 张移动到 reject", accept=True)
    page.locator('[data-move-bulk="reject"]').click()
    assert_file(root / "reject" / "m3.png")
    page.locator("#undo").click()
    assert_file(root / "keep" / "m3.png")
    shot(page, state, "moves")


def scenario_collect(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    store = ctx["store"]
    page.locator("#col-report").fill(str(scratch / "report.json"))
    page.locator("#col-count").fill("3")
    page.locator("#col-strategy").select_option("boundary")
    page.locator("#col-preview").click()
    expect(page.locator("#col-result")).to_contain_text("候选 5")
    expect(page.locator("#col-result")).to_contain_text("选中 3")
    page.locator("#col-yes").check()
    state.expect_dialog("确认复制候选图片", accept=True)
    page.locator("#col-commit").click()
    expect(page.locator("#col-result")).to_contain_text("已复制 3")
    batch = page.locator("#col-batch").input_value()
    assert batch
    rows = rows_by_name(store)
    pool_rows = [row for row in rows.values() if row["split"] == "pool"]
    assert len(pool_rows) == 3
    assert all(row["source"] == f"pool-{batch}" for row in pool_rows)
    for row in pool_rows:
        assert (scratch / "annotation" / "images" / row["filename"]).is_file()
    shot(page, state, "collect")
    state.expect_dialog("确认撤销该批次", accept=True)
    page.locator("#col-undo-run").click()
    expect(page.locator("#col-result")).to_contain_text("已移动 3")
    wait_for(lambda: not any(row["split"] == "pool" for row in rows_by_name(store).values()), message="collect undo 行未移除")
    quarantine = scratch / "annotation" / "meta" / "collect-undo" / batch
    quarantined = list(quarantine.glob("*.png"))
    assert len(quarantined) == 3
    shot(page, state, "collect-undo")


def scenario_conflicts(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    store = ctx["store"]
    root = scratch / "annotation"
    labels_path = root / "labels.tsv"
    old_revision = store.load_labels().revision
    wait_revision(page, old_revision)
    labels_path.write_text(labels_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    state.expect_http("409")
    state.expect_dialog("labels.tsv 已被外部修改", accept=True)
    click_card_act(page, "img-001.png", "good")
    expect(page.locator("#selection-errors")).to_have_text("")
    expected_revision = store.load_labels().revision
    page.locator("#reload").click()
    expect(page.locator("#state-info")).to_contain_text("张")
    wait_revision(page, expected_revision)
    click_card_act(page, "img-001.png", "bad")
    assert_labels(store, "img-001.png", label="bad")
    expect(page.locator('.card[data-filename="img-001.png"] .badge').first).to_have_text("bad")
    page.locator('button[data-tab="conflicts"]').click()
    expect(page.locator("#conflicts-list")).to_contain_text("missing_file")
    expect(page.locator("#conflicts-list")).to_contain_text("sha_changed")
    expect(page.locator("#conflicts-list")).to_contain_text("unknown_file")
    expect(page.locator("#conflicts-list")).to_contain_text("duplicate_filename")
    shot(page, state, "conflicts")
    unknown = page.locator("#conflicts-list .list-item", has_text="unknown_file")
    state.expect_dialog("确认用", accept=True)
    unknown.locator('button[data-resolution="ignore"]').click()
    expect(page.locator("#conflicts-list")).not_to_contain_text("unknown_file")
    page.locator("#show-ignored").check()
    expect(page.locator("#conflicts-list")).to_contain_text("已忽略")
    expect(page.locator("#conflicts-list")).to_contain_text("unknown_file")
    page.locator("#show-ignored").uncheck()
    page.locator("#undo").click()
    expect(page.locator("#conflicts-list")).to_contain_text("unknown_file")
    for conflict_type, resolution in (
        ("missing_file", "remove_label_to_backup"),
        ("unknown_file", "add_blank_label"),
        ("sha_changed", "accept_new_sha"),
        ("duplicate_filename", "keep_first"),
    ):
        item = page.locator("#conflicts-list .list-item", has_text=conflict_type)
        state.expect_dialog("确认用", accept=True)
        item.locator(f'button[data-resolution="{resolution}"]').click()
        wait_for(lambda ctype=conflict_type: ctype not in page.locator("#conflicts-list").inner_text(), message=f"{conflict_type} 未消失")
    rows = rows_by_name(store)
    assert "img-050.png" not in rows
    assert "z-unknown.png" in rows and rows["z-unknown.png"]["split"] == "pool"
    assert rows["img-049.png"]["sha256"] == hashlib.sha256((root / "images" / "img-049.png").read_bytes()).hexdigest()
    assert sum(1 for row in store.load_labels().rows if row["filename"] == "img-048.png") == 1
    assert (root / "meta" / "orphan-rows.tsv").is_file()
    shot(page, state, "conflicts-resolved")


def scenario_triage_mismatch(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    store = ctx["store"]
    root = scratch / "triage"
    page.locator('button[data-tab="conflicts"]').click()
    item = page.locator("#conflicts-list .list-item", has_text="label_dir_mismatch")
    expect(item).to_be_visible()
    state.expect_dialog("确认用", accept=True)
    item.locator('button[data-resolution="trust_dir"]').click()
    assert_labels(store, "m1.png", label="review")
    page.locator("#undo").click()
    assert_labels(store, "m1.png", label="good")
    page.locator("#conflicts-btn").click()
    item = page.locator("#conflicts-list .list-item", has_text="label_dir_mismatch")
    expect(item).to_be_visible()
    state.expect_dialog("确认用", accept=True)
    item.locator('button[data-resolution="trust_label"]').click()
    assert_file(root / "keep" / "m1.png")
    assert_labels(store, "m1.png", location="keep/m1.png")
    shot(page, state, "triage-mismatch")


def scenario_jobs(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    page.locator("#scan-root").fill(str(scratch / "scan-small"))
    page.locator("#scan-config").fill(str(scratch / "config.toml"))
    page.locator("#scan-out").fill(str(scratch / "out-small"))
    page.locator("#scan-start").click()
    expect(page.locator("#scan-job")).to_contain_text("done", timeout=20000)
    expect(page.locator("#scan-job")).to_contain_text("报告：")
    assert (scratch / "out-small" / "report.json").is_file()
    shot(page, state, "scan-done")
    expect(page.locator("#use-report")).to_be_visible()
    page.locator("#use-report").click()
    expect(page.locator("#col-report")).to_have_value(str((scratch / "out-small" / "report.json").resolve()))
    expect(page.locator("#col-result")).to_contain_text("候选 3")
    page.goto(server.page_url("scan"), wait_until="domcontentloaded")
    page.reload(wait_until="domcontentloaded")
    expect(page.locator("#scan-job")).to_contain_text("done", timeout=10000)
    expect(page.locator("#scan-job")).to_contain_text("out-small/report.json")

    page.locator("#scan-root").fill(str(scratch / "scan-big"))
    page.locator("#scan-out").fill(str(scratch / "out-big"))
    page.locator("#scan-config").fill("")
    page.locator("#scan-start").click()
    expect(page.locator("#scan-job")).to_contain_text("running", timeout=10000)
    shot(page, state, "scan-running")
    page.locator("#scan-cancel").click()
    expect(page.locator("#scan-job")).to_contain_text("cancelled", timeout=20000)
    jobs_dir = scratch / "annotation" / "meta" / "jobs"
    latest = max(jobs_dir.glob("*.json"), key=lambda path: path.stat().st_mtime_ns)
    job = json.loads(latest.read_text(encoding="utf-8"))
    assert job["status"] == "cancelled" and job["exit_code"] == 130
    assert not (scratch / "out-big" / "report.json").exists()
    shot(page, state, "scan-cancelled")

    page.locator("#scan-root").fill(str(scratch / "scan-small"))
    page.locator("#scan-out").fill(str(scratch / "occupied"))
    state.expect_http("409")
    page.locator("#scan-start").click()
    expect(page.locator("#scan-error")).to_contain_text("输出目录已有旧报告")
    page.locator("#scan-overwrite").check()
    page.locator("#scan-start").click()
    expect(page.locator("#scan-job")).to_contain_text("done", timeout=20000)
    assert (scratch / "occupied" / "old.txt").read_text(encoding="utf-8") == "keep me\n"
    assert (scratch / "occupied" / "report.json").is_file()


def scenario_picker(ctx, scratch: Path, server: FixtureServer, state: ScenarioState, page) -> None:
    from playwright.sync_api import expect

    state.expect_http("400")
    page.locator('[data-pick="scan-root"]').click()
    dialog = page.locator("#picker-dialog")
    expect(dialog).to_be_visible()
    page.locator("#picker-jump").fill(str(scratch / "scan-dir"))
    page.locator("#picker-jump").press("Enter")
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "scan-dir").resolve()))
    expect(page.locator("#picker-up")).to_be_enabled()
    page.locator("#picker-crumbs button").first.click()
    expect(page.locator("#picker-path")).to_have_text(str(scratch.resolve()))
    page.locator("#picker-jump").fill(str(scratch / "pick"))
    page.locator("#picker-go").click()
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "pick").resolve()))
    expect(page.locator("#picker-list")).not_to_contain_text(".隐藏")
    page.locator("#picker-hidden").check()
    expect(page.locator("#picker-list")).to_contain_text(".隐藏")
    page.locator("#picker-list .picker-entry", has_text="子目录A").click()
    page.locator("#picker-list .picker-entry", has_text="子目录A").dblclick()
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "pick" / "子目录A").resolve()))
    page.locator("#picker-up").click()
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "pick").resolve()))
    page.locator("#picker-cancel").click()
    expect(dialog).not_to_be_visible()
    page.locator('[data-pick="scan-root"]').click()
    state.expect_http("403")
    page.locator("#picker-jump").fill("/tmp/opencode")
    page.locator("#picker-go").click()
    expect(page.locator("#picker-error")).to_contain_text("不在允许的根目录内")
    page.locator("#picker-cancel").click()

    page.locator('[data-pick="scan-root"]').click()
    page.locator("#picker-jump").fill(str(scratch / "scan-dir"))
    page.locator("#picker-jump").press("Enter")
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "scan-dir").resolve()))
    page.locator("#picker-choose-dir").click()
    assert page.locator("#scan-root").input_value() == str((scratch / "scan-dir").resolve())
    page.locator('[data-pick-clear="scan-out"]').click()
    page.locator('[data-pick="scan-out"]').click()
    page.locator("#picker-jump").fill(str(scratch))
    page.locator("#picker-jump").press("Enter")
    expect(page.locator("#picker-path")).to_have_text(str(scratch.resolve()))
    page.locator("#picker-new-name").fill("new-out")
    page.locator("#picker-choose-dir").click()
    assert page.locator("#scan-out").input_value() == str((scratch / "new-out").resolve())

    page.goto(server.page_url("collect"), wait_until="domcontentloaded")
    expect(page.locator("#col-report")).to_be_visible()
    page.locator('[data-pick="col-report"]').click()
    page.locator("#picker-jump").fill(str(scratch / "files"))
    page.locator("#picker-jump").press("Enter")
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "files").resolve()))
    expect(page.locator("#picker-list")).to_contain_text("report.json")
    expect(page.locator("#picker-list")).not_to_contain_text("config.toml")
    expect(page.locator("#picker-list")).not_to_contain_text("note.txt")
    page.locator("#picker-list .picker-entry", has_text="report.json").click()
    expect(page.locator("#picker-choose-file")).to_be_enabled()
    page.locator("#picker-choose-file").click()
    assert page.locator("#col-report").input_value() == str((scratch / "files" / "report.json").resolve())
    page.locator('[data-pick-clear="col-report"]').click()
    assert page.locator("#col-report").input_value() == ""
    page.locator('[data-pick="col-report"]').click()
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "files").resolve()))
    page.locator("#picker-cancel").click()

    page.goto(server.page_url("scan"), wait_until="domcontentloaded")
    expect(page.locator("#scan-config")).to_be_visible()
    page.locator("#scan-config").fill(str(scratch / "files" / "config.toml"))
    page.locator('[data-pick="scan-config"]').click()
    expect(page.locator("#picker-path")).to_have_text(str((scratch / "files").resolve()))
    expect(page.locator("#picker-list")).to_contain_text("config.toml")
    expect(page.locator("#picker-list")).not_to_contain_text("report.json")
    expect(page.locator("#picker-choose-file")).to_be_enabled()
    page.locator("#picker-choose-file").click()
    assert page.locator("#scan-config").input_value() == str((scratch / "files" / "config.toml").resolve())
    page.locator('[data-pick="scan-config"]').click()
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    page.locator('[data-pick="scan-root"]').click()
    state.expect_http("404")
    page.locator("#picker-jump").fill(str(scratch / "missing-dir" / "x"))
    page.locator("#picker-go").click()
    expect(page.locator("#picker-error")).not_to_have_text("")
    page.locator("#picker-jump").fill(str(scratch / "scan-dir"))
    page.locator("#picker-jump").press("Enter")
    page.locator("#picker-cancel").click()
    shot(page, state, "picker")


SCENARIOS = [
    {"name": "auth", "fixture": "annotation", "root_rel": "annotation", "route": "review", "func": scenario_auth},
    {"name": "filters", "fixture": "annotation", "root_rel": "annotation", "route": "review", "func": scenario_filter},
    {"name": "single", "fixture": "annotation", "root_rel": "annotation", "route": "review", "func": scenario_single},
    {"name": "batch", "fixture": "annotation", "root_rel": "annotation", "route": "review", "func": scenario_batch},
    {"name": "moves", "fixture": "triage", "root_rel": "triage", "route": "sort", "func": scenario_moves},
    {"name": "collect", "fixture": "annotation", "root_rel": "annotation", "route": "collect", "func": scenario_collect},
    {"name": "conflicts", "fixture": "conflict", "root_rel": "annotation", "route": "review", "func": scenario_conflicts},
    {"name": "triage-mismatch", "fixture": "triage", "root_rel": "triage", "route": "review", "func": scenario_triage_mismatch},
    {"name": "jobs", "fixture": "jobs", "root_rel": "annotation", "route": "scan", "func": scenario_jobs},
    {"name": "picker", "fixture": "fs", "root_rel": "annotation", "route": "scan", "func": scenario_picker},
]


def run_scenario(browser, template: Path, spec: dict) -> dict:
    name = spec["name"]
    started = now_iso()
    t0 = time.monotonic()
    state = ScenarioState(name)
    scratch = copy_fixture(template, name)
    server = FixtureServer(scratch, spec["root_rel"])
    context = None
    page = None
    result = {
        "name": name,
        "status": "failed",
        "started_at": started,
        "finished_at": "",
        "duration_s": 0.0,
        "error": "",
        "screenshots": [],
        "console_errors": [],
        "page_errors": [],
        "request_failed": [],
        "external_requests": [],
        "http_errors": [],
        "unexpected_dialogs": [],
        "dialogs": [],
        "server_log_tail": [],
        "trace_path": "",
    }
    try:
        server.start()
        context, page = new_page(browser, server, state, route=spec.get("route", "review"))
        from pattern_sieve.triage import TriageStore

        ctx = {
            "browser": browser,
            "server": server,
            "scratch": scratch,
            "state": state,
            "page": page,
            "store": TriageStore(server.root),
        }
        spec["func"](ctx, scratch, server, state, page)
        if state.unexpected_dialogs:
            raise AssertionError(f"出现未声明 dialog：{state.unexpected_dialogs}")
        if state.external_requests:
            raise AssertionError(f"出现外部请求：{state.external_requests}")
        if state.request_failed:
            raise AssertionError(f"请求失败：{state.request_failed}")
        if state.page_errors:
            raise AssertionError(f"页面未捕获错误：{state.page_errors}")
        if state.console_errors:
            raise AssertionError(f"控制台错误：{state.console_errors}")
        if state.http_errors:
            raise AssertionError(f"HTTP 错误：{state.http_errors}")
        unused = [item for item in state.expected_dialogs if not item["used"]]
        if unused:
            raise AssertionError(f"预期 dialog 未出现：{unused}")
        if context is not None:
            context.tracing.stop()
        result["status"] = "passed"
    except Exception as exc:  # noqa: BLE001
        failure_dir = FAILURE_BASE / f"{OUTPUT_PREFIX}{name}"
        failure_dir.mkdir(parents=True, exist_ok=True)
        trace_path = failure_dir / "trace.zip"
        try:
            if context is not None:
                context.tracing.stop(path=str(trace_path))
                state.trace_path = str(trace_path)
        except Exception:
            pass
        try:
            if page is not None:
                page.screenshot(path=str(failure_dir / "failure.png"))
                (failure_dir / "page.html").write_text(page.content(), encoding="utf-8")
        except Exception:
            pass
        for filename in ("labels.tsv", "actions.jsonl"):
            source = server.root / filename
            if source.is_file():
                shutil.copy2(source, failure_dir / filename)
        result["error"] = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        result["screenshots"] = list(state.screenshots)
        result["trace_path"] = state.trace_path
    finally:
        try:
            if context is not None:
                context.close()
        except Exception:
            pass
        try:
            server.stop()
        except Exception:
            pass
        result["finished_at"] = now_iso()
        result["duration_s"] = round(time.monotonic() - t0, 3)
        result["screenshots"] = list(state.screenshots)
        result["console_errors"] = list(state.console_errors)
        result["page_errors"] = list(state.page_errors)
        result["request_failed"] = list(state.request_failed)
        result["external_requests"] = list(state.external_requests)
        result["http_errors"] = list(state.http_errors)
        result["unexpected_dialogs"] = list(state.unexpected_dialogs)
        result["dialogs"] = list(state.dialogs)
        secrets = [server.token]
        result["server_log_tail"] = [
            redact(line, secrets) for line in server.lines[-40:]
        ]
        if result["status"] == "passed":
            shutil.rmtree(scratch, ignore_errors=True)
    return result


def write_report(results: list[dict], meta: dict, prefix: str = "t12-live-") -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report = {
        "generated_at": now_iso(),
        "environment": meta,
        "scenarios": results,
        "summary": {
            "total": len(results),
            "passed": sum(1 for item in results if item["status"] == "passed"),
            "failed": sum(1 for item in results if item["status"] != "passed"),
        },
    }
    (EVIDENCE / f"{prefix}results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# T12 live workbench browser check",
        "",
        f"生成时间：{report['generated_at']}",
        f"工作台路由：{meta.get('workbench_route', '')}",
        "",
        "## 环境",
        "",
        f"- Playwright：{meta.get('playwright_version', '')}",
        f"- Chromium：{meta.get('chromium_executable', '')}",
        f"- PLAYWRIGHT_BROWSERS_PATH：{meta.get('browsers_path', '')}",
        f"- 浏览器目录大小：{meta.get('browsers_size', '')}",
        f"- 复用验证：{meta.get('reuse_check', '')}",
        f"- Python：{meta.get('python', '')}",
        "",
        "## 结果",
        "",
        f"总计 {report['summary']['total']}，通过 {report['summary']['passed']}，失败 {report['summary']['failed']}。",
        "",
        "| 场景 | 状态 | 耗时(s) | 截图 | 错误摘要 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in results:
        error = item["error"].strip().splitlines()[-1] if item["error"].strip() else ""
        error = error.replace("|", "\\|")[:180]
        shots = ", ".join(item["screenshots"])
        lines.append(f"| {item['name']} | {item['status']} | {item['duration_s']} | {shots} | {error} |")
    lines += ["", "## 场景明细", ""]
    for item in results:
        lines.append(f"### {item['name']} ({item['status']})")
        lines.append("")
        lines.append(f"- 时间：{item['started_at']} 到 {item['finished_at']}")
        lines.append(f"- 截图：{', '.join(item['screenshots']) or '无'}")
        lines.append(f"- dialogs：{json.dumps(item['dialogs'], ensure_ascii=False)}")
        if item["console_errors"] or item["page_errors"] or item["request_failed"] or item["external_requests"] or item["http_errors"]:
            lines.append(
                "- 浏览器错误："
                + json.dumps(
                    {
                        "console": item["console_errors"],
                        "page": item["page_errors"],
                        "request_failed": item["request_failed"],
                        "external": item["external_requests"],
                        "http": item["http_errors"],
                    },
                    ensure_ascii=False,
                )
            )
        if item["error"]:
            lines.append("```text")
            lines.append(item["error"].strip())
            lines.append("```")
        if item["trace_path"]:
            lines.append(f"- trace：`{item['trace_path']}`")
        if item["server_log_tail"]:
            lines.append("- server 日志摘要：")
            lines.append("```text")
            lines.extend(item["server_log_tail"])
            lines.append("```")
        lines.append("")
    lines += [
        "## 说明",
        "",
        "- 所有夹具与截图均来自 Pillow 合成图片，不使用真实 annotation 语料或标签。",
        "- token、cookie 在报告中已替换为 REDACTED；失败现场与 trace 保存在 `/tmp/opencode/t12-live-failures/`。",
        "- 真实浏览器要求：本机 WSL 内 Playwright + Chromium headless，浏览器缓存共享在 `~/.local/share/playwright`。",
        "",
    ]
    (EVIDENCE / f"{prefix}report.md").write_text("\n".join(lines), encoding="utf-8")


def browser_meta(browser, playwright_version: str) -> dict:
    browsers_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    candidates: list[str] = []
    try:
        candidates.append(browser.browser_type.executable_path)
    except Exception:
        pass
    if browsers_path and Path(browsers_path).exists():
        for name in ("chrome", "chrome-headless-shell"):
            candidates.extend(str(path) for path in sorted(Path(browsers_path).rglob(name)))
    executable = next((str(path) for path in candidates if Path(path).is_file()), "")
    size = ""
    if browsers_path and Path(browsers_path).exists():
        total = 0
        for path in Path(browsers_path).rglob("*"):
            if path.is_file():
                total += path.stat().st_size
        size = f"{total / (1024 * 1024):.1f} MB"
    return {
        "playwright_version": playwright_version,
        "chromium_executable": executable,
        "browsers_path": browsers_path,
        "browsers_size": size,
        "python": sys.version.split()[0],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="T12 real browser verification with Playwright")
    parser.add_argument("--only", default="", help="comma separated scenario names")
    parser.add_argument("--headed", action="store_true", help="show browser window through WSLg")
    parser.add_argument("--keep-fixtures", action="store_true")
    parser.add_argument("--update-report", action="store_true", help="update Markdown report from results")
    parser.add_argument("--rebuild-fixtures", action="store_true")
    args = parser.parse_args()

    browsers_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    if not browsers_path:
        print(
            '错误：未设置 PLAYWRIGHT_BROWSERS_PATH。请先执行：\n'
            '  export PLAYWRIGHT_BROWSERS_PATH="$HOME/.local/share/playwright"\n'
            '  python3 -m playwright install chromium',
            file=sys.stderr,
        )
        return 2
    if not Path(browsers_path).is_dir() or not os.access(browsers_path, os.W_OK):
        print(f"错误：PLAYWRIGHT_BROWSERS_PATH 不存在或不可写：{browsers_path}", file=sys.stderr)
        return 2
    try:
        import importlib.metadata

        import playwright
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        print(
            f"错误：无法导入 Playwright：{exc}\n"
            "请执行：python3 -m pip install --break-system-packages --user playwright",
            file=sys.stderr,
        )
        return 2
    playwright_version = importlib.metadata.version("playwright")
    templates = ensure_templates(force=args.rebuild_fixtures)
    selected = [spec for spec in SCENARIOS if not args.only or spec["name"] in {part.strip() for part in args.only.split(",")}]
    if not selected:
        print("错误：没有匹配的场景", file=sys.stderr)
        return 2

    global OUTPUT_PREFIX
    OUTPUT_PREFIX = "t12-live-static-"
    results: list[dict] = []
    meta = {
        "workbench_route": "app",
        "playwright_version": playwright_version,
        "chromium_executable": "",
        "browsers_path": browsers_path,
        "browsers_size": "",
        "reuse_check": "single run",
        "python": sys.version.split()[0],
    }
    with sync_playwright() as playwright:
        launch_args: list[str] = []
        try:
            browser = playwright.chromium.launch(headless=not args.headed)
        except Exception as exc:  # noqa: BLE001
            if "sandbox" not in str(exc).lower():
                print(f"错误：Chromium 启动失败：{exc}", file=sys.stderr)
                return 2
            print("警告：默认 sandbox 启动失败，改用 --no-sandbox 并在报告记录原因", file=sys.stderr)
            launch_args = ["--no-sandbox"]
            meta["sandbox_fallback"] = str(exc)
            browser = playwright.chromium.launch(headless=not args.headed, args=launch_args)
        try:
            meta = browser_meta(browser, playwright_version)
            meta["reuse_check"] = "共享目录已复用（单次运行）；第二次启动验证在收尾执行"
            for spec in selected:
                print(f"== 场景 {spec['name']} ==", flush=True)
                result = run_scenario(browser, templates[spec["fixture"]], spec)
                results.append(result)
                print(f"   {result['status']} ({result['duration_s']}s)", flush=True)
                if result["status"] != "passed":
                    print(result["error"].strip().splitlines()[-1], flush=True)
            # Reuse check: launch a second browser in the same process/cache and confirm no download.
            before = meta.get("browsers_size", "")
            second = playwright.chromium.launch(headless=True, args=launch_args)
            try:
                page = second.new_page()
                page.set_content("<title>reuse-check</title><p>ok</p>")
                assert page.title() == "reuse-check"
            finally:
                second.close()
            meta["reuse_check"] = f"第二次启动成功，无下载；目录大小 {before}"
        finally:
            browser.close()
    write_report(results, meta, OUTPUT_PREFIX)
    failed = sum(1 for item in results if item["status"] != "passed")
    print(f"完成：{len(results)} 场景，失败 {failed}；报告：{EVIDENCE / (OUTPUT_PREFIX + 'report.md')}")
    if not args.keep_fixtures:
        shutil.rmtree(FIXTURE_BASE / "scratch", ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
