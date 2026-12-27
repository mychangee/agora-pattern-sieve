export function esc(value) {
  return String(value == null ? "" : value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("data-")) node.setAttribute(key, value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value != null) node.setAttribute(key, String(value));
  }
  for (const child of Array.isArray(children) ? children : [children]) {
    if (child == null) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function inputField(label, name, attrs = {}) {
  const input = el("input", Object.assign({ name, id: attrs.id || name }, attrs));
  const wrapper = el("label", { class: "field" }, [el("span", { text: label }), input]);
  wrapper.dataset.cliOption = attrs["data-cli-option"] || "";
  return wrapper;
}

export function checkboxField(label, name, attrs = {}) {
  const input = el("input", Object.assign({ type: "checkbox", name, id: attrs.id || name }, attrs));
  const wrapper = el("label", { class: "check" }, [input, el("span", { text: label })]);
  if (attrs["data-cli-option"]) wrapper.dataset.cliOption = attrs["data-cli-option"];
  return wrapper;
}

export function selectField(label, name, options, attrs = {}) {
  const select = el("select", Object.assign({ name, id: attrs.id || name }, attrs));
  for (const [value, text] of options) select.append(el("option", { value, text }));
  return el("label", { class: "field", "data-cli-option": attrs["data-cli-option"] || "" }, [el("span", { text: label }), select]);
}

export function table(headers, rows) {
  const head = el("tr", {}, headers.map((header) => el("th", { text: header })));
  const body = rows.map((row) => el("tr", {}, row.map((cell) => el("td", {}, cell instanceof Node ? cell : document.createTextNode(cell == null ? "" : String(cell))))));
  return el("table", {}, [el("thead", {}, head), el("tbody", {}, body)]);
}

export function boolValue(id) {
  const node = document.getElementById(id);
  return !!(node && node.checked);
}

export function textValue(id) {
  const node = document.getElementById(id);
  return node ? node.value.trim() : "";
}

export function numberValue(id) {
  const raw = textValue(id);
  if (raw === "") return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

export function formDataObject(form) {
  const data = {};
  for (const element of form.elements) {
    if (!element.name) continue;
    if (element.type === "checkbox") data[element.name] = element.checked;
    else if (element.value !== "") data[element.name] = element.value;
  }
  return data;
}
