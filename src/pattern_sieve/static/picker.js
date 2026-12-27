import { api, formatError } from "./api.js";
import { el, esc, textValue } from "./dom.js";

let state = null;

function parentOf(path) {
  const trimmed = String(path || "").replace(/\/+$/, "");
  if (!trimmed || trimmed === "/") return "";
  const idx = trimmed.lastIndexOf("/");
  return idx <= 0 ? (idx === 0 ? "/" : "") : trimmed.slice(0, idx);
}

function joinPath(base, name) {
  return base.endsWith("/") ? `${base}${name}` : `${base}/${name}`;
}

async function load(path, opts = {}) {
  if (!state) return;
  const seq = ++state.seq;
  const params = new URLSearchParams();
  if (path) params.set("path", path);
  params.set("mode", state.config.mode || "dir");
  if (state.config.exts?.length) params.set("ext", state.config.exts.join(","));
  params.set("hidden", document.getElementById("picker-hidden").checked ? "1" : "0");
  try {
    const data = await api(`/api/fs/list?${params}`);
    if (!state || seq !== state.seq) return;
    state.data = data;
    state.selected = null;
    if (opts.preselect) state.selected = data.entries.find((entry) => entry.name === opts.preselect) || null;
    document.getElementById("picker-error").textContent = "";
    if (data.path) localStorage.setItem(`sievePicker:${state.field}`, data.path);
    render();
  } catch (error) {
    if (seq === state.seq) document.getElementById("picker-error").textContent = formatError(error);
    throw error;
  }
}

function chosenDir() {
  if (!state?.data) return "";
  if (state.config.allowNewSubdir) {
    const name = textValue("picker-new-name");
    if (name) {
      if (name.includes("/") || name.includes("\\") || name === "." || name === "..") {
        return { error: "新建子目录名只能是单个路径段" };
      }
      return { path: joinPath(state.data.path, name) };
    }
  }
  if (state.selected && state.selected.type === "dir") return { path: state.selected.path };
  return { path: state.data.path };
}

function render() {
  const data = state.data;
  if (!data) return;
  document.getElementById("picker-path").textContent = data.path;
  document.getElementById("picker-truncated").hidden = !data.truncated;
  const roots = document.getElementById("picker-roots");
  roots.innerHTML = data.roots.map((root) => `<option value="${esc(root)}">${esc(root)}</option>`).join("");
  roots.value = data.root;
  const crumbs = document.getElementById("picker-crumbs");
  crumbs.innerHTML = "";
  const rootParts = String(data.root || "").split("/").filter(Boolean);
  const rootButton = el("button", { type: "button", class: "crumb", text: rootParts.length ? rootParts[rootParts.length - 1] : "/" });
  rootButton.onclick = () => { load(data.root).catch(() => {}); };
  crumbs.append(rootButton);
  const relative = data.path === data.root ? "" : String(data.path || "").slice(String(data.root || "").length).replace(/^\/+/, "");
  let accumulated = data.root;
  for (const part of relative ? relative.split("/") : []) {
    accumulated = joinPath(accumulated, part);
    const target = accumulated;
    const button = el("button", { type: "button", class: "crumb", text: part });
    button.onclick = () => { load(target).catch(() => {}); };
    crumbs.append(button);
  }
  document.getElementById("picker-up").disabled = !data.parent;
  const list = document.getElementById("picker-list");
  list.innerHTML = "";
  const filterInput = document.getElementById("picker-filter");
  const keyword = (filterInput ? filterInput.value : "").trim().toLowerCase();
  const visible = data.entries
    .filter((entry) => !keyword || String(entry.name || "").toLowerCase().includes(keyword))
    .slice()
    .sort((left, right) => {
      if (left.type !== right.type) return left.type === "dir" ? -1 : 1;
      return String(left.name || "").localeCompare(String(right.name || ""), "zh-CN");
    });
  if (!visible.length) list.append(el("div", { class: "muted", text: keyword ? "没有匹配的名称" : "没有可选项" }));
  for (const entry of visible) {
    const row = el("button", { type: "button", class: `picker-entry${state.selected?.path === entry.path ? " selected" : ""}`, text: `${entry.type === "dir" ? "📁 " : "📄 "}${entry.name}` });
    row.onclick = () => { state.selected = entry; render(); };
    row.ondblclick = () => {
      if (entry.type === "dir") load(entry.path).catch(() => {});
      else if (state.config.mode === "file") chooseFile();
    };
    list.append(row);
  }
  const isDir = state.config.mode !== "file";
  document.getElementById("picker-choose-dir").hidden = !isDir;
  document.getElementById("picker-choose-file").hidden = isDir;
  document.getElementById("picker-choose-file").disabled = !(state.selected && state.selected.type === "file");
  document.getElementById("picker-new-row").hidden = !state.config.allowNewSubdir;
  const chosen = chosenDir();
  const chooseDirButton = document.getElementById("picker-choose-dir");
  if (chosen.error) {
    chooseDirButton.textContent = "选择当前目录";
  } else if (isDir && chosen.path && chosen.path !== data.path) {
    chooseDirButton.textContent = state.config.allowNewSubdir && !(state.selected && state.selected.type === "dir") ? "新建并选择" : "选择此目录";
  } else {
    chooseDirButton.textContent = "选择当前目录";
  }
  if (chosen.error) {
    document.getElementById("picker-hint").textContent = chosen.error;
  } else if (isDir && chosen.path) {
    document.getElementById("picker-hint").textContent = `将选择：${chosen.path}`;
  } else {
    document.getElementById("picker-hint").textContent = state.config.allowNewSubdir
      ? "可选已有目录或填新子目录名；非空目录提交时会要求确认"
      : (isDir ? "只能选择允许根目录内的目录" : "只能选择允许根目录内的文件");
  }
  chooseDirButton.disabled = !!chosen.error;
}

function chooseFile() {
  if (!state?.selected || state.selected.type !== "file") return;
  state.onPick(state.selected.path);
  close();
}

function close() {
  const dialog = document.getElementById("picker-dialog");
  if (dialog.open) dialog.close();
  const field = state?.field;
  state = null;
  if (field) document.getElementById(field)?.focus();
}

export async function openPicker(field, config = {}, onPick = null) {
  state = { field, config, seq: 0, data: null, selected: null, onPick: onPick || ((value) => { const input = document.getElementById(field); if (input) input.value = value; }) };
  document.getElementById("picker-error").textContent = "";
  document.getElementById("picker-hidden").checked = false;
  document.getElementById("picker-jump").value = "";
  document.getElementById("picker-new-name").value = "";
  document.getElementById("picker-filter").value = "";
  document.getElementById("picker-list").innerHTML = "";
  document.getElementById("picker-title").textContent = config.title || (config.mode === "file" ? "选择文件" : "选择目录");
  document.getElementById("picker-choose-dir").textContent = config.allowNewSubdir ? "选择当前目录 / 新建" : "选择当前目录";
  document.getElementById("picker-dialog").showModal();
  const input = document.getElementById(field);
  let candidate = (input?.value || localStorage.getItem(`sievePicker:${field}`) || "").trim();
  let preselect = "";
  if (candidate && config.mode === "file") preselect = candidate.split("/").filter(Boolean).pop() || "";
  let steps = 0;
  while (candidate) {
    try {
      await load(candidate, { preselect });
      return;
    } catch (error) {
      if (error.code === "not_a_directory") { preselect = candidate.split("/").filter(Boolean).pop() || ""; candidate = parentOf(candidate); }
      else if (error.code === "dir_not_found" || error.code === "path_not_allowed") candidate = parentOf(candidate);
      else break;
      steps++;
      if (steps > 20) { candidate = ""; break; }
    }
  }
  try { await load(""); } catch (error) { document.getElementById("picker-error").textContent = formatError(error); }
}

export function initPicker() {
  document.getElementById("picker-up").onclick = () => { if (state?.data?.parent) load(state.data.parent).catch(() => {}); };
  document.getElementById("picker-refresh").onclick = () => { if (state?.data) load(state.data.path).catch(() => {}); };
  document.getElementById("picker-hidden").onchange = () => { if (state?.data) load(state.data.path).catch(() => {}); };
  document.getElementById("picker-go").onclick = () => { const value = textValue("picker-jump"); if (value) load(value).catch(() => {}); };
  document.getElementById("picker-filter").oninput = () => { if (state) render(); };
  document.getElementById("picker-new-name").oninput = () => { if (state) render(); };
  document.getElementById("picker-jump").onkeydown = (event) => { if (event.key === "Enter") { event.preventDefault(); const value = textValue("picker-jump"); if (value) load(value).catch(() => {}); } };
  document.getElementById("picker-roots").onchange = (event) => { if (state && event.target.value) load(event.target.value).catch(() => {}); };
  document.getElementById("picker-choose-dir").onclick = () => {
    if (!state?.data) return;
    const chosen = chosenDir();
    if (chosen.error) {
      document.getElementById("picker-error").textContent = chosen.error;
      return;
    }
    state.onPick(chosen.path);
    close();
  };
  document.getElementById("picker-choose-file").onclick = chooseFile;
  document.getElementById("picker-cancel").onclick = close;
  document.getElementById("picker-dialog").addEventListener("cancel", (event) => { event.preventDefault(); close(); });
}
