import { api, formatError } from "../api.js";
import { el, textValue, table, boolValue } from "../dom.js";
import { openPicker } from "../picker.js";
import { artifactLinks } from "../artifacts.js";

export default {
  title: "配置与关于",
  render(root) {
    root.innerHTML = `
      <section class="card" data-cli-command="config">
        <h2>配置与关于</h2>
        <div id="about-box">加载中…</div>
      </section>
      <section class="card" data-cli-command="scan --print-config">
        <h3>配置预览 / 校验（只读，不保存文件）</h3>
        <div class="row">
          <label class="field" data-cli-option="--config"><span>配置路径（可选）</span><div class="row"><input id="cfg-path" class="grow"><button type="button" data-pick="cfg-path" data-mode="file" data-ext="toml">浏览</button></div></label>
          <label class="field" data-cli-option="config_text"><span>或粘贴 TOML</span><textarea id="cfg-text"></textarea></label>
        </div>
        <div class="row"><button type="button" id="cfg-preview">预览配置</button></div>
        <div id="cfg-error" class="error"></div>
        <div id="cfg-result"></div>
      </section>
      <section class="card" data-cli-command="doctor">
        <h3>环境诊断</h3>
        <div class="row">
          <label class="field" data-cli-option="--root"><span>检查根目录（CLI，可选）</span><input id="doctor-root" placeholder="默认当前目录"></label>
          <label class="field" data-cli-option="--config"><span>配置路径（CLI，可选）</span><input id="doctor-config"></label>
          <label class="check" data-cli-option="--strict"><input id="doctor-strict" type="checkbox"> strict</label>
          <button type="button" id="doctor-run">运行诊断</button>
        </div>
        <div id="doctor-error" class="error"></div>
        <div id="doctor-result"></div>
      </section>
      <section class="card">
        <h3>任务历史</h3>
        <div class="row"><button type="button" id="jobs-refresh">刷新</button></div>
        <div id="jobs-error" class="error"></div>
        <div id="jobs-list"></div>
      </section>`;
    root.querySelectorAll("[data-pick]").forEach((button) => button.addEventListener("click", () => openPicker(button.dataset.pick, { mode: button.dataset.mode, exts: button.dataset.ext ? button.dataset.ext.split(",") : null })));
    async function loadAbout() {
      const box = root.querySelector("#about-box");
      try {
        const data = await api("/api/about");
        box.replaceChildren(
          table(["项", "值"], [
            ["version", data.version || ""],
            ["config_hash", data.config_hash || ""],
            ["model_manifest_hash", data.model_manifest_hash || ""],
            ["allowed_roots", (data.allowed_roots || []).join("\n")],
            ["commands", (data.commands || []).map((cmd) => typeof cmd === "string" ? cmd : cmd.command).join(", ")],
          ]),
          el("details", {}, [el("summary", { text: "命令/参数 schema" }), el("pre", { text: JSON.stringify(data.schemas || {}, null, 2) })]),
        );
      } catch (error) { box.textContent = formatError(error); }
    }
    root.querySelector("#cfg-preview").addEventListener("click", async () => {
      const errorBox = root.querySelector("#cfg-error");
      errorBox.textContent = "";
      try {
        const payload = {};
        if (textValue("cfg-text")) payload.config_text = textValue("cfg-text");
        else if (textValue("cfg-path")) payload.config = textValue("cfg-path");
        const data = await api("/api/scan/config-preview", { method: "POST", body: JSON.stringify(payload) });
        root.querySelector("#cfg-result").replaceChildren(el("div", { class: "muted", text: `config_hash: ${data.config_hash}` }), el("pre", { text: JSON.stringify(data.config, null, 2) }));
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    async function loadJobs() {
      const errorBox = root.querySelector("#jobs-error");
      errorBox.textContent = "";
      try {
        const data = await api("/api/jobs");
        const box = root.querySelector("#jobs-list");
        const rows = (data.jobs || []).map((job) => [
          job.kind || "scan",
          job.status,
          job.created_at || "",
          String(job.exit_code ?? ""),
          job.error_message || "",
          el("div", {}, [
            job.status === "running" || job.status === "queued"
              ? el("button", { type: "button", text: "取消", onclick: async () => { try { await api(`/api/jobs/${encodeURIComponent(job.id)}/cancel`, { method: "POST", body: "{}" }); loadJobs(); } catch (err) { errorBox.textContent = formatError(err); } } })
              : null,
            " ",
            artifactLinks(job.artifacts || [], ""),
          ]),
        ]);
        box.replaceChildren(rows.length ? table(["kind", "状态", "创建时间", "退出码", "错误", "产物/操作"], rows) : el("div", { class: "muted", text: "暂无任务" }));
      } catch (error) { errorBox.textContent = formatError(error); }
    }
    root.querySelector("#doctor-run").addEventListener("click", async () => {
      const errorBox = root.querySelector("#doctor-error");
      const resultBox = root.querySelector("#doctor-result");
      errorBox.textContent = "";
      try {
        const query = new URLSearchParams();
        if (textValue("doctor-root")) query.set("root", textValue("doctor-root"));
        if (textValue("doctor-config")) query.set("config", textValue("doctor-config"));
        if (boolValue("doctor-strict")) query.set("strict", "1");
        const suffix = query.toString() ? `?${query.toString()}` : "";
        const data = await api(`/api/doctor${suffix}`);
        resultBox.replaceChildren(
          el("div", { class: "muted", text: `状态：${data.status}，退出码：${data.exit_code}` }),
          table(["检查", "状态", "说明", "建议"], (data.checks || []).map((item) => [item.name, item.status, item.message, item.suggestion || ""])),
        );
      } catch (error) { errorBox.textContent = formatError(error); }
    });
    root.querySelector("#jobs-refresh").addEventListener("click", loadJobs);
    loadAbout();
    loadJobs();
  },
};
