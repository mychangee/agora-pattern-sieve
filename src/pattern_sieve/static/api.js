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

export async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (options.method && options.method.toUpperCase() !== "GET") {
    headers["Content-Type"] = headers["Content-Type"] || "application/json";
    headers["X-CSRF-Token"] = csrfToken();
  }
  const response = await fetch(path, Object.assign({}, options, { headers }));
  let data = {};
  try { data = await response.json(); } catch (err) { data = {}; }
  if (response.status === 401) {
    window.dispatchEvent(new CustomEvent("sieve:unauthorized"));
  }
  if (!response.ok || data.ok === false) {
    throw new ApiError(data.message || `${response.status} ${response.statusText}`, {
      status: response.status,
      code: data.code || "",
      details: data.details || {},
      fieldErrors: data.field_errors || {},
      exitCode: data.exit_code ?? 2,
    });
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
