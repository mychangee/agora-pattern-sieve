import { api, formatError } from "../api.js";
import { el, textValue, boolValue, numberValue, table } from "../dom.js";
import { openPicker } from "../picker.js";

export default {
  title: "候选采集",
  render(root, params = {}) {
    root.innerHTML = `
      <section class="card" data-cli-command="collect">
        <h2>候选采集</h2>
        <div class="grid2">
          <label class="field" data-cli-option="report"><span>report.json（undo 时可空）</span><div class="row"><input id="col-report" class="grow"><button type="button" data-pick="col-report" data-mode="file" data-ext="json">浏览</button><button type="button" data-pick-clear="col-report">清空</button></div></label>
          <label class="field" data-cli-option="--to"><span>annotation 目录（可选，默认 served root）</span><div class="row"><input id="col-to" class="grow"><button type="button" data-pick="col-to" data-mode="dir">浏览</button><button type="button" data-pick-clear="col-to">清空</button></div></label>
        </div>
        <div class="grid2">
          <label class="field" data-cli-option="--count"><span>count</span><input id="col-count" type="number" value="30" min="1"></label>
          <label class="field" data-cli-option="--strategy"><span>strategy</span><select id="col-strategy"><option value="boundary">boundary</option><option value="stratified">stratified</option><option value="random">random</option></select></label>
          <label class="field" data-cli-option="--seed"><span>seed</span><input id="col-seed" type="number" value="42"></label>
          <label class="field" data-cli-option="--max-per-prompt"><span>max-per-prompt</span><input id="col-max-per-prompt" type="number" value="2"></label>
          <label class="field" data-cli-option="--min-per-verdict"><span>min-per-verdict</span><input id="col-min-per-verdict" type="number" value="2"></label>
          <label class="field" data-cli-option="--max-bytes"><span>max-bytes（可选）</span><input id="col-max-bytes" type="number"></label>
        </div>
        <div class="row">
          <button type="button" id="col-preview">预览（dry-run）</button>
          <button type="button" class="primary" id="col-commit">确认复制</button>
          <label class="check" data-cli-option="--undo"><input id="col-undo" type="checkbox"> undo 批次</label>
          <label class="field" data-cli-option="--batch"><span>batch</span><input id="col-batch"></label>
          <label class="check" data-cli-option="--yes"><input id="col-yes" type="checkbox"> yes 确认执行</label>
          <button type="button" class="danger" id="col-undo-run">撤销批次</button>
        </div>
        <div id="col-error" class="error"></div>
        <div id="col-result"></div>
      </section>`;
    root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null })));
    root.querySelectorAll("[data-pick-clear]").forEach((button) => button.addEventListener("click", () => {
      const input = root.querySelector(`#${button.dataset.pickClear}`);
      if (input) { input.value = ""; input.focus(); }
    }));
    if (params.report) root.querySelector("#col-report").value = params.report;
    const errorBox = root.querySelector("#col-error");
    const resultBox = root.querySelector("#col-result");
    function basePayload() {
      const payload = {
        count: numberValue("col-count") ?? 30,
        strategy: textValue("col-strategy") || "boundary",
        seed: numberValue("col-seed") ?? 42,
        max_per_prompt: numberValue("col-max-per-prompt") ?? 2,
        min_per_verdict: numberValue("col-min-per-verdict") ?? 2,
      };
      if (textValue("col-report")) payload.report = textValue("col-report");
      if (textValue("col-to")) payload.to = textValue("col-to");
      if (numberValue("col-max-bytes") != null) payload.max_bytes = numberValue("col-max-bytes");
      return payload;
    }
    function renderResult(payload) {
      const data = payload.result || payload;
      const selected = data.selected || data.items || [];
      const parts = [];
      if (data.total_candidates != null) parts.push(`候选 ${data.total_candidates}`);
      if (selected.length) parts.push(`选中 ${selected.length}`);
      if (data.copied) parts.push(`已复制 ${data.copied.length}`);
      if (data.moved) parts.push(`已移动 ${data.moved.length}`);
      if (data.batch) parts.push(`批次 ${data.batch}`);
      resultBox.replaceChildren(el("div", { class: "muted", text: parts.join("，") || "完成" }), el("pre", { text: JSON.stringify(data, null, 2) }));
      if (data.batch) root.querySelector("#col-batch").value = data.batch;
    }
    async function runPreview() {
      errorBox.textContent = "";
      try { renderResult(await api("/api/collect/preview", { method: "POST", body: JSON.stringify(basePayload()) })); } catch (error) { errorBox.textContent = formatError(error); }
    }
    root.querySelector("#col-preview").addEventListener("click", runPreview);
    if (params.report) runPreview();
    root.querySelector("#col-commit").addEventListener("click", async () => {
      errorBox.textContent = "";
      if (!boolValue("col-yes")) { errorBox.textContent = "请先勾选 yes 确认"; return; }
      if (!confirm("确认复制候选图片到 annotation/images 并追加空白标签？")) return;
      try { renderResult(await api("/api/collect/commit", { method: "POST", body: JSON.stringify(Object.assign(basePayload(), { yes: true })) })); } catch (error) { errorBox.textContent = formatError(error); }
    });
    root.querySelector("#col-undo-run").addEventListener("click", async () => {
      errorBox.textContent = "";
      if (!boolValue("col-yes")) { errorBox.textContent = "请先勾选 yes 确认"; return; }
      if (!confirm("确认撤销该批次？副本将移动到 meta/collect-undo，不删除。")) return;
      const payload = { batch: textValue("col-batch"), yes: true };
      if (textValue("col-to")) payload.to = textValue("col-to");
      try { renderResult(await api("/api/collect/undo", { method: "POST", body: JSON.stringify(payload) })); } catch (error) { errorBox.textContent = formatError(error); }
    });
  },
};
