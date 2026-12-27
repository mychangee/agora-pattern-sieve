# T12 live workbench browser check

生成时间：2026-12-27T07:54:49Z
工作台路由：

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
| auth | passed | 1.383 | t12-live-static-auth.png |  |
| filters | passed | 2.044 | t12-live-static-filters.png |  |
| single | passed | 2.436 | t12-live-static-single-label.png |  |
| batch | passed | 5.958 | t12-live-static-batch.png |  |
| moves | passed | 1.702 | t12-live-static-moves.png |  |
| collect | passed | 1.111 | t12-live-static-collect.png, t12-live-static-collect-undo.png |  |
| conflicts | passed | 3.296 | t12-live-static-conflicts.png, t12-live-static-conflicts-resolved.png |  |
| triage-mismatch | passed | 1.269 | t12-live-static-triage-mismatch.png |  |
| jobs | passed | 3.409 | t12-live-static-scan-done.png, t12-live-static-scan-running.png, t12-live-static-scan-cancelled.png |  |
| picker | passed | 2.782 | t12-live-static-picker.png |  |

## 场景明细

### auth (passed)

- 时间：2026-12-27T07:54:23Z 到 2026-12-27T07:54:24Z
- 截图：t12-live-static-auth.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:39583/app?token=REDACTED
按 Ctrl+C 停止。
```

### filters (passed)

- 时间：2026-12-27T07:54:24Z 到 2026-12-27T07:54:26Z
- 截图：t12-live-static-filters.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:38847/app?token=REDACTED
按 Ctrl+C 停止。
```

### single (passed)

- 时间：2026-12-27T07:54:26Z 到 2026-12-27T07:54:29Z
- 截图：t12-live-static-single-label.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:45691/app?token=REDACTED
按 Ctrl+C 停止。
```

### batch (passed)

- 时间：2026-12-27T07:54:29Z 到 2026-12-27T07:54:35Z
- 截图：t12-live-static-batch.png
- dialogs：[{"text": "全选当前筛选结果 6 张？", "accepted": true}, {"text": "确认将 2 张的备注写为「批量备注」？已有不同备注会被拒绝", "accepted": true}, {"text": "所选图片已有不同备注，需要 overwrite_notes=true 才覆盖\nimg-006.png: note_differs", "accepted": true}, {"text": "确认将 2 张的备注写为「批量备注」？将覆盖已有不同备注", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:42787/app?token=REDACTED
按 Ctrl+C 停止。
```

### moves (passed)

- 时间：2026-12-27T07:54:35Z 到 2026-12-27T07:54:37Z
- 截图：t12-live-static-moves.png
- dialogs：[{"text": "确认将 1 张从 review 移动到 reject？", "accepted": true}, {"text": "确认将 1 张移动到 reject？", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:42191/app?token=REDACTED
按 Ctrl+C 停止。
```

### collect (passed)

- 时间：2026-12-27T07:54:37Z 到 2026-12-27T07:54:38Z
- 截图：t12-live-static-collect.png, t12-live-static-collect-undo.png
- dialogs：[{"text": "确认复制候选图片到 annotation/images 并追加空白标签？", "accepted": true}, {"text": "确认撤销该批次？副本将移动到 meta/collect-undo，不删除。", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:38525/app?token=REDACTED
按 Ctrl+C 停止。
```

### conflicts (passed)

- 时间：2026-12-27T07:54:38Z 到 2026-12-27T07:54:41Z
- 截图：t12-live-static-conflicts.png, t12-live-static-conflicts-resolved.png
- dialogs：[{"text": "labels.tsv 已被外部修改，请重新载入后再提交", "accepted": true}, {"text": "确认用「ignore」解决冲突？", "accepted": true}, {"text": "确认用「remove_label_to_backup」解决冲突？", "accepted": true}, {"text": "确认用「add_blank_label」解决冲突？", "accepted": true}, {"text": "确认用「accept_new_sha」解决冲突？", "accepted": true}, {"text": "确认用「keep_first」解决冲突？", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:44171/app?token=REDACTED
按 Ctrl+C 停止。
```

### triage-mismatch (passed)

- 时间：2026-12-27T07:54:41Z 到 2026-12-27T07:54:42Z
- 截图：t12-live-static-triage-mismatch.png
- dialogs：[{"text": "确认用「trust_dir」解决冲突？", "accepted": true}, {"text": "确认用「trust_label」解决冲突？", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:46603/app?token=REDACTED
按 Ctrl+C 停止。
```

### jobs (passed)

- 时间：2026-12-27T07:54:42Z 到 2026-12-27T07:54:46Z
- 截图：t12-live-static-scan-done.png, t12-live-static-scan-running.png, t12-live-static-scan-cancelled.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:35675/app?token=REDACTED
按 Ctrl+C 停止。
```

### picker (passed)

- 时间：2026-12-27T07:54:46Z 到 2026-12-27T07:54:48Z
- 截图：t12-live-static-picker.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:44327/app?token=REDACTED
按 Ctrl+C 停止。
```

## 说明

- 所有夹具与截图均来自 Pillow 合成图片，不使用真实 annotation 语料或标签。
- token、cookie 在报告中已替换为 REDACTED；失败现场与 trace 保存在 `/tmp/opencode/t12-live-failures/`。
- 真实浏览器要求：本机 WSL 内 Playwright + Chromium headless，浏览器缓存共享在 `~/.local/share/playwright`。
