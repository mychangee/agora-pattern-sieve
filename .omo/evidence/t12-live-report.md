# T12 live workbench browser check

生成时间：2026-12-26T15:30:25Z

## 环境

- Playwright：1.66.1
- Chromium：/home/opencode/.local/share/playwright/chromium-1260/chrome-linux64/chrome
- PLAYWRIGHT_BROWSERS_PATH：/home/opencode/.local/share/playwright
- 浏览器目录大小：719.6 MB
- 复用验证：第二次启动成功，无下载；目录大小 719.6 MB
- Python：3.12.3

## 结果

总计 10，通过 10，失败 0。

| 场景 | 状态 | 耗时(s) | 截图 | 错误摘要 |
| --- | --- | --- | --- | --- |
| auth | passed | 0.848 | t12-live-auth.png |  |
| filters | passed | 1.286 | t12-live-filters.png |  |
| single | passed | 1.457 | t12-live-single-label.png |  |
| batch | passed | 2.789 | t12-live-batch.png |  |
| moves | passed | 1.171 | t12-live-moves.png |  |
| collect | passed | 0.994 | t12-live-collect.png, t12-live-collect-undo.png |  |
| conflicts | passed | 3.083 | t12-live-conflicts.png, t12-live-conflicts-resolved.png |  |
| triage-mismatch | passed | 0.774 | t12-live-triage-mismatch.png |  |
| jobs | passed | 3.766 | t12-live-scan-done.png, t12-live-scan-running.png, t12-live-scan-cancelled.png |  |
| picker | passed | 2.936 | t12-live-picker.png |  |

## 场景明细

### auth (passed)

- 时间：2026-12-26T15:30:05Z 到 2026-12-26T15:30:06Z
- 截图：t12-live-auth.png
- dialogs：[]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:42873/?token=REDACTED
按 Ctrl+C 停止。
```

### filters (passed)

- 时间：2026-12-26T15:30:06Z 到 2026-12-26T15:30:07Z
- 截图：t12-live-filters.png
- dialogs：[]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:43893/?token=REDACTED
按 Ctrl+C 停止。
```

### single (passed)

- 时间：2026-12-26T15:30:07Z 到 2026-12-26T15:30:09Z
- 截图：t12-live-single-label.png
- dialogs：[]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:44851/?token=REDACTED
按 Ctrl+C 停止。
```

### batch (passed)

- 时间：2026-12-26T15:30:09Z 到 2026-12-26T15:30:12Z
- 截图：t12-live-batch.png
- dialogs：[{"text": "全选当前筛选结果 6 张？", "accepted": true}, {"text": "确认将 2 张的备注写为「批量备注」？已有不同备注会被拒绝", "accepted": true}, {"text": "所选图片已有不同备注，需要 overwrite_notes=true 才覆盖\nimg-006.png: note_differs", "accepted": true}, {"text": "确认将 2 张的备注写为「批量备注」？将覆盖已有不同备注", "accepted": true}]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:36693/?token=REDACTED
按 Ctrl+C 停止。
```

### moves (passed)

- 时间：2026-12-26T15:30:12Z 到 2026-12-26T15:30:13Z
- 截图：t12-live-moves.png
- dialogs：[{"text": "确认将 1 张移动到 reject？", "accepted": true}]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:41223/?token=REDACTED
按 Ctrl+C 停止。
```

### collect (passed)

- 时间：2026-12-26T15:30:13Z 到 2026-12-26T15:30:14Z
- 截图：t12-live-collect.png, t12-live-collect-undo.png
- dialogs：[{"text": "确认复制候选图片到 annotation/images 并追加空白标签？", "accepted": true}, {"text": "确认撤销批次 20261226_153014_220ef0？文件会移动到 meta/collect-undo，不删除。", "accepted": true}]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:43541/?token=REDACTED
按 Ctrl+C 停止。
```

### conflicts (passed)

- 时间：2026-12-26T15:30:14Z 到 2026-12-26T15:30:17Z
- 截图：t12-live-conflicts.png, t12-live-conflicts-resolved.png
- dialogs：[{"text": "labels.tsv 已被外部修改，请重新载入后再提交", "accepted": true}, {"text": "确认用「ignore」解决冲突？", "accepted": true}, {"text": "确认用「remove_label_to_backup」解决冲突？", "accepted": true}, {"text": "确认用「add_blank_label」解决冲突？", "accepted": true}, {"text": "确认用「accept_new_sha」解决冲突？", "accepted": true}, {"text": "确认用「keep_first」解决冲突？", "accepted": true}]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:45871/?token=REDACTED
按 Ctrl+C 停止。
```

### triage-mismatch (passed)

- 时间：2026-12-26T15:30:17Z 到 2026-12-26T15:30:18Z
- 截图：t12-live-triage-mismatch.png
- dialogs：[{"text": "确认用「trust_dir」解决冲突？", "accepted": true}, {"text": "确认用「trust_label」解决冲突？", "accepted": true}]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:36149/?token=REDACTED
按 Ctrl+C 停止。
```

### jobs (passed)

- 时间：2026-12-26T15:30:18Z 到 2026-12-26T15:30:22Z
- 截图：t12-live-scan-done.png, t12-live-scan-running.png, t12-live-scan-cancelled.png
- dialogs：[{"text": "输出目录已存在且非空：/tmp/opencode/t12-live-fixture/scratch/jobs/occupied；需要 overwrite_out=true 确认\n确认覆盖该目录下的 report 文件？", "accepted": true}]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:40481/?token=REDACTED
按 Ctrl+C 停止。
```

### picker (passed)

- 时间：2026-12-26T15:30:22Z 到 2026-12-26T15:30:24Z
- 截图：t12-live-picker.png
- dialogs：[]
- server 日志摘要：
```text
审阅工作台：http://127.0.0.1:33121/?token=REDACTED
按 Ctrl+C 停止。
```

## 说明

- 所有夹具与截图均来自 Pillow 合成图片，不使用真实 annotation 语料或标签。
- token、cookie 在报告中已替换为 REDACTED；失败现场与 trace 保存在 `/tmp/opencode/t12-live-failures/`。
- 真实浏览器要求：本机 WSL 内 Playwright + Chromium headless，浏览器缓存共享在 `~/.local/share/playwright`。
