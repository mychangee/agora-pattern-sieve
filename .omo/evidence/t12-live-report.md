# T12 live workbench check

日期：2026-12-26

## 自动化验证（实测）

- `python3 -m pytest -q -m "not ml"`：默认测试通过（见最终测试输出）。
- `python3 -m pytest -q -m ml`：8 个真实模型推理 / OCR 测试通过。
- 从 `_html_page(token, nonce)` 提取内联脚本，执行 `node --check /tmp/opencode/t12-ui-script.js`：通过（js-syntax-ok）。
- HTTP API 测试覆盖：一次性 bootstrap token 303 + 过期拒绝、Host/Origin 精确端口、Cookie CSRF、CSP script nonce、请求体 413、非法 JSON 400、allow-root 与符号链接逃逸拒绝、ETag/304、ids_only、冲突解决、scan job 生命周期/取消/重启 interrupted。
- T12 第 8 项路径选择弹窗：`tests/test_triage_fs.py` 覆盖目录列表、hidden/ext 过滤、嵌套允许根、符号链接、截断、未读权限、`out_not_empty` 守卫与页面契约；页面脚本再次通过 `node --check`。真实浏览器点击选择仍受下方环境限制跳过。

## 真实浏览器实测（跳过）

- 跳过原因：本机未安装 chromium/chrome/firefox，也未安装 playwright/selenium/pyppeteer，无法按要求启动真实浏览器与截图。
- 未生成 `.omo/evidence/t12-live-*.png`，未伪造截图或浏览器结果。
- 已覆盖的替代证据：Node 脚本语法检查 + 上述 HTTP/API 自动化测试。真实浏览器交互（批量 Shift 连选、键盘 G/B/U/Z、扫描进度条刷新恢复、冲突按钮确认）仍需在有浏览器的环境补测。
