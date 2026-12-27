export class ApiError extends Error {
  constructor(message, { status = 0, code = "", details = {}, fieldErrors = {}, exitCode = 2 } = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
    this.fieldErrors = fieldErrors;
    this.exitCode = exitCode;
  }
}

export function csrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") || "" : "";
}

function clearFieldErrors() {
  document.querySelectorAll(".field-error").forEach((node) => node.remove());
  document.querySelectorAll('[aria-invalid="true"]').forEach((node) => node.removeAttribute("aria-invalid"));
}

function markFieldErrors(fieldErrors) {
  clearFieldErrors();
  if (!fieldErrors || !Object.keys(fieldErrors).length) return;
  for (const [field, messages] of Object.entries(fieldErrors)) {
    const candidates = Array.from(document.querySelectorAll(`[name="${CSS.escape(field)}"], [id="${CSS.escape(field)}"]`));
    if (!candidates.length) {
      for (const node of document.querySelectorAll("#page input[id], #page select[id], #page textarea[id]")) {
        if (node.id === field || node.id.endsWith(`-${field}`) || node.id.replaceAll("-", "_").endsWith(`_${field}`)) candidates.push(node);
      }
    }
    for (const node of candidates) {
      node.setAttribute("aria-invalid", "true");
      const wrapper = node.closest(".field") || node.parentElement;
      if (wrapper) {
        const existing = wrapper.querySelector(".field-error");
        if (existing) existing.remove();
        const error = document.createElement("div");
        error.className = "field-error";
        error.textContent = (messages || []).join("; ");
        wrapper.append(error);
      }
    }
  }
}

export async function api(path, options = {}) {
  const { silentConflict = false, ...fetchOptions } = options;
  const headers = Object.assign({}, fetchOptions.headers || {});
  if (fetchOptions.method && fetchOptions.method.toUpperCase() !== "GET") {
    headers["Content-Type"] = headers["Content-Type"] || "application/json";
    headers["X-CSRF-Token"] = csrfToken();
  }
  const response = await fetch(path, Object.assign({}, fetchOptions, { headers }));
  let data = {};
  try { data = await response.json(); } catch (err) { data = {}; }
  if (!response.ok || data.ok === false) {
    const error = new ApiError(data.message || `${response.status} ${response.statusText}`, {
      status: response.status,
      code: data.code || "",
      details: data.details || {},
      fieldErrors: data.field_errors || {},
      exitCode: data.exit_code ?? 2,
    });
    if (error.fieldErrors && Object.keys(error.fieldErrors).length) markFieldErrors(error.fieldErrors);
    if (response.status === 409 && !silentConflict) window.dispatchEvent(new CustomEvent("sieve:conflict", { detail: { message: error.message, code: error.code } }));
    if (response.status === 401) window.dispatchEvent(new CustomEvent("sieve:unauthorized"));
    throw error;
  }
  return data;
}

export function formatError(error) {
  let text = error.message || String(error);
  if (error.fieldErrors && Object.keys(error.fieldErrors).length) {
    text += "\n" + Object.entries(error.fieldErrors).map(([field, messages]) => `${field}: ${messages.join("; ")}`).join("\n");
  } else if (error.details && Array.isArray(error.details.items)) {
    text += "\n" + error.details.items.map((item) => typeof item === "string" ? item : `${item.filename || item.source || ""}: ${item.reason || item.detail || JSON.stringify(item)}`).join("\n");
  }
  return text;
}
