# pattern-sieve

按多个维度筛选 SD1.5 生成图片的命令行工具。默认只读扫描，产出 JSON / TSV 报告和自包含的缩略图总览；需要时按报告做哈希校验后安全搬运，只搬不删。

首版 5 个维度：技术质量、构图与边框、配色、元数据、重复。可选二期 `semantic` 维度（CLIP 图文相似度、LAION 美学分、实验性 RapidOCR）已实现，默认关闭，不影响首版安装与行为。

## 安装

本机 `python3 -m venv` 缺 `ensurepip`，直接用：

```bash
pip install --break-system-packages -e '.[dev]'
```

网络慢时加 `--timeout 120 --retries 5` 或换镜像：

```bash
pip install --break-system-packages --no-build-isolation \
  -i https://mirrors.aliyun.com/pypi/simple/ -e '.[dev]'
```

安装后命令是 `sieve`（在 `~/.local/bin`）。如果当前 shell 找不到，可用 `python3 -m pattern_sieve` 或把 `~/.local/bin` 加进 `PATH`。在交互终端运行时，`sieve scan` 与 `sieve models fetch` 会显示进度条；`--quiet` 可关闭；输出被重定向时自动不显示。

可选 ML / OCR 依赖：

```bash
pip install --break-system-packages -e '.[clip]'   # CLIP + 美学头（onnxruntime + tokenizers）
pip install --break-system-packages -e '.[ocr]'    # 实验性 OCR（RapidOCR）
pip install --break-system-packages -e '.[ml]'     # 两者都装
```

## 快速开始

```bash
# 只读扫描（输出到 ./sieve-out）
sieve scan /path/to/images

# 指定输出目录与配置
sieve scan /path/to/images -o /path/to/out --config sieve.toml

# 只看 reject 与 review
sieve scan /path/to/images -o /path/to/out --only-failed

# 查看合并后的有效配置与 config_hash（不写报告）
sieve scan /path/to/images --print-config

# 搬运预览（dry-run，不创建目录、不动文件）
sieve apply /path/to/out/report.json --dest /path/to/dest

# 真正搬运 reject 与 review 两个桶
sieve apply /path/to/out/report.json --dest /path/to/dest --yes

# 只搬 review（或只搬 reject）
sieve apply /path/to/out/report.json --dest /path/to/dest --verdict review --yes

# 可选 semantic 模型
sieve models list
sieve models fetch --only clip --mirror https://hf-mirror.com
sieve models fetch --only ocr
sieve models verify

# 开启 semantic 的扫描
sieve scan /path/to/images -o /path/to/out --config sieve.toml
```

## 输出

- `report.json`：完整记录，含 `schema_version`、`tool_version`、`root`、`config_hash`、`config`、`images`。每张图有 metadata、各维度 measures、flags（含中文理由与 evidence）。
- `report.tsv`：一行一张，路径、verdict、命中维度 / code、提示词 base / motif 与关键 measure。
- `review.html`：单文件自包含，缩略图 base64 内嵌，不访问网络。按 reject / review / keep 与 flag 数排序，可按 verdict 和维度筛选。超过 2000 张时默认只内嵌 reject 与 review 的缩略图。

## 判定

- 任一 `fail` → `reject`；否则任一 `warn` → `review`；否则 `keep`。
- 口径偏宽容：只有客观项 fail，包括解码失败、过小、近纯色、黑白提示词配彩色图；其余可疑项都是 warn。

| 维度 | 测什么 | 主要规则 |
| --- | --- | --- |
| `technical` 技术质量 | 坏图、分辨率、近纯色、模糊、曝光、噪点、对比度 | 解码失败 / 最小边 < 128px → fail；luma std < 7 且直方图峰占比 ≥ 0.45 → near_uniform fail；低对比 < 16、Laplacian p99 < 5、剪切 > 35%、噪声 MAD > 15 → warn |
| `layout` 构图与边框 | 边框、留白、疏密、接缝、渐变、位置分布 | 对照提示词：要边框但检测不到、要无边框却有框、要细边框但外环异常、无缝平铺断缝、sparse 但内容覆盖高、centered / four corner 偏弱、no gradients 但低频变化大 → 全部 warn |
| `palette` 配色 | 量化主色（6 色）、命名色 CIELAB 匹配、饱和度、色度 | 提示词 `X base` 与图中配色最近 Lab 距离 > 24 → warn；`black and white` 但 chroma > 0.10 → fail；`muted / pastel` 且饱和度高 → warn；提示词列出的颜色全部缺席 → warn |
| `metadata` 元数据 | prompt / seed / style / timestamp / sha256 字段、文件名一致性 | 缺 prompt 或字段、文件名与 `<style>_<seed>_<sha8>.png` 不一致 → warn |
| `duplicates` 重复 | 精确重复与近重复簇 | SHA-256 精确分组；8×8 dHash ≤ 10 只生成候选，再要求平均 RGB 差 ≤ 10 且 32×32 标准化亮度 MAE ≤ 0.15 才成簇 → warn；只报告不删 |
| `semantic` 语义 / 美学 / OCR（可选，默认关） | CLIP 图文相似度、LAION 美学分、实验性 OCR | 总开关 `enabled=false`；开启后 `clip_enabled=true`、`aesthetic_enabled=true`、`ocr_enabled=true`；clip / ocr flag 默认 `info`；美学已启用判定：< 3.5 直接 reject，3.5 到 4.5 review；模型 `clip_vit_b32_quantized` + `aesthetic_laion_vit_b_32` + RapidOCR。CLIP 相似度 AUC 0.554 只作诊断；美学 AUC 0.906；OCR 仅实验性 |

### 可选 `semantic` 维度：CLIP、美学分、OCR 的分工

只有 `semantic.enabled = true` 时才会加载模型并运行。三个子项职责不同：

| 子项 | 负责什么 | 输出与 flag | 当前默认阈值 | 是否影响 verdict |
| --- | --- | --- | --- | --- |
| CLIP 图文相似度 | 判断图片与提示词像不像 | `clip_similarity`；低于阈值输出 `clip_similarity_low`（默认 `info`） | `clip_threshold = 0.22`，文本模式 `full` | 否，`clip_affects_verdict = false` |
| 美学分 | 判断图片好不好看 / 是否可用，独立于提示词 | `aesthetic_score`；`< 3.5` 输出 `aesthetic_too_low`（`fail` → reject）；`3.5` 到 `4.5` 输出 `aesthetic_low`（`warn` → review） | `aesthetic_fail_threshold = 3.5`、`aesthetic_threshold = 4.5` | **是**，`aesthetic_affects_verdict = true` |
| OCR（实验性） | 检测图里任何文字类元素：水印、签名、乱码、logo 字母、装饰字符误读 | `ocr_text_count`；命中输出 `ocr_text_detected`（默认 `info`）并附文本片段与置信度 | `ocr_min_confidence = 0.7`、`ocr_min_text_box_area_ratio = 0.01`、`ocr_min_chars = 2` | 否，`ocr_affects_verdict = false` |

运行顺序：CLIP 图像编码器产出图片 embedding；同一 embedding 用于算图文相似度和喂给 LAION 美学线性头；OCR 独立对原图做文字检测。

注意：

- CLIP 相似度在当前 161 张验证集上 AUC 仅 0.554，只作诊断，不适合当质量判据。
- 美学分标定 AUC 0.906；默认模型组合 `clip_vit_b32_quantized` + `aesthetic_laion_vit_b_32`，B/16 CLIP 与 B/32 美学头 family 不匹配会报错。
- OCR 不区分水印 / 签名 / 装饰误读，实验阶段只输出 `info`，不改 verdict。
- 模型校准数据与 OCR 实验见 `annotation/docs/t10-semantic-eval.md`、`annotation/docs/ocr-experiment.md`。

### 元数据说明

- PNG 文本块里的 `sha256` 是 `image-creator` 写入文本块**之前**的内存 PNG 字节哈希，不是文件字节哈希。它只用于核对文件名 `<style>_<seed>_<sha8>.png`、seed、style 的一致性；文件实际 SHA-256 由 `sieve` 自己计算并用于 `apply` 前校验。
- 提示词优先读同目录 `generations.log` 的完整提示词；没有日志时退回 PNG 内嵌提示词。
- 提示词里的非断行连字符（U+2010 到 U+2015）会先规范化为 ASCII `-`。

## 配置

默认值在各维度模块的 `DEFAULT_CONFIG` 里，`sieve.toml` 只写覆盖项。未知维度 / 未知键 / 类型错误直接退出 2。

```toml
[technical]
luma_std_fail = 7.0
hist_peak_fail = 0.45

[layout]
sparse_coverage_warn = 0.65

[duplicates]
dhash_max = 10
color_delta_max = 10.0
zmad_max = 0.15

[semantic]
enabled = true
clip_enabled = true
aesthetic_enabled = true
ocr_enabled = true
clip_model = "clip_vit_b32_quantized"
clip_text_mode = "full"
clip_threshold = 0.22
aesthetic_threshold = 4.5
aesthetic_fail_threshold = 3.5
aesthetic_affects_verdict = true
ocr_min_confidence = 0.7
# clip / ocr 默认仍为 info，需要时再打开：
# clip_affects_verdict = true
# ocr_affects_verdict = true
```

任何维度设 `enabled = false` 即可关闭。有效配置的 SHA-256 记录在报告 `config_hash`。

## 安全边界

- `scan` 只读；输出目录不允许位于被扫描目录内部。
- `apply` 默认 dry-run；加 `--yes` 才动文件。搬运前重新计算文件 SHA-256，与报告不一致就跳过并报告。
- 只调用 `shutil.move`，只搬 `reject` 与 `review`，`keep` 留在原地，不覆盖已存在文件（重名加 `-1`、`-2` 后缀），不删除任何文件。
- 目标目录是 `<dest>/待筛选_<时间戳>/{reject,review}/`，同目录写 `mapping.tsv`（源、目标、verdict、dimensions、codes、reasons）。默认 `--verdict both` 两桶都搬；`--verdict reject` 或 `--verdict review` 只搬一个桶。

## 可选 semantic 模型

- 模型清单随包发布在 `src/pattern_sieve/model_manifest.json`，固定 URL、SHA-256、大小与许可证；缓存目录 `${XDG_CACHE_HOME:-~/.cache}/pattern-sieve/models`。
- `sieve models fetch` 默认拉取全部模型（含 B/32、B/16 的 quantized / fp32 候选），可用 `--only clip` / `--only ocr` 只拉一部分，用 `--mirror` 指定镜像（如 `https://hf-mirror.com`）或用 `--model-dir` 从本地目录复制。下载使用临时文件 + 文件锁 + 原子重命名，哈希不符会失败退出。
- 默认选型：`clip_vit_b32_quantized` + `aesthetic_laion_vit_b_32`；精度优先对比结果与 161 张验证集校准见 `annotation/docs/t10-semantic-eval.md`。
- 选择 `clip_vit_b16_*` 时会因美学头 family 不匹配报错；若要换 B/16 需改用匹配的美学模型或关闭 `aesthetic_enabled`。
- 开启 `semantic` 后，2026-12-26 实测 64 张 full semantic（CLIP + 美学 + OCR）约 68s、峰值 RSS 615MB；OCR 是主要耗时项。

## 人工标注文件与反馈用途

### annotation/ 标注专用目录

所有标注相关图片、标签、报告与文档集中在 `annotation/`，不再分散在多个目录：

```text
annotation/
├── README.md
├── labels.tsv                 # 统一标注清单（161 行）
├── images/                    # 161 张验证集图片，扁平存放（未进 git）
├── source-labels/             # 原始 97 标注（GB18030）、UTF-8 归一化副本、新 100 张模板
├── reports/                   # 97 / 64 张基线 report 与缩略图墙
├── docs/                      # 验证集分析、T10 校准、OCR 实验记录
└── meta/                      # Windows Zone.Identifier 附件（忽略）
```

**`annotation/` 是唯一冻结的标注 / 验证集目录**：操作台或命令行只能修改 `annotation/labels.tsv`，不能移动、改名、删除或覆盖 `annotation/images/` 下的 161 张图片。其他目录（`image-creator/output/`、`triage/` 等）都是普通工作区，可以自由移动整理；如果确实要处理某张验证集图片，先复制到工作区再移动。

标准标注文件是 TSV（制表符分隔）。权威文件是 `annotation/labels.tsv`；原始标注与模板在 `annotation/source-labels/`；后续 `sieve triage` 审阅台 / 操作台导出的标注文件也使用同一 schema，可以直接复用现有分析脚本，不需要转换。

列定义：

```tsv
filename	label	note	location
sd-portrait_xxx.png	good	配色合适	path/to/image.png
sd-portrait_yyy.png	bad	密集图案	path/to/image.png
sd-portrait_zzz.png	review	待定	path/to/image.png
```

- `filename`：图片文件名，作为主键；同一批图片文件名不重复。
- `label`：`good`、`bad` 或 `review`；留空表示未标注。`review` 是待定，明确不参与二分类统计。
- `note`：可选备注，记录原因或标签，如 `密集图案`、`配色不适`、`pair-1`。
- `location`：可选路径，仅用于找图和兼容旧模板；`annotation/labels.tsv` 当前统一指向 `pattern-sieve/annotation/images/<filename>`。
- 编码兼容 UTF-8、UTF-8 BOM、GB18030 和 CRLF；`reviwe` 等拼写差异会归一化为 `review`，`Zone.Identifier` 会被忽略。

### 操作台产出的标注文件

`sieve triage` 操作台（T12 已实现）按上面的 schema 导出 `labels.tsv`，用户也可以用 Excel / LibreOffice 直接编辑同一文件。操作台只写标注、写标注并移动文件、只移动文件三种模式都保持 `labels.tsv` 与 `actions.jsonl` 分离，因此操作台产出的文件可以直接被 T10 / T11 分析读取；表格编辑后也可用 `import-labels` 或重新载入同步回操作台。

### 这些标注用来做什么

1. **反馈校准规则与阈值**：重新跑验证集，统计各维度 / 各 flag 的误报与漏报，调整 `DEFAULT_CONFIG` 阈值和规则，例如美学分阈值、密度覆盖率、配色距离、重复门控等。
2. **发现未覆盖的失败模式**：根据 `note` 和错分样本判断是否需要新增指标或维度，而不是按文件名写特例。
3. **T10 semantic 校准**：用 good / bad 标签计算美学分与 CLIP 相似度的方向、AUC / Spearman 与置信区间，决定阈值、是否启用、是否影响 verdict；`review` 待定排除在二分类之外。有真实文字 / 水印标注时也可校准 OCR。
4. **T11 提示词优化**：按提示词字段、短语和模板统计 good / bad 率，找高风险词与模板，生成对比提示词变体。
5. **可选轻量质量头**：标注量足够且相对均衡时，可在 CLIP 图像 embedding 上训练小型线性 / 逻辑回归头，训练前必须留出独立验证集避免过拟合；当前 T10 只用固定 LAION 美学头，尚未训练自定义头。
6. **固定基准与审计**：`annotation/images/` 下 161 张与 `annotation/labels.tsv` 作为固定验证集，改动前后结果写入 `.omo/evidence/calibration.md`，并跑 `pytest` 回归；不把真实语料或标注写入单元测试。

反馈方式：把标注文件放到项目内或告知路径即可，本机读取，不上传网络。只给路径、标注分布、改动前后指标与仍然抓不到的样本，不承诺超出样本量的泛化效果。

## 本地工作台（T13）

`sieve triage serve annotation` 现在只打印统一工作台 URL `/app?token=...`：

- `/app` 侧栏页面：扫描、审阅与标注、三桶分拣、候选采集、归档搬运、模型管理、提示词分析、配置与关于。
- 新 API 包括 `/api/about`、`/api/config/preview`、`/api/scan/config-preview`、`/api/models/list|verify`、`/api/jobs/models-fetch`、`/api/jobs/prompt-report`、`/api/apply/preview|commit`、`/api/prompt/variants|compare`、`/api/triage/*`、`/api/actions` 与白名单 `/api/artifacts/<id>/<name>`。
- `/app` 是唯一工作台入口（侧栏 8 页面）；`/app#/review` 是只改标签的标注页（冲突修复例外），`/app#/sort` 是只做 `keep/review/reject` 三桶移动的分拣页。
- 分拣工作区与标注根解耦：`sieve triage serve annotation` 时标注页仍只读 annotation，但分拣页可在允许根内选择任意目录（或启动时加 `--sort-root PATH`）；目录没有 `labels.tsv` 时会自动初始化为分拣工作区，图片移动只发生在该分拣工作区内，annotation 图片不会被移动。
- 本阶段共有 160 默认测试 + 8 ml 测试；真实浏览器 smoke 工具在 `.omo/tools/t13_live_browser.py`，证据在 `.omo/evidence/t13-live-*`。
- `/` 不再提供独立工作台，访问会 303 重定向到 `/app`；`/review`、旧 `workbench.html/css/js` 与旧 `_html_page`/`/legacy` 回退已删除；标注/分拣共用 `/static/pages/review-core.js`、页面模块 `review.js`/`sort.js` 与作用域 CSS `/static/workbench.css`，静态页使用 `script-src 'self'` CSP。

## 标注与审阅工作台（T12）

```bash
# 迁移现有 annotation/labels.tsv：补 split/sha256，写 schema 与备份
sieve triage migrate-annotation annotation --yes

# 启动本地工作台（只绑定 127.0.0.1，一次性 bootstrap URL + session cookie）
sieve triage serve annotation --allow-root /path/to/scan-dir --allow-root /path/to/reports

# 从 report 预览/采集候选到 annotation/images/（默认 dry-run）
sieve collect out/report.json --to annotation --count 30 --strategy boundary
sieve collect out/report.json --to annotation --count 30 --strategy boundary --yes
sieve collect --undo --batch <batch-id> --to annotation --yes

# 普通工作区三桶导入/互移（默认 dry-run，加 --yes 执行）
sieve triage import out/report.json --workdir triage/
sieve triage import --source-buckets "待筛选_20261226_003318" --workdir triage/ --latest
sieve triage move triage/ --to reject a.png b.png --yes
sieve triage label annotation a.png --label good --note "配色合适"
sieve triage conflicts annotation
sieve triage conflicts annotation --resolve <conflict-id> remove_label_to_backup --yes
sieve triage conflicts annotation --show-ignored
sieve triage export-labels annotation -o labels.tsv
sieve triage import-labels annotation labels.tsv
sieve triage undo annotation

# 生成新验证集版本（默认 dry-run；--copy-images 才复制独立副本）
sieve triage export-validation annotation --name v2 --splits baseline-161 --require-binary
sieve triage export-validation annotation --name v2 --splits baseline-161,pool --copy-images --yes
sieve triage verify-validation annotation/versions/v2
```

- `annotation/` 是唯一冻结目录：`annotation/images/` 已有图片不可移动、改名、删除或覆盖；只允许改 `annotation/labels.tsv`（写前备份、原子写入、If-Match 乐观并发）、写 `meta/` 内部状态、通过 append-only `sieve collect` 追加候选，或通过 `export-validation` 生成 `annotation/versions/<version>/` 只读快照。
- 普通 `triage/` 工作区可自由移动三桶，移动/导入/冲突解决/整批 undo 写入 `actions.jsonl`；主指标仍以 `annotation/labels.tsv` 为准。
- `sieve collect` 默认 dry-run；复制前按 SHA-256 去重、检查 `--max-bytes` / 磁盘空间、同名不同 sha 用 `<stem>-<sha8>.png`；新行写 `split=pool`、`source=pool-<batch>`；撤销批次只移动到 `annotation/meta/collect-undo/<batch>/`，不删除文件。
- 工作台 API 需要一次性 bootstrap token / session cookie 或 Bearer；Host/Origin 精确匹配本地端口，Cookie POST 需要 `X-CSRF-Token`；响应带 CSP `script-src 'self'`、nosniff、no-referrer；`serve --allow-root` 限制 API 可访问路径，默认包含被 serve 的目录与启动 cwd；缩略图按需缓存，不内嵌 base64。
- 工作台里 `scan-root` / `scan-out` / `scan-config` / `report-path` 都支持点“浏览”在允许根目录内选目录或文件（`GET /api/fs/list`）；手输仍可用。`scan-out` 留空会自动生成唯一的 `triage-out/<job>` 目录，避免与 `sieve-out` 旧报告冲突；显式选择已有非空目录时需勾选“覆盖已有输出目录”（请求带 `overwrite_out=true`）才会覆盖 report 文件，不会删除目录内其它文件。要选默认根之外的目录，启动 `serve` 时加 `--allow-root`。
- 标注文件读取兼容 UTF-8 / UTF-8 BOM / GB18030 / CRLF；`reviwe` 自动归一化，忽略 `Zone.Identifier`。
- 工作台支持批量选择、冲突解决/忽略、页面内触发 scan job（单 worker 队列、可取消、重启标 interrupted）；`--allow-root` 外路径、符号链接逃逸、冻结目录写路径均被拒绝。
- 旧桶通过 `sieve triage import --source-buckets DIR --workdir DIR [--latest]` 接管；mapping 元数据写 `import-log.jsonl`，不改 note；copy 导入撤销时副本隔离到 `.triage-undo/<batch>/`。
- `annotation/versions/<version>/` 是只读导出快照：`manifest.json` 记录逐文件 sha 与源 labels revision，`labels.tsv` 与 `README.md` 一并生成；`versions/*/images/` 不进 git。

## 提示词闭环分析（T11）

```bash
# 分析 report + 人工标签：字段 / 短语 / 模板 good 率、Wilson CI、source 分层、flag 冲突、特征画像
sieve prompt-report annotation/reports/report-real-97.json annotation/reports/report-good-64.json \
  --labels annotation/labels.tsv -o .omo/evidence/t11-prompt-report

# 从分析结果生成 正向 || 反向 prompt 文件（只写文件，不自动生成图片）
sieve prompt-variants --prompt-report .omo/evidence/t11-prompt-report/prompt-report.json \
  --out /tmp/opencode/t11-variants --max-base 3

# 前后报告对比；提供两边标签时比较人工 good 率与 Newcombe 95% CI
sieve compare before.json after.json \
  --before-labels before-labels.tsv --after-labels after-labels.tsv -o compare-out
```

- 主指标是人工 good / bad，`review` 与空标签不参与二分类；flag 只做诊断，flag 与标签冲突会显式标出。
- 支持多份 report 合并、sha256 优先 / filename 兜底 join、BOM/GB18030/CRLF、旧 3/6 列标签、验证集版本 manifest 校验。
- 标签读取与 T12 共用 `labels.py`；T11 只读标注与报告，不写 `annotation/`，不自动调用远程 SD。
- 真实基线探索结果见 `.omo/evidence/t11-prompt-analysis.md`；仍需要人工受控生成 3 到 4 批新图并用 T12 标注后再用 `compare` 下结论。

## 测试

```bash
python3 -m pytest            # 160 个默认测试，离线、不依赖模型
python3 -m pytest -m ml      # 8 个真实模型推理 / OCR 测试（需已 fetch 模型）
```

默认测试与 E2E 只用 Pillow 合成夹具，不依赖真实语料、网络或模型权重。真实语料校准记录见 `.omo/evidence/calibration.md`、`annotation/docs/t10-semantic-eval.md`、`annotation/docs/ocr-experiment.md`。

## 项目文档

- 实施计划与调研证据：`.omo/plans/pattern-sieve.md`、`.omo/evidence/`
- 标注目录与说明：`annotation/README.md`、`annotation/labels.tsv`、`annotation/docs/`
- 提示词闭环分析（T11，已实现，待受控生成批次验证）、工作台与候选采集（T12，含剩余增强与真实浏览器验收）、CLI 全功能 UI 覆盖（T13，已完成；T15 静态审阅工作台；T16 拆分标注页 `/app#/review` 与三桶分拣页 `/app#/sort`）：见 `.omo/plans/pattern-sieve.md` 的 T11 / T12 / T13 章节；浏览器验收证据见 `.omo/evidence/t12-live-report.md`，T11 证据见 `.omo/evidence/t11-prompt-analysis.md`，复跑工具见 `.omo/tools/README.md`
- 二期模型清单与待补验证样本：`.omo/evidence/pending-inputs.md`
