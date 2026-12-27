const TOKEN = document.querySelector('meta[name="csrf-token"]').content;
let REVISION = "";
let ITEMS = [];
let PAGE = 1;
let FROZEN = false;
let FOCUSED = null;
let LAST_INDEX = -1;
const SELECTED = new Map();
let currentJobId = localStorage.getItem("sieveJob") || "";
let jobTimer = null;
const $ = (id) => document.getElementById(id);
function esc(value) {
  return String(value == null ? "" : value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}
function errText(err) {
  let text = err.message || String(err);
  if (err.details && Array.isArray(err.details.items)) {
    text += "\n" + err.details.items.map((item) => {
      if (typeof item === "string") return item;
      return (item.filename || item.source || "") + ": " + (item.reason || item.detail || JSON.stringify(item));
    }).join("\n");
  }
  return text;
}
async function api(path, opts = {}) {
  const headers = Object.assign({"Content-Type": "application/json", "X-CSRF-Token": TOKEN}, opts.headers || {});
  const res = await fetch(path, Object.assign({}, opts, {headers}));
  let data = {};
  try { data = await res.json(); } catch (err) { data = {}; }
  if (!res.ok || data.ok === false) {
    const error = new Error(data.message || (res.status + " " + res.statusText));
    error.code = data.code || "";
    error.details = data.details || {};
    throw error;
  }
  return data;
}
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.style.display = "block";
  setTimeout(() => { t.style.display = "none"; }, 2500);
}
async function refreshState() {
  const s = await api("/api/state");
  FROZEN = !!s.frozen;
  REVISION = s.revision || "";
  $("state-info").textContent = `${s.total} 张 · good ${s.counts.good || 0} · bad ${s.counts.bad || 0} · review ${s.counts.review || 0} · 未标注 ${s.counts.unlabeled || 0} · 冲突 ${s.conflicts}${FROZEN ? " · 冻结只读" : ""}`;
  const mode = $("mode");
  if (FROZEN) { mode.value = "label"; mode.disabled = true; } else { mode.disabled = false; }
  document.querySelectorAll("[data-move-bulk]").forEach((b) => { b.disabled = FROZEN; });
  return s;
}
function renderSelection() {
  const onPage = ITEMS.filter((item) => SELECTED.get(item.filename) === item.sha256).length;
  $("selected-info").textContent = `本页已选 ${onPage} / 总选中 ${SELECTED.size} 张`;
  for (const card of document.querySelectorAll(".card")) {
    const box = card.querySelector("input.select");
    if (box) box.checked = SELECTED.get(card.dataset.filename) === card.dataset.sha;
  }
}
async function pruneSelection() {
  if (!SELECTED.size) return;
  try {
    const data = await api("/api/items?ids_only=1&filter=all&query=&sort=filename");
    const present = new Map(data.items.map((item) => [item.filename, item.sha256]));
    for (const [name, sha] of Array.from(SELECTED.entries())) {
      if (!present.has(name) || present.get(name) !== sha) SELECTED.delete(name);
    }
    renderSelection();
  } catch (err) {
    // Too many rows to validate; keep selection and let the action preflight decide.
  }
}
async function loadItems() {
  await refreshState();
  const filter = $("filter").value || "all";
  const q = $("query").value.trim();
  const sort = $("sort").value;
  const data = await api(`/api/items?query=${encodeURIComponent(q)}&filter=${encodeURIComponent(filter)}&sort=${encodeURIComponent(sort)}&page=${PAGE}&page_size=48`);
  REVISION = data.revision || REVISION;
  ITEMS = data.items || [];
  renderItems(data);
  renderSelection();
  pruneSelection();
}
function renderItems(data) {
  const box = $("items");
  box.innerHTML = "";
  ITEMS.forEach((item, index) => {
    const card = document.createElement("article");
    card.className = "card" + (FOCUSED === item.filename ? " focused" : "");
    card.dataset.filename = item.filename;
    card.dataset.sha = item.sha256 || "";
    card.dataset.index = String(index);
    const label = item.label || "unlabeled";
    const flags = (item.flags || []).join(", ");
    const measures = Object.entries(item.measures || {}).map(([k, v]) => `${k}=${Number(v).toFixed(3)}`).join(" ");
    const canMove = !FROZEN;
    const checked = SELECTED.get(item.filename) === item.sha256 ? " checked" : "";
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
          <button class="good" data-act="good">G good</button>
          <button class="pending" data-act="review">U review</button>
          <button class="bad" data-act="bad">B bad</button>
        </div>
        ${canMove ? `<div class="row">
          <button data-move="keep">→ keep</button><button data-move="review">→ review</button><button data-move="reject">→ reject</button>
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
    b.textContent = "上一页";
    b.onclick = () => { PAGE--; loadItems(); };
    pager.appendChild(b);
  }
  if (data.page < pages) {
    const b = document.createElement("button");
    b.textContent = "下一页";
    b.onclick = () => { PAGE++; loadItems(); };
    pager.appendChild(b);
  }
  if (!ITEMS.length) pager.appendChild(Object.assign(document.createElement("div"), {className: "muted", textContent: "没有符合条件的图片"}));
}
function showSelectionError(err) {
  $("selection-errors").textContent = err ? errText(err) : "";
}
async function doLabel(filename, label, note) {
  const item = ITEMS.find((x) => x.filename === filename);
  const mode = $("mode").value;
  const payload = {filenames: [filename], revision: REVISION};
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
  await api("/api/action", {method: "POST", body: JSON.stringify(payload)});
  await loadItems();
}
async function doNote(filename, note) {
  const item = ITEMS.find((x) => x.filename === filename);
  const data = await api("/api/action", {method: "POST", body: JSON.stringify({
    action: "note", filenames: [filename], note, overwrite_notes: true, revision: REVISION
  })});
  const revision = data && data.result && data.result.result && data.result.result.revision;
  if (revision) REVISION = revision;
  if (item) item.note = note;
  toast("备注已保存");
}
async function bulkLabel(label) {
  const names = Array.from(SELECTED.keys());
  if (!names.length) { toast("请先选择图片"); return; }
  const mode = $("mode").value;
  const payload = {filenames: names, revision: REVISION};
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
  if (isMove && FROZEN) { toast("冻结目录禁止移动"); return; }
  if (names.length > 10 || isMove) {
    if (!confirm(`确认对 ${names.length} 张执行 ${payload.action} -> ${payload.to || payload.label}？${FROZEN ? "（冻结目录）" : ""}`)) return;
  }
  try {
    showSelectionError(null);
    await api("/api/action", {method: "POST", body: JSON.stringify(payload)});
    SELECTED.clear();
    FOCUSED = null;
    await loadItems();
    toast(`已批量更新 ${names.length} 张`);
  } catch (err) {
    showSelectionError(err);
    alert(errText(err));
  }
}
async function bulkMove(bucket) {
  const names = Array.from(SELECTED.keys());
  if (!names.length) { toast("请先选择图片"); return; }
  if (FROZEN) { toast("冻结目录禁止移动"); return; }
  if (!confirm(`确认将 ${names.length} 张移动到 ${bucket}？`)) return;
  try {
    showSelectionError(null);
    await api("/api/action", {method: "POST", body: JSON.stringify({
      action: "move", filenames: names, to: bucket, revision: REVISION
    })});
    SELECTED.clear();
    FOCUSED = null;
    await loadItems();
    toast(`已移动 ${names.length} 张到 ${bucket}`);
  } catch (err) {
    showSelectionError(err);
    alert(errText(err));
  }
}
async function bulkNote() {
  const names = Array.from(SELECTED.keys());
  if (!names.length) { toast("请先选择图片"); return; }
  const note = $("bulk-note").value;
  const overwrite = $("overwrite-notes").checked;
  if (!confirm(`确认将 ${names.length} 张的备注写为「${note}」？${overwrite ? "将覆盖已有不同备注" : "已有不同备注会被拒绝"}`)) return;
  try {
    showSelectionError(null);
    await api("/api/action", {method: "POST", body: JSON.stringify({
      action: "note", filenames: names, note, overwrite_notes: overwrite, revision: REVISION
    })});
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
    for (const item of data.items) SELECTED.set(item.filename, item.sha256);
    renderSelection();
    toast(`已选择 ${SELECTED.size} 张`);
  } catch (err) {
    showSelectionError(err);
    alert(errText(err));
  }
}
function toggleSelect(card, checked, shiftKey) {
  const index = Number(card.dataset.index);
  if (shiftKey && LAST_INDEX >= 0) {
    const start = Math.min(LAST_INDEX, index);
    const end = Math.max(LAST_INDEX, index);
    for (let i = start; i <= end; i++) {
      const item = ITEMS[i];
      if (!item) continue;
      if (checked) SELECTED.set(item.filename, item.sha256);
      else SELECTED.delete(item.filename);
    }
  } else if (checked) {
    SELECTED.set(card.dataset.filename, card.dataset.sha);
  } else {
    SELECTED.delete(card.dataset.filename);
  }
  LAST_INDEX = index;
  renderSelection();
}
document.addEventListener("click", async (e) => {
  const t = e.target;
  if (!(t instanceof HTMLElement)) return;
  if (t.dataset.tab) {
    document.querySelectorAll(".tabs button").forEach((b) => b.classList.remove("active"));
    t.classList.add("active");
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    $("panel-" + t.dataset.tab).classList.add("active");
    if (t.dataset.tab === "conflicts") loadConflicts();
    return;
  }
  if (t.dataset.bulk) {
    if (t.dataset.moveBulk) await bulkMove(t.dataset.bulk);
    else await bulkLabel(t.dataset.bulk);
    return;
  }
  if (t.dataset.conflictId) {
    const label = t.textContent;
    if (!confirm(`确认用「${label}」解决冲突？`)) return;
    try {
      await api("/api/conflicts/resolve", {method: "POST", body: JSON.stringify({
        conflict_id: t.dataset.conflictId, resolution: t.dataset.resolution, revision: REVISION, confirm: true
      })});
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
  const card = t.closest(".card");
  if (card) {
    const filename = card.dataset.filename;
    if (t instanceof HTMLInputElement && t.classList.contains("select")) {
      toggleSelect(card, t.checked, e.shiftKey);
      return;
    }
    if (t.dataset.act) {
      try { await doLabel(filename, t.dataset.act); toast("已更新 " + filename); } catch (err) { alert(errText(err)); }
    } else if (t.dataset.move) {
      if (FROZEN) { toast("冻结目录禁止移动"); return; }
      try {
        await api("/api/action", {method: "POST", body: JSON.stringify({action: "move", filenames: [filename], to: t.dataset.move, revision: REVISION})});
        await loadItems();
        toast("已移动 " + filename);
      } catch (err) { alert(errText(err)); }
    } else {
      FOCUSED = filename;
      document.querySelectorAll(".card").forEach((c) => c.classList.remove("focused"));
      card.classList.add("focused");
    }
  }
});
document.addEventListener("change", async (e) => {
  const t = e.target;
  if (!(t instanceof HTMLElement)) return;
  if (t.classList && t.classList.contains("note")) {
    const card = t.closest(".card");
    if (!card) return;
    try { await doNote(card.dataset.filename, t.value); } catch (err) { alert(errText(err)); }
  }
});
document.addEventListener("keydown", async (e) => {
  if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.target instanceof HTMLTextAreaElement) return;
  const key = e.key.toLowerCase();
  if (!["g", "b", "u", "z"].includes(key)) return;
  if (key === "z") {
    await undoAction();
    return;
  }
  const map = {g: "good", b: "bad", u: "review"};
  if (SELECTED.size) { await bulkLabel(map[key]); return; }
  const target = ITEMS.find((x) => x.filename === FOCUSED) || ITEMS[0];
  if (!target) return;
  try { await doLabel(target.filename, map[key]); toast("已标注 " + target.filename); } catch (err) { alert(errText(err)); }
});
async function loadConflicts() {
  try {
    const show = $("show-ignored").checked ? "1" : "0";
    const data = await api(`/api/conflicts?show_ignored=${show}`);
    const box = $("conflicts-list");
    box.innerHTML = "";
    for (const c of data.conflicts) {
      const el = document.createElement("div");
      el.className = "list-item";
      const title = `${c.type} | ${c.filename} | ${c.id}${c.ignored ? " | 已忽略" : ""}`;
      const detail = c.detail || "";
      const actions = (c.options || []).map((option) => `<button data-conflict-id="${esc(c.id)}" data-resolution="${esc(option)}">${esc(option)}</button>`).join(" ");
      el.innerHTML = `<div><strong>${esc(title)}</strong></div><div class="muted">${esc(detail)}</div><div class="row" style="margin-top:6px">${actions}</div>`;
      box.appendChild(el);
    }
    if (!data.conflicts.length) box.textContent = "没有冲突";
  } catch (err) { alert(errText(err)); }
}
function renderJob(job) {
  if (!job) return;
  $("job-status").textContent = `任务 ${job.id.slice(0, 8)}：${job.status} ${job.done}/${job.total}${job.cancel_requested ? "（取消中）" : ""}`;
  const pct = job.total ? Math.round(job.done * 100 / job.total) : (job.status === "done" ? 100 : 0);
  $("job-progress").style.width = pct + "%";
  let detail = job.current ? `当前：${job.current}` : "";
  if (job.report_path) detail += ` | 报告：${job.report_path}`;
  if (job.error_message) detail += ` | ${job.error_code}: ${job.error_message}（退出码 ${job.exit_code}）`;
  if (job.counts && job.status === "done") detail += ` | keep ${job.counts.keep || 0} / review ${job.counts.review || 0} / reject ${job.counts.reject || 0}`;
  $("job-detail").textContent = detail;
  $("use-report").style.display = job.status === "done" && job.report_path ? "inline-block" : "none";
}
async function pollJob(jobId) {
  if (!jobId) return;
  try {
    const data = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
    const job = data.job;
    currentJobId = job.id;
    localStorage.setItem("sieveJob", job.id);
    renderJob(job);
    if (job.status === "queued" || job.status === "running") {
      clearTimeout(jobTimer);
      jobTimer = setTimeout(() => pollJob(job.id), 500);
    }
  } catch (err) {
    $("job-status").textContent = "任务查询失败：" + errText(err);
  }
}
async function submitScan(payload, retried) {
  try {
    const data = await api("/api/jobs/scan", {method: "POST", body: JSON.stringify(payload)});
    renderJob(data.job);
    pollJob(data.job.id);
  } catch (err) {
    if (err.code === "out_not_empty" && !retried) {
      if (confirm(err.message + "\n确认覆盖该目录下的 report 文件？")) {
        payload.overwrite_out = true;
        await submitScan(payload, true);
        return;
      }
      alert("已取消覆盖：输出目录已有旧报告。请换一个空目录，或再次扫描并确认覆盖。");
      return;
    }
    alert(errText(err));
  }
}
async function startScan() {
  const root = $("scan-root").value.trim();
  if (!root) { alert("请输入扫描目录"); return; }
  const payload = {root};
  if ($("scan-out").value.trim()) payload.out = $("scan-out").value.trim();
  if ($("scan-config").value.trim()) payload.config = $("scan-config").value.trim();
  await submitScan(payload, false);
}
async function cancelScan() {
  if (!currentJobId) return;
  try {
    const data = await api(`/api/jobs/${encodeURIComponent(currentJobId)}/cancel`, {method: "POST", body: JSON.stringify({})});
    renderJob(data.job);
    pollJob(currentJobId);
  } catch (err) { alert(errText(err)); }
}
function collectPayload() {
  return {report: $("report-path").value.trim(), strategy: $("strategy").value, count: Number($("count").value), seed: Number($("seed").value)};
}
function renderCollect(result) {
  const box = $("collect-result");
  box.innerHTML = "";
  const summary = document.createElement("div");
  summary.className = "muted";
  summary.textContent = `候选 ${result.total_candidates}，选中 ${(result.selected || []).length}，跳过重复 ${result.skipped_duplicate || 0}，警告：${(result.warnings || []).join("；") || "无"}`;
  box.appendChild(summary);
  for (const c of (result.selected || [])) {
    const el = document.createElement("div");
    el.className = "list-item";
    el.textContent = `${c.filename} | ${c.verdict} | ${c.reason || ""}`;
    box.appendChild(el);
  }
  if (result.batch) {
    $("undo-batch").value = result.batch;
    const b = document.createElement("div");
    b.className = "muted";
    b.textContent = "已复制批次 " + result.batch;
    box.appendChild(b);
  }
}
$("filter").innerHTML = `<option value="all">全部</option><option value="unlabeled">未标注</option><option value="pool">pool</option><option value="baseline">baseline-161</option><option value="has_note">有备注</option><option value="conflicts">有冲突</option><option value="flag:aesthetic_too_low">aesthetic_too_low</option><option value="flag:aesthetic_low">aesthetic_low</option><option value="flag:ocr_text_detected">ocr_text_detected</option><option value="flag:density_mismatch">density_mismatch</option>`;
$("reload").onclick = () => loadItems();
$("filter").onchange = () => { PAGE = 1; loadItems(); };
$("query").onkeydown = (e) => { if (e.key === "Enter") { PAGE = 1; loadItems(); } };
async function undoAction() {
  try {
    await api("/api/undo", {method: "POST", body: JSON.stringify({})});
    await loadItems();
    if ($("panel-conflicts").classList.contains("active")) await loadConflicts();
    toast("已撤销");
  } catch (err) { alert(errText(err)); }
}
$("undo").onclick = undoAction;
$("select-filtered").onclick = selectFiltered;
$("clear-selection").onclick = () => { SELECTED.clear(); renderSelection(); };
$("invert-page").onclick = () => {
  for (const item of ITEMS) {
    if (SELECTED.get(item.filename) === item.sha256) SELECTED.delete(item.filename);
    else SELECTED.set(item.filename, item.sha256);
  }
  renderSelection();
};
$("apply-note").onclick = bulkNote;
$("conflicts-btn").onclick = loadConflicts;
$("show-ignored").onchange = loadConflicts;
$("preview-btn").onclick = async () => {
  try {
    const data = await api("/api/collect/preview", {method: "POST", body: JSON.stringify(collectPayload())});
    renderCollect(data.result);
  } catch (err) { alert(errText(err)); }
};
$("commit-btn").onclick = async () => {
  if (!confirm("确认复制候选图片到 annotation/images 并追加空白标签？")) return;
  try {
    const p = collectPayload();
    p.yes = true;
    const data = await api("/api/collect/commit", {method: "POST", body: JSON.stringify(p)});
    renderCollect(data.result);
    toast("采集完成");
    await loadItems();
  } catch (err) { alert(errText(err)); }
};
$("collect-undo-btn").onclick = async () => {
  const batch = $("undo-batch").value.trim();
  if (!batch) return;
  if (!confirm("确认撤销批次 " + batch + "？文件会移动到 meta/collect-undo，不删除。")) return;
  try {
    const data = await api("/api/collect/undo", {method: "POST", body: JSON.stringify({batch, yes: true})});
    $("collect-result").textContent = JSON.stringify(data.result, null, 2);
    await loadItems();
    toast("已撤销批次");
  } catch (err) { alert(errText(err)); }
};
$("scan-start").onclick = startScan;
$("scan-cancel").onclick = cancelScan;
$("use-report").onclick = () => {
  const detail = $("job-detail").textContent;
  const match = detail.match(/报告：([^|]+)/);
  if (match) $("report-path").value = match[1].trim();
  $("preview-btn").click();
};
const PICKER_FIELDS = {
  "scan-root": {mode: "dir", title: "选择扫描目录"},
  "scan-out": {mode: "dir", allowNewSubdir: true, title: "选择输出目录"},
  "scan-config": {mode: "file", exts: ["toml"], title: "选择配置文件"},
  "report-path": {mode: "file", exts: ["json"], title: "选择报告文件"},
};
let picker = null;
function pickerParent(value) {
  const trimmed = String(value || "").replace(/\/+$/, "");
  const index = trimmed.lastIndexOf("/");
  if (index < 0) return "";
  if (index === 0) return "/";
  return trimmed.slice(0, index);
}
function pickerJoin(base, name) {
  return base.endsWith("/") ? base + name : base + "/" + name;
}
function pickerShowError(err) {
  $("picker-error").textContent = err ? errText(err) : "";
}
async function pickerLoad(path, options = {}) {
  if (!picker) return;
  const seq = ++picker.seq;
  const params = new URLSearchParams();
  if (path) params.set("path", path);
  params.set("mode", picker.config.mode);
  if (picker.config.exts) params.set("ext", picker.config.exts.join(","));
  params.set("hidden", $("picker-hidden").checked ? "1" : "0");
  let data;
  try {
    data = await api("/api/fs/list?" + params.toString());
  } catch (err) {
    if (seq === picker.seq) throw err;
    return;
  }
  if (!picker || seq !== picker.seq) return;
  picker.data = data;
  picker.selected = null;
  if (options.preselect) {
    const found = data.entries.find((entry) => entry.name === options.preselect);
    if (found) picker.selected = found;
  }
  pickerShowError(null);
  renderPicker();
  if (data.path) localStorage.setItem("sievePicker:" + picker.field, data.path);
}
async function pickerNavigate(path) {
  try { await pickerLoad(path); } catch (err) { pickerShowError(err); }
}
function renderPicker() {
  const data = picker.data;
  if (!data) return;
  $("picker-path").textContent = data.path;
  $("picker-truncated").style.display = data.truncated ? "block" : "none";
  $("picker-up").disabled = !data.parent;
  const roots = $("picker-roots");
  roots.innerHTML = data.roots.map((root) => `<option value="${esc(root)}">${esc(root)}</option>`).join("");
  roots.value = data.root;
  const crumbs = $("picker-crumbs");
  crumbs.innerHTML = "";
  const rootParts = data.root.split("/").filter(Boolean);
  const rootLabel = rootParts.length ? rootParts[rootParts.length - 1] : "/";
  const rootButton = document.createElement("button");
  rootButton.type = "button";
  rootButton.className = "crumb";
  rootButton.textContent = rootLabel;
  rootButton.onclick = () => pickerNavigate(data.root);
  crumbs.appendChild(rootButton);
  const relative = data.path === data.root ? "" : data.path.slice(data.root.length).replace(/^\/+/, "");
  let accumulated = data.root;
  for (const part of relative ? relative.split("/") : []) {
    accumulated = pickerJoin(accumulated, part);
    const target = accumulated;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "crumb";
    button.textContent = part;
    button.onclick = () => pickerNavigate(target);
    crumbs.appendChild(button);
  }
  const list = $("picker-list");
  list.innerHTML = "";
  if (!data.entries.length) {
    const empty = document.createElement("div");
    empty.className = "muted";
    empty.textContent = picker.config.mode === "dir" ? "这里没有子目录" : "这里没有可选项";
    list.appendChild(empty);
  }
  data.entries.forEach((entry) => {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "picker-entry" + (picker.selected && picker.selected.path === entry.path ? " selected" : "");
    row.setAttribute("role", "option");
    row.setAttribute("aria-selected", picker.selected && picker.selected.path === entry.path ? "true" : "false");
    row.textContent = (entry.type === "dir" ? "📁 " : "📄 ") + entry.name;
    row.title = entry.path;
    row.onclick = () => { picker.selected = entry; renderPicker(); };
    row.ondblclick = () => {
      if (entry.type === "dir") pickerNavigate(entry.path);
      else if (picker.config.mode === "file") pickerChooseFile();
    };
    list.appendChild(row);
  });
  const isDirMode = picker.config.mode === "dir";
  $("picker-choose-dir").style.display = isDirMode ? "inline-block" : "none";
  $("picker-choose-file").style.display = isDirMode ? "none" : "inline-block";
  $("picker-choose-file").disabled = !(picker.selected && picker.selected.type === "file");
  $("picker-new-row").style.display = picker.config.allowNewSubdir ? "flex" : "none";
  $("picker-hint").textContent = picker.config.allowNewSubdir
    ? "可选已有目录或填新子目录名；非空目录提交时会要求确认"
    : (isDirMode ? "只能选择允许根目录内的目录" : "只能选择允许根目录内的文件");
}
function closePicker() {
  const dialog = $("picker-dialog");
  if (dialog.open) dialog.close();
}
function pickerChooseFile() {
  if (!picker || !picker.selected || picker.selected.type !== "file") return;
  $(picker.field).value = picker.selected.path;
  closePicker();
}
async function openPicker(field) {
  const config = PICKER_FIELDS[field];
  if (!config) return;
  picker = {field, config, seq: 0, data: null, selected: null, returnFocus: document.activeElement};
  $("picker-title").textContent = config.title;
  $("picker-hidden").checked = false;
  $("picker-new-name").value = "";
  $("picker-jump").value = "";
  $("picker-list").innerHTML = "";
  $("picker-path").textContent = "";
  pickerShowError(null);
  $("picker-dialog").showModal();
  const remembered = localStorage.getItem("sievePicker:" + field) || "";
  let candidate = ($(field).value.trim() || remembered).trim();
  let preselect = "";
  if (candidate && config.mode === "file") {
    preselect = candidate.split("/").filter(Boolean).pop() || "";
  }
  let steps = 0;
  while (candidate && steps < 40) {
    try {
      await pickerLoad(candidate, {preselect});
      return;
    } catch (err) {
      if (err.code === "not_a_directory") {
        preselect = candidate.split("/").filter(Boolean).pop() || "";
        candidate = pickerParent(candidate);
      } else if (err.code === "dir_not_found" || err.code === "path_not_allowed") {
        candidate = pickerParent(candidate);
      } else {
        pickerShowError(err);
        try { await pickerLoad("", {}); } catch (fallbackErr) { pickerShowError(fallbackErr); }
        return;
      }
      steps++;
    }
  }
  try { await pickerLoad("", {}); } catch (err) { pickerShowError(err); }
  if (steps > 0) toast("原路径不可用，已回到允许根目录");
}
document.querySelectorAll("[data-picker]").forEach((button) => {
  button.addEventListener("click", () => openPicker(button.dataset.picker));
});
document.querySelectorAll("[data-picker-clear]").forEach((button) => {
  button.addEventListener("click", () => {
    const field = button.dataset.pickerClear;
    $(field).value = "";
    $(field).focus();
  });
});
$("picker-roots").onchange = () => { if ($("picker-roots").value) pickerNavigate($("picker-roots").value); };
$("picker-up").onclick = () => { if (picker && picker.data && picker.data.parent) pickerNavigate(picker.data.parent); };
$("picker-refresh").onclick = () => { if (picker && picker.data) pickerNavigate(picker.data.path); };
$("picker-hidden").onchange = () => { if (picker && picker.data) pickerNavigate(picker.data.path); };
$("picker-go").onclick = () => {
  const value = $("picker-jump").value.trim();
  if (value) pickerNavigate(value);
};
$("picker-jump").onkeydown = (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    const value = $("picker-jump").value.trim();
    if (value) pickerNavigate(value);
  }
};
$("picker-choose-dir").onclick = () => {
  if (!picker || !picker.data) return;
  let value = picker.data.path;
  if (picker.config.allowNewSubdir) {
    const newName = $("picker-new-name").value.trim();
    if (newName) {
      if (newName.includes("/") || newName.includes("\\") || newName === "." || newName === "..") {
        pickerShowError(new Error("新建子目录名只能是单个路径段"));
        return;
      }
      value = pickerJoin(value, newName);
    }
  }
  $(picker.field).value = value;
  closePicker();
};
$("picker-choose-file").onclick = pickerChooseFile;
$("picker-cancel").onclick = closePicker;
$("picker-dialog").addEventListener("cancel", (event) => { event.preventDefault(); closePicker(); });
$("picker-dialog").addEventListener("close", () => {
  const target = picker && picker.returnFocus;
  if (target && typeof target.focus === "function") target.focus();
});
loadItems().catch((err) => { document.body.insertAdjacentHTML("afterbegin", `<pre class="error">${esc(errText(err))}</pre>`); });
if (currentJobId) pollJob(currentJobId);
