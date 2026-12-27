import { api, formatError } from "../api.js";
import { el, textValue, boolValue, table } from "../dom.js";
import { openPicker } from "../picker.js";
import { mountReviewWorkbench } from "./review-workbench.js";

function pickerButtons(root) {
  root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null, allowNewSubdir: button.dataset.new === "1" })));
}

export default {
  title: "审阅与标注",
  render(root, params = {}) {
    root.innerHTML = `
      <div class="row" role="tablist">
        <button type="button" class="primary" data-review-view="workbench">审阅工作台</button>
        <button type="button" data-review-view="tools">CLI 工具</button>
      </div>
      <div id="review-workbench" class="review-workbench" data-no-form-state></div>
      <div id="review-tools" hidden>
      <section class="card">
        <h2>审阅与标注</h2>
        <p>日常标注、批量选择、冲突处理、快捷键与撤销在上方“审阅工作台”页签。下面是 CLI 等价工具表单，操作当前 served root。</p>
        <div class="muted">当前 served root：<span id="t12-root">加载中…</span></div>
      </section>
      <section class="card" data-cli-command="eval">
        <h3>人工标签评估</h3>
        <div class="grid2">
          <label class="field" data-cli-option="reports"><span>report.json（每行一个）</span><textarea id="eval-reports" placeholder="report.json"></textarea></label>
          <label class="field" data-cli-option="--labels"><span>labels.tsv</span><input id="eval-labels" value="annotation/labels.tsv"></label>
          <label class="field" data-cli-option="--config"><span>TOML 配置（可选）</span><input id="eval-config"></label>
          <label class="field" data-cli-option="--splits"><span>splits（可选）</span><input id="eval-splits"></label>
          <label class="field" data-cli-option="--min-support"><span>min-support</span><input id="eval-min-support" type="number" value="5" min="1"></label>
          <label class="field" data-cli-option="-o"><span>输出目录</span><input id="eval-out" value="sieve-eval-out"></label>
        </div>
        <div class="row"><button type="button" id="eval-run">运行评估</button></div>
        <div id="eval-result"></div>
      </section>
      <section class="card" data-cli-command="triage export-labels">
        <h3>导出 labels</h3>
        <div class="row">
          <label class="field" data-cli-option="-o"><span>输出路径（可选，省略只返回文本）</span><div class="row"><input id="exp-out" class="grow"><button type="button" data-pick="exp-out" data-mode="dir" data-new="1">浏览</button></div></label>
          <label class="check" data-cli-option="--bom"><input id="exp-bom" type="checkbox"> UTF-8 BOM</label>
          <button type="button" id="exp-run">导出</button>
        </div>
        <div id="exp-result"></div>
      </section>
      <section class="card" data-cli-command="triage import-labels">
        <h3>导入 labels</h3>
        <div class="row">
          <label class="field" data-cli-option="source"><span>标签 TSV</span><div class="row"><input id="il-source" class="grow"><button type="button" data-pick="il-source" data-mode="file" data-ext="tsv">浏览</button></div></label>
          <label class="field" data-cli-option="--revision"><span>revision（可选）</span><input id="il-revision"></label>
          <label class="field" data-cli-option="--variant-map"><span>variant-map.jsonl（可选）</span><input id="il-variant-map"></label>
          <label class="field" data-cli-option="--variant-id"><span>variant-id（可选）</span><input id="il-variant-id"></label>
          <button type="button" id="il-run">导入</button>
        </div>
        <div id="il-result"></div>
      </section>
      <section class="card" data-cli-command="triage import">
        <h3>旧桶 / report 导入</h3>
        <div class="grid2">
          <label class="field" data-cli-option="report"><span>report.json（与旧桶二选一）</span><div class="row"><input id="imp-report" class="grow"><button type="button" data-pick="imp-report" data-mode="file" data-ext="json">浏览</button></div></label>
          <label class="field" data-cli-option="--source-buckets"><span>旧桶目录</span><div class="row"><input id="imp-buckets" class="grow"><button type="button" data-pick="imp-buckets" data-mode="dir">浏览</button></div></label>
        </div>
        <div class="row">
          <label class="check" data-cli-option="--latest"><input id="imp-latest" type="checkbox"> latest</label>
          <label class="check" data-cli-option="--move"><input id="imp-move" type="checkbox"> move</label>
          <label class="field" data-cli-option="--variant-map"><span>variant-map.jsonl（可选）</span><input id="imp-variant-map"></label>
          <label class="field" data-cli-option="--variant-id"><span>variant-id（可选）</span><input id="imp-variant-id"></label>
          <label class="check" data-cli-option="--yes"><input id="imp-yes" type="checkbox"> yes 执行（否则 dry-run）</label>
          <button type="button" id="imp-run">导入</button>
        </div>
        <div id="imp-result"></div>
      </section>
      <section class="card" data-cli-command="triage move">
        <h3>三桶移动</h3>
        <div class="grid2">
          <label class="field" data-cli-option="--to"><span>目标桶</span><select id="mv-to"><option value="keep">keep</option><option value="review">review</option><option value="reject">reject</option></select></label>
          <label class="field" data-cli-option="filenames"><span>文件名（逗号分隔）</span><input id="mv-files"></label>
          <label class="field" data-cli-option="--revision"><span>revision（可选）</span><input id="mv-revision"></label>
        </div>
        <div class="row">
          <label class="check" data-cli-option="--with-label"><input id="mv-with-label" type="checkbox"> with-label</label>
          <label class="check" data-cli-option="--yes"><input id="mv-yes" type="checkbox"> yes 执行</label>
          <button type="button" id="mv-run">执行</button>
        </div>
        <div id="mv-result"></div>
      </section>
      <section class="card" data-cli-command="triage migrate-annotation">
        <h3>迁移 annotation</h3>
        <div class="row">
          <label class="check" data-cli-option="--yes"><input id="mig-yes" type="checkbox"> yes 写入（否则 dry-run）</label>
          <button type="button" id="mig-run">执行迁移</button>
        </div>
        <div id="mig-result"></div>
      </section>
      <section class="card" data-cli-command="triage export-validation">
        <h3>导出验证集版本</h3>
        <div class="grid2">
          <label class="field" data-cli-option="--name"><span>版本名</span><input id="ev-name"></label>
          <label class="field" data-cli-option="--labels"><span>源 labels（可选）</span><div class="row"><input id="ev-labels" class="grow"><button type="button" data-pick="ev-labels" data-mode="file" data-ext="tsv">浏览</button></div></label>
          <label class="field" data-cli-option="--splits"><span>splits（可选）</span><input id="ev-splits" placeholder="baseline-161"></label>
        </div>
        <div class="row">
          <label class="check" data-cli-option="--require-binary"><input id="ev-binary" type="checkbox"> require-binary</label>
          <label class="check" data-cli-option="--copy-images"><input id="ev-copy" type="checkbox"> copy-images</label>
          <label class="check" data-cli-option="--yes"><input id="ev-yes" type="checkbox"> yes 写入（否则 dry-run）</label>
          <button type="button" id="ev-run">导出</button>
        </div>
        <div id="ev-result"></div>
      </section>
      <section class="card" data-cli-command="triage verify-validation">
        <h3>校验验证集版本</h3>
        <div class="row">
          <label class="field" data-cli-option="version_dir"><span>版本目录</span><div class="row"><input id="vv-dir" class="grow"><button type="button" data-pick="vv-dir" data-mode="dir">浏览</button></div></label>
          <button type="button" id="vv-run">校验</button>
        </div>
        <div id="vv-result"></div>
      </section>
      <section class="card" data-cli-command="triage undo">
        <h3>撤销</h3>
        <div class="row">
          <label class="field" data-cli-option="--action"><span>动作（可选，默认最近）</span><select id="undo-action"><option value="">最近动作</option></select></label>
          <button type="button" id="undo-refresh">刷新动作</button>
          <button type="button" class="danger" id="undo-run">撤销</button>
        </div>
        <div id="undo-result"></div>
      </section>
      </div>`;
    pickerButtons(root);
    const cleanupWorkbench = mountReviewWorkbench(root.querySelector("#review-workbench"), params);
    root.querySelectorAll("[data-review-view]").forEach((button) => button.addEventListener("click", () => {
      const showWorkbench = button.dataset.reviewView === "workbench";
      root.querySelector("#review-workbench").hidden = !showWorkbench;
      root.querySelector("#review-tools").hidden = showWorkbench;
      root.querySelectorAll("[data-review-view]").forEach((item) => item.classList.toggle("primary", item === button));
    }));
    const show = (id, data, isError = false) => {
      const box = root.querySelector(`#${id}`);
      box.replaceChildren(el(isError ? "div" : "pre", { class: isError ? "error" : "", text: isError ? formatError(data) : JSON.stringify(data, null, 2) }));
    };
    async function run(id, fn) {
      try { show(`${id}-result`, await fn()); } catch (error) { show(`${id}-result`, error, true); }
    }
    api("/api/state").then((state) => { root.querySelector("#t12-root").textContent = state.root || ""; }).catch((error) => { root.querySelector("#t12-root").textContent = formatError(error); });
    root.querySelector("#eval-run").addEventListener("click", () => run("eval", async () => {
      const payload = {
        reports: textValue("eval-reports").split(/\r?\n/).map((line) => line.trim()).filter(Boolean),
        labels: textValue("eval-labels"),
        splits: textValue("eval-splits") || null,
        min_support: Number(textValue("eval-min-support") || 5),
        out: textValue("eval-out"),
      };
      if (textValue("eval-config")) payload.config = textValue("eval-config");
      return api("/api/eval", { method: "POST", body: JSON.stringify(payload) });
    }));
    root.querySelector("#exp-run").addEventListener("click", () => run("exp", () => api("/api/triage/export-labels", { method: "POST", body: JSON.stringify({ out: textValue("exp-out") || null, bom: boolValue("exp-bom") }) })));
    root.querySelector("#il-run").addEventListener("click", () => run("il", () => {
      const payload = { source: textValue("il-source"), revision: textValue("il-revision") || null };
      if (textValue("il-variant-map")) payload.variant_map = textValue("il-variant-map");
      if (textValue("il-variant-id")) payload.variant_id = textValue("il-variant-id");
      return api("/api/triage/import-labels", { method: "POST", body: JSON.stringify(payload) });
    }));
    root.querySelector("#imp-run").addEventListener("click", () => {
      const payload = { report: textValue("imp-report") || null, source_buckets: textValue("imp-buckets") || null, latest: boolValue("imp-latest"), move: boolValue("imp-move"), yes: boolValue("imp-yes") };
      if (textValue("imp-variant-map")) payload.variant_map = textValue("imp-variant-map");
      if (textValue("imp-variant-id")) payload.variant_id = textValue("imp-variant-id");
      return run("imp", () => api("/api/triage/import", { method: "POST", body: JSON.stringify(payload) }));
    });
    root.querySelector("#mv-run").addEventListener("click", () => run("mv", () => api("/api/triage/move", { method: "POST", body: JSON.stringify({ to: textValue("mv-to"), filenames: textValue("mv-files").split(",").map((item) => item.trim()).filter(Boolean), with_label: boolValue("mv-with-label"), yes: boolValue("mv-yes"), revision: textValue("mv-revision") || null }) })));
    root.querySelector("#mig-run").addEventListener("click", () => run("mig", () => api("/api/triage/migrate-annotation", { method: "POST", body: JSON.stringify({ yes: boolValue("mig-yes") }) })));
    root.querySelector("#ev-run").addEventListener("click", () => run("ev", () => api("/api/triage/export-validation", { method: "POST", body: JSON.stringify({ name: textValue("ev-name"), labels: textValue("ev-labels") || null, splits: textValue("ev-splits") || null, require_binary: boolValue("ev-binary"), copy_images: boolValue("ev-copy"), yes: boolValue("ev-yes") }) })));
    root.querySelector("#vv-run").addEventListener("click", () => run("vv", () => api("/api/triage/verify-validation", { method: "POST", body: JSON.stringify({ version_dir: textValue("vv-dir") }) })));
    async function loadActions() {
      try {
        const data = await api("/api/actions?limit=50");
        const select = root.querySelector("#undo-action");
        select.innerHTML = `<option value="">最近动作</option>` + data.actions.map((action) => `<option value="${action.action_id}">${action.type} · ${action.status} · ${action.action_id.slice(0, 8)} · ${action.ts}</option>`).join("");
      } catch (error) { show("undo-result", error, true); }
    }
    root.querySelector("#undo-refresh").addEventListener("click", loadActions);
    root.querySelector("#undo-run").addEventListener("click", () => run("undo", () => api("/api/triage/undo", { method: "POST", body: JSON.stringify({ action_id: textValue("undo-action") || null }) })));
    loadActions();
    return () => { if (typeof cleanupWorkbench === "function") cleanupWorkbench(); };
  },
};
