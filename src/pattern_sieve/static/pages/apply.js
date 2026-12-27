import { api, formatError } from "../api.js";
import { el, textValue, table, boolValue } from "../dom.js";
import { openPicker } from "../picker.js";
import { artifactLinks } from "../artifacts.js";
import { jobTracker, renderJobBox } from "../jobs.js";

export default {
  title: "归档搬运",
  render(root) {
    root.innerHTML = `
      <section class="card" data-cli-command="apply">
        <h2>归档搬运</h2>
        <div class="grid2">
          <label class="field" data-cli-option="report"><span>report.json</span><div class="row"><input id="apply-report" class="grow" placeholder="report.json"><button type="button" data-pick="apply-report" data-mode="file" data-ext="json">浏览</button></div></label>
          <label class="field" data-cli-option="--dest"><span>目标目录</span><div class="row"><input id="apply-dest" class="grow" placeholder="/path/to/dest"><button type="button" data-pick="apply-dest" data-mode="dir" data-new="1">浏览</button></div></label>
          <label class="field" data-cli-option="--verdict"><span>verdict</span><select id="apply-verdict"><option value="both">both</option><option value="reject">reject</option><option value="review">review</option></select></label>
        </div>
        <div class="row">
          <button type="button" id="apply-preview">预览计划（dry-run）</button>
          <label class="check" data-cli-option="--yes"><input id="apply-confirm" type="checkbox"> 我已确认计划</label>
          <button type="button" class="primary" id="apply-commit" disabled>确认搬运</button>
        </div>
        <div class="row">
          <label class="field" data-cli-option="--undo"><span>mapping.tsv 回滚</span><div class="row"><input id="apply-undo-mapping" class="grow" placeholder="mapping.tsv"><button type="button" data-pick="apply-undo-mapping" data-mode="file" data-ext="tsv">浏览</button></div></label>
          <label class="check" data-cli-option="--allow-unverified"><input id="apply-allow-unverified" type="checkbox"> allow-unverified</label>
          <label class="check" data-cli-option="--allow-partial"><input id="apply-allow-partial" type="checkbox"> allow-partial</label>
          <label class="check" data-cli-option="--yes"><input id="apply-undo-confirm" type="checkbox"> 确认回滚</label>
          <button type="button" id="apply-undo-preview">预览回滚</button>
          <button type="button" class="danger" id="apply-undo-run">执行回滚</button>
        </div>
        <div id="apply-error" class="error"></div>
        <div id="apply-summary"></div>
        <div id="apply-moves"></div>
        <div id="apply-result"></div>
        <div id="apply-undo-result"></div>
        <div id="apply-job" class="card"></div>
      </section>`;
    root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null, allowNewSubdir: button.dataset.new === "1" })));
    let plan = null;
    const errorBox = root.querySelector("#apply-error");
    const summary = root.querySelector("#apply-summary");
    const movesBox = root.querySelector("#apply-moves");
    const resultBox = root.querySelector("#apply-result");
    const jobBox = root.querySelector("#apply-job");
    const commitButton = root.querySelector("#apply-commit");
    let currentJobId = localStorage.getItem("sieveJob:apply") || "";
    let unsubscribe = null;
    function listen(jobId) {
      if (unsubscribe) unsubscribe();
      currentJobId = jobId;
      localStorage.setItem("sieveJob:apply", jobId);
      unsubscribe = jobTracker.track(jobId, (job, error) => {
        renderJobBox(jobBox, job, error);
        if (job && job.status === "done") {
          resultBox.replaceChildren(
            el("div", { text: `已搬运 ${job.moved || 0} 张，跳过 ${(job.skipped || []).length} 张` }),
            el("div", { class: "muted", text: job.mapping || "" }),
            artifactLinks(job.artifacts || []),
          );
        }
      });
    }
    if (currentJobId) listen(currentJobId);
    const payloadBase = () => ({ report: textValue("apply-report"), dest: textValue("apply-dest"), verdict: textValue("apply-verdict") || "both" });
    root.querySelector("#apply-preview").addEventListener("click", async () => {
      errorBox.textContent = "";
      resultBox.replaceChildren();
      try {
        plan = await api("/api/apply/preview", { method: "POST", body: JSON.stringify(payloadBase()) });
        const moves = plan.moves || [];
        summary.replaceChildren(el("div", { class: "muted", text: `计划搬运 ${moves.length} 张，跳过 ${(plan.skipped || []).length} 张，总字节 ${plan.total_bytes}；batch=${plan.batch_dir}` }));
        movesBox.replaceChildren(table(["源", "目标", "verdict"], moves.slice(0, 200).map((move) => [move.source, move.target, move.verdict])));
        if (moves.length > 200) movesBox.append(el("div", { class: "muted", text: `仅显示前 200 条，共 ${moves.length} 条` }));
        commitButton.disabled = false;
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    const undoBox = root.querySelector("#apply-undo-result");
    const undoPayload = (yes) => ({
      mapping: textValue("apply-undo-mapping"),
      yes,
      allow_unverified: boolValue("apply-allow-unverified"),
      allow_partial: boolValue("apply-allow-partial"),
    });
    root.querySelector("#apply-undo-preview").addEventListener("click", async () => {
      errorBox.textContent = "";
      try {
        const data = await api("/api/apply/undo", { method: "POST", body: JSON.stringify(undoPayload(false)) });
        undoBox.replaceChildren(el("pre", { text: JSON.stringify(data, null, 2) }));
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    root.querySelector("#apply-undo-run").addEventListener("click", async () => {
      errorBox.textContent = "";
      if (!boolValue("apply-undo-confirm")) { errorBox.textContent = "请勾选确认回滚"; return; }
      if (!confirm("确认按 mapping 回滚搬运？文件只搬回原位置，不删除。")) return;
      try {
        const data = await api("/api/apply/undo", { method: "POST", body: JSON.stringify(undoPayload(true)) });
        undoBox.replaceChildren(el("div", { class: "muted", text: `已回滚 ${data.moved || 0} 张` }), el("pre", { text: JSON.stringify(data, null, 2) }));
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    commitButton.addEventListener("click", async () => {
      errorBox.textContent = "";
      if (!plan) { errorBox.textContent = "请先预览计划"; return; }
      if (!boolValue("apply-confirm")) { errorBox.textContent = "请勾选确认"; return; }
      if (!confirm(`确认搬运 ${(plan.moves || []).length} 张到 ${plan.dest}？`)) return;
      try {
        const payload = Object.assign({}, payloadBase(), { yes: true, plan_hash: plan.plan_hash, timestamp: plan.timestamp });
        const data = await api("/api/jobs/apply", { method: "POST", body: JSON.stringify(payload) });
        renderJobBox(jobBox, data.job);
        listen(data.job.id);
        plan = null;
        commitButton.disabled = true;
      } catch (error) { errorBox.textContent = formatError(error); }
    });
  },
};
