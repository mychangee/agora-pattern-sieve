import { api, formatError } from "../api.js";
import { el, textValue, boolValue } from "../dom.js";
import { openPicker } from "../picker.js";
import { mountReviewCore } from "./review-core.js";

const BUCKETS = ["keep", "review", "reject"];
const SORT_PATHS = {
  state: "/api/sort/state",
  items: "/api/sort/items",
  action: "/api/sort/action",
  undo: "/api/sort/undo",
  duplicates: "/api/sort/duplicates",
  facets: "/api/sort/facets",
  image: (name) => `/api/sort/image/${encodeURIComponent(name)}`,
};

function sortCardActions(item, ctx) {
  const buttons = BUCKETS.map((bucket) => {
    const current = item.bucket === bucket;
    if (current && !ctx.frozen) return "";
    const disabled = ctx.frozen || current ? " disabled" : "";
    return `<button type="button" data-move="${bucket}"${disabled}>→ ${bucket}</button>`;
  }).join("");
  return buttons ? `<div class="row">${buttons}</div>` : "";
}

const MOVE_BULK_ACTIONS = `
  <span class="muted">批量移动到：</span>
  ${BUCKETS.map((bucket) => `<button type="button" data-move-bulk="${bucket}">→ ${bucket}</button>`).join("")}
`;

export default {
  title: "三桶分拣",
  render(root, params = {}) {
    const initialBucket = BUCKETS.includes(params.bucket) ? params.bucket : "all";
    root.innerHTML = `
      <div class="row" role="tablist">
        <button type="button" class="primary" data-sort-view="workbench">分拣工作台</button>
        <button type="button" data-sort-view="tools">CLI 工具</button>
      </div>
      <section class="card" id="sort-workspace-panel">
        <div class="row">
          <span class="muted">分拣工作区：<strong id="sort-workspace-current">未配置</strong></span>
          <button type="button" id="sort-workspace-toggle">选择/更换目录</button>
        </div>
        <div id="sort-workspace-setup" hidden>
          <div class="row">
            <label class="field"><span>目录（允许根内的任意目录；没有 labels.tsv 时会自动初始化为分拣工作区）</span>
              <div class="row"><input id="sort-workspace-path" class="grow" placeholder="/path/to/source-or-triage-workspace"><button type="button" data-pick="sort-workspace-path" data-mode="dir" data-new="1">浏览</button></div>
            </label>
            <button type="button" class="primary" id="sort-workspace-use">使用此目录分拣</button>
          </div>
          <div id="sort-workspace-error" class="error"></div>
        </div>
      </section>
      <div id="sort-main" hidden>
        <div id="sort-buckets" class="row" role="tablist">
          <button type="button" data-sort-bucket="all">全部</button>
          <button type="button" data-sort-bucket="keep">keep</button>
          <button type="button" data-sort-bucket="review">review</button>
          <button type="button" data-sort-bucket="reject">reject</button>
        </div>
        <div id="sort-workbench" class="workbench" data-workbench data-no-form-state data-cli-command="triage move"></div>
      </div>
      <div id="sort-tools" hidden>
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
    let disposed = false;
    let core = null;
    let bucket = initialBucket;
    let frozenState = false;
    const workbench = root.querySelector("#sort-workbench");
    const main = root.querySelector("#sort-main");
    const tools = root.querySelector("#sort-tools");
    const setup = root.querySelector("#sort-workspace-setup");
    const workspaceCurrent = root.querySelector("#sort-workspace-current");
    const workspaceError = root.querySelector("#sort-workspace-error");

    root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null, allowNewSubdir: button.dataset.new === "1" })));

    function setBucketButtons() {
      root.querySelectorAll("[data-sort-bucket]").forEach((button) => {
        button.classList.toggle("primary", button.dataset.sortBucket === bucket);
        button.disabled = frozenState && button.dataset.sortBucket !== "all";
      });
    }

    function updateBucketHash() {
      if (!core) return;
      core.updateHashParams({ bucket: bucket === "all" ? "" : bucket });
    }

    function mountCore() {
      if (core) core.cleanup();
      core = mountReviewCore(workbench, {
        page: "sort",
        mode: "move",
        heading: "pattern-sieve 三桶分拣",
        storageKey: "sieveSortFilters",
        hashPrefix: "#/sort",
        initialParams: params,
        tabs: ["sort", "duplicates"],
        baseFilters: () => (bucket !== "all" && !frozenState ? [`bucket:${bucket}`] : []),
        facetsExclude: ["bucket"],
        filterOptions: [["all", "全部"], ["has_note", "有备注"], ["conflicts", "有冲突"]],
        bulkActionsHtml: MOVE_BULK_ACTIONS,
        cardActions: sortCardActions,
        allowSelectFiltered: false,
        showExport: false,
        silentConflict: false,
        undoLabel: "撤销最近动作",
        paths: SORT_PATHS,
        onState: (state) => {
          frozenState = !!state.frozen;
          if (frozenState && bucket !== "all") bucket = "all";
          setBucketButtons();
          root.querySelectorAll("[data-move-bulk]").forEach((b) => { b.disabled = frozenState; });
        },
      });
      main.hidden = false;
      setBucketButtons();
    }

    async function useWorkspace(path) {
      workspaceError.textContent = "";
      try {
        const data = await api("/api/sort/workspace", { method: "POST", body: JSON.stringify({ path }) });
        if (disposed) return;
        workspaceCurrent.textContent = data.root;
        setup.hidden = true;
        bucket = initialBucket;
        params.cluster = "";
        const rawHash = location.hash.replace(/^#\/?/, "");
        const qIdx = rawHash.indexOf("?");
        if (qIdx >= 0) {
          const q = new URLSearchParams(rawHash.slice(qIdx + 1));
          q.delete("cluster");
          const qs = q.toString();
          history.replaceState(null, "", `#/sort${qs ? `?${qs}` : ""}`);
        }
        mountCore();
      } catch (error) {
        workspaceError.textContent = formatError(error);
      }
    }

    root.querySelector("#sort-workspace-toggle").addEventListener("click", () => {
      setup.hidden = !setup.hidden;
      if (!setup.hidden) {
        const input = root.querySelector("#sort-workspace-path");
        if (!input.value && workspaceCurrent.textContent !== "未配置") input.value = workspaceCurrent.textContent;
      }
    });
    root.querySelector("#sort-workspace-use").addEventListener("click", () => useWorkspace(textValue("sort-workspace-path")));

    root.querySelectorAll("[data-sort-view]").forEach((button) => button.addEventListener("click", () => {
      const showWorkbench = button.dataset.sortView === "workbench";
      if (!showWorkbench && core) core.closeLightbox();
      main.hidden = !showWorkbench;
      tools.hidden = showWorkbench;
      root.querySelectorAll("[data-sort-view]").forEach((item) => item.classList.toggle("primary", item === button));
    }));

    setBucketButtons();

    api("/api/sort/workspace").then((info) => {
      if (disposed) return;
      if (info.configured) {
        workspaceCurrent.textContent = info.root;
        setup.hidden = true;
        mountCore();
      } else {
        workspaceCurrent.textContent = "未配置";
        setup.hidden = false;
        main.hidden = true;
      }
    }).catch((error) => {
      workspaceCurrent.textContent = "未配置";
      setup.hidden = false;
      workspaceError.textContent = formatError(error);
    });

    // delegated handling for bucket + move buttons on the page root
    root.addEventListener("click", async (event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target) return;
      const bucketBtn = target.closest("[data-sort-bucket]");
      if (bucketBtn) {
        if (frozenState && bucketBtn.dataset.sortBucket !== "all") return;
        bucket = bucketBtn.dataset.sortBucket;
        if (core) core.clearSelection();
        setBucketButtons();
        updateBucketHash();
        if (core) await core.reload();
        return;
      }
      const moveBtn = target.closest("[data-move]");
      if (moveBtn) {
        if (!core || frozenState) { if (core) core.toast("冻结目录禁止移动"); return; }
        if (moveBtn.disabled) return;
        const card = moveBtn.closest(".card");
        if (!card) return;
        const current = card.dataset.bucket || "";
        const targetBucket = moveBtn.dataset.move;
        if (current === targetBucket) return;
        if (!confirm(`确认将 1 张从 ${current} 移动到 ${targetBucket}？`)) return;
        try {
          await api(SORT_PATHS.action, { method: "POST", body: JSON.stringify({ action: "move", filenames: [card.dataset.filename], to: targetBucket, revision: core.getRevision() }) });
          core.clearSelection();
          await core.reload();
          core.toast(`已移动 ${card.dataset.filename} 到 ${targetBucket}`);
        } catch (err) {
          if (err.code === "read_only") core.toast("冻结目录禁止移动");
          else alert(formatError(err));
        }
        return;
      }
      const bulkBtn = target.closest("[data-move-bulk]");
      if (bulkBtn) {
        if (!core) return;
        if (frozenState) { core.toast("冻结目录禁止移动"); return; }
        const targetBucket = bulkBtn.dataset.moveBulk;
        const selected = core.getSelected();
        if (!selected.length) { core.toast("请先选择图片"); return; }
        const byName = new Map(core.getItems().map((item) => [item.filename, item]));
        const movable = selected.filter((name) => {
          const item = byName.get(name);
          return item && item.bucket !== targetBucket;
        });
        if (!movable.length) { core.toast("已在目标桶"); return; }
        if (!confirm(`确认将 ${movable.length} 张移动到 ${targetBucket}？`)) return;
        try {
          await api(SORT_PATHS.action, { method: "POST", body: JSON.stringify({ action: "move", filenames: movable, to: targetBucket, revision: core.getRevision() }) });
          core.clearSelection();
          await core.reload();
          core.toast(`已移动 ${movable.length} 张到 ${targetBucket}`);
        } catch (err) {
          if (err.code === "read_only") core.toast("冻结目录禁止移动");
          else alert(formatError(err));
        }
      }
    });

    const show = (id, data, isError = false) => {
      const box = root.querySelector(`#${id}`);
      if (!box) return;
      box.replaceChildren(el(isError ? "div" : "pre", { class: isError ? "error" : "", text: isError ? formatError(data) : JSON.stringify(data, null, 2) }));
    };
    async function run(id, fn) {
      try { show(`${id}-result`, await fn()); } catch (error) { show(`${id}-result`, error, true); }
    }
    root.querySelector("#mv-run").addEventListener("click", () => run("mv", () => api("/api/triage/move", { method: "POST", body: JSON.stringify({ to: textValue("mv-to"), filenames: textValue("mv-files").split(",").map((item) => item.trim()).filter(Boolean), with_label: boolValue("mv-with-label"), yes: boolValue("mv-yes"), revision: textValue("mv-revision") || null }) })));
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

    return () => { disposed = true; if (core) core.cleanup(); };
  },
};
