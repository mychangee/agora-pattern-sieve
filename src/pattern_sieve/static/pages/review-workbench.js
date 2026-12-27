import { api as rawApi, formatError } from "../api.js";
import { el, esc } from "../dom.js";

const api = (path, options = {}) => rawApi(path, { ...options, silentConflict: true });

function panelTemplate() {
  return `
    <div class="wb-header">
      <h1>pattern-sieve 审阅工作台</h1>
      <span id="state-info" class="muted"></span>
      <div class="tabs">
        <button type="button" data-tab="review" class="active">审阅标注</button>
        <button type="button" data-tab="duplicates">重复簇</button>
        <button type="button" data-tab="conflicts">冲突</button>
      </div>
      <select id="mode">
        <option value="label">仅标注</option>
        <option value="label_and_move">标注并移动</option>
        <option value="move">仅移动</option>
      </select>
      <select id="filter">
        <option value="all">全部</option><option value="unlabeled">未标注</option><option value="pool">pool</option><option value="baseline">baseline-161</option><option value="has_note">有备注</option><option value="conflicts">有冲突</option><option value="flag:aesthetic_too_low">aesthetic_too_low</option><option value="flag:aesthetic_low">aesthetic_low</option><option value="flag:ocr_text_detected">ocr_text_detected</option><option value="flag:density_mismatch">density_mismatch</option>
      </select>
      <input id="query" placeholder="搜索 filename / seed / 提示词">
      <select id="sort"><option value="filename">文件名</option><option value="aesthetic_score">美学分↑</option><option value="-aesthetic_score">美学分↓</option><option value="flags">flag 数</option></select>
      <button id="reload" type="button">刷新</button>
      <a href="/api/labels/export" target="_blank"><button type="button">导出 labels.tsv</button></a>
      <button id="undo" class="danger" type="button">撤销 Z</button>
    </div>
    <section id="panel-review" class="panel active" data-cli-command="triage label">
      <div class="selection-bar">
        <span id="selected-info" class="muted">未选择</span>
        <button id="select-filtered" type="button">全选当前筛选</button>
        <button id="invert-page" type="button">反选本页</button>
        <button id="clear-selection" type="button">清空选择</button>
        <span class="muted">批量：</span>
        <button class="good" data-bulk="good" type="button" data-cli-option="label">G good</button>
        <button class="pending" data-bulk="review" type="button">U review</button>
        <button class="bad" data-bulk="bad" type="button">B bad</button>
        <button data-bulk="keep" data-move-bulk="1" type="button">→ keep</button>
        <button data-bulk="review" data-move-bulk="1" type="button">→ review</button>
        <button data-bulk="reject" data-move-bulk="1" type="button">→ reject</button>
        <input id="bulk-note" placeholder="批量备注" data-cli-option="note">
        <label class="muted"><input id="overwrite-notes" type="checkbox"> 覆盖已有备注</label>
        <button id="apply-note" type="button">应用备注</button>
      </div>
      <div class="row"><label class="field"><span>多选筛选（同组 OR，组间 AND）</span><select id="multi-filter" multiple size="4"></select></label></div>
      <div id="selection-errors" class="error"></div>
      <div id="items" class="grid" data-cli-option="filenames"></div>
      <div id="pager" class="row pager-row"></div>
    </section>
    <section id="panel-duplicates" class="panel">
      <div class="row"><button id="dups-refresh" type="button">刷新重复簇</button></div>
      <div id="dups-list" class="list conflict-list"></div>
    </section>
    <section id="panel-conflicts" class="panel" data-cli-command="triage conflicts" data-cli-option="action">
      <div class="row">
        <button id="conflicts-btn" type="button">刷新冲突</button>
        <label class="muted"><input id="show-ignored" type="checkbox" data-cli-option="show_ignored"> 显示已忽略</label>
      </div>
      <div id="conflicts-list" class="list conflict-list" data-cli-option="resolution"></div>
    </section>
    <dialog id="lightbox" class="lightbox">
      <div class="row lightbox-actions"><button type="button" id="lightbox-close">关闭 Esc</button></div>
      <img id="lightbox-image" alt="">
      <div id="lightbox-caption" class="muted"></div>
      <div class="row"><button type="button" id="lightbox-prev">上一张 ←</button><button type="button" id="lightbox-next">下一张 →</button></div>
    </dialog>
    <div id="toast" class="toast" hidden></div>
  `;
}

export function mountReviewWorkbench(root, initialParams = {}) {
  root.innerHTML = panelTemplate();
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
  const $ = (id) => root.querySelector(`#${id}`);
  const errText = formatError;

  function toast(message) {
    const node = $("toast");
    if (!node) return;
    node.textContent = message;
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      if (!disposed) node.hidden = true;
    }, 2500);
  }

  async function refreshState() {
    const state = await api("/api/state");
    if (disposed) return state;
    frozen = !!state.frozen;
    revision = state.revision || "";
    root.dataset.revision = revision;
    $("state-info").textContent = `${state.total} 张 · good ${state.counts.good || 0} · bad ${state.counts.bad || 0} · review ${state.counts.review || 0} · 未标注 ${state.counts.unlabeled || 0} · 冲突 ${state.conflicts}${frozen ? " · 冻结只读" : ""}`;
    const mode = $("mode");
    if (frozen) { mode.value = "label"; mode.disabled = true; } else { mode.disabled = false; }
    root.querySelectorAll("[data-move-bulk]").forEach((b) => { b.disabled = frozen; });
    return state;
  }

  function renderSelection() {
    const onPage = items.filter((item) => selected.get(item.filename) === item.sha256).length;
    $("selected-info").textContent = `本页已选 ${onPage} / 总选中 ${selected.size} 张`;
    for (const card of root.querySelectorAll(".card")) {
      const box = card.querySelector("input.select");
      if (box) box.checked = selected.get(card.dataset.filename) === card.dataset.sha;
    }
  }

  async function pruneSelection() {
    if (!selected.size) return;
    try {
      const data = await api("/api/items?ids_only=1&filter=all&query=&sort=filename");
      if (disposed) return;
      const present = new Map(data.items.map((item) => [item.filename, item.sha256]));
      for (const [name, sha] of Array.from(selected.entries())) {
        if (!present.has(name) || present.get(name) !== sha) selected.delete(name);
      }
      renderSelection();
    } catch (err) {
      /* keep selection; action preflight decides */
    }
  }

  function selectedMultiFilters() {
    const node = $("multi-filter");
    return node ? Array.from(node.selectedOptions).map((option) => option.value) : [];
  }

  async function loadItems() {
    const seq = ++loadSeq;
    await refreshState();
    if (disposed || seq !== loadSeq) return;
    const filter = $("filter").value || "all";
    const q = $("query").value.trim();
    const sort = $("sort").value;
    const params = new URLSearchParams({ query: q, filter, sort, page: String(page), page_size: "48" });
    for (const value of selectedMultiFilters()) params.append("filters", value);
    const data = await api(`/api/items?${params.toString()}`);
    if (disposed || seq !== loadSeq) return;
    revision = data.revision || revision;
    root.dataset.revision = revision;
    items = data.items || [];
    renderItems(data);
    renderSelection();
    pruneSelection();
  }

  function renderItems(data) {
    const box = $("items");
    box.innerHTML = "";
    items.forEach((item, index) => {
      const card = document.createElement("article");
      card.className = "card" + (focused === item.filename ? " focused" : "");
      card.dataset.filename = item.filename;
      card.dataset.sha = item.sha256 || "";
      card.dataset.index = String(index);
      const label = item.label || "unlabeled";
      const flags = (item.flags || []).join(", ");
      const measures = Object.entries(item.measures || {}).map(([k, v]) => `${k}=${Number(v).toFixed(3)}`).join(" ");
      const canMove = !frozen;
      const checked = selected.get(item.filename) === item.sha256 ? " checked" : "";
      card.innerHTML = `
        <input class="pick select" type="checkbox"${checked} aria-label="选择">
        <img loading="lazy" src="${esc(item.thumb_url)}" alt="">
        <div class="body">
          <div class="name" title="${esc(item.filename)}">${esc(item.filename)}</div>
          <div class="row"><span class="badge ${label === 'good' ? 'good' : label === 'bad' ? 'bad' : label === 'review' ? 'review' : 'info'}">${esc(label)}</span>
          <span class="badge">${esc(item.sieve_verdict || "?")}</span><span class="badge">${esc(item.split || "")}</span><span class="badge">${esc(item.bucket)}</span></div>
          <div class="flags">${esc(flags)}${measures ? " · " + esc(measures) : ""}</div>
          <input class="note" placeholder="备注" value="${esc(item.note || "")}">
          <div class="row">
            <button class="good" data-act="good" type="button">G good</button>
            <button class="pending" data-act="review" type="button">U review</button>
            <button class="bad" data-act="bad" type="button">B bad</button>
          </div>
          ${canMove ? `<div class="row">
            <button data-move="keep" type="button">→ keep</button><button data-move="review" type="button">→ review</button><button data-move="reject" type="button">→ reject</button>
          </div>` : ""}
        </div>`;
      box.appendChild(card);
    });
    const pager = $("pager");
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
      b.onclick = () => { page--; loadItems().catch((err) => showSelectionError(err)); };
      pager.appendChild(b);
    }
    if (data.page < pages) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = "下一页";
      b.onclick = () => { page++; loadItems().catch((err) => showSelectionError(err)); };
      pager.appendChild(b);
    }
    if (!items.length) pager.appendChild(Object.assign(document.createElement("div"), { className: "muted", textContent: "没有符合条件的图片" }));
  }

  function showSelectionError(err) {
    $("selection-errors").textContent = err ? errText(err) : "";
  }

  async function doLabel(filename, label, note) {
    const mode = $("mode").value;
    const payload = { filenames: [filename], revision };
    if (note !== undefined) payload.note = note;
    if (mode === "label_and_move") {
      payload.action = "label_and_move";
      payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
      payload.label = label;
    } else if (mode === "move") {
      payload.action = "move";
      payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
    } else {
      payload.action = "label";
      payload.label = label;
    }
    await api("/api/action", { method: "POST", body: JSON.stringify(payload) });
    await loadItems();
  }

  async function doNote(filename, note) {
    const item = items.find((x) => x.filename === filename);
    const data = await api("/api/action", { method: "POST", body: JSON.stringify({
      action: "note", filenames: [filename], note, overwrite_notes: true, revision
    }) });
    if (disposed) return;
    const nextRevision = data && data.result && data.result.result && data.result.result.revision;
    if (nextRevision) {
      revision = nextRevision;
      root.dataset.revision = revision;
    }
    if (item) item.note = note;
    toast("备注已保存");
  }

  async function bulkLabel(label) {
    const names = Array.from(selected.keys());
    if (!names.length) { toast("请先选择图片"); return; }
    const mode = $("mode").value;
    const payload = { filenames: names, revision };
    if (mode === "label_and_move") {
      payload.action = "label_and_move";
      payload.label = label;
      payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
    } else if (mode === "move") {
      payload.action = "move";
      payload.to = label === "good" ? "keep" : label === "bad" ? "reject" : "review";
    } else {
      payload.action = "label";
      payload.label = label;
    }
    const isMove = payload.action !== "label";
    if (isMove && frozen) { toast("冻结目录禁止移动"); return; }
    if (names.length > 10 || isMove) {
      if (!confirm(`确认对 ${names.length} 张执行 ${payload.action} -> ${payload.to || payload.label}？${frozen ? "（冻结目录）" : ""}`)) return;
    }
    try {
      showSelectionError(null);
      await api("/api/action", { method: "POST", body: JSON.stringify(payload) });
      selected.clear();
      focused = null;
      await loadItems();
      toast(`已批量更新 ${names.length} 张`);
    } catch (err) {
      showSelectionError(err);
      alert(errText(err));
    }
  }

  async function bulkMove(bucket) {
    const names = Array.from(selected.keys());
    if (!names.length) { toast("请先选择图片"); return; }
    if (frozen) { toast("冻结目录禁止移动"); return; }
    if (!confirm(`确认将 ${names.length} 张移动到 ${bucket}？`)) return;
    try {
      showSelectionError(null);
      await api("/api/action", { method: "POST", body: JSON.stringify({
        action: "move", filenames: names, to: bucket, revision
      }) });
      selected.clear();
      focused = null;
      await loadItems();
      toast(`已移动 ${names.length} 张到 ${bucket}`);
    } catch (err) {
      showSelectionError(err);
      alert(errText(err));
    }
  }

  async function bulkNote() {
    const names = Array.from(selected.keys());
    if (!names.length) { toast("请先选择图片"); return; }
    const note = $("bulk-note").value;
    const overwrite = $("overwrite-notes").checked;
    if (!confirm(`确认将 ${names.length} 张的备注写为「${note}」？${overwrite ? "将覆盖已有不同备注" : "已有不同备注会被拒绝"}`)) return;
    try {
      showSelectionError(null);
      await api("/api/action", { method: "POST", body: JSON.stringify({
        action: "note", filenames: names, note, overwrite_notes: overwrite, revision
      }) });
      toast(`已更新 ${names.length} 张备注`);
      await loadItems();
    } catch (err) {
      showSelectionError(err);
      alert(errText(err));
    }
  }

  async function selectFiltered() {
    const filter = $("filter").value || "all";
    const q = $("query").value.trim();
    const sort = $("sort").value;
    try {
      const data = await api(`/api/items?ids_only=1&filter=${encodeURIComponent(filter)}&query=${encodeURIComponent(q)}&sort=${encodeURIComponent(sort)}`);
      if (!data.items.length) { toast("没有匹配项"); return; }
      if (!confirm(`全选当前筛选结果 ${data.items.length} 张？`)) return;
      for (const item of data.items) selected.set(item.filename, item.sha256);
      renderSelection();
      toast(`已选择 ${selected.size} 张`);
    } catch (err) {
      showSelectionError(err);
      alert(errText(err));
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

  let lightboxIndex = -1;
  function showLightbox(index) {
    if (!items.length) return;
    lightboxIndex = (index + items.length) % items.length;
    const item = items[lightboxIndex];
    const dialog = $("lightbox");
    $("lightbox-image").src = `/api/image/${encodeURIComponent(item.filename)}`;
    $("lightbox-caption").textContent = `${item.filename} · ${item.label || "unlabeled"} · ${item.sieve_verdict || ""}`;
    if (!dialog.open) dialog.showModal();
  }
  function closeLightbox() {
    const dialog = $("lightbox");
    if (dialog.open) dialog.close();
  }

  async function undoAction() {
    try {
      await api("/api/undo", { method: "POST", body: JSON.stringify({}) });
      await loadItems();
      if ($("panel-conflicts").classList.contains("active")) await loadConflicts();
      toast("已撤销");
    } catch (err) {
      alert(errText(err));
    }
  }

  let duplicateClusters = [];
  const duplicateRepresentatives = new Map();
  function renderDuplicateClusters() {
    const box = $("dups-list");
    if (!box) return;
    box.innerHTML = "";
    if (!duplicateClusters.length) { box.textContent = "没有重复簇"; return; }
    for (const cluster of duplicateClusters) {
      const members = cluster.members || [];
      const row = document.createElement("div");
      row.className = "list-item";
      const representative = duplicateRepresentatives.get(cluster.cluster_id) || cluster.representative || members[0] || "";
      const title = `${cluster.cluster_id} | ${cluster.exact ? "精确重复" : "近重复"} | 代表：${representative}`;
      const select = document.createElement("select");
      for (const member of members) {
        const option = document.createElement("option");
        option.value = member;
        option.textContent = member;
        if (member === representative) option.selected = true;
        select.appendChild(option);
      }
      select.onchange = () => {
        duplicateRepresentatives.set(cluster.cluster_id, select.value);
        renderDuplicateClusters();
      };
      const move = document.createElement("button");
      move.type = "button";
      move.className = "danger";
      move.textContent = "其余成员移到 review";
      move.onclick = async () => {
        if (frozen) { toast("冻结目录禁止移动"); return; }
        const others = members.filter((name) => name !== representative);
        if (!others.length) return;
        if (!confirm(`确认把 ${others.length} 张非代表成员移到 review？\n${cluster.cluster_id}`)) return;
        try {
          await api("/api/action", { method: "POST", body: JSON.stringify({ action: "move", filenames: others, to: "review", revision }) });
          toast(`已移动 ${others.length} 张到 review`);
          await loadItems();
          await loadDuplicateClusters();
        } catch (err) { alert(errText(err)); }
      };
      row.innerHTML = `<div><strong>${cluster.cluster_id}</strong> · ${cluster.exact ? "精确重复" : "近重复"}</div>`;
      const controls = document.createElement("div");
      controls.className = "row conflict-actions";
      controls.append(el("span", { class: "muted", text: "代表图" }), select, move);
      const list = document.createElement("div");
      list.className = "muted";
      list.textContent = members.join(", ");
      row.append(controls, list);
      box.appendChild(row);
    }
  }
  async function loadDuplicateClusters() {
    try {
      const data = await api("/api/duplicates");
      if (disposed) return;
      duplicateClusters = data.clusters || [];
      renderDuplicateClusters();
    } catch (err) { alert(errText(err)); }
  }

  async function loadConflicts() {
    try {
      const show = $("show-ignored").checked ? "1" : "0";
      const data = await api(`/api/conflicts?show_ignored=${show}`);
      if (disposed) return;
      const box = $("conflicts-list");
      box.innerHTML = "";
      for (const c of data.conflicts) {
        const row = document.createElement("div");
        row.className = "list-item";
        const title = `${c.type} | ${c.filename} | ${c.id}${c.ignored ? " | 已忽略" : ""}`;
        const detail = c.detail || "";
        const actions = (c.options || []).map((option) => `<button type="button" data-conflict-id="${esc(c.id)}" data-resolution="${esc(option)}" data-cli-option="resolve">${esc(option)}</button>`).join(" ");
        row.innerHTML = `<div><strong>${esc(title)}</strong></div><div class="muted">${esc(detail)}</div><div class="row conflict-actions">${actions}</div>`;
        box.appendChild(row);
      }
      if (!data.conflicts.length) box.textContent = "没有冲突";
    } catch (err) {
      alert(errText(err));
    }
  }

  async function onClick(event) {
    const target = event.target instanceof Element ? event.target : null;
    if (!target || !root.contains(target)) return;
    const tab = target.closest("[data-tab]");
    if (tab) {
      root.querySelectorAll(".tabs button").forEach((b) => b.classList.remove("active"));
      tab.classList.add("active");
      root.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      $("panel-" + tab.dataset.tab).classList.add("active");
      if (tab.dataset.tab === "conflicts") await loadConflicts();
      if (tab.dataset.tab === "duplicates") await loadDuplicateClusters();
      return;
    }
    const bulk = target.closest("[data-bulk]");
    if (bulk) {
      if (bulk.dataset.moveBulk) await bulkMove(bulk.dataset.bulk);
      else await bulkLabel(bulk.dataset.bulk);
      return;
    }
    const conflict = target.closest("[data-conflict-id]");
    if (conflict) {
      const label = conflict.textContent;
      if (!confirm(`确认用「${label}」解决冲突？`)) return;
      try {
        await api("/api/conflicts/resolve", { method: "POST", body: JSON.stringify({
          conflict_id: conflict.dataset.conflictId, resolution: conflict.dataset.resolution, revision, confirm: true
        }) });
        toast("冲突已处理");
        await refreshState();
        await loadConflicts();
        await loadItems();
      } catch (err) {
        alert(errText(err));
        if (err.code === "external_edit" || err.code === "stale_conflict") await loadItems();
      }
      return;
    }
    const image = target.closest(".card img");
    if (image) {
      const imageCard = image.closest(".card");
      const idx = items.findIndex((item) => item.filename === imageCard.dataset.filename);
      showLightbox(idx >= 0 ? idx : 0);
      return;
    }
    const card = target.closest(".card");
    if (!card || !root.contains(card)) return;
    const filename = card.dataset.filename;
    if (target instanceof HTMLInputElement && target.classList.contains("select")) {
      toggleSelect(card, target.checked, event.shiftKey);
      return;
    }
    const act = target.closest("[data-act]");
    if (act) {
      try { await doLabel(filename, act.dataset.act); toast("已更新 " + filename); } catch (err) { alert(errText(err)); }
      return;
    }
    const move = target.closest("[data-move]");
    if (move) {
      if (frozen) { toast("冻结目录禁止移动"); return; }
      try {
        await api("/api/action", { method: "POST", body: JSON.stringify({ action: "move", filenames: [filename], to: move.dataset.move, revision }) });
        await loadItems();
        toast("已移动 " + filename);
      } catch (err) { alert(errText(err)); }
      return;
    }
    focused = filename;
    root.querySelectorAll(".card").forEach((c) => c.classList.remove("focused"));
    card.classList.add("focused");
  }

  async function onChange(event) {
    const target = event.target instanceof Element ? event.target : null;
    if (!target || !root.contains(target)) return;
    if (target.classList && target.classList.contains("note")) {
      const card = target.closest(".card");
      if (!card || !root.contains(card)) return;
      try { await doNote(card.dataset.filename, target.value); } catch (err) { alert(errText(err)); }
    }
  }

  async function onKeyDown(event) {
    if (disposed || !root.isConnected || root.hidden) return;
    const lightbox = $("lightbox");
    if (lightbox && lightbox.open) {
      if (event.key === "Escape") { event.preventDefault(); closeLightbox(); return; }
      if (event.key === "ArrowLeft") { event.preventDefault(); showLightbox(lightboxIndex - 1); return; }
      if (event.key === "ArrowRight") { event.preventDefault(); showLightbox(lightboxIndex + 1); return; }
      return;
    }
    const target = event.target;
    if (target instanceof Element && target.closest("input, textarea, select, button, dialog, [contenteditable='true']")) return;
    const key = event.key.toLowerCase();
    if (!["g", "b", "u", "z"].includes(key)) return;
    if (key === "z") {
      await undoAction();
      return;
    }
    const map = { g: "good", b: "bad", u: "review" };
    if (selected.size) { await bulkLabel(map[key]); return; }
    const candidate = items.find((x) => x.filename === focused) || items[0];
    if (!candidate) return;
    try { await doLabel(candidate.filename, map[key]); toast("已标注 " + candidate.filename); } catch (err) { alert(errText(err)); }
  }

  $("reload").onclick = () => loadItems().catch((err) => showSelectionError(err));
  $("filter").onchange = () => { page = 1; loadItems().catch((err) => showSelectionError(err)); };
  $("multi-filter").onchange = () => {
    const values = selectedMultiFilters();
    try { sessionStorage.setItem("sieveReviewFilters", JSON.stringify(values)); } catch (err) { /* ignore */ }
    const nextHash = values.length ? `#/review?filters=${encodeURIComponent(JSON.stringify(values))}` : "#/review";
    if (location.hash !== nextHash) history.replaceState(null, "", nextHash);
    page = 1;
    loadItems().catch((err) => showSelectionError(err));
  };
  $("query").onkeydown = (event) => { if (event.key === "Enter") { page = 1; loadItems().catch((err) => showSelectionError(err)); } };
  $("undo").onclick = undoAction;
  $("select-filtered").onclick = selectFiltered;
  $("clear-selection").onclick = () => { selected.clear(); renderSelection(); };
  $("invert-page").onclick = () => {
    for (const item of items) {
      if (selected.get(item.filename) === item.sha256) selected.delete(item.filename);
      else selected.set(item.filename, item.sha256);
    }
    renderSelection();
  };
  $("apply-note").onclick = bulkNote;
  $("conflicts-btn").onclick = loadConflicts;
  $("show-ignored").onchange = loadConflicts;
  $("dups-refresh").onclick = loadDuplicateClusters;
  $("lightbox-close").onclick = closeLightbox;
  $("lightbox-prev").onclick = () => showLightbox(lightboxIndex - 1);
  $("lightbox-next").onclick = () => showLightbox(lightboxIndex + 1);
  $("lightbox").addEventListener("click", (event) => { if (event.target === $("lightbox")) closeLightbox(); });
  root.addEventListener("click", onClick);
  root.addEventListener("change", onChange);
  document.addEventListener("keydown", onKeyDown);

  api("/api/facets").then((data) => {
    if (disposed) return;
    const filter = $("filter");
    const existing = new Set(Array.from(filter.options).map((option) => option.value));
    const multi = $("multi-filter");
    const existingMulti = new Set(Array.from(multi.options).map((option) => option.value));
    const multiValues = [];
    for (const code of data.flags || []) multiValues.push(`flag:${code}`);
    for (const verdict of data.verdicts || []) multiValues.push(`sieve_verdict:${verdict}`);
    for (const source of data.sources || []) multiValues.push(`source:${source}`);
    for (const split of data.splits || []) multiValues.push(`split:${split}`);
    for (const bucket of data.buckets || []) multiValues.push(`bucket:${bucket}`);
    for (const conflict of data.conflicts || []) multiValues.push(`conflict:${conflict}`);
    for (const value of multiValues) {
      if (existingMulti.has(value)) continue;
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      multi.appendChild(option);
      existingMulti.add(value);
    }
    let desired = [];
    try { desired = JSON.parse(initialParams.filters || sessionStorage.getItem("sieveReviewFilters") || "[]"); } catch (err) { desired = []; }
    if (Array.isArray(desired) && desired.length) {
      for (const option of multi.options) option.selected = desired.includes(option.value);
      page = 1;
      loadItems().catch((err) => showSelectionError(err));
    }
    for (const code of data.flags || []) {
      const value = `flag:${code}`;
      if (!existing.has(value)) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = `flag:${code}`;
        filter.appendChild(option);
        existing.add(value);
      }
    }
    for (const source of data.sources || []) {
      const value = `source:${source}`;
      if (!existing.has(value)) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = `source:${source}`;
        filter.appendChild(option);
        existing.add(value);
      }
    }
    for (const split of data.splits || []) {
      const value = `split:${split}`;
      if (!existing.has(value)) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = `split:${split}`;
        filter.appendChild(option);
        existing.add(value);
      }
    }
    for (const verdict of data.verdicts || []) {
      const value = `sieve_verdict:${verdict}`;
      if (!existing.has(value)) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = `sieve_verdict:${verdict}`;
        filter.appendChild(option);
        existing.add(value);
      }
    }
  }).catch(() => {});
  loadItems().catch((err) => showSelectionError(err));

  return () => {
    disposed = true;
    clearTimeout(toastTimer);
    root.removeEventListener("click", onClick);
    root.removeEventListener("change", onChange);
    document.removeEventListener("keydown", onKeyDown);
  };
}
