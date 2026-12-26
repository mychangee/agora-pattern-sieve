# .omo/tools

## T12 真实浏览器验收

`t12_live_browser.py` 是可选的 Playwright 验收工具，不进入包依赖，也不被默认 `pytest` 收集。

### 一次性安装（用户级共享）

```bash
mkdir -p ~/.local/share/playwright
export PLAYWRIGHT_BROWSERS_PATH="$HOME/.local/share/playwright"
# 写入 ~/.profile 与 ~/.bashrc 后可跨 shell 复用
python3 -m pip install --break-system-packages --user playwright
python3 -m playwright install chromium
```

网络下载慢时可临时指定镜像：

```bash
export PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"
python3 -m playwright install chromium --no-progress
```

浏览器缓存在 `~/.local/share/playwright`，同用户下其他项目设置同一 `PLAYWRIGHT_BROWSERS_PATH` 即可复用。不要设成 `/tmp` 或 `PLAYWRIGHT_BROWSERS_PATH=0`。

### 运行

```bash
cd /home/opencode/oc-project/pattern-sieve
export PLAYWRIGHT_BROWSERS_PATH="$HOME/.local/share/playwright"
python3 .omo/tools/t12_live_browser.py
# 只跑部分场景 / 显示 WSLg 窗口 / 重建夹具
python3 .omo/tools/t12_live_browser.py --only conflicts,picker
python3 .omo/tools/t12_live_browser.py --headed
python3 .omo/tools/t12_live_browser.py --rebuild-fixtures
```

- 夹具生成在 `/tmp/opencode/t12-live-fixture`，全部为 Pillow 合成图片，不读取真实 `annotation/`。
- 结果写入 `.omo/evidence/t12-live-results.json` 与 `.omo/evidence/t12-live-report.md`，截图写入 `.omo/evidence/t12-live-*.png`。
- 失败现场、trace、页面 HTML 保存在 `/tmp/opencode/t12-live-failures/<scenario>/`。
- 每个场景独立复制夹具、启动真实 `sieve triage serve` 子进程、使用独立 Chromium context；禁止外部网络请求，token/cookie 在报告中脱敏。

### 本次验收发现并修复的问题

- 批量选择 Shift 连选：原实现监听 `change` 事件读取 `shiftKey`，但 `change` 事件没有该字段；改为在 checkbox `click` 事件处理范围选择。
- 单张备注保存后未更新前端 `REVISION`，紧接着的键盘/按钮动作会使用旧 revision 触发 409；`doNote` 现在从响应更新 revision。
- 路径弹窗重新打开时保留上一次列表，初始加载完成前可能点到旧项；打开时清空列表与路径显示。
- 冲突页执行撤销后未刷新冲突列表；撤销后用当前激活面板刷新 conflicts。
- `/api/conflicts` 的 `show_ignored` 查询参数此前用 `bool(list)` 解析，`show_ignored=0` 仍为真；改为只接受 `1/true/yes`。
