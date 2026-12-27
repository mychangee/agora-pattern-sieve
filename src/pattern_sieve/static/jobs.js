import { api, formatError } from "./api.js";
import { el } from "./dom.js";
import { artifactLinks } from "./artifacts.js";

export function formatProgress(job) {
  const unit = job.progress_unit || "images";
  if (unit === "bytes") {
    const fmt = (n) => `${(Number(n || 0) / 1_000_000).toFixed(1)}MB`;
    return `${fmt(job.done)} / ${fmt(job.total)}`;
  }
  return `${job.done || 0}/${job.total || 0}`;
}

class JobTracker {
  constructor() {
    this.timers = new Map();
    this.listeners = new Map();
  }

  track(jobId, listener) {
    if (!jobId) return () => {};
    if (!this.listeners.has(jobId)) this.listeners.set(jobId, new Set());
    this.listeners.get(jobId).add(listener);
    if (!this.timers.has(jobId)) this.poll(jobId);
    return () => this.listeners.get(jobId)?.delete(listener);
  }

  async poll(jobId) {
    try {
      const data = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
      for (const listener of this.listeners.get(jobId) || []) listener(data.job);
      if (["queued", "running"].includes(data.job.status)) {
        this.timers.set(jobId, setTimeout(() => this.poll(jobId), 500));
      } else {
        this.timers.delete(jobId);
      }
    } catch (error) {
      if (error.status === 404) {
        for (const listener of this.listeners.get(jobId) || []) listener(null, error);
        this.timers.delete(jobId);
      } else if (error.status !== 401) {
        for (const listener of this.listeners.get(jobId) || []) listener(null, error);
        this.timers.delete(jobId);
      }
    }
  }

  stopAll() {
    for (const timer of this.timers.values()) clearTimeout(timer);
    this.timers.clear();
  }
}

export const jobTracker = new JobTracker();

export function renderJobBox(container, job, error = null) {
  container.replaceChildren();
  if (error) {
    container.append(el("div", { class: "error", text: formatError(error) }));
    return;
  }
  if (!job) {
    container.append(el("div", { class: "muted", text: "没有任务" }));
    return;
  }
  container.dataset.jobId = job.id;
  const head = el("div", { class: "row" }, [
    el("strong", { text: `${job.kind || "scan"} · ${job.status}` }),
    el("span", { class: "badge", text: formatProgress(job) }),
    job.current ? el("span", { class: "muted", text: job.current }) : null,
  ]);
  const bar = el("div", { class: "progress" }, [el("div")]);
  const fill = bar.firstChild;
  const total = Number(job.total || 0);
  const pct = total ? Math.round(Number(job.done || 0) * 100 / total) : (job.status === "done" ? 100 : 0);
  fill.style.width = `${pct}%`;
  container.append(head, bar);
  if (job.error_message) container.append(el("div", { class: "error", text: `${job.error_code || "error"}: ${job.error_message}（退出码 ${job.exit_code ?? ""}）` }));
  if (job.report_path) container.append(el("div", { class: "muted", text: `报告：${job.report_path}` }));
  if (job.summary) container.append(el("pre", { text: JSON.stringify({ summary: job.summary, baseline: job.report?.baseline }, null, 2) }));
  if (job.artifacts) container.append(artifactLinks(job.artifacts));
}
