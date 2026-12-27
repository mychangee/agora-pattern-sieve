# T13 live browser check

- 状态：passed
- page errors：0
- console errors：0
- 截图：t13-live-scan.png, t13-live-review.png, t13-live-collect.png, t13-live-apply.png, t13-live-models.png, t13-live-prompt.png, t13-live-config.png, t13-live-workbench.png, t13-live-apply-done.png
- 检查项：7 pages load, static /review workbench, scan default out blank, scan config preview, models list missing, apply preview+commit, prompt compare

使用共享 Playwright headless Chromium（`PLAYWRIGHT_BROWSERS_PATH=~/.local/share/playwright`），合成夹具，零外网请求。
