import { api, formatError } from "../api.js";
import { el, textValue, boolValue, numberValue } from "../dom.js";
import { openPicker } from "../picker.js";
import { jobTracker, renderJobBox } from "../jobs.js";
import { setDirty } from "../router.js";

export default {
  title: "扫描",
  render(root) {
    root.innerHTML = `
      <section class="card" data-cli-command="scan">
        <h2>扫描</h2>
        <div class="grid2">
          <label class="field" data-cli-option="root"><span>扫描目录</span><div class="row"><input id="scan-root" class="grow" placeholder="/path/to/images"><button type="button" data-pick="scan-root" data-mode="dir">浏览</button></div></label>
          <label class="field" data-cli-option="-o"><span>输出目录（可选）</span><div class="row"><input id="scan-out" class="grow" placeholder="留空自动生成 triage-out/<job>"><button type="button" data-pick="scan-out" data-mode="dir" data-new="1">浏览</button><button type="button" data-pick-clear="scan-out">清空</button></div></label>
          <label class="field" data-cli-option="--config"><span>TOML 配置（可选）</span><div class="row"><input id="scan-config" class="grow" placeholder="sieve.toml"><button type="button" data-pick="scan-config" data-mode="file" data-ext="toml">浏览</button><button type="button" data-pick-clear="scan-config">清空</button></div></label>
        </div>
        <div class="row">
          <label class="check" data-cli-option="--only-failed"><input id="scan-only-failed" type="checkbox"> 仅输出 reject/review</label>
          <label class="check" data-cli-option="--quiet"><input id="scan-quiet" type="checkbox"> quiet</label>
          <label class="check"><input id="scan-overwrite" type="checkbox"> 覆盖已有输出目录（仅重写 report 文件）</label>
          <label class="check" data-cli-option="--no-cache"><input id="scan-no-cache" type="checkbox"> 禁用缓存</label>
          <label class="check" data-cli-option="--refresh"><input id="scan-refresh" type="checkbox"> 刷新缓存</label>
          <label class="field" data-cli-option="--cache-dir"><span>缓存目录（可选）</span><div class="row"><input id="scan-cache-dir" class="grow" placeholder="~/.cache/pattern-sieve/scan-cache"><button type="button" data-pick="scan-cache-dir" data-mode="dir">浏览</button></div></label>
          <label class="field" data-cli-option="--cache-max-mb"><span>缓存上限 MB</span><input id="scan-cache-max-mb" type="number" value="512" min="0"></label>
          <span data-cli-option="--print-config"><button type="button" id="scan-preview-config">配置预览 / 校验（只读）</button></span>
          <button type="button" class="primary" id="scan-start">开始扫描</button>
          <button type="button" id="scan-cancel" class="danger">取消当前任务</button>
        </div>
        <label class="field" data-cli-option="config_text"><span>或粘贴 TOML 仅预览（不保存，不能直接用于扫描）</span><textarea id="scan-config-text" placeholder="[semantic]&#10;enabled = true"></textarea></label>
        <div id="scan-config-result"></div>
        <div id="scan-error" class="error"></div>
        <div id="scan-job" class="card"></div>
        <div class="row"><button type="button" id="use-report" hidden>用此报告预览采集</button></div>
      </section>`;
    const pickerConfig = { mode: "dir" };
    root.querySelectorAll("[data-pick]").forEach((button) => {
      button.addEventListener("click", () => openPicker(button.dataset.pick, {
        mode: button.dataset.mode,
        exts: button.dataset.ext ? button.dataset.ext.split(",") : null,
        allowNewSubdir: button.dataset.new === "1",
      }));
    });
    root.querySelectorAll("[data-pick-clear]").forEach((button) => button.addEventListener("click", () => {
      const input = root.querySelector(`#${button.dataset.pickClear}`);
      if (input) { input.value = ""; input.focus(); }
    }));
    let currentJobId = localStorage.getItem("sieveJob:scan") || localStorage.getItem("sieveJob") || "";
    let currentJob = null;
    const jobBox = root.querySelector("#scan-job");
    const errorBox = root.querySelector("#scan-error");
    const useReport = root.querySelector("#use-report");
    let unsubscribe = null;
    function showUseReport(job) {
      currentJob = job || null;
      useReport.hidden = !(job && job.status === "done" && job.report_path);
    }
    function listen(jobId) {
      if (unsubscribe) unsubscribe();
      currentJobId = jobId;
      localStorage.setItem("sieveJob:scan", jobId);
      unsubscribe = jobTracker.track(jobId, (job, error) => {
        renderJobBox(jobBox, job, error);
        showUseReport(job);
      });
    }
    if (currentJobId) listen(currentJobId);
    root.querySelector("#scan-preview-config").addEventListener("click", async () => {
      errorBox.textContent = "";
      try {
        const payload = {};
        const configPath = textValue("scan-config");
        const configText = textValue("scan-config-text");
        if (configText) payload.config_text = textValue("scan-config-text");
        else if (configPath) payload.config = configPath;
        const data = await api("/api/scan/config-preview", { method: "POST", body: JSON.stringify(payload) });
        const box = root.querySelector("#scan-config-result");
        box.replaceChildren(el("div", { class: "muted", text: `config_hash: ${data.config_hash}（只读预览，不保存）` }), el("pre", { text: JSON.stringify(data.config, null, 2) }));
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    async function submitScan(payload) {
      errorBox.textContent = "";
      try {
        const data = await api("/api/jobs/scan", { method: "POST", body: JSON.stringify(payload) });
        renderJobBox(jobBox, data.job);
        listen(data.job.id);
      } catch (error) {
        if (error.code === "out_not_empty") {
          errorBox.textContent = "输出目录已有旧报告。如需覆盖请勾选“覆盖已有输出目录”，或换一个空目录。";
          return;
        }
        errorBox.textContent = formatError(error);
      }
    }
    useReport.addEventListener("click", () => {
      if (!currentJob || !currentJob.report_path) return;
      setDirty(false);
      location.hash = `#/collect?report=${encodeURIComponent(currentJob.report_path)}`;
    });
    root.querySelector("#scan-start").addEventListener("click", () => {
      showUseReport(null);
      const payload = { root: textValue("scan-root"), only_failed: boolValue("scan-only-failed"), quiet: boolValue("scan-quiet") };
      if (textValue("scan-out")) payload.out = textValue("scan-out");
      if (textValue("scan-config")) payload.config = textValue("scan-config");
      if (payload.only_failed) payload.only_failed = true;
      if (payload.quiet) payload.quiet = true;
      if (boolValue("scan-overwrite")) payload.overwrite_out = true;
      if (textValue("scan-cache-dir")) payload.cache_dir = textValue("scan-cache-dir");
      if (boolValue("scan-no-cache")) payload.no_cache = true;
      if (boolValue("scan-refresh")) payload.refresh = true;
      const cacheMb = numberValue("scan-cache-max-mb");
      if (cacheMb != null) payload.cache_max_mb = cacheMb;
      submitScan(payload);
    });
    root.querySelector("#scan-cancel").addEventListener("click", async () => {
      if (!currentJobId) return;
      try { await api(`/api/jobs/${encodeURIComponent(currentJobId)}/cancel`, { method: "POST", body: "{}" }); } catch (error) { errorBox.textContent = formatError(error); }
    });
    return () => { if (unsubscribe) unsubscribe(); };
  },
};
