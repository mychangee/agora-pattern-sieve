import { api, formatError } from "../api.js";
import { el, textValue, boolValue, numberValue, table } from "../dom.js";
import { openPicker } from "../picker.js";
import { artifactLinks } from "../artifacts.js";
import { jobTracker, renderJobBox } from "../jobs.js";

function lines(id) {
  return textValue(id).split(/\n+/).map((line) => line.trim()).filter(Boolean);
}

export default {
  title: "提示词分析",
  render(root) {
    root.innerHTML = `
      <section class="card">
        <h2>提示词分析</h2>
        <div class="row">
          <button type="button" data-subtab="report">prompt-report</button>
          <button type="button" data-subtab="variants">prompt-variants</button>
          <button type="button" data-subtab="compare">compare</button>
        </div>
      </section>
      <section class="card subtab" id="prompt-report-panel" data-cli-command="prompt-report">
        <h3>prompt-report</h3>
        <label class="field" data-cli-option="reports"><span>report.json 列表（每行一个）</span><textarea id="pr-reports" placeholder="/path/report.json"></textarea></label>
        <div class="grid2">
          <label class="field" data-cli-option="--labels"><span>labels.tsv</span><div class="row"><input id="pr-labels" class="grow" value="annotation/labels.tsv"><button type="button" data-pick="pr-labels" data-mode="file" data-ext="tsv">浏览</button></div></label>
          <label class="field" data-cli-option="-o"><span>输出目录</span><div class="row"><input id="pr-out" class="grow" value="sieve-prompt-out"><button type="button" data-pick="pr-out" data-mode="dir" data-new="1">浏览</button></div></label>
          <label class="field" data-cli-option="--min-support"><span>min-support</span><input id="pr-min-support" type="number" value="5" min="1"></label>
          <label class="field" data-cli-option="--splits"><span>splits（逗号分隔）</span><input id="pr-splits" placeholder="baseline-161"></label>
        </div>
        <div class="row"><button type="button" class="primary" id="pr-run">运行分析（job）</button></div>
        <div id="pr-error" class="error"></div>
        <div id="pr-job" class="card"></div>
      </section>
      <section class="card subtab" id="prompt-variants-panel" data-cli-command="prompt-variants" hidden>
        <h3>prompt-variants</h3>
        <div class="grid2">
          <label class="field" data-cli-option="--prompt-report"><span>prompt-report.json</span><div class="row"><input id="pv-report" class="grow"><button type="button" data-pick="pv-report" data-mode="file" data-ext="json">浏览</button></div></label>
          <label class="field" data-cli-option="-o"><span>输出目录</span><div class="row"><input id="pv-out" class="grow" value="sieve-variants-out"><button type="button" data-pick="pv-out" data-mode="dir" data-new="1">浏览</button></div></label>
          <label class="field" data-cli-option="--max-base"><span>max-base</span><input id="pv-max-base" type="number" value="3" min="1"></label>
          <label class="field" data-cli-option="--base-file"><span>base-file（可选）</span><div class="row"><input id="pv-base-file" class="grow"><button type="button" data-pick="pv-base-file" data-mode="file" data-ext="txt">浏览</button></div></label>
        </div>
        <label class="field" data-cli-option="--base-prompt"><span>base-prompt（单条，与 base-file 互斥）</span><textarea id="pv-base-prompt"></textarea></label>
        <div class="row">
          <label class="check" data-cli-option="--overwrite"><input id="pv-overwrite" type="checkbox"> --overwrite 允许覆盖</label>
          <button type="button" class="primary" id="pv-run">生成变体</button>
        </div>
        <div id="pv-error" class="error"></div>
        <div id="pv-result"></div>
      </section>
      <section class="card subtab" id="prompt-compare-panel" data-cli-command="compare" hidden>
        <h3>compare</h3>
        <div class="grid2">
          <label class="field" data-cli-option="before"><span>before report</span><div class="row"><input id="cmp-before" class="grow"><button type="button" data-pick="cmp-before" data-mode="file" data-ext="json">浏览</button></div></label>
          <label class="field" data-cli-option="after"><span>after report</span><div class="row"><input id="cmp-after" class="grow"><button type="button" data-pick="cmp-after" data-mode="file" data-ext="json">浏览</button></div></label>
          <label class="field" data-cli-option="--before-labels"><span>before labels（可选）</span><div class="row"><input id="cmp-before-labels" class="grow"><button type="button" data-pick="cmp-before-labels" data-mode="file" data-ext="tsv">浏览</button></div></label>
          <label class="field" data-cli-option="--after-labels"><span>after labels（可选）</span><div class="row"><input id="cmp-after-labels" class="grow"><button type="button" data-pick="cmp-after-labels" data-mode="file" data-ext="tsv">浏览</button></div></label>
          <label class="field" data-cli-option="--before-variants"><span>before variant-map（可选）</span><div class="row"><input id="cmp-before-variants" class="grow"><button type="button" data-pick="cmp-before-variants" data-mode="file" data-ext="jsonl">浏览</button></div></label>
          <label class="field" data-cli-option="--after-variants"><span>after variant-map（可选）</span><div class="row"><input id="cmp-after-variants" class="grow"><button type="button" data-pick="cmp-after-variants" data-mode="file" data-ext="jsonl">浏览</button></div></label>
          <label class="field" data-cli-option="-o"><span>输出目录</span><div class="row"><input id="cmp-out" class="grow" value="sieve-compare-out"><button type="button" data-pick="cmp-out" data-mode="dir" data-new="1">浏览</button></div></label>
        </div>
        <div class="row"><button type="button" class="primary" id="cmp-run">运行对比</button></div>
        <div id="cmp-error" class="error"></div>
        <div id="cmp-result"></div>
      </section>`;
    root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null, allowNewSubdir: button.dataset.new === "1" })));
    root.querySelectorAll("[data-subtab]").forEach((button) => button.addEventListener("click", () => {
      for (const panel of root.querySelectorAll(".subtab")) panel.hidden = panel.id !== `prompt-${button.dataset.subtab}-panel`;
    }));
    let currentJobId = localStorage.getItem("sieveJob:prompt") || "";
    const jobBox = root.querySelector("#pr-job");
    let unsubscribe = null;
    if (currentJobId) {
      unsubscribe = jobTracker.track(currentJobId, (job, error) => renderJobBox(jobBox, job, error));
    }
    root.querySelector("#pr-run").addEventListener("click", async () => {
      const errorBox = root.querySelector("#pr-error");
      errorBox.textContent = "";
      const payload = { reports: lines("pr-reports"), labels: textValue("pr-labels"), out: textValue("pr-out"), min_support: numberValue("pr-min-support") ?? 5 };
      if (textValue("pr-splits")) payload.splits = textValue("pr-splits");
      try {
        const data = await api("/api/jobs/prompt-report", { method: "POST", body: JSON.stringify(payload) });
        currentJobId = data.job.id;
        localStorage.setItem("sieveJob:prompt", currentJobId);
        renderJobBox(jobBox, data.job);
        if (unsubscribe) unsubscribe();
        unsubscribe = jobTracker.track(currentJobId, (job, error) => renderJobBox(jobBox, job, error));
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    root.querySelector("#pv-run").addEventListener("click", async () => {
      const errorBox = root.querySelector("#pv-error");
      errorBox.textContent = "";
      if (boolValue("pv-overwrite") && !confirm("确认允许覆盖输出目录中已生成文件？")) return;
      const payload = { prompt_report: textValue("pv-report"), out: textValue("pv-out"), max_base: numberValue("pv-max-base") ?? 3, overwrite: boolValue("pv-overwrite") };
      if (payload.overwrite) payload.confirm = true;
      if (textValue("pv-base-prompt")) payload.base_prompt = textValue("pv-base-prompt");
      if (textValue("pv-base-file")) payload.base_file = textValue("pv-base-file");
      try {
        const data = await api("/api/prompt/variants", { method: "POST", body: JSON.stringify(payload) });
        root.querySelector("#pv-result").replaceChildren(
          el("div", { class: "muted", text: `写入 ${data.written}，跳过 ${data.skipped}，base ${data.bases}` }),
          artifactLinks(data.artifacts || []),
        );
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    root.querySelector("#cmp-run").addEventListener("click", async () => {
      const errorBox = root.querySelector("#cmp-error");
      errorBox.textContent = "";
      const payload = { before: textValue("cmp-before"), after: textValue("cmp-after"), out: textValue("cmp-out") };
      if (textValue("cmp-before-labels")) payload.before_labels = textValue("cmp-before-labels");
      if (textValue("cmp-after-labels")) payload.after_labels = textValue("cmp-after-labels");
      if (textValue("cmp-before-variants")) payload.before_variants = textValue("cmp-before-variants");
      if (textValue("cmp-after-variants")) payload.after_variants = textValue("cmp-after-variants");
      try {
        const data = await api("/api/prompt/compare", { method: "POST", body: JSON.stringify(payload) });
        const result = data.result;
        const labels = result.labels;
        const box = root.querySelector("#cmp-result");
        const children = [
          el("div", { class: "muted", text: `before ${result.reports.before.total} 张，after ${result.reports.after.total} 张` }),
          labels && labels.before && labels.after
            ? table(["标签", "good", "bad", "good_rate", "CI"], [
                ["before", labels.before.good, labels.before.bad, `${(labels.before.good_rate * 100).toFixed(1)}%`, `[${labels.before.wilson_low?.toFixed(3) ?? ""}, ${labels.before.wilson_high?.toFixed(3) ?? ""}]`],
                ["after", labels.after.good, labels.after.bad, `${(labels.after.good_rate * 100).toFixed(1)}%`, `[${labels.after.wilson_low?.toFixed(3) ?? ""}, ${labels.after.wilson_high?.toFixed(3) ?? ""}]`],
              ])
            : el("div", { class: "muted", text: "未提供两边标签，仅比较报告指标" }),
        ];
        if (labels) {
          const rows = [];
          for (const side of ["before", "after"]) {
            for (const [variantId, row] of Object.entries((labels[side] && labels[side].variants) || {})) {
              rows.push([side, variantId, row.good, row.bad, row.n, `${(row.good_rate * 100).toFixed(1)}%`, `[${row.wilson_low?.toFixed(3) ?? ""}, ${row.wilson_high?.toFixed(3) ?? ""}]`]);
            }
          }
          if (rows.length) children.push(el("h3", { text: "Variant 分组" }), table(["side", "variant", "good", "bad", "n", "good_rate", "CI"], rows));
        }
        children.push(artifactLinks(data.artifacts || []));
        box.replaceChildren(...children);
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    return () => { if (unsubscribe) unsubscribe(); };
  },
};
