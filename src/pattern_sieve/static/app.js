import { api } from "./api.js";
import { initPicker } from "./picker.js";
import { handleRoute, initRouter, registerRoute } from "./router.js";
import scanPage from "./pages/scan.js";
import reviewPage from "./pages/review.js";
import collectPage from "./pages/collect.js";
import applyPage from "./pages/apply.js";
import modelsPage from "./pages/models.js";
import promptPage from "./pages/prompt.js";
import configPage from "./pages/config.js";
import { jobTracker } from "./jobs.js";

registerRoute("scan", scanPage);
registerRoute("review", reviewPage);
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
initPicker();
initRouter(pageContainer);
if (!location.hash) location.hash = "#/scan";
handleRoute(pageContainer);
api("/api/about").then((data) => {
  document.getElementById("global-status").textContent = `v${data.version || ""}`;
}).catch(() => {});
