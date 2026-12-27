import { api as rawApi, formatError } from "../api.js";
import { el, esc } from "../dom.js";

const TAB_LABELS = { review: "审阅标注", sort: "三桶分拣", duplicates: "重复簇", conflicts: "冲突" };
const REVIEW_FILTERS = [
  ["all", "全部"], ["unlabeled", "未标注"], ["pool", "pool"], ["baseline", "baseline-161"],
  ["has_note", "有备注"], ["conflicts", "有冲突"],
  ["flag:aesthetic_too_low", "aesthetic_too_low"], ["flag:aesthetic_low", "aesthetic_low"],
  ["flag:ocr_text_detected", "ocr_text_detected"], ["flag:density_mismatch", "density_mismatch"],
];
const SORT_FILTERS = [["all", "全部"], ["has_note", "有备注"], ["conflicts", "有冲突"]];

function optionsHtml(options) {
  return options.map(([value, label]) => `<option value="${esc(value)}">${esc(label)}</option>`).join("");
}

function panelTemplate(opts) {
  const mainTab = opts.mode === "move" ? "sort" : "review";
  const tabs = (opts.tabs && opts.tabs.length ? opts.tabs : [mainTab, "duplicates"]).filter((id) => TAB_LABELS[id]);
  const tabButtons = tabs
    .map((id) => `<button type="button" data-tab="${id}"${id === mainTab ? ' class="active"' : ""}>${TAB_LABELS[id]}</button>`)
    .join("");
  const conflicts = tabs.includes("conflicts")
    ? `<section id="panel-conflicts" class="panel" data-cli-option="action">
      <div class="row">
        <button id="conflicts-btn" type="button">刷新冲突</button>
        <label class="muted"><input id="show-ignored" type="checkbox" data-cli-option="show_ignored"> 显示已忽略</label>
      </div>
      <div id="conflicts-list" class="list conflict-list" data-cli-option="resolution"></div>
    </section>`
    : "";
  const duplicates = tabs.includes("duplicates")
    ? `<section id="panel-duplicates" class="panel">
      <div class="row"><button id="dups-refresh" type="button">刷新重复簇</button></div>
      <div id="dups-list" class="list conflict-list"></div>
    </section>`
    : "";
  return `
    <div class="wb-header">
      <h1>${esc(opts.heading)}</h1>
      <span id="state-info" class="muted"></span>
      <div class="tabs">${tabButtons}</div>
      <select id="filter">${optionsHtml(opts.filterOptions || (opts.mode === "move" ? SORT_FILTERS : REVIEW_FILTERS))}</select>
      <input id="query" placeholder="搜索 filename / seed / 提示词">
      <select id="sort"><option value="filename">文件名</option><option value="aesthetic_score">美学分↑</option><option value="-aesthetic_score">美学分↓</option><option value="flags">flag 数</option></select>
      <button id="reload" type="button">刷新</button>
      ${opts.showExport === false ? "" : '<a href="/api/labels/export" target="_blank"><button type="button">导出 labels.tsv</button></a>'}
      <button id="undo" class="danger" type="button">${esc(opts.undoLabel || "撤销")}</button>
    </div>
    <section id="panel-${mainTab}" class="panel active">
      <div class="selection-bar">
        <span id="selected-info" class="muted">未选择</span>
        ${opts.allowSelectFiltered === false ? "" : '<button id="select-filtered" type="button">全选当前筛选</button>'}
        <button id="invert-page" type="button">反选本页</button>
        <button id="clear-selection" type="button">清空选择</button>
        <span id="bulk-actions" class="row">${opts.bulkActionsHtml || ""}</span>
      </div>
      <details id="multi-filter" class="multi-filter">
        <summary>多选筛选（同组 OR，组间 AND） <span id="multi-filter-count" class="muted">未选择</span></summary>
        <div id="multi-filter-groups" class="multi-filter-groups"></div>
        <div class="row"><button type="button" id="multi-filter-clear">清空筛选</button></div>
      </details>
      <div id="selection-errors" class="error"></div>
      <div id="items" class="grid" data-cli-option="filenames"></div>
      <div id="pager" class="row pager-row"></div>
    </section>
    ${duplicates}
    ${conflicts}
    <dialog id="lightbox" class="lightbox">
      <div class="row lightbox-actions"><button type="button" id="lightbox-close">关闭 Esc</button></div>
      <img id="lightbox-image" alt="">
      <div id="lightbox-caption" class="muted"></div>
      <div class="row"><button type="button" id="lightbox-prev">上一张 ←</button><button type="button" id="lightbox-next">下一张 →</button></div>
    </dialog>
    <div id="toast" class="toast" hidden></div>
  `;
}

export function mountReviewCore(root, options = {}) {
  const opts = {
    page: "review",
    mode: "label",
    heading: "pattern-sieve 审阅工作台",
    storageKey: "sieveReviewFilters",
    hashPrefix: "#/review",
    tabs: [],
    baseFilters: () => [],
    facetsExclude: [],
    cardActions: () => "",
    bulkActionsHtml: "",
    onState: () => {},
    onMutation: () => {},
    onTab: () => {},
    onShortcut: null,
    silentConflict: true,
    undoLabel: "撤销 Z",
    allowSelectFiltered: true,
    initialParams: {},
    ...options,
  };
  const paths = {
    state: opts.paths?.state || "/api/state",
    items: opts.paths?.items || "/api/items",
    action: opts.paths?.action || "/api/action",
    undo: opts.paths?.undo || "/api/undo",
    duplicates: opts.paths?.duplicates || "/api/duplicates",
    facets: opts.paths?.facets || "/api/facets",
    image: opts.paths?.image || ((name) => `/api/image/${encodeURIComponent(name)}`),
  };
  const api = (path, init = {}) => rawApi(path, { ...init, silentConflict: opts.silentConflict });
  root.innerHTML = panelTemplate(opts);
  let disposed = false;
  let revision = "";
  let items = [];
  let page = 1;
  let frozen = false;
  let focused = null;
  let lastIndex = -1;
  const selected = new Map();
  let toastTimer = null;
  let loadSeq = 0;
  const duplicateRepresentatives = new Map();
  let duplicateClusters = [];
  let litIndex = -1;
  const $ = (id) => root.querySelector(`#${id}`);
  const errText = formatError;

  function toast(message) {
    const node = $("toast");
    if (!node) return;
    node.textContent = message;
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { if (!disposed) node.hidden = true; }, 2500);
  }

  function setSelectionError(err) {
    const node = $("selection-errors");
    if (node) node.textContent = err ? errText(err) : "";
  }

  async function refreshState() {
    const state = await api(paths.state);
    if (disposed) return state;
    frozen = !!state.frozen;
    revision = state.revision || "";
    root.dataset.revision = revision;
    root.dataset.frozen = frozen ? "1" : "0";
    const info = $("state-info");
    if (info) {
      info.textContent = `${state.total} 张 · good ${state.counts.good || 0} · bad ${state.counts.bad || 0} · review ${state.counts.review || 0} · 未标注 ${state.counts.unlabeled || 0} · 冲突 ${state.conflicts}${frozen ? " · 冻结只读" : ""}`;
    }
    opts.onState(state);
    return state;
  }

  function selectedMultiFilters() {
    const node = $("multi-filter-groups");
    if (!node) return [];
    return Array.from(node.querySelectorAll("input[data-multi-filter]:checked")).map((input) => input.dataset.multiFilter);
  }

  function updateMultiFilterCount() {
    const node = $("multi-filter-count");
    if (!node) return;
    const count = selectedMultiFilters().length;
    node.textContent = count ? `已选 ${count}` : "未选择";
  }

  function renderMultiFilters(data) {
    const box = $("multi-filter-groups");
    if (!box) return;
    box.innerHTML = "";
    const excluded = new Set(opts.facetsExclude || []);
    const groups = [];
    const flags = data.flags || [];
    const verdicts = data.verdicts || [];
    const sources = data.sources || [];
    const splits = data.splits || [];
    const buckets = excluded.has("bucket") ? [] : (data.buckets || []);
    const conflicts = data.conflicts || [];
    if (flags.length) groups.push(["Flag", flags.map((code) => [`flag:${code}`, code])]);
    if (verdicts.length) groups.push(["机器 verdict", verdicts.map((verdict) => [`sieve_verdict:${verdict}`, verdict])]);
    if (sources.length) groups.push(["Source", sources.map((source) => [`source:${source}`, source])]);
    if (splits.length) groups.push(["Split", splits.map((split) => [`split:${split}`, split])]);
    if (buckets.length) groups.push(["物理桶", buckets.map((bucket) => [`bucket:${bucket}`, bucket])]);
    if (conflicts.length) groups.push(["冲突", conflicts.map((conflict) => [`conflict:${conflict}`, conflict])]);
    for (const [title, entries] of groups) {
      const group = document.createElement("div");
      group.className = "multi-group";
      const head = document.createElement("div");
      head.className = "multi-group-title";
      head.textContent = title;
      const row = document.createElement("div");
      row.className = "row multi-options";
      for (const [value, label] of entries) {
        const wrapper = document.createElement("label");
        wrapper.className = "multi-option";
        const input = document.createElement("input");
        input.type = "checkbox";
        input.dataset.multiFilter = value;
        input.value = value;
        const span = document.createElement("span");
        span.textContent = label;
        wrapper.append(input, span);
        row.append(wrapper);
      }
      group.append(head, row);
      box.append(group);
    }
    updateMultiFilterCount();
  }

  function buildItemParams(idsOnly) {
    const params = new URLSearchParams();
    if (idsOnly) {
      params.set("ids_only", "1");
      params.set("filter", $("filter").value || "all");
      params.set("query", ($("query").value || "").trim());
      params.set("sort", $("sort").value || "filename");
    } else {
      params.set("query", ($("query").value || "").trim());
      params.set("filter", $("filter").value || "all");
      params.set("sort", $("sort").value || "filename");
      params.set("page", String(page));
      params.set("page_size", "48");
    }
    for (const value of [...(opts.baseFilters() || []), ...selectedMultiFilters()]) {
      if (value && value !== "all") params.append("filters", value);
    }
    return params;
  }

  function renderSelection() {
    const onPage = items.filter((item) => selected.get(item.filename) === item.sha256).length;
    const node = $("selected-info");
    if (node) node.textContent = `本页已选 ${onPage} / 总选中 ${selected.size} 张`;
    for (const card of root.querySelectorAll(".card")) {
      const box = card.querySelector("input.select");
      if (box) box.checked = selected.get(card.dataset.filename) === card.dataset.sha;
    }
  }

  async function pruneSelection() {
    if (!selected.size) return;
    try {
      const params = new URLSearchParams({ ids_only: "1", filter: "all", query: "", sort: "filename" });
      const data = await api(`${paths.items}?${params.toString()}`);
      if (disposed) return;
      const present = new Map(data.items.map((item) => [item.filename, item.sha256]));
      for (const [name, sha] of Array.from(selected.entries())) {
        if (!present.has(name) || present.get(name) !== sha) selected.delete(name);
      }
      renderSelection();
    } catch (err) {
      /* keep selection; server preflight decides */
    }
  }

  async function loadItems() {
    const seq = ++loadSeq;
    await refreshState();
    if (disposed || seq !== loadSeq) return;
    const data = await api(`${paths.items}?${buildItemParams(false).toString()}`);
    if (disposed || seq !== loadSeq) return;
    revision = data.revision || revision;
    root.dataset.revision = revision;
    items = data.items || [];
    renderItems(data);
    renderSelection();
    pruneSelection();
    if ($("panel-duplicates") && $("panel-duplicates").classList.contains("active")) loadDuplicateClusters();
  }

  function renderItems(data) {
    const box = $("items");
    if (!box) return;
    box.innerHTML = "";
    items.forEach((item, index) => {
      const card = document.createElement("article");
      card.className = "card" + (focused === item.filename ? " focused" : "");
      card.dataset.filename = item.filename;
      card.dataset.sha = item.sha256 || "";
      card.dataset.bucket = item.bucket || "";
      card.dataset.index = String(index);
      const label = item.label || "unlabeled";
      const flags = (item.flags || []).join(", ");
      const measures = Object.entries(item.measures || {}).map(([k, v]) => `${k}=${Number(v).toFixed(3)}`).join(" ");
      const checked = selected.get(item.filename) === item.sha256 ? " checked" : "";
      const noteHtml = opts.mode === "label"
        ? `<input class="note" placeholder="备注" value="${esc(item.note || "")}">`
        : (item.note ? `<div class="muted note-text">${esc(item.note)}</div>` : "");
      const actions = opts.cardActions(item, { frozen }) || "";
      card.innerHTML = `
        <input class="pick select" type="checkbox"${checked} aria-label="选择">
        <img loading="lazy" src="${esc(item.thumb_url)}" alt="">
        <div class="body">
          <div class="name" title="${esc(item.filename)}">${esc(item.filename)}</div>
          <div class="row"><span class="badge ${label === "good" ? "good" : label === "bad" ? "bad" : label === "review" ? "review" : "info"}">${esc(label)}</span>
          <span class="badge">${esc(item.sieve_verdict || "?")}</span><span class="badge">${esc(item.split || "")}</span><span class="badge">${esc(item.bucket)}</span></div>
          <div class="flags">${esc(flags)}${measures ? " · " + esc(measures) : ""}</div>
          ${noteHtml}
          ${actions}
        </div>`;
      box.appendChild(card);
    });
    const pager = $("pager");
    if (pager) {
      pager.innerHTML = "";
      const pages = Math.max(1, Math.ceil((data.total || 0) / (data.page_size || 48)));
      const info = document.createElement("span");
      info.className = "muted";
      info.textContent = `第 ${data.page} / ${pages} 页，共 ${data.total} 条`;
      pager.appendChild(info);
      if (data.page > 1) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = "上一页";
        b.onclick = () => { page--; loadItems().catch((err) => setSelectionError(err)); };
        pager.appendChild(b);
      }
      if (data.page < pages) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = "下一页";
        b.onclick = () => { page++; loadItems().catch((err) => setSelectionError(err)); };
        pager.appendChild(b);
      }
      if (!items.length) pager.appendChild(Object.assign(document.createElement("div"), { className: "muted", textContent: "没有符合条件的图片" }));
    }
  }

  function toggleSelect(card, checked, shiftKey) {
    const index = Number(card.dataset.index);
    if (shiftKey && lastIndex >= 0) {
      const start = Math.min(lastIndex, index);
      const end = Math.max(lastIndex, index);
      for (let i = start; i <= end; i++) {
        const item = items[i];
        if (!item) continue;
        if (checked) selected.set(item.filename, item.sha256);
        else selected.delete(item.filename);
      }
    } else if (checked) {
      selected.set(card.dataset.filename, card.dataset.sha);
    } else {
      selected.delete(card.dataset.filename);
    }
    lastIndex = index;
    renderSelection();
  }

  async function selectFiltered() {
    try {
      const data = await api(`${paths.items}?${buildItemParams(true).toString()}`);
      if (disposed) return;
      if (!data.items.length) { toast("没有匹配项"); return; }
      if (!confirm(`全选当前筛选结果 ${data.items.length} 张？`)) return;
      for (const item of data.items) selected.set(item.filename, item.sha256);
      renderSelection();
      toast(`已选择 ${selected.size} 张`);
    } catch (err) {
      setSelectionError(err);
    }
  }

  function showLightbox(index) {
    if (!items.length) return;
    litIndex = (index + items.length) % items.length;
    const item = items[litIndex];
    const dialog = $("lightbox");
    if (!dialog) return;
    $("lightbox-image").src = paths.image(item.filename);
    $("lightbox-caption").textContent = `${item.filename} · ${item.label || "unlabeled"} · ${item.sieve_verdict || ""}`;
    if (!dialog.open) dialog.showModal();
  }

  function closeLightbox() {
    const dialog = $("lightbox");
    if (dialog && dialog.open) dialog.close();
  }

  async function undoAction() {
    try {
      await api(paths.undo, { method: "POST", body: JSON.stringify({}) });
      await loadItems();
      if ($("panel-conflicts") && $("panel-conflicts").classList.contains("active")) opts.onTab("conflicts");
      if ($("panel-duplicates") && $("panel-duplicates").classList.contains("active")) await loadDuplicateClusters();
      opts.onMutation("undo");
      toast("已撤销");
    } catch (err) {
      alert(errText(err));
    }
  }

  async function loadDuplicateClusters(focusId = "") {
    try {
      const data = await api(paths.duplicates);
      if (disposed) return;
      duplicateClusters = data.clusters || [];
      renderDuplicateClusters();
      if (focusId) {
        const target = root.querySelector(`[data-cluster-id="${CSS.escape(focusId)}"]`);
        if (target) target.scrollIntoView({ block: "nearest" });
        else toast("未找到指定重复簇");
      }
    } catch (err) {
      alert(errText(err));
    }
  }

  function renderDuplicateClusters() {
    const box = $("dups-list");
    if (!box) return;
    box.innerHTML = "";
    if (!duplicateClusters.length) { box.textContent = "没有重复簇"; return; }
    for (const cluster of duplicateClusters) {
      const members = cluster.members || [];
      const row = document.createElement("div");
      row.className = "list-item";
      row.dataset.clusterId = cluster.cluster_id;
      const representative = duplicateRepresentatives.get(cluster.cluster_id) || cluster.representative || members[0] || "";
      const head = document.createElement("div");
      head.innerHTML = `<strong>${esc(cluster.cluster_id)}</strong> · ${cluster.exact ? "精确重复" : "近重复"} · 代表：${esc(representative)}`;
      const list = document.createElement("div");
      list.className = "muted";
      list.textContent = members.join(", ");
      if (opts.mode === "move" && !frozen) {
        const controls = document.createElement("div");
        controls.className = "row conflict-actions";
        const select = el("select", { "data-dup-representative": cluster.cluster_id, "aria-label": "代表图" });
        for (const member of members) {
          const option = document.createElement("option");
          option.value = member;
          option.textContent = member;
          if (member === representative) option.selected = true;
          select.append(option);
        }
        const btn = el("button", { type: "button", class: "danger", "data-dup-move": cluster.cluster_id, text: "其余成员移到 review" });
        controls.append(el("span", { class: "muted", text: "代表图" }), select, btn);
        row.append(head, controls, list);
      } else if (opts.mode === "move") {
        const controls = document.createElement("div");
        controls.className = "row conflict-actions";
        controls.append(el("button", { type: "button", class: "danger", disabled: true, "data-dup-move": cluster.cluster_id, text: "其余成员移到 review（冻结只读）" }));
        row.append(head, controls, list);
      } else {
        const link = document.createElement("a");
        link.href = `#/sort?cluster=${encodeURIComponent(cluster.cluster_id)}`;
        link.textContent = "去分拣页处理";
        const controls = document.createElement("div");
        controls.className = "row conflict-actions";
        controls.append(link);
        row.append(head, controls, list);
      }
      box.appendChild(row);
    }
  }

  async function moveDuplicateMembers(clusterId, button) {
    if (frozen) { toast("冻结目录禁止移动"); return; }
    const cluster = duplicateClusters.find((item) => item.cluster_id === clusterId);
    if (!cluster) return;
    const members = cluster.members || [];
    const representative = duplicateRepresentatives.get(clusterId) || cluster.representative || members[0];
    const others = members.filter((name) => name !== representative);
    if (!others.length) return;
    if (!confirm(`确认把 ${others.length} 张非代表成员移到 review？\n${clusterId}`)) return;
    try {
      await api(paths.action, { method: "POST", body: JSON.stringify({ action: "move", filenames: others, to: "review", revision }) });
      toast(`已移动 ${others.length} 张到 review`);
      await loadItems();
      await loadDuplicateClusters();
    } catch (err) {
      alert(errText(err));
    }
  }

  function activateTab(tabId) {
    if (!TAB_LABELS[tabId]) return;
    const tab = root.querySelector(`.tabs button[data-tab="${tabId}"]`);
    const panel = $(`panel-${tabId}`);
    if (!tab || !panel) return;
    root.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b === tab));
    root.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p === panel));
    if (tabId === "duplicates") loadDuplicateClusters();
    if (tabId === "conflicts") opts.onTab("conflicts");
  }

  async function onClick(event) {
    const target = event.target instanceof Element ? event.target : null;
    if (!target || !root.contains(target)) return;
    const tab = target.closest("[data-tab]");
    if (tab) { activateTab(tab.dataset.tab); return; }
    const image = target.closest(".card img");
    if (image) {
      const card = image.closest(".card");
      const idx = items.findIndex((item) => item.filename === card.dataset.filename);
      showLightbox(idx >= 0 ? idx : 0);
      return;
    }
    const card = target.closest(".card");
    if (card && root.contains(card)) {
      if (target.matches("input.select")) { toggleSelect(card, target.checked, event.shiftKey); return; }
      if (target.closest("button, a, input, select, textarea, dialog")) return;
      focused = card.dataset.filename;
      root.querySelectorAll(".card").forEach((c) => c.classList.remove("focused"));
      card.classList.add("focused");
    }
  }

  function onChange(event) {
    const target = event.target instanceof Element ? event.target : null;
    if (!target || !root.contains(target)) return;
    if (target.matches("input[data-multi-filter]")) {
      updateMultiFilterCount();
      selectedMulti();
      return;
    }
    const dup = target.closest("[data-dup-representative]");
    if (dup) duplicateRepresentatives.set(dup.dataset.dupRepresentative, dup.value);
  }

  async function onKeyDown(event) {
    if (disposed || !root.isConnected || root.hidden) return;
    const lightbox = $("lightbox");
    if (lightbox && lightbox.open) {
      if (event.key === "Escape") { event.preventDefault(); closeLightbox(); return; }
      if (event.key === "ArrowLeft") { event.preventDefault(); showLightbox(litIndex - 1); return; }
      if (event.key === "ArrowRight") { event.preventDefault(); showLightbox(litIndex + 1); return; }
      return;
    }
    if (opts.mode !== "label") return;
    const target = event.target;
    if (target instanceof Element && target.closest("input, textarea, select, button, dialog, [contenteditable='true']")) return;
    const key = event.key.toLowerCase();
    if (!["g", "b", "u", "z"].includes(key)) return;
    if (key === "z") { await undoAction(); return; }
    if (typeof opts.onShortcut === "function") await opts.onShortcut(key);
  }

  function updateHashParams(updates) {
    const raw = location.hash.replace(/^#\/?/, "");
    const qIndex = raw.indexOf("?");
    const params = new URLSearchParams(qIndex >= 0 ? raw.slice(qIndex + 1) : "");
    for (const [key, value] of Object.entries(updates)) {
      if (value === "" || value == null) params.delete(key);
      else params.set(key, String(value));
    }
    const qs = params.toString();
    const next = `${opts.hashPrefix}${qs ? `?${qs}` : ""}`;
    if (location.hash !== next) history.replaceState(null, "", next);
  }

  function selectedMulti() {
    const values = selectedMultiFilters();
    try { sessionStorage.setItem(opts.storageKey, JSON.stringify(values)); } catch (err) { /* ignore */ }
    updateHashParams({ filters: values.length ? JSON.stringify(values) : "" });
    page = 1;
    loadItems().catch((err) => setSelectionError(err));
  }

  async function onDupClick(event) {
    const target = event.target instanceof Element ? event.target : null;
    const dup = target ? target.closest("[data-dup-move]") : null;
    if (dup) await moveDuplicateMembers(dup.dataset.dupMove, dup);
  }

  $("reload").onclick = () => loadItems().catch((err) => setSelectionError(err));
  $("filter").onchange = () => { page = 1; loadItems().catch((err) => setSelectionError(err)); };
  $("query").onkeydown = (event) => { if (event.key === "Enter") { page = 1; loadItems().catch((err) => setSelectionError(err)); } };
  $("undo").onclick = undoAction;
  if ($("select-filtered")) $("select-filtered").onclick = selectFiltered;
  $("clear-selection").onclick = () => { selected.clear(); renderSelection(); };
  $("multi-filter-clear").onclick = () => {
    root.querySelectorAll("input[data-multi-filter]").forEach((input) => { input.checked = false; });
    updateMultiFilterCount();
    selectedMulti();
  };
  $("invert-page").onclick = () => {
    for (const item of items) {
      if (selected.get(item.filename) === item.sha256) selected.delete(item.filename);
      else selected.set(item.filename, item.sha256);
    }
    renderSelection();
  };
  if ($("dups-refresh")) $("dups-refresh").onclick = () => loadDuplicateClusters();
  $("lightbox-close").onclick = closeLightbox;
  $("lightbox-prev").onclick = () => showLightbox(litIndex - 1);
  $("lightbox-next").onclick = () => showLightbox(litIndex + 1);
  $("lightbox").addEventListener("click", (event) => { if (event.target === $("lightbox")) closeLightbox(); });
  root.addEventListener("click", onClick);
  root.addEventListener("change", onChange);
  root.addEventListener("click", onDupClick);
  document.addEventListener("keydown", onKeyDown);

  api(paths.facets).then((data) => {
    if (disposed) return;
    const filter = $("filter");
    const existing = new Set(Array.from(filter.options).map((option) => option.value));
    renderMultiFilters(data);
    if (opts.mode === "label") {
      for (const code of data.flags || []) {
        const value = `flag:${code}`;
        if (!existing.has(value)) { const option = document.createElement("option"); option.value = value; option.textContent = `flag:${code}`; filter.appendChild(option); existing.add(value); }
      }
      for (const source of data.sources || []) {
        const value = `source:${source}`;
        if (!existing.has(value)) { const option = document.createElement("option"); option.value = value; option.textContent = `source:${source}`; filter.appendChild(option); existing.add(value); }
      }
      for (const split of data.splits || []) {
        const value = `split:${split}`;
        if (!existing.has(value)) { const option = document.createElement("option"); option.value = value; option.textContent = `split:${split}`; filter.appendChild(option); existing.add(value); }
      }
      for (const verdict of data.verdicts || []) {
        const value = `sieve_verdict:${verdict}`;
        if (!existing.has(value)) { const option = document.createElement("option"); option.value = value; option.textContent = `sieve_verdict:${verdict}`; filter.appendChild(option); existing.add(value); }
      }
    }
    let desired = [];
    try { desired = JSON.parse(opts.initialParams.filters || sessionStorage.getItem(opts.storageKey) || "[]"); } catch (err) { desired = []; }
    if (Array.isArray(desired) && desired.length) {
      const wanted = new Set(desired);
      root.querySelectorAll("input[data-multi-filter]").forEach((input) => { input.checked = wanted.has(input.dataset.multiFilter); });
      updateMultiFilterCount();
      if (selectedMultiFilters().length) {
        page = 1;
        loadItems().catch((err) => setSelectionError(err));
      }
    }
  }).catch(() => {});

  const initialCluster = opts.initialParams && opts.initialParams.cluster ? String(opts.initialParams.cluster) : "";
  if (initialCluster && $("panel-duplicates")) {
    const tab = root.querySelector('.tabs button[data-tab="duplicates"]');
    const panel = $("panel-duplicates");
    root.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b === tab));
    root.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p === panel));
  }
  loadItems().then(() => { if (initialCluster && $("panel-duplicates")) return loadDuplicateClusters(initialCluster); return undefined; }).catch((err) => setSelectionError(err));

  return {
    reload: (resetPage = true) => { if (resetPage) page = 1; return loadItems(); },
    refreshState,
    getSelected: () => Array.from(selected.keys()),
    getItems: () => items,
    getFocused: () => focused,
    getRevision: () => revision,
    getFrozen: () => frozen,
    clearSelection: () => { selected.clear(); renderSelection(); },
    setSelectionError,
    showSelectionError: setSelectionError,
    toast,
    closeLightbox,
    activateTab,
    loadDuplicateClusters,
    updateHashParams,
    cleanup: () => {
      disposed = true;
      clearTimeout(toastTimer);
      closeLightbox();
      root.removeEventListener("click", onClick);
      root.removeEventListener("change", onChange);
      root.removeEventListener("click", onDupClick);
      document.removeEventListener("keydown", onKeyDown);
    },
  };
}
