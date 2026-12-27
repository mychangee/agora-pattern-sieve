import { api, formatError } from "../api.js";
import { el, textValue, table, boolValue } from "../dom.js";
import { openPicker } from "../picker.js";
import { artifactLinks } from "../artifacts.js";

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
        <div id="apply-error" class="error"></div>
        <div id="apply-summary"></div>
        <div id="apply-moves"></div>
        <div id="apply-result"></div>
      </section>`;
    root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null, allowNewSubdir: button.dataset.new === "1" })));
    let plan = null;
    const errorBox = root.querySelector("#apply-error");
    const summary = root.querySelector("#apply-summary");
    const movesBox = root.querySelector("#apply-moves");
    const resultBox = root.querySelector("#apply-result");
    const commitButton = root.querySelector("#apply-commit");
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
    commitButton.addEventListener("click", async () => {
      errorBox.textContent = "";
      if (!plan) { errorBox.textContent = "请先预览计划"; return; }
      if (!boolValue("apply-confirm")) { errorBox.textContent = "请勾选确认"; return; }
      if (!confirm(`确认搬运 ${(plan.moves || []).length} 张到 ${plan.dest}？`)) return;
      try {
        const payload = Object.assign({}, payloadBase(), { yes: true, plan_hash: plan.plan_hash, timestamp: plan.timestamp });
        const data = await api("/api/apply/commit", { method: "POST", body: JSON.stringify(payload) });
        resultBox.replaceChildren(el("div", { text: `已搬运 ${data.moved} 张，跳过 ${(data.skipped || []).length} 张` }), el("div", { class: "muted", text: data.mapping || "" }), artifactLinks(data.artifacts || []));
        plan = null;
        commitButton.disabled = true;
      } catch (error) { errorBox.textContent = formatError(error); }
    });
  },
};
