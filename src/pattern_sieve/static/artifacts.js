import { el } from "./dom.js";

export function artifactUrl(artifact) {
  const name = artifact.name || "";
  return `/api/artifacts/${encodeURIComponent(artifact.id)}/${encodeURIComponent(name)}`;
}

export function artifactLinks(artifacts, emptyText = "暂无产物") {
  const list = Array.isArray(artifacts) ? artifacts : [];
  if (!list.length) return el("span", { class: "muted", text: emptyText });
  const wrap = el("div", { class: "row" });
  for (const artifact of list) {
    const href = artifactUrl(artifact);
    const link = el("a", { href, target: "_blank", rel: "noopener", "data-testid": "artifact-link" }, [`${artifact.name || artifact.id}${artifact.partial ? "（部分）" : ""}`]);
    wrap.append(el("span", { class: "badge" }, [link]));
  }
  return wrap;
}
