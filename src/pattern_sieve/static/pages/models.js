import { api, formatError } from "../api.js";
import { el, textValue, boolValue, table } from "../dom.js";
import { openPicker } from "../picker.js";
import { jobTracker, renderJobBox } from "../jobs.js";

export default {
  title: "模型管理",
  render(root) {
    root.innerHTML = `
      <section class="card" data-cli-command="models list">
        <h2>模型管理</h2>
        <div class="grid2">
          <label class="field" data-cli-option="--only"><span>--only</span><input id="models-only" placeholder="clip | ocr | 模型名"></label>
          <label class="field" data-cli-option="--model-dir"><span>本地模型目录</span><div class="row"><input id="models-dir" class="grow"><button type="button" data-pick="models-dir" data-mode="dir">浏览</button></div></label>
        </div>
        <div class="row">
          <button type="button" id="models-list">刷新状态</button>
          <span data-cli-command="models verify"><button type="button" id="models-verify">校验</button></span>
        </div>
        <div id="models-error" class="error"></div>
        <div id="models-rows"></div>
        <div id="models-verify-result"></div>
      </section>
      <section class="card" data-cli-command="models fetch">
        <h3>获取模型（显式确认后下载，不会自动执行）</h3>
        <div class="grid2">
          <label class="field" data-cli-option="--mirror"><span>--mirror</span><input id="models-mirror" placeholder="https://hf-mirror.com"></label>
          <label class="field" data-cli-option="--force"><span><input id="models-force" type="checkbox"> --force 强制重新获取</span></label>
          <label class="field" data-cli-option="--quiet"><span><input id="models-quiet" type="checkbox"> --quiet</span></label>
        </div>
        <div class="row">
          <label class="check"><input id="models-confirm" type="checkbox"> 确认发起网络/本地复制请求</label>
          <button type="button" class="primary" id="models-fetch">获取模型</button>
          <button type="button" id="models-cancel" class="danger">取消任务</button>
        </div>
        <div id="models-fetch-error" class="error"></div>
        <div id="models-job" class="card"></div>
      </section>`;
    root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode })));
    const errorBox = root.querySelector("#models-error");
    const rowsBox = root.querySelector("#models-rows");
    const listPayload = () => {
      const payload = {};
      if (textValue("models-only")) payload.only = textValue("models-only");
      if (textValue("models-dir")) payload.model_dir = textValue("models-dir");
      return payload;
    };
    async function loadList() {
      errorBox.textContent = "";
      try {
        const data = await api("/api/models/list", { method: "POST", body: JSON.stringify(listPayload()) });
        rowsBox.replaceChildren(table(["模型", "角色", "状态", "大小", "路径"], data.models.map((row) => [row.model, row.role || "", el("span", { class: row.status === "ok" || row.status === "bundled" ? "ok" : "bad", text: row.status }), row.size ? `${(row.size / 1e6).toFixed(1)}MB` : "", row.path || ""])));
      } catch (error) { errorBox.textContent = formatError(error); }
    }
    root.querySelector("#models-list").addEventListener("click", loadList);
    root.querySelector("#models-verify").addEventListener("click", async () => {
      errorBox.textContent = "";
      try {
        const data = await api("/api/models/verify", { method: "POST", body: JSON.stringify(listPayload()) });
        const box = root.querySelector("#models-verify-result");
        box.replaceChildren(el("div", { class: data.errors.length ? "error" : "ok", text: data.errors.length ? `校验失败：\n${data.errors.join("\n")}` : "所有模型校验通过。" }), el("div", { class: "muted", text: `退出码 ${data.exit_code}` }));
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    let currentJobId = localStorage.getItem("sieveJob:models") || "";
    const jobBox = root.querySelector("#models-job");
    const fetchError = root.querySelector("#models-fetch-error");
    let unsubscribe = null;
    function listen(jobId) {
      if (unsubscribe) unsubscribe();
      currentJobId = jobId;
      localStorage.setItem("sieveJob:models", jobId);
      unsubscribe = jobTracker.track(jobId, (job, error) => renderJobBox(jobBox, job, error));
    }
    if (currentJobId) listen(currentJobId);
    root.querySelector("#models-fetch").addEventListener("click", async () => {
      fetchError.textContent = "";
      if (!boolValue("models-confirm")) { fetchError.textContent = "请先勾选确认"; return; }
      const payload = { confirm: true, force: boolValue("models-force"), quiet: boolValue("models-quiet") };
      if (textValue("models-only")) payload.only = textValue("models-only");
      if (textValue("models-mirror")) payload.mirror = textValue("models-mirror");
      if (textValue("models-dir")) payload.model_dir = textValue("models-dir");
      if (payload.force && !confirm("确认强制重新获取模型？")) return;
      try {
        const data = await api("/api/jobs/models-fetch", { method: "POST", body: JSON.stringify(payload) });
        renderJobBox(jobBox, data.job);
        listen(data.job.id);
      } catch (error) { fetchError.textContent = formatError(error); }
    });
    root.querySelector("#models-cancel").addEventListener("click", async () => {
      if (!currentJobId) return;
      try { await api(`/api/jobs/${encodeURIComponent(currentJobId)}/cancel`, { method: "POST", body: "{}" }); } catch (error) { fetchError.textContent = formatError(error); }
    });
    loadList();
    return () => { if (unsubscribe) unsubscribe(); };
  },
};
