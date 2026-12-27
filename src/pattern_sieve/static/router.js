const routes = new Map();
let cleanup = null;
let dirty = false;
let currentRouteName = null;

function saveFormState(name) {
  if (!name) return;
  const state = {};
  document.querySelectorAll("#page input[id], #page select[id], #page textarea[id]").forEach((node) => {
    if (node.type === "file" || node.closest("[data-no-form-state]")) return;
    state[node.id] = node.type === "checkbox" ? node.checked : node.value;
  });
  try { sessionStorage.setItem(`t13:form:v2:${name}`, JSON.stringify(state)); } catch (err) { /* ignore */ }
}

function restoreFormState(name) {
  let state = null;
  try { state = JSON.parse(sessionStorage.getItem(`t13:form:v2:${name}`) || "null"); } catch (err) { state = null; }
  if (!state) return;
  for (const [id, value] of Object.entries(state)) {
    const node = document.getElementById(id);
    if (!node || node.closest("[data-no-form-state]")) continue;
    if (node.type === "checkbox") node.checked = !!value;
    else node.value = value;
  }
}

export function setDirty(value) { dirty = !!value; }

export function registerRoute(name, page) { routes.set(name, page); }

export function parseHash() {
  const raw = location.hash.replace(/^#\/?/, "");
  const [pathPart, queryPart = ""] = raw.split("?");
  const name = pathPart || "scan";
  const params = Object.fromEntries(new URLSearchParams(queryPart).entries());
  return { name, params };
}

export function navigate(name, params = {}) {
  const query = new URLSearchParams(params).toString();
  location.hash = `#/${name}${query ? `?${query}` : ""}`;
}

export async function handleRoute(container) {
  const { name, params } = parseHash();
  const page = routes.get(name) || routes.get("scan");
  const routeName = routes.has(name) ? name : "scan";
  if (currentRouteName && currentRouteName !== routeName && dirty) {
    if (!window.confirm("当前页面有未提交修改，确定切换页面？")) {
      location.hash = `#/${currentRouteName}`;
      return;
    }
  }
  if (currentRouteName) saveFormState(currentRouteName);
  document.querySelectorAll("#nav a").forEach((link) => link.classList.toggle("active", link.dataset.route === routeName));
  document.getElementById("page-title").textContent = page.title || routeName;
  if (typeof cleanup === "function") {
    try { cleanup(); } catch (err) { /* ignore */ }
  }
  cleanup = null;
  dirty = false;
  container.replaceChildren();
  try {
    cleanup = await page.render(container, params) || null;
    restoreFormState(routeName);
  } catch (error) {
    container.append(Object.assign(document.createElement("pre"), { className: "error", textContent: error.message || String(error) }));
  }
  currentRouteName = routeName;
}

export function initRouter(container) {
  window.addEventListener("hashchange", () => handleRoute(container));
  window.addEventListener("beforeunload", (event) => {
    if (!dirty) return;
    event.preventDefault();
    event.returnValue = "";
  });
}
