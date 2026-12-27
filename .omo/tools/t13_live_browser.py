#!/usr/bin/env python3
from __future__ import annotations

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
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / ".omo" / "evidence"
BASE = Path("/tmp/opencode/t13-live-fixture")
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from tests import fixtures as fx  # noqa: E402
from pattern_sieve.triage import TriageStore  # noqa: E402


def build_fixture() -> Path:
    if BASE.exists():
        shutil.rmtree(BASE)
    root = BASE / "annotation"
    (root / "images").mkdir(parents=True)
    (root / "reports").mkdir()
    rows = ["filename\tlabel\tnote\tsource\tlocation\tsieve_verdict"]
    for index, (name, label) in enumerate([("a.png", "good"), ("b.png", "bad")]):
        fx.save_png(fx.patterned_with_two_colors((64 + 16 * index, 64 + 16 * index)), root / "images" / name)
        rows.append(f"{name}\t{label}\t\tphase1-97\tpattern-sieve/annotation/images/{name}\t{'keep' if label == 'good' else 'reject'}")
    (root / "labels.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    TriageStore(root).migrate_annotation()
    (root / "report.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "images": [],
                "duplicate_clusters": [
                    {"cluster_id": "dup-test", "exact": True, "representative": "a.png", "members": ["a.png", "b.png"], "edges": []}
                ],
            }
        ),
        encoding="utf-8",
    )
    src = BASE / "apply-src"
    src.mkdir()
    images = []
    for index, verdict in enumerate(["reject", "review"]):
        path = src / f"move-{index}.png"
        fx.save_png(fx.solid(color=(30 + index * 50, 70, 110), size=(64, 64)), path)
        images.append(
            {
                "path": str(path),
                "rel_path": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "verdict": verdict,
                "meta": {},
                "results": [],
            }
        )
    (BASE / "apply-report.json").write_text(json.dumps({"schema_version": 1, "images": images}), encoding="utf-8")
    (BASE / "empty-models").mkdir()
    sort_src = BASE / "sort-src"
    sort_src.mkdir()
    fx.save_png(fx.solid(color=(30, 80, 120), size=(64, 64)), sort_src / "s1.png")
    fx.save_png(fx.patterned_with_two_colors((64, 64)), sort_src / "s2.png")
    return BASE


def start_server(scratch: Path):
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        [sys.executable, "-m", "pattern_sieve", "triage", "serve", str(scratch / "annotation"), "--port", "0", "--allow-root", str(scratch)],
        cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, env=env,
    )
    q: queue.Queue[str | None] = queue.Queue()
    lines: list[str] = []

    def reader():
        assert proc.stdout
        for line in proc.stdout:
            q.put(line.rstrip("\n"))
        q.put(None)

    threading.Thread(target=reader, daemon=True).start()
    deadline = time.monotonic() + 10
    port = token = None
    while time.monotonic() < deadline:
        try:
            line = q.get(timeout=0.2)
        except queue.Empty:
            continue
        if line is None:
            break
        lines.append(line)
        match = re.search(r"工作台：http://127\.0\.0\.1:(\d+)/app\?token=([A-Za-z0-9_\-]+)", line)
        if match:
            port, token = int(match.group(1)), match.group(2)
            break
    if port is None or token is None:
        proc.kill()
        raise SystemExit("server 未就绪:\n" + "\n".join(lines))
    return proc, port, token


def main() -> int:
    browsers_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    if not browsers_path:
        print('错误：未设置 PLAYWRIGHT_BROWSERS_PATH（export PLAYWRIGHT_BROWSERS_PATH="$HOME/.local/share/playwright"）', file=sys.stderr)
        return 2
    from playwright.sync_api import expect, sync_playwright

    scratch = build_fixture()
    proc, port, token = start_server(scratch)
    errors: list[str] = []
    console_errors: list[str] = []
    shots: list[str] = []
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(f"http://127.0.0.1:{port}/app?token={token}", wait_until="domcontentloaded")
            expect(page.locator("#nav")).to_be_visible()
            for route in ("scan", "review", "sort", "collect", "apply", "models", "prompt", "config"):
                page.goto(f"http://127.0.0.1:{port}/app#/{route}", wait_until="domcontentloaded")
                page.wait_for_timeout(250)
                path = EVIDENCE / f"t13-live-{route}.png"
                page.screenshot(path=str(path))
                shots.append(path.name)
            # native review workbench
            page.goto(f"http://127.0.0.1:{port}/app#/review", wait_until="domcontentloaded")
            expect(page.locator("#review-workbench #items .card").first).to_be_visible(timeout=10000)
            expect(page.locator("iframe")).to_have_count(0)
            expect(page.locator("#picker-dialog")).to_have_count(1)
            expect(page.locator("#multi-filter")).to_be_visible()
            expect(page.locator("#multi-filter [data-multi-filter]")).not_to_have_count(0)
            page.locator("#items .card img").first.click()
            expect(page.locator("#lightbox")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator("#lightbox")).not_to_be_visible()
            assert page.locator("#review-workbench button[data-move]").count() == 0
            page.locator('#review-workbench button[data-tab="duplicates"]').click()
            expect(page.locator("#review-workbench #dups-list")).to_contain_text("dup-test")
            expect(page.locator("#review-workbench #dups-list button[data-dup-move]")).to_have_count(0)
            path = EVIDENCE / "t13-live-workbench.png"
            page.screenshot(path=str(path))
            shots.append(path.name)
            page.locator("#review-workbench #dups-list a", has_text="去分拣页处理").click()
            expect(page).to_have_url(f"http://127.0.0.1:{port}/app#/sort?cluster=dup-test", timeout=10000)
            expect(page.locator("#sort-workspace-setup")).to_be_visible(timeout=10000)
            expect(page.locator("#sort-workspace-current")).to_have_text("未配置")
            path = EVIDENCE / "t13-live-sort-setup.png"
            page.screenshot(path=str(path))
            shots.append(path.name)
            page.locator("#sort-workspace-path").fill(str(scratch / "sort-src"))
            page.locator("#sort-workspace-use").click()
            expect(page.locator("#sort-workbench #items .card").first).to_be_visible(timeout=10000)
            expect(page.locator("#sort-workbench #items .card")).to_have_count(2)
            expect(page.locator("#sort-workspace-setup")).to_be_hidden()
            expect(page.locator("#sort-workbench button[data-move]").first).to_be_enabled()
            path = EVIDENCE / "t13-live-sort-workspace.png"
            page.screenshot(path=str(path))
            shots.append(path.name)
            page.goto(f"http://127.0.0.1:{port}/app#/review", wait_until="domcontentloaded")
            expect(page.locator("#review-workbench #items .card").first).to_be_visible(timeout=10000)
            # native review CLI tools: eval form endpoint
            page.locator('[data-review-view="tools"]').click()
            page.locator("#eval-reports").fill(str(scratch / "apply-report.json"))
            page.locator("#eval-labels").fill(str(scratch / "annotation" / "labels.tsv"))
            page.locator("#eval-out").fill(str(scratch / "eval-out"))
            page.locator("#eval-run").click()
            expect(page.locator("#eval-result")).to_contain_text("summary", timeout=10000)
            # config preview on scan page
            page.goto(f"http://127.0.0.1:{port}/app#/scan", wait_until="domcontentloaded")
            page.evaluate("() => sessionStorage.setItem('t13:form:scan', JSON.stringify({ 'scan-out': 'sieve-out' }))")
            page.reload(wait_until="domcontentloaded")
            expect(page.locator("#scan-out")).to_have_value("")
            expect(page.locator("#scan-overwrite")).not_to_be_checked()
            page.locator("#scan-config-text").fill("[semantic]\nenabled = true\n")
            page.locator("#scan-preview-config").click()
            expect(page.locator("#scan-config-result")).to_contain_text("config_hash")
            # models list with empty model dir (fast, no model hashing)
            page.goto(f"http://127.0.0.1:{port}/app#/models", wait_until="domcontentloaded")
            page.locator("#models-dir").fill(str(scratch / "empty-models"))
            page.locator("#models-list").click()
            expect(page.locator("#models-rows")).to_contain_text("missing", timeout=10000)
            # apply preview + commit
            page.goto(f"http://127.0.0.1:{port}/app#/apply", wait_until="domcontentloaded")
            page.locator("#apply-report").fill(str(scratch / "apply-report.json"))
            page.locator("#apply-dest").fill(str(scratch / "dest"))
            page.locator("#apply-preview").click()
            expect(page.locator("#apply-summary")).to_contain_text("计划搬运 2 张")
            page.locator("#apply-confirm").check()
            page.locator("#apply-commit").click()
            expect(page.locator("#apply-result")).to_contain_text("已搬运 2 张", timeout=10000)
            path = EVIDENCE / "t13-live-apply-done.png"
            page.screenshot(path=str(path))
            shots.append(path.name)
            mappings = sorted((scratch / "dest").glob("待筛选_*/mapping.tsv"))
            assert mappings, "apply 未生成 mapping.tsv"
            page.locator("#apply-undo-mapping").fill(str(mappings[0]))
            page.locator("#apply-undo-preview").click()
            expect(page.locator("#apply-undo-result")).to_contain_text('"dry_run": true', timeout=10000)
            page.locator("#apply-undo-confirm").check()
            page.locator("#apply-undo-run").click()
            expect(page.locator("#apply-undo-result")).to_contain_text("已回滚 2 张", timeout=10000)
            # prompt compare page quick
            page.goto(f"http://127.0.0.1:{port}/app#/prompt", wait_until="domcontentloaded")
            page.locator('[data-subtab="compare"]').click()
            page.locator("#cmp-before").fill(str(scratch / "apply-report.json"))
            page.locator("#cmp-after").fill(str(scratch / "apply-report.json"))
            page.locator("#cmp-out").fill(str(scratch / "compare-out"))
            page.locator("#cmp-run").click()
            expect(page.locator("#cmp-result")).to_contain_text("before 2 张", timeout=10000)
            # config doctor
            page.goto(f"http://127.0.0.1:{port}/app#/config", wait_until="domcontentloaded")
            page.locator("#doctor-run").click()
            expect(page.locator("#doctor-result")).to_contain_text("状态", timeout=10000)
            browser.close()
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    results = {
        "status": "passed" if not errors and not console_errors else "failed",
        "page_errors": errors,
        "console_errors": console_errors,
        "screenshots": shots,
        "checks": ["8 pages load", "native review workbench", "review lightbox", "review multi-filter", "review duplicate readonly + sort deep link", "sort workspace setup + init", "eval form", "scan default out blank", "scan config preview", "models list missing", "apply preview+commit+undo", "prompt compare", "doctor"],
    }
    (EVIDENCE / "t13-live-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# T13 live browser check",
        "",
        f"- 状态：{results['status']}",
        f"- page errors：{len(errors)}",
        f"- console errors：{len(console_errors)}",
        f"- 截图：{', '.join(shots)}",
        f"- 检查项：{', '.join(results['checks'])}",
        "",
        "使用共享 Playwright headless Chromium（`PLAYWRIGHT_BROWSERS_PATH=~/.local/share/playwright`），合成夹具，零外网请求。",
    ]
    (EVIDENCE / "t13-live-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False))
    return 0 if results["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
