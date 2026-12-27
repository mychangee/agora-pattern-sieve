# AGENTS.md — pattern-sieve

## 项目定位

Python CLI，用多个可插拔维度筛选 SD1.5 生成的图片。只读扫描 + 报告；按报告做 SHA-256 校验后搬运。安全边界是只搬不删、默认 dry-run。

## Tech Stack

- Python 3.11+（本机 3.12.3）
- Pillow、numpy、Typer、Rich、pytest
- 单文件 TOML 配置通过标准库 `tomllib` 读取

## 架构

```
src/pattern_sieve/
├── cli.py               # Typer: scan / apply
├── scanner.py           # 扫描图片、PNG 文本块、同目录 generations.log 回填、文件 SHA-256
├── model.py             # PromptMeta / PromptFields / Flag / DimensionResult / ImageRecord / Verdict
├── prompt_meta.py       # 连字符规范化 + 逗号切段 + PromptFields 解析
├── prompt_terms.py      # 版式 / 风格 / 母题 / 颜色词表数据
├── labels.py            # 共享标签读取（编码/旧格式/reviwe/Zone.Identifier）
├── prompt_analysis.py   # T11：prompt-report、Wilson/Newcombe、join、flag/特征/规则、compare
├── prompt_variants.py   # T11：prompt-variants 变换表与 正向 || 反向 文件输出
├── palette_names.py     # 命名色 → sRGB / CIELAB，anchors_for_phrase
├── imgutil.py           # 统一缩到短边 512 / RGB / luma 数组
├── config.py            # DEFAULT_CONFIG 合并、TOML 校验、config_hash
├── models.py            # 模型 manifest、fetch/list/verify、缓存与哈希校验
├── pipeline.py          # 扫描 → 逐维度 measure / measure_batch → finish_batch → verdict
├── dimensions/
│   ├── __init__.py      # @register 注册表 + pkgutil 自动发现
│   ├── technical.py
│   ├── layout.py
│   ├── palette.py
│   ├── metadata.py
│   ├── duplicates.py
│   └── semantic.py      # 可选：CLIP 图文相似度、LAION 美学分、实验性 OCR（默认关）
├── report.py            # report.json / report.tsv / 自包含 review.html
├── mover.py             # apply 计划、SHA-256 校验、shutil.move、mapping.tsv
├── triage.py            # T12：annotation 迁移/标签/三桶移动/undo/冲突/collect/import/export-validation
├── triage_jobs.py       # T12/T13：scan/models-fetch/prompt-report 通用 job 队列、取消、持久化、interrupted
├── triage_server.py     # T12/T13：本地 127.0.0.1 工作台 HTTP/静态服务（旧 / + 新 /app）
├── errors.py            # T13：统一错误目录 code/http_status/exit_code
├── service_*.py         # T13：CLI/UI 共用 service（scan/apply/models/prompt/triage）
├── workspace.py         # T13：workspace 操作锁 + ArtifactRegistry
├── ui_coverage.py       # T13：CLI 选项 ↔ service/API/UI 覆盖矩阵
├── web/                 # T13：路由注册表/中间件与各领域路由
└── static/              # T13：/app 原生静态前端（index/css/js/pages）
```

## 约定

- 每个维度是独立模块，用 `@register("name")` 自动登记；`DEFAULT_CONFIG` 在各自类属性里，`sieve.toml` 只写覆盖。
- `Dimension.measure(path, image, meta, config) -> DimensionResult` 处理单张图；可选 `measure_batch(items, config)` 钩子由 pipeline 按 `batch_size` 分组调用（`semantic` 使用）；需要跨图状态的维度（`duplicates`、`semantic` 百分位）实现 `finish_batch(records, config) -> dict[Path, list[Flag]]`。
- 所有判定产出 `Flag(dimension, code, level, reason, evidence)`；证据用中文理由和实测值，不写空话。
- 宽容口径：只有客观坏图 fail；构图 / 配色 / 重复 / 元数据都是 warn。`layout` 不产生 fail。`Level` 还支持 `info`：只展示不改 verdict。
- `semantic` 默认 `enabled=false`；开启后子开关 `clip_enabled=true / aesthetic_enabled=true / ocr_enabled=true`（OCR 实验性）。`aesthetic_affects_verdict=true`：美学分 < 3.5 直接 reject（`aesthetic_too_low` fail），3.5 到 4.5 review（`aesthetic_low` warn）；clip / ocr 仍 `*_affects_verdict=false` 记 `info`。CLIP 相似度当前语料 AUC 0.554 只作诊断；美学 AUC 0.906 已校准；不要把这套模型当通用质量标注。
- 模型文件只在 `sieve models fetch` 时下载；manifest 随包发布在 `src/pattern_sieve/model_manifest.json`，加载前校验 SHA-256 与 clip_family / embedding_dim；缺文件 / 哈希不符 / 缺依赖报中文错误退出 2。不要自动下载或把模型放进 git。
- 图像指标统一缩到短边 512 再算，阈值跨尺寸一致。
- 不在代码或测试里写死语料路径；真实语料只用于 `.omo/evidence/` 的校准记录。
- 文件名一致性检查只看 `<style>_<seed>_<content_sha[:8]>.png`；PNG 的 `sha256` 字段不是文件字节哈希（生成器在写入文本块前算的），绝不拿它比对文件哈希。
- `scan` 只读；`-o` 不能在扫描目录内部。`apply` 默认 dry-run，`--yes` 才搬；搬运前重算 SHA-256；只搬 reject / review；不覆盖同名（加序号）；不出现 `unlink / rmtree / os.remove`。

`run_pipeline` 支持可选 `progress(done, total, label)` 回调，CLI 在交互终端且非 `--quiet` 时用 Rich Progress 展示；`fetch_models` 同样支持 `progress(done_bytes, total_bytes, filename)`。

## 测试

```bash
python3 -m pytest            # 160 默认测试，离线不依赖模型
python3 -m pytest -m ml      # 8 个真实模型推理 / OCR 测试（需先 fetch 模型）
```

夹具在 `tests/fixtures.py`（Pillow 合成图，不依赖真实语料）。当前 168 个测试（160 默认 + 8 ml）。

## T11 约定

- `sieve prompt-report` / `prompt-variants` / `compare` 共用 `labels.py`、`prompt_analysis.py`、`prompt_variants.py`；主指标是人工 good/bad，review 与空标签不参与二分类；flag 只做诊断并显式标记 flag 冲突。
- 多 report 合并按 sha256 去重，join 优先 sha256 再 filename；sha 不一致、歧义、unmatched、no_prompt 必须列在 summary/excluded，不静默丢弃。
- Wilson 95% CI；variants 表驱动固定五组、输出 `正向 || 反向` 与 manifest；输出目录非空默认拒绝，`--overwrite` 不删除未知文件；不自动生成图片、不调用远程 SD、不写 `annotation/`。
- 真实数据探索证据在 `.omo/evidence/t11-prompt-analysis.md` 与 `.omo/evidence/t11-prompt-report/`；单元测试只用合成夹具。

## T13 约定（第一阶段已实现）

- CLI 与新 `/app` UI 共用 `service_*`；错误经 `errors.py` 映射 HTTP/退出码；新路由在 `web/routes_*.py` 注册并声明 `dangerous/confirm_field/path_fields`。
- `workspace.py` 提供共享/独占操作锁与持久化 ArtifactRegistry；新 API 产物下载只按 registry id/name，强制 attachment，缺失/变化 410；CLI 默认不写 registry。
- `/app` 静态前端使用原生 ES modules，`script-src 'self'`；旧 `/` 审阅页保留且旧 API 保持兼容；所有新路径走 `--allow-root`。
- 当前 T13/T15/T16 状态：已完成；`/app` 是唯一工作台入口（8 页面），`/app#/review` 负责标注与冲突修复，`/app#/sort` 负责三桶分拣，共用 `/static/pages/review-core.js` 与 `/static/workbench.css`；分拣工作区通过 `/api/sort/workspace` 或 `serve --sort-root` 独立于 annotation，允许任意允许根内目录并自动初始化 `labels.tsv`，annotation 图片不可作为分拣源；`/` 303 重定向到 `/app`；`/review`、旧 `workbench.html/css/js`、`/legacy` 与旧 `_html_page` 已删除；legacy API 写路由有操作审计，CLI conflicts 有写锁。

## T12 约定

- `annotation/` 是唯一冻结目录：`annotation/images/` 已有图片只读，标签 `annotation/labels.tsv`（列含 `split`, `sha256`）可改但写前备份、原子写、If-Match 乐观并发；新候选只允许 append-only `sieve collect`。
- 普通 `triage/` 工作区三桶 `keep/review/reject` 可移动，移动/整批 undo 写 `actions.jsonl`；不删除文件。
- `sieve collect` 默认 dry-run；`--yes` 才复制；撤销只把副本移到 `annotation/meta/collect-undo/<batch>/` 并移除行。
- `triage_server` 仅绑定 127.0.0.1；一次性 bootstrap token（303 换 cookie）、Bearer、精确 Host/Origin、Cookie POST CSRF、CSP `script-src 'self'`、nosniff/no-referrer、`--allow-root` 路径白名单与符号链接逃逸检查必须保留；缩略图按需缓存，不内嵌 base64。
- 写操作统一用 `TriageStore.lock()`（进程内 RLock + 跨进程 flock 覆盖完整 read-check-write）；`labels.tsv` 写前备份、默认保留最近 20 份、原子替换。统一 undo 栈覆盖 label/move/import/conflict_resolve，已撤销动作不重复撤销；collect 撤销仍按批次独立。
- 冲突有稳定 ID；ignore 只绑定冲突自身事实，不随无关 labels 编辑失效；解决动作写 `conflict_resolve` 并支持 undo；压缩/归档行写 `meta/orphan-rows.tsv`、`meta/duplicate-rows-<batch>.tsv`，不删除。
- `sieve triage export-validation` 生成 `annotation/versions/<version>/`（labels/README/manifest/index），`manifest.json` 是下游权威来源；`versions/*/images/` 进 `.gitignore`。
- `triage import --source-buckets` 默认 copy + dry-run；mapping 元数据写 `import-log.jsonl` 不污染 note；copy 导入撤销隔离到 `.triage-undo/<batch>/`。
- 扫描 job 存 `<served root>/meta/jobs/<id>.json`；单 worker 队列、幂等提交、cancel 下一张前停止、重启把 queued/running 标 interrupted；out 不得在被扫描目录或冻结 annotation 内；out 已存在且非空需要 `overwrite_out=true` 否则 409 `out_not_empty`。
- `GET /api/fs/list` 只读列出 `--allow-root` 内目录项，响应仅 name/path/type（无 size/mtime/内容），符号链接解析后越界跳过/拒绝，条目上限 `MAX_FS_ENTRIES=2000`，嵌套根取最深根并禁止上跳；工作台路径输入框的“浏览”弹窗依赖该接口，提交时仍重新校验。
- 真实浏览器验收使用可选工具 `.omo/tools/t12_live_browser.py`（Playwright headless Chromium，`PLAYWRIGHT_BROWSERS_PATH=~/.local/share/playwright` 共享缓存）；不进包依赖、不被默认 pytest 收集；复跑说明与本次修复见 `.omo/tools/README.md`，证据见 `.omo/evidence/t12-live-report.md`。
- `sieve.toml` 的 `clip_affects_verdict` / `ocr_affects_verdict` / `aesthetic_fail_threshold` 可能由用户本地调整；不要把用户未提交配置改动当默认值覆盖。

## 计划与证据

- 标注/验证集目录：`annotation/`（唯一冻结目录，图片只读，标签可改；图片在 `annotation/images/`，权威标签 `annotation/labels.tsv`，说明见 `annotation/README.md`）
- 计划：`.omo/plans/pattern-sieve.md`
- 校准：`.omo/evidence/calibration.md`、`annotation/docs/t10-semantic-eval.md`、`annotation/docs/ocr-experiment.md`
- 调研：`.omo/evidence/baseline-survey.md`、`prompt-vocabulary.md`
- 待补验证样本 / 二期模型：`.omo/evidence/pending-inputs.md`
