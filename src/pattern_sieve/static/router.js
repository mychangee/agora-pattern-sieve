const routes = new Map();
let cleanup = null;
let dirty = false;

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
  } catch (error) {
    container.append(Object.assign(document.createElement("pre"), { className: "error", textContent: error.message || String(error) }));
  }
}

export function initRouter(container) {
  window.addEventListener("hashchange", () => handleRoute(container));
  window.addEventListener("beforeunload", (event) => {
    if (!dirty) return;
    event.preventDefault();
    event.returnValue = "";
  });
}
