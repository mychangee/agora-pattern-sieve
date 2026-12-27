# T13 live browser check

- 状态：passed
- page errors：0
- console errors：0
- 截图：t13-live-scan.png, t13-live-review.png, t13-live-sort.png, t13-live-collect.png, t13-live-apply.png, t13-live-models.png, t13-live-prompt.png, t13-live-config.png, t13-live-workbench.png, t13-live-sort-setup.png, t13-live-sort-workspace.png, t13-live-apply-done.png
- 检查项：8 pages load, native review workbench, review lightbox, review multi-filter, review duplicate readonly + sort deep link, sort workspace setup + init, eval form, scan default out blank, scan config preview, models list missing, apply preview+commit+undo, prompt compare, doctor

使用共享 Playwright headless Chromium（`PLAYWRIGHT_BROWSERS_PATH=~/.local/share/playwright`），合成夹具，零外网请求。
