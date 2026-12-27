# T12 live workbench browser check

生成时间：2026-12-27T07:17:15Z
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
| auth | passed | 1.567 | t12-live-static-auth.png |  |
| filters | passed | 2.506 | t12-live-static-filters.png |  |
| single | passed | 2.136 | t12-live-static-single-label.png |  |
| batch | passed | 5.671 | t12-live-static-batch.png |  |
| moves | passed | 1.605 | t12-live-static-moves.png |  |
| collect | passed | 1.202 | t12-live-static-collect.png, t12-live-static-collect-undo.png |  |
| conflicts | passed | 3.402 | t12-live-static-conflicts.png, t12-live-static-conflicts-resolved.png |  |
| triage-mismatch | passed | 1.245 | t12-live-static-triage-mismatch.png |  |
| jobs | passed | 3.441 | t12-live-static-scan-done.png, t12-live-static-scan-running.png, t12-live-static-scan-cancelled.png |  |
| picker | passed | 4.448 | t12-live-static-picker.png |  |

## 场景明细

### auth (passed)

- 时间：2026-12-27T07:16:47Z 到 2026-12-27T07:16:49Z
- 截图：t12-live-static-auth.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:39315/app?token=REDACTED
按 Ctrl+C 停止。
----------------------------------------
Exception occurred during processing of request from ('127.0.0.1', 55806)
Traceback (most recent call last):
  File "/usr/lib/python3.12/socketserver.py", line 692, in process_request_thread
    self.finish_request(request, client_address)
  File "/usr/lib/python3.12/socketserver.py", line 362, in finish_request
    self.RequestHandlerClass(request, client_address, self)
  File "/usr/lib/python3.12/socketserver.py", line 761, in __init__
    self.handle()
  File "/usr/lib/python3.12/http/server.py", line 438, in handle
    self.handle_one_request()
  File "/usr/lib/python3.12/http/server.py", line 404, in handle_one_request
    self.raw_requestline = self.rfile.readline(65537)
                           ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/lib/python3.12/socket.py", line 707, in readinto
    return self._sock.recv_into(b)
           ^^^^^^^^^^^^^^^^^^^^^^^
ConnectionResetError: [Errno 104] Connection reset by peer
----------------------------------------
```

### filters (passed)

- 时间：2026-12-27T07:16:49Z 到 2026-12-27T07:16:51Z
- 截图：t12-live-static-filters.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:46863/app?token=REDACTED
按 Ctrl+C 停止。
```

### single (passed)

- 时间：2026-12-27T07:16:51Z 到 2026-12-27T07:16:53Z
- 截图：t12-live-static-single-label.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:38775/app?token=REDACTED
按 Ctrl+C 停止。
```

### batch (passed)

- 时间：2026-12-27T07:16:53Z 到 2026-12-27T07:16:59Z
- 截图：t12-live-static-batch.png
- dialogs：[{"text": "全选当前筛选结果 6 张？", "accepted": true}, {"text": "确认将 2 张的备注写为「批量备注」？已有不同备注会被拒绝", "accepted": true}, {"text": "所选图片已有不同备注，需要 overwrite_notes=true 才覆盖\nimg-006.png: note_differs", "accepted": true}, {"text": "确认将 2 张的备注写为「批量备注」？将覆盖已有不同备注", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:36607/app?token=REDACTED
按 Ctrl+C 停止。
```

### moves (passed)

- 时间：2026-12-27T07:16:59Z 到 2026-12-27T07:17:01Z
- 截图：t12-live-static-moves.png
- dialogs：[{"text": "确认将 1 张从 review 移动到 reject？", "accepted": true}, {"text": "确认将 1 张移动到 reject？", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:34273/app?token=REDACTED
按 Ctrl+C 停止。
----------------------------------------
Exception occurred during processing of request from ('127.0.0.1', 49742)
```

### collect (passed)

- 时间：2026-12-27T07:17:01Z 到 2026-12-27T07:17:02Z
- 截图：t12-live-static-collect.png, t12-live-static-collect-undo.png
- dialogs：[{"text": "确认复制候选图片到 annotation/images 并追加空白标签？", "accepted": true}, {"text": "确认撤销该批次？副本将移动到 meta/collect-undo，不删除。", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:37379/app?token=REDACTED
按 Ctrl+C 停止。
```

### conflicts (passed)

- 时间：2026-12-27T07:17:02Z 到 2026-12-27T07:17:05Z
- 截图：t12-live-static-conflicts.png, t12-live-static-conflicts-resolved.png
- dialogs：[{"text": "labels.tsv 已被外部修改，请重新载入后再提交", "accepted": true}, {"text": "确认用「ignore」解决冲突？", "accepted": true}, {"text": "确认用「remove_label_to_backup」解决冲突？", "accepted": true}, {"text": "确认用「add_blank_label」解决冲突？", "accepted": true}, {"text": "确认用「accept_new_sha」解决冲突？", "accepted": true}, {"text": "确认用「keep_first」解决冲突？", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:38379/app?token=REDACTED
按 Ctrl+C 停止。
```

### triage-mismatch (passed)

- 时间：2026-12-27T07:17:05Z 到 2026-12-27T07:17:06Z
- 截图：t12-live-static-triage-mismatch.png
- dialogs：[{"text": "确认用「trust_dir」解决冲突？", "accepted": true}, {"text": "确认用「trust_label」解决冲突？", "accepted": true}]
- server 日志摘要：
```text
工作台：http://127.0.0.1:39071/app?token=REDACTED
按 Ctrl+C 停止。
```

### jobs (passed)

- 时间：2026-12-27T07:17:06Z 到 2026-12-27T07:17:10Z
- 截图：t12-live-static-scan-done.png, t12-live-static-scan-running.png, t12-live-static-scan-cancelled.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:39139/app?token=REDACTED
按 Ctrl+C 停止。
```

### picker (passed)

- 时间：2026-12-27T07:17:10Z 到 2026-12-27T07:17:14Z
- 截图：t12-live-static-picker.png
- dialogs：[]
- server 日志摘要：
```text
工作台：http://127.0.0.1:34985/app?token=REDACTED
按 Ctrl+C 停止。
```

## 说明

- 所有夹具与截图均来自 Pillow 合成图片，不使用真实 annotation 语料或标签。
- token、cookie 在报告中已替换为 REDACTED；失败现场与 trace 保存在 `/tmp/opencode/t12-live-failures/`。
- 真实浏览器要求：本机 WSL 内 Playwright + Chromium headless，浏览器缓存共享在 `~/.local/share/playwright`。
