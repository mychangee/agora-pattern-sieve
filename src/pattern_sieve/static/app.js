import { api } from "./api.js";
import { initPicker } from "./picker.js";
import { handleRoute, initRouter, registerRoute, setDirty } from "./router.js";
import scanPage from "./pages/scan.js";
import reviewPage from "./pages/review.js";
import sortPage from "./pages/sort.js";
import collectPage from "./pages/collect.js";
import applyPage from "./pages/apply.js";
import modelsPage from "./pages/models.js";
import promptPage from "./pages/prompt.js";
import configPage from "./pages/config.js";
import { jobTracker } from "./jobs.js";

registerRoute("scan", scanPage);
registerRoute("review", reviewPage);
registerRoute("sort", sortPage);
registerRoute("collect", collectPage);
registerRoute("apply", applyPage);
registerRoute("models", modelsPage);
registerRoute("prompt", promptPage);
registerRoute("config", configPage);

const pageContainer = document.getElementById("page");
window.addEventListener("sieve:unauthorized", () => {
  document.getElementById("session-banner").hidden = false;
  jobTracker.stopAll();
});
window.addEventListener("sieve:conflict", (event) => {
  const banner = document.getElementById("conflict-banner");
  banner.hidden = false;
  document.getElementById("conflict-text").textContent = (event.detail && event.detail.message) || "数据已变化，请重新载入。";
});
document.getElementById("conflict-reload").addEventListener("click", () => location.reload());
document.addEventListener("input", (event) => {
  if (event.target && event.target.closest && event.target.closest("#page") && !event.target.closest("[data-no-form-state]")) setDirty(true);
});
document.addEventListener("change", (event) => {
  if (event.target && event.target.closest && event.target.closest("#page") && !event.target.closest("[data-no-form-state]")) setDirty(true);
});
initPicker();
initRouter(pageContainer);
if (!location.hash) location.hash = "#/scan";
handleRoute(pageContainer);
api("/api/about").then((data) => {
  document.getElementById("global-status").textContent = `v${data.version || ""}`;
}).catch(() => {});
