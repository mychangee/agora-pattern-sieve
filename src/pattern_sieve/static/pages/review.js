import { api, formatError } from "../api.js";
import { el, textValue, boolValue } from "../dom.js";
import { openPicker } from "../picker.js";
import { mountReviewCore } from "./review-core.js";

function pickerButtons(root) {
  root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null, allowNewSubdir: button.dataset.new === "1" })));
}

const REVIEW_FILTERS = [
  ["all", "全部"], ["unlabeled", "未标注"], ["pool", "pool"], ["baseline", "baseline-161"],
  ["has_note", "有备注"], ["conflicts", "有冲突"],
  ["flag:aesthetic_too_low", "aesthetic_too_low"], ["flag:aesthetic_low", "aesthetic_low"],
  ["flag:ocr_text_detected", "ocr_text_detected"], ["flag:density_mismatch", "density_mismatch"],
];

function reviewCardActions() {
  return `<div class="row">
    <button class="good" data-act="good" type="button">G good</button>
    <button class="pending" data-act="review" type="button">U review</button>
    <button class="bad" data-act="bad" type="button">B bad</button>
  </div>`;
}

const LABEL_BULK_ACTIONS = `
  <span class="muted">批量：</span>
  <button class="good" data-bulk="good" type="button" data-cli-option="label">G good</button>
  <button class="pending" data-bulk="review" type="button">U review</button>
  <button class="bad" data-bulk="bad" type="button">B bad</button>
  <input id="bulk-note" placeholder="批量备注" data-cli-option="note">
  <label class="muted"><input id="overwrite-notes" type="checkbox"> 覆盖已有备注</label>
  <button id="apply-note" type="button">应用备注</button>`;

export default {
  title: "审阅与标注",
  render(root, params = {}) {
    root.innerHTML = `
      <div class="row" role="tablist">
        <button type="button" class="primary" data-review-view="workbench">审阅工作台</button>
        <button type="button" data-review-view="tools">CLI 工具</button>
      </div>
      <div id="review-workbench" class="workbench" data-workbench data-no-form-state data-cli-command="triage label"></div>
      <span hidden data-cli-command="triage conflicts"></span>
      <div id="review-tools" hidden>
      <section class="card">
        <h2>审阅与标注</h2>
        <p>日常标注、批量选择、冲突查看、快捷键与撤销在上方“审阅工作台”。移动图片文件请到“三桶分拣”页。下面是 CLI 等价工具表单，操作当前 served root。</p>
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
      </div>`;
    pickerButtons(root);
    let disposed = false;
    const workbench = root.querySelector("#review-workbench");
    const tools = root.querySelector("#review-tools");
    const core = mountReviewCore(workbench, {
      page: "review",
      mode: "label",
      heading: "pattern-sieve 审阅工作台",
      storageKey: "sieveReviewFilters",
      hashPrefix: "#/review",
      initialParams: params,
      tabs: ["review", "duplicates", "conflicts"],
      filterOptions: REVIEW_FILTERS,
      bulkActionsHtml: LABEL_BULK_ACTIONS,
      cardActions: reviewCardActions,
      silentConflict: true,
      undoLabel: "撤销 Z",
      onState: (state) => {
        const node = root.querySelector("#t12-root");
        if (node) node.textContent = state.root || "";
      },
      onTab: (tab) => { if (tab === "conflicts") loadConflicts(); },
      onMutation: (kind) => { if (kind === "undo") refreshActivePanels(); },
      onShortcut: async (key) => {
        const map = { g: "good", b: "bad", u: "review" };
        if (core.getSelected().length) { await bulkLabel(map[key]); return; }
        const items = core.getItems();
        const candidate = items.find((x) => x.filename === core.getFocused()) || items[0];
        if (!candidate) return;
        try { await doLabel(candidate.filename, map[key]); core.toast("已标注 " + candidate.filename); } catch (err) { alert(formatError(err)); }
      },
    });
    root.querySelectorAll("[data-review-view]").forEach((button) => button.addEventListener("click", () => {
      const showWorkbench = button.dataset.reviewView === "workbench";
      if (!showWorkbench) core.closeLightbox();
      workbench.hidden = !showWorkbench;
      tools.hidden = showWorkbench;
      root.querySelectorAll("[data-review-view]").forEach((item) => item.classList.toggle("primary", item === button));
    }));
    const show = (id, data, isError = false) => {
      const box = root.querySelector(`#${id}`);
      if (!box) return;
      box.replaceChildren(el(isError ? "div" : "pre", { class: isError ? "error" : "", text: isError ? formatError(data) : JSON.stringify(data, null, 2) }));
    };
    async function run(id, fn) {
      try { show(`${id}-result`, await fn()); } catch (error) { show(`${id}-result`, error, true); }
    }

    async function doLabel(filename, label, note) {
      const payload = { action: "label", filenames: [filename], label, revision: core.getRevision() };
      if (note !== undefined) payload.note = note;
      await api("/api/action", { method: "POST", body: JSON.stringify(payload) });
      await core.reload();
    }
    async function doNote(filename, note) {
      const item = core.getItems().find((x) => x.filename === filename);
      const data = await api("/api/action", { method: "POST", body: JSON.stringify({ action: "note", filenames: [filename], note, overwrite_notes: true, revision: core.getRevision() }) });
      if (disposed) return;
      if (item) item.note = note;
      await core.refreshState();
      core.toast("备注已保存");
    }
    async function bulkLabel(label) {
      const names = core.getSelected();
      if (!names.length) { core.toast("请先选择图片"); return; }
      if (names.length > 10) {
        if (!confirm(`确认对 ${names.length} 张执行 label -> ${label}？`)) return;
      }
      try {
        core.setSelectionError(null);
        await api("/api/action", { method: "POST", body: JSON.stringify({ action: "label", filenames: names, label, revision: core.getRevision() }) });
        core.clearSelection();
        await core.reload();
        core.toast(`已批量更新 ${names.length} 张`);
      } catch (err) {
        core.setSelectionError(err);
        alert(formatError(err));
      }
    }
    async function bulkNote() {
      const names = core.getSelected();
      if (!names.length) { core.toast("请先选择图片"); return; }
      const note = textValue("bulk-note");
      const overwrite = boolValue("overwrite-notes");
      if (!confirm(`确认将 ${names.length} 张的备注写为「${note}」？${overwrite ? "将覆盖已有不同备注" : "已有不同备注会被拒绝"}`)) return;
      try {
        core.setSelectionError(null);
        await api("/api/action", { method: "POST", body: JSON.stringify({ action: "note", filenames: names, note, overwrite_notes: overwrite, revision: core.getRevision() }) });
        core.toast(`已更新 ${names.length} 张备注`);
        await core.reload();
      } catch (err) {
        core.setSelectionError(err);
        alert(formatError(err));
      }
    }

    async function loadConflicts() {
      try {
        const showIgnored = root.querySelector("#show-ignored");
        const box = root.querySelector("#conflicts-list");
        if (!box) return;
        const data = await api(`/api/conflicts?show_ignored=${showIgnored && showIgnored.checked ? "1" : "0"}`);
        if (disposed) return;
        box.innerHTML = "";
        for (const c of data.conflicts) {
          const row = document.createElement("div");
          row.className = "list-item";
          const title = `${c.type} | ${c.filename} | ${c.id}${c.ignored ? " | 已忽略" : ""}`;
          const head = document.createElement("div");
          const strong = document.createElement("strong");
          strong.textContent = title;
          head.appendChild(strong);
          const desc = document.createElement("div");
          desc.className = "muted";
          desc.textContent = c.detail || "";
          const buttons = document.createElement("div");
          buttons.className = "row conflict-actions";
          const esc = (value) => String(value == null ? "" : value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
          buttons.innerHTML = (c.options || []).map((option) => `<button type="button" data-conflict-id="${esc(c.id)}" data-resolution="${esc(option)}" data-cli-option="resolve">${esc(option)}</button>`).join(" ");
          row.append(head, desc, buttons);
          box.appendChild(row);
        }
        if (!data.conflicts.length) box.textContent = "没有冲突";
      } catch (err) {
        alert(formatError(err));
      }
    }

    async function refreshActivePanels() {
      const conflicts = root.querySelector("#panel-conflicts");
      if (conflicts && conflicts.classList.contains("active")) await loadConflicts();
    }

    root.addEventListener("click", async (event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target) return;
      const conflict = target.closest("[data-conflict-id]");
      if (conflict) {
        if (!confirm(`确认用「${conflict.textContent}」解决冲突？`)) return;
        try {
          await api("/api/conflicts/resolve", { method: "POST", body: JSON.stringify({
            conflict_id: conflict.dataset.conflictId, resolution: conflict.dataset.resolution, revision: core.getRevision(), confirm: true
          }) });
          core.toast("冲突已处理");
          await core.refreshState();
          await loadConflicts();
          await core.reload();
        } catch (err) {
          alert(formatError(err));
          if (err.code === "external_edit" || err.code === "stale_conflict") await core.reload();
        }
        return;
      }
      const act = target.closest("[data-act]");
      if (act) {
        const card = act.closest(".card");
        if (!card) return;
        try { await doLabel(card.dataset.filename, act.dataset.act); core.toast("已更新 " + card.dataset.filename); } catch (err) { alert(formatError(err)); }
        return;
      }
      const bulk = target.closest("[data-bulk]");
      if (bulk) { await bulkLabel(bulk.dataset.bulk); return; }
      if (target.closest("#apply-note")) { await bulkNote(); return; }
      if (target.closest("#conflicts-btn")) { await loadConflicts(); return; }
    });
    root.addEventListener("change", async (event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target) return;
      if (target.id === "show-ignored") { await loadConflicts(); return; }
      if (target.classList.contains("note")) {
        const card = target.closest(".card");
        if (!card) return;
        try { await doNote(card.dataset.filename, target.value); } catch (err) { alert(formatError(err)); }
      }
    });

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
    root.querySelector("#mig-run").addEventListener("click", () => run("mig", () => api("/api/triage/migrate-annotation", { method: "POST", body: JSON.stringify({ yes: boolValue("mig-yes") }) })));
    root.querySelector("#ev-run").addEventListener("click", () => run("ev", () => api("/api/triage/export-validation", { method: "POST", body: JSON.stringify({ name: textValue("ev-name"), labels: textValue("ev-labels") || null, splits: textValue("ev-splits") || null, require_binary: boolValue("ev-binary"), copy_images: boolValue("ev-copy"), yes: boolValue("ev-yes") }) })));
    root.querySelector("#vv-run").addEventListener("click", () => run("vv", () => api("/api/triage/verify-validation", { method: "POST", body: JSON.stringify({ version_dir: textValue("vv-dir") }) })));

    return () => { disposed = true; core.cleanup(); };
  },
};
