# pattern-sieve - Work Plan

## TL;DR (For humans)

**What you'll get:** 一个命令行工具 `sieve`，对 SD1.5 生成的图片按多个维度逐张测量并给出 `keep / review / reject` 结论。首版 5 个维度：技术质量（坏图、近纯色、模糊、曝光）、构图与边框（边框、留白、疏密、平铺接缝、渐变、位置分布）、配色（主色、命名色、提示词颜色一致性）、元数据（提示词 / seed / 风格 / 内容哈希字段一致性）、重复（SHA-256 精确重复 + dHash 近重复簇）。`sieve scan` 只读，产出 `report.json`、`report.tsv`、自包含缩略图总览 `review.html`；`sieve apply` 根据报告做校验后搬运，只搬不删。

**Why this approach:** 这批图片的提示词是结构化的（母题、主色、底色、版式、风格）。把提示词拆成字段，让构图和配色规则对照字段判断，比全图"好不好看"的单一打分更贴近"这张图是否符合我点的那道菜"。维度做成注册表，二期加 CLIP、美学预测、OCR 只增一个模块，不改主流程。

**What it will NOT do:** 不删除、不改写任何原图；不调用远程 SD 服务；首版不引入 torch / CLIP / OCR 模型；不做母题语义识别（向日葵、云朵等）；不改动 `image-creator` 或 `pic_purge`。本项目没有 git remote 与 PR 平台，交付单元用 todo 编号 T1 到 T9 代替 PR 编号。

**Effort:** Medium（首版 9 个 todo，4 个并行波次，约 2 个工作日；二期 T10 可选 ML 维度另计约 2 天（含流水线批钩子、模型选型与资源基准）；T11 提示词闭环优化另计约 1 天，不含人工生成批次；T12 标注与审阅工作台另计约 1.5 天；T13 CLI 全功能 UI 覆盖另计约 1 到 1.5 天，需 T10/T11/T12 完成后开始）
**Risk:** Low（只读扫描，默认 dry-run，只搬不删，阈值可配置，搬运前校验文件哈希）
> 执行状态（2026-12-27）：T1 到 T9、F1 到 F4、T10、T11（代码与基线分析，待用户受控生成批次验证）、T12（含剩余增强）、T13（含 R1-R4 与 `/legacy` 清理）均已完成；175 默认 + 8 ml 测试通过。T12 真实浏览器验收：共享 Playwright 1.66.1 + Chromium headless，10/10 场景在 `/` 与 `/review` 通过，证据见 `.omo/evidence/t12-live-report.md` 与 `.omo/evidence/t12-live-static-report.md`；T11 基线证据见 `.omo/evidence/t11-prompt-analysis.md`；T13 静态审阅工作台已完成；T15 已完成：审阅模块原生并入 `/app#/review`，`/review`、旧 `workbench.html/css/js`、iframe 与 `/legacy`/旧 `_html_page` 已删除，`/app` 唯一入口、`/` 303 重定向到 `/app`；T12 10 场景与 T13 smoke 在 `/app` 原生路由通过，legacy API 写路由有操作审计，CLI conflicts 有写锁。T14 全部完成：T14A（eval、apply --undo）、T14B（增量缓存、variant 归属）、T14C（重复簇 report/TSV/API 与工作台簇视图、代表图/移 review、facets 多选筛选与 hash query/sessionStorage 状态、原图流式端点、灯箱、doctor/冷却缓存/配置页）与优化清单全部落地；真实 161 标签 `sieve eval` 证据写入 `.omo/evidence/t14-eval/`；T13 浏览器 smoke 扩展覆盖 eval、apply undo、lightbox、multi-filter、doctor 并通过；默认 173 测试 + 8 ml 测试通过。`Zone.Identifier` 视为多余附件，不作为阻塞项。T16（标注页与三桶分拣页拆分）已完成；T17（架构优化与边界收敛）、T18（Docker 打包与部署）已登记待实现。T10 后续调整：美学分 `< 3.5` 直接 reject，`3.5–4.5` review。

**调研证据（本次实测，详见 `.omo/evidence/baseline-survey.md`）:**
- 语料 97 张 PNG（初始 53 张 1024×1024；2026-12-26 新增 44 张：20×768、20×512、4×1024），全部带 PNG 文本块 `prompt / seed / style / sha256 / timestamp`；3 个 `generations.log` 覆盖 97/97（初始阶段曾只有 26/53，后补齐）。
- PNG 的 `sha256` 字段是写入元数据**之前**的内存 PNG 哈希，不是文件字节哈希；实测 97/97 与文件实际 SHA-256 不同，属正常。元数据校验只能核对文件名 `<style>_<seed>_<sha8>.png`、seed、style 的一致性，文件哈希另行计算。
- 肉眼抽检初始 53 张（`.omo/evidence/survey-contact.png`）发现近纯色 `sd-portrait_143017312256` / `144639328256` / `165507825670` / `170679468047`、厚画框 `sd-portrait_175254863895`、灰底抽象 `sd-portrait_172946423827`、缺边框 `sd-portrait_168369520651`、配色不符 `sd-portrait_165507825670`。
- 新增 44 张（`.omo/evidence/survey-new-sizes.png`）出现更多近纯色 `463320055820` / `467228426259` / `464996401167` / `465549918224` / `457321152515`、画板 `468570144768` / `470809509898` 与非平铺插画 `451580067840` / `472238063629` 等。
- 提示词共 168 个不同片段，13 张含 U+2011 非断行连字符（如 `cream‑greige`、`off‑white`、`border‑free`），解析前必须规范化。
- 重复候选：97 张中 8 对 dHash ≤10/64 经肉眼复核全部是低对比假阳性；最小一对 `144639328256`（密集纹理）与 `467228426259`（近纯米色）距离 6/64 但明显不相关。合成缩放 / JPEG 近重复的 RGB 差 0.2 到 0.8、结构 MAE 0.01，8 对假阳性为 11.4 到 105.3 与 0.78 到 1.11，可用多信号门控区分。
- 本机 Python 3.12.3、Pillow 10.2.0，未装 numpy / opencv / torch；`pip` 联网可用，但本次下载 numpy 曾 ReadTimeoutError；`python3 -m venv` 缺 ensurepip 不可用。

**已确认的决定（2026-12-25）:**
- **阈值口味：宽容。** 客观坏图（损坏、近纯色、黑白约束冲突等）进 `reject`，主观 / 内容相关可疑项进 `review`，不因可疑直接 reject。
- **二期 ML：允许。** 首版不装模型依赖；T9 完成后按 Phase 2 与 T10 下载 ONNX 模型做 CLIP 图文对齐、美学分、OCR 文字 / 水印检测。
- **apply 目录结构：默认两个桶都搬。** `待筛选_<时间戳>/{reject,review}/` 是两个桶；`--verdict reject` 或 `--verdict review` 只搬其中一个桶，另一个桶留在原地。
- **筛选范围：用 CLI 参数指定目录。** `sieve scan <DIR>` 指定扫描目录，`-o` 指定报告输出目录，`sieve apply <report> --dest <DIR>` 指定搬运目标。代码与测试不写死语料路径。
- 默认只读；`apply` 需要 `--yes`，搬运前校验文件实际 SHA-256 与报告一致，只搬不删。
- 配置只有一个来源（代码内置默认值），`sieve.toml` 只做覆盖。
- 提示词缺失或字段解析不到时跳过对应规则，不直接判死。
- 首版只用 Pillow + numpy 的传统视觉指标。
- 依赖与风格对齐 `pic_purge`：Typer + Rich + pytest，中文 README 与 CLI 提示。
- 重复簇只报告，不自动删；代表图取技术质量分最高的一张。

Your next move: 审批 → 从 T1 开始执行。

---

> TL;DR (machine): Medium effort, Low risk, 9 todos across 4 waves, Python 3.12 CLI, Pillow+numpy classic CV, 5 pluggable dimensions, read-only scan + verified-move apply, calibrated on 97 real SD1.5 pattern PNGs (initial 53 + 44 other sizes).

## 调研结论

### 语料与元数据
- 目录 `/home/opencode/oc-project/image-creator/output/`，递归 97 张 PNG：`output/` 70 张（30×1024、20×768、20×512），`output/4/` 13 张 1024×1024，`output/5/` 14 张 1024×1024；3 个 `generations.log`（73 / 13 / 14 行）。
- 每张 PNG 文本块：`prompt`、`seed`、`style`（全部 `sd-portrait`）、`sha256`、`timestamp`。97/97 有 `prompt`。
- `sha256` 字段读自 `image_creator/cli.py:375-392`：先保存无文本块 PNG 到内存字节，取 SHA-256，再嵌入文本块落盘。因此字段值等于文件名后缀，不等于文件字节哈希。实测 97/97 文件哈希与字段不同。**不要拿字段比对文件哈希。**
- `generations.log` 是 TSV（文件名、完整提示词、seed、style、时间戳）。当前 97/97 命中（初始阶段曾 26/53，新生成后补齐）。日志里的提示词是 `gen.last_prompt`（组装后完整版），PNG 里的是原始 base prompt（前缀 / 后缀 / 加权在 `remote.py` 完成）。当前 97/97 两者一致。
- 提示词示例：`flat print, no shadow, no gradients, sparse composition, few large motifs, ample empty negative space, bold oversized motifs, eucalyptus branch, retro color block, dusty blue base, double-layer border, vintage stamp style`。
- 97 张共 168 个不同片段：51 张以 `flat print, no shadow` 起头，46 张以 `no shadow, no gradients` 起头；每张恰好 1 个 `... base` 片段。完整词表见 `.omo/evidence/prompt-vocabulary.md`。

### 肉眼抽检（缩略图总览）
| 现象 | 样本（seed） | 提示词要点 | 可用维度 |
| --- | --- | --- | --- |
| 厚画框包围纯青色 | 175254863895 | `turquoise, greige cream base, geometric thin frame border` | 构图与边框 |
| 灰底抽象图形而非提示词底色 | 172946423827 | `clouds, olive green, off-white base, open layout` | 配色、构图 |
| 暖色提示词但实际赭红 + 青蓝 + 黄 | 165507825670 | `rainbow, warm rust, pale apricot base` | 配色 |
| 提示词要双层边框，画面蓝底一枝尤加利叶 | 168369520651 | `eucalyptus branch, dusty blue base, double-layer border` | 构图与边框 |
| 近纯色 / 极低对比 | 143017312256, 144639328256, 165507825670, 170679468047 | 各类 | 技术质量 |
| 满版密纹但提示词 `sparse, ample empty negative space` | 100451352582, 101573263368, 102140608521, 97665351681, 98774548483 等 | 稀疏构图 | 构图与边框 |
| 新增尺寸近纯色 / 纯色 | 463320055820, 467228426259, 464996401167, 465549918224, 457321152515 | 各类 | 技术质量 |
| 新增尺寸画框 / 画板 | 468570144768, 470809509898 | `border-free` / 各类 | 构图与边框 |
| 新增尺寸非平铺插画 | 451580067840, 472238063629, 473342214162 | 各类 | 构图与边框 |

### 指标基线（用于校准起点）
- luma std（初始 53 张）：`sd-portrait_143017312256` = 7.3，`sd-portrait_165507825670` = 11.1，`sd-portrait_170679468047` = 12.5；正常图多在 30 到 120。
- Laplacian 方差（3×3 核）：58 到 6105；大面积纯色图天然偏低，只能 warn。
- 外环 4px 环 std：`sd-portrait_172946423827` = 7.2，`sd-portrait_143017312256` = 9.7，`sd-portrait_175254863895` = 62.8。
- 上下循环接缝错位比：`sd-portrait_175254863895` = 81.3，`sd-portrait_133230755850` = 34.9。
- 16×16 dHash 256 bit 最近距离 52/256；8×8 dHash 64 bit 初始 53 张最小 12/64、中位 31/64、≤10 配对 0；97 张语料最小 6/64、≤10 配对 8 对，最小一对是 `sd-portrait_144639328256`（1024）与 `sd-portrait_467228426259`（768）。
- 短边 512 归一后 luma std 中位：512 档 50.2，768 档 32.1，1024 档 54.1；768 档整体更低对比。最低 std 为 `463320055820` 3.2、`467228426259` 4.0、`464996401167` 4.8、`465549918224` 4.9、`457321152515` 5.5、`143017312256` 6.6。
- 近纯色判据修正：8 色量化主色占比在近纯色图上只有 0.15 到 0.42，不可用；改用 luma std 加 luma 直方图峰占比（32 bin）。`472894996496`（稀疏单花，512）std 8.7 但峰占比 0.97，不能只凭峰占比误杀。
- dHash 门控数据：8 对 ≤10/64 全部为低对比假阳性（最小对 `144639328256` vs `467228426259`，6/64，RGB 差 11.4，32×32 标准化亮度 MAE 0.85；证据图 `.omo/evidence/dup-pair-min-dhash.png`）；其余候选 RGB 差 11.4 到 105.3、MAE 0.78 到 1.11。合成缩放 50% 与 JPEG q80 近重复：RGB 差 0.2 到 0.8、MAE 0.01。

### 环境
- Python 3.12.3，Pillow 10.2.0；numpy / opencv / imagehash / torch 未装；`pip` 联网可用，但本次 `pip download numpy` 曾出现 `ReadTimeoutError`，依赖安装需重试或换镜像。
- `python3 -m venv` 失败（缺 `ensurepip`），用 `pip install --break-system-packages -e '.[dev]'`；兜底 `PYTHONPATH=src`。
- 既有模式：`pic_purge` 的 Typer + Rich + dry-run + 时间戳目录 + mapping.tsv；`image-creator` 的 `@register` 注册表。

### 人工验证集（2026-12-26）

- 目录：`annotation/` 为唯一冻结标注目录，图片在 `annotation/images/`（只读），标签、报告、文档都在该目录下；说明见 `annotation/README.md`。
- 清单：`annotation/labels.tsv`。good 65（`pattern-sieve/annotation/images/` 64 张 + 标注 good 1 张）、bad 85、review 11（待定，明确不参与二分类）。
- 标签口径：`review` 待定不参与二分类；原文件把 2 行写成 `reviwe`，已归一化为 `review`；原始 `annotation/source-labels/phase1-97.tsv` 是 GB18030 + CRLF，已生成 UTF-8 归一化副本。
- 一期 verdict 基线：good 中 keep 7 / review 58 / reject 0；bad 中 keep 8 / review 71 / reject 6；review 待定中 keep 1 / review 10。
- 重要：`density_mismatch` 在 good 命中 48/65（74%）、bad 47/85（55%），不能当质量标签替代。好消息的 edge_density / laplacian_var 中位数更低，饱和度和 gradient_energy 更高。
- 混杂提示：good 的 64 张 `annotation/images/` 全为 1024×1024，bad 含 1024/768/512 三档；T10 / T11 需在仅 1024 子集上复查，防止把尺寸或批次差异学成质量信号。
- 基线报告：`annotation/docs/validation-merged-161.md`、`annotation/docs/validation-97-labels.md`。

### 基线证据
- `.omo/evidence/baseline-survey.md`
- `.omo/evidence/survey-contact.png`
- `.omo/evidence/survey-new-sizes.png`
- `.omo/evidence/dup-pair-min-dhash.png`
- `.omo/evidence/prompt-vocabulary.md`
- `.omo/evidence/pending-inputs.md`
- `.omo/evidence/sample-52-framed.png`
- `.omo/evidence/sample-35-palette.png`

## 维度设计

首版 T1 到 T9 实现 5 个传统视觉维度。T10 在二期实现已批准的 `semantic` ML 维度，首版只留注册接口与配置约定。

| 维度 | 首版 | 测什么 | 主要指标（具体阈值在 T3 到 T7 校准） | 规则方向 |
| --- | --- | --- | --- | --- |
| `technical` 技术质量 | 是 | 坏图、近纯色、模糊、过曝 / 欠曝、对比度、噪点、透明度 | 解码失败；最小边 / 长宽比；luma 均值与标准差；暗部 / 高光剪切比例；Laplacian 方差；luma 直方图峰占比（32 bin）与 \|luma − median\| ≤ 8 比例；平均饱和度；高频残差 MAD；PNG 带 alpha 时先在白底合成 | 解码失败 / 过小 → fail；近纯色（luma std 低且直方图峰占比高，双条件）→ fail；稀疏单花等合法低对比图不因峰占比高误杀；模糊 / 曝光 / 高噪 → warn |
| `layout` 构图与边框 | 是 | 边框、留白、疏密、接缝、渐变、位置分布 | 外环带边缘能量占比（边框）；内容覆盖率 / 留白率；边缘密度；中心区 / 四角区能量占比；象限能量熵；左右对称相关；四边循环接缝错位比（首尾列 / 行差异比内部相邻差异）；低频渐变能量 | 提示词 `border-free / seamless / open layout` 但有厚框或接缝断裂 → warn（宽容）；`thin/solid/wide/double border` 但无边框 → warn；`sparse / ample negative space` 但边缘密度高 → warn；`centered / medallion` 但中心能量低、`four corner` 但四角能量低 → warn；`no gradients / no shadow` 但渐变能量高 → warn；缺字段跳过 |
| `palette` 配色 | 是 | 主色、底色、黑白与低饱和约束、提示词颜色一致性 | 中位切分量化 6 色及占比；主色 → 命名色（CIELAB 最近邻，词典覆盖提示词颜色词 + 基础色）；背景 / 底色主色；平均饱和度与色度 | `X base` 的底色命名距离过远 → warn；`black and white` 但色度高 → fail；`muted / pastel` 但饱和度高 → warn；提示词列出的颜色全部缺席 → warn |
| `metadata` 元数据 | 是 | 提示词 / seed / 风格 / 内容哈希字段完整性 | `prompt / seed / style / timestamp` 是否存在；文件名是否等于 `<style>_<seed>_<sha8>.png`；文件名中的 style / seed 是否与文本块一致；`generations.log` 是否可回填完整提示词；记录真实文件 SHA-256 | 缺 prompt → warn（提示词规则自动跳过）；文件名或 style / seed 与文本块不一致 → warn；**不拿 `sha256` 字段比对文件字节哈希** |
| `duplicates` 重复 | 是 | 精确重复与近重复簇 | 文件 SHA-256 精确分组；8×8 dHash 64 bit ≤ 阈值生成候选；候选再过平均 RGB 差与 32×32 标准化亮度 MAE 门控（起点 10 与 0.15，按校准调整）；簇成员、两两距离、代表图（技术质量分最高） | 通过全部门控才成簇 → warn；dHash 只做候选生成；只报告，不自动删 |
| `semantic` 语义 / 美学 / OCR | 否（T10 已实现，默认 `semantic.enabled=false`） | CLIP 图文相似度、美学分、文字 / 水印检测 | 可选依赖的 ONNX 模型，独立模块 + `@register("semantic")`，`enabled=false`，子开关 `clip_enabled / aesthetic_enabled / ocr_enabled` 默认 true / true / true（美学已校准，OCR 实验性，全部 flag 默认 info） | 不改首版依赖与安装体积；模型经 `sieve models fetch` 下载到本地缓存并校验哈希；美学 AUC 0.906 后默认启用且参与 verdict（< 3.5 reject，3.5–4.5 review）；CLIP 相似度实测弱（AUC 0.554），只记 info；OCR 实验性开启不改 verdict；NSFW 不纳入首轮 |

### 提示词字段
`PromptFields`：
- `motif: list[str]`，如 `eucalyptus branch`、`clouds`
- `colors: list[str]`，如 `warm rust`
- `base: str | None`，如 `dusty blue`
- `layout: list[str]`，如 `double-layer border`、`sparse composition`、`seamless repeat`、`centered composition`
- `style: list[str]`，如 `flat print`、`vintage stamp style`
- `raw_extra: list[str]`，未识别的片段原样保留，不猜

提示词来源优先级：`generations.log` 的完整提示词（若命中该文件）高于 PNG 内嵌 base prompt；来源记录在 `PromptMeta.prompt_source`。只解析可测量的版式与配色词；母题词只写入报告供后续 ML 使用，不作为传统视觉规则。

- 规范化：先 strip，连字符 U+2010 到 U+2015 统一替换为 ASCII `-`，再按逗号切段；否则 `cream‑greige`、`border‑free` 等 13 张的片段会漏匹配。
- 词表实测 97 张共 168 个不同片段，每张恰好 1 个 `... base` 片段（97/97）。词表数据集中放 `prompt_terms.py`，解析逻辑放 `prompt_meta.py`。
- 解析性质：每个逗号片段必须落入且只落入一个字段（`motif / colors / base / layout / style` 之一或 `raw_extra`），不允许静默丢弃；测试按此性质断言并输出归类覆盖表。

### 指标计算约定
- 先统一到短边 512 的灰度图（LANCZOS）再算 Laplacian、边缘、对称与接缝；调色板在短边 256 的 RGB 图上量化。
- 连接块 / 象限类指标在 64×64 网格上二值化后计算，避免纯 Python 逐像素扫描；纯 numpy 实现，不引入 opencv / scipy。
- 所有分数写入 `DimensionResult.measures`，所有判定通过 `Flag` 输出，规则不做隐式判定。

## Scope

### Must have
- 递归扫描任意目录（由 CLI 参数指定），支持 png / jpg / jpeg / webp / bmp / tiff，跳过软链与损坏文件并记 warning。
- 从 PNG 文本块读取 `prompt / seed / style / sha256 / timestamp`；缺失时用同目录 `generations.log` 回填完整提示词，记录 `prompt_source`。
- 提示词解析为 `motif / colors / base / layout / style` 字段，未知片段进 `raw_extra`。
- 5 个首版维度模块可独立启停，`@register` 自动注册，新增维度不改主流程。
- `sieve scan <DIR>`：只读；输出 `report.json`、`report.tsv`、自包含 `review.html` 与 Rich 汇总。
- `sieve apply <report> --dest <DIR> [--yes]`：默认两桶都搬，`--verdict` 只搬一个桶；搬运前校验文件实际 SHA-256；写 `mapping.tsv`。
- `sieve.toml` 只做默认阈值的覆盖，未知键 / 未知维度报错；报告记录 `config_hash`。
- 全量 pytest 测试 + 真实 97 张语料（含新增 768 / 512 尺寸）校准证据 + 中文 README 与 AGENTS.md。

### Must NOT have
- 不删除、不改名、不修改源图片；`scan` 绝不写源目录。
- 首版不安装、不下载、不加载 GPU / torch / ONNX 模型或远程 SD 服务；模型只在 T10 二期按需下载。
- 首版不做 CLIP / 美学预测 / OCR / NSFW；不做母题语义识别。
- 不自动合并或删除重复项；只报告簇；不把 dHash 单独作为近重复判定依据。
- 不支持 GUI；不做数据库 / 服务端 / 守护进程。
- 不修改 `image-creator` 或 `pic_purge` 的任何文件。
- 不因缺提示词直接 reject；降级为通用规则。
- 不在代码和测试里硬编码语料路径（`/home/opencode/oc-project/image-creator/output` 只出现在文档示例与证据里）。
- 不把图片字节或完整提示词外发到任何网络服务；二期模型下载只从用户指定源拉取模型文件。

## 领域模型与架构

```
PromptMeta
  prompt_base / prompt_full: str | None
  prompt_source: "log" | "png" | "none"
  fields: PromptFields
  seed / style / timestamp / content_sha256: str | None

Flag
  dimension: str
  code: str            # 如 "near_uniform"、"border_missing"、"base_mismatch"
  level: "fail" | "warn"
  reason: str          # 可直接展示的中文理由
  evidence: dict[str, float | str | bool]   # 实测值 + 阈值，一步可追溯

DimensionResult
  dimension: str
  measures: dict[str, float]
  flags: list[Flag]
  artifacts: dict[str, object]   # 维度内部签名（dHash hex、32×32 亮度签名等），供 finish_batch 使用，不直接写入报告

ImageRecord
  path / rel_path: Path
  sha256: str          # 实际文件字节哈希
  width / height: int
  meta: PromptMeta
  results: list[DimensionResult]
  verdict: Verdict     # keep | review | reject

Dimension(Protocol)
  name: str
  measure(path, image, meta, config) -> DimensionResult       # 每张图；image 为 None 时跳过视觉计算
  finish_batch(records, config) -> dict[Path, list[Flag]]    # 可选；跨图维度（duplicates）追加 flag
DIMENSIONS: dict[str, Dimension]   # @register("technical") 自动登记
```

- **判定聚合**：任一 `fail` → `reject`；否则任一 `warn` → `review`；否则 `keep`。维度可通过配置 `enabled = false` 关闭。
- **扫描流水线**：`scanner` 收集文件与元数据 → 逐张解码 → 按启用维度调用 `measure` → 有 `finish_batch` 的维度追加跨图 flag（`duplicates`）→ `aggregate_verdict` → 报告。解码失败时 `technical` 产出 `decode_failed` fail，其余视觉维度跳过，CLI 不崩溃。
- **配置单一来源**：每个维度的 `DEFAULT_CONFIG` 在代码里；用户 `sieve.toml` 只写覆盖项；`--config` 读到未知键或未知维度名直接报错退出（防拼写错误静默失效）。`--print-config` 打印合并结果与哈希，报告记录应用后的配置与 `config_hash`。

  覆盖示例（数值仅示意，最终值在 T3 到 T7 校准后写入模块 `DEFAULT_CONFIG`）：

  ```toml
  [technical]
  enabled = true
  luma_std_fail = 8.0
  hist_peak_fail = 0.45

  [layout]
  enabled = true

  [duplicates]
  enabled = true
  dhash_max = 10
  color_delta_max = 10.0
  zmad_max = 0.15
  ```
- **报告 schema**：含 `schema_version`、`tool_version`、`root`、`config_hash`、`config`、`images`。`report.tsv` 一行一张：路径、verdict、命中的维度与 code、各维度关键 measure。
- **review.html**：单文件自包含，缩略图以 160px JPEG quality 70 的 base64 内嵌，不访问网络；按 verdict 和 flag 数排序，卡片显示缩略图、文件名、verdict、每条 flag 的中文理由与 evidence；原生 JS 做维度 / verdict 过滤。超过 2000 张时默认只内嵌 reject 与 review，可在配置中改。
- **安全边界**：`scan` 不允许把 `-o` 输出目录放进被扫描根目录内部，避免污染源目录；`apply` 读报告后先校验文件实际 SHA-256 与报告一致，再移动；只调用 `shutil.move`，目标重名加序号，不覆盖；不出现 `unlink / rmtree / os.remove`。
- **可复现**：遍历排序稳定，量化 / 聚类用固定参数，同一输入同一配置产出内容一致的 JSON（时间戳只放总运行元信息，不参与图片记录）。

### 文件结构
```
pattern-sieve/
├── pyproject.toml
├── README.md
├── AGENTS.md
├── .gitignore                   # sieve-out/ 待筛选_*/ __pycache__/ .pytest_cache/ *.egg-info/
├── src/pattern_sieve/
│   ├── __init__.py              # __version__
│   ├── cli.py                   # Typer: scan / apply
│   ├── scanner.py               # 发现图片、读 PNG 文本块、回填 generations.log、算文件 SHA-256
│   ├── model.py                 # PromptMeta / Flag / DimensionResult / ImageRecord / Verdict / 聚合
│   ├── prompt_meta.py           # 提示词规范化与解析 → PromptFields（未知片段保留）
│   ├── prompt_terms.py          # 版式 / 配色 / 风格词表数据（实测 168 片段整理）
│   ├── palette_names.py         # 命名色词典（提示词颜色词 + 基础色）→ sRGB / Lab
│   ├── config.py                # 默认配置合并、TOML 校验、配置哈希、--print-config
│   ├── dimensions/__init__.py   # 注册表 + pkgutil 自动导入
│   ├── dimensions/technical.py
│   ├── dimensions/layout.py
│   ├── dimensions/palette.py
│   ├── dimensions/metadata.py
│   ├── dimensions/duplicates.py
│   ├── report.py                # report.json / report.tsv / review.html
│   └── mover.py                 # apply：哈希校验 + 搬运 + mapping.tsv
└── tests/
    ├── fixtures.py              # Pillow 合成图工厂（带 / 不带 PNG 文本块）
    ├── test_scanner.py
    ├── test_prompt_meta.py
    ├── test_technical.py
    ├── test_layout.py
    ├── test_palette.py
    ├── test_metadata.py
    ├── test_duplicates.py
    ├── test_config.py
    ├── test_report.py
    ├── test_cli.py
    └── test_e2e.py
```

### CLI 形状
```bash
sieve scan DIR                      # 只读；默认输出 ./sieve-out/{report.json,report.tsv,review.html}
sieve scan DIR -o OUT --config sieve.toml --only-failed
sieve scan DIR --print-config       # 打印合并后的有效配置与 config_hash，不写报告
sieve apply OUT/report.json --dest DIR              # dry-run，列出将要搬动的文件
sieve apply OUT/report.json --dest DIR --yes        # 校验哈希后搬运 reject 与 review 两个桶
sieve apply OUT/report.json --dest DIR --verdict review --yes   # 只搬 review 这一个桶
```

- **两个桶**指 `待筛选_<时间戳>/reject/` 与 `待筛选_<时间戳>/review/` 两个子目录。默认 `--verdict both` 两桶都搬；`--verdict reject` 或 `--verdict review` 只搬其中一个桶，另一个桶的图片留在原地。
- **目录都由参数指定**：扫描目录是 `sieve scan` 的位置参数，报告输出是 `-o`，搬运目标是 `--dest`。代码不读取任何写死路径。

## Verification strategy
- Test decision: TDD。每个维度先写失败测试再实现；`tests/fixtures.py` 用 Pillow 现场生成合成图（纯色、模糊图、边框图、无缝与断缝图、渐变图、配色图、近重复对、带 / 不带文本块、损坏文件）。
- Evidence: `.omo/evidence/task-<N>-pattern-sieve.log`，外加 `.omo/evidence/calibration.md`（各指标分布、选定阈值、被命中样本编号）。
- **真实语料验证（不是单测替代）**：每个维度落地后对 97 张实图（含新增尺寸）跑一遍，打开 `review.html` 或查看单张样本，确认 flag 与肉眼判断一致。阈值错了改规则，不能跳过或硬编码样本编号。
- **只读不变量**：扫描前后对源目录做文件列表 + 文件字节 SHA-256 清单比对，必须完全一致。
- **可重复性**：同一输入同一配置跑两次，`report.json` 中 `images` 部分字节一致（忽略顶层生成时间）。
- **新尺寸不回归**：T3 到 T5 的真实语料核对分别看 1024 / 768 / 512 三档，确认没有因缩放导致的系统性误报；阈值全局一致，不按尺寸分叉。

## Execution strategy

### 并行波次
- **Wave 1**：T1 脚手架 → T2 扫描 / 元数据 / 提示词解析（关键路径）。
- **Wave 2**：T3 technical ∥ T4 layout ∥ T5 palette ∥ T6 metadata ∥ T7 duplicates。五个维度各写自己的 `dimensions/<name>.py` 与 `tests/test_<name>.py`，文件互不重叠；注册表用自动发现，不改共享文件。
- **Wave 3**：T8 配置聚合、verdict、报告、review.html 与 `scan` CLI（依赖全部维度）。
- **Wave 4**：T9 `apply` 安全搬运、真实语料校准、E2E 与文档。

### 依赖矩阵
| Todo | 依赖 | 阻塞 | 可并行 |
| --- | --- | --- | --- |
| T1 | — | T2 | — |
| T2 | T1 | T3,T4,T5,T6,T7 | — |
| T3 | T2 | T8 | T4,T5,T6,T7 |
| T4 | T2 | T8 | T3,T5,T6,T7 |
| T5 | T2 | T8 | T3,T4,T6,T7 |
| T6 | T2 | T8 | T3,T4,T5,T7 |
| T7 | T2 | T8 | T3,T4,T5,T6 |
| T8 | T3,T4,T5,T6,T7 | T9 | — |
| T9 | T8 | F1 到 F4 | — |
| T10 | T9、F1 到 F4 | — | — |
| T11 | T9 | — | T10 |
| T12 | T9（可选读取 T10 measures） | — | T11 |
| T13 | T10、T11、T12 | — | — |

### 共享写入与隔离
- T3 到 T7 各自只写 `dimensions/<name>.py` 与 `tests/test_<name>.py`；不碰 `config.py`、`report.py`、`model.py`、`dimensions/__init__.py`。
- 各维度默认阈值放各自模块的 `DEFAULT_CONFIG`，T8 汇总合并，不并行编辑同一配置文件。

## Todos
> Implementation + Test = ONE todo. Never separate.

- [x] 1. 脚手架：git init、pyproject、依赖、包骨架、夹具工厂
  What to do / Must NOT do: `git init`；写 `pyproject.toml`（`requires-python >= 3.11`；依赖 `pillow`、`numpy`、`typer`、`rich`；dev 依赖 `pytest`；`[project.scripts] sieve = "pattern_sieve.cli:main"`）；用 `pip install --break-system-packages -e '.[dev]'` 安装，超时则加 `--timeout 120 --retries 5`，或换 `-i` 镜像 / 本地 wheel；建 `src/pattern_sieve/` 骨架与 `tests/`；`tests/fixtures.py` 提供 Pillow 合成图工厂（纯色、棋盘、高斯模糊、粗边框、无缝平铺、断缝、渐变、指定主色、近重复对、`PngInfo` 文本块、损坏文件）；`cli.py` 先支持 `--version` 与 `scan/apply --help`；写 `.gitignore`。Must NOT 引入 torch / opencv / scipy / 模型权重；Must NOT 修改 image-creator 或 pic_purge。
  Parallelization: Wave 1 | Blocked by: — | Blocks: T2
  Acceptance criteria: `python3 -m pytest` 退出 0；`sieve --version` 输出 `0.1.0`；`python3 -c "import pattern_sieve"` 成功；`git status` 干净（提交后）。
  QA scenarios: `sieve --version` → exit 0；`sieve scan --help` 列出 option；夹具工厂生成的各类图片能被 Pillow 重新打开。
  Commit: Y | chore: scaffold pattern-sieve project

- [x] 2. 扫描、元数据读取与提示词解析
  What to do / Must NOT do: 写测试后实现。`scanner.py`：`scan_images(root, extensions, recursive=True) -> list[Path]`（排序、跳过软链与损坏文件并记 warning）；`read_metadata(path) -> RawMeta`（读 PNG `tEXt` 的 `prompt / seed / style / sha256 / timestamp`；缺失字段时在同目录 `generations.log` 按文件名回填完整提示词；记录 `prompt_source`；计算文件实际 SHA-256）；`prompt_terms.py` 放词表数据；`prompt_meta.py`：`parse_prompt(text) -> PromptFields`，先规范化连字符（U+2010 到 U+2015 → `-`）再按逗号切段，用词表拆出 `motif / colors / base / layout / style`，未识别片段进 `raw_extra`，不猜，任何片段不得丢弃；`model.py` 定义类型与 `aggregate_verdict(results) -> Verdict`。`ImageRecord.meta.content_sha256` 保存文本块里的 `sha256` 字段，`ImageRecord.sha256` 保存文件实际哈希，两者分开。Must NOT 把 `content_sha256` 与文件哈希比较并报错；Must NOT 因缺提示词抛错；Must NOT 在该步计算视觉指标。
  Parallelization: Wave 1 | Blocked by: T1 | Blocks: T3,T4,T5,T6,T7
  Acceptance criteria: `python3 -m pytest tests/test_scanner.py tests/test_prompt_meta.py` 全过。对真实语料跑扫描脚本：97 张全部识别，97/97 `prompt_source` 非 `none`，97/97 有 `prompt_full`（来自 log）；168 个不同片段全部归类（`motif / colors / base / layout / style` 或 `raw_extra`），无丢弃；各字段非空比例写到证据日志。
  QA scenarios: 合成 PNG 带 5 个文本块 → 字段齐全；无文本块 JPG → prompt 为空、source=none、不报错；只有 `generations.log` 的图 → `prompt_full` 回填；`output/4/` 子目录使用自己的 `generations.log`；损坏文件 → 跳过并记 warning；真实目录 → 97 张、顺序稳定；`sd-portrait_168369520651` 与 `sd-portrait_175254863895` 的 prompt 解析出 `base`、`layout` 字段；U+2011 变体 `cream‑greige base` / `border‑free seamless repeat` 与 ASCII 版本解析一致；每张恰好 1 个 base 字段（97/97）；任意片段都不丢失。
  Commit: Y | feat(scanner): scan images, read SD metadata, parse prompt fields

- [x] 3. `technical` 维度：技术质量
  What to do / Must NOT do: 写测试后实现 `dimensions/technical.py`，`@register("technical")`。指标：解码失败、最小边、长宽比、luma mean / std、暗部剪切（≤8）与高光剪切（≥247）比例、Laplacian 方差（3×3 核 `[0,1,0; 1,-4,1; 0,1,0]`）、luma 直方图峰占比（32 bin）与 |luma − median| ≤ 8 比例、HSV 平均饱和度、高频残差 MAD（luma 与 3×3 均值模糊之差的 median absolute deviation）。PNG 带 alpha 时先在白底合成再算。规则：解码失败 / 过小 → fail；近纯色用「luma std 低 且 直方图峰占比高」双条件 → fail；`472894996496` 这类合法稀疏图 std 8.7、峰占比 0.97，不能只凭峰值误杀；模糊 / 曝光 / 高噪 → warn。默认阈值写在模块 `DEFAULT_CONFIG` 并在真实 97 张上校准；分布与命中记录写入 `.omo/evidence/calibration.md`。Must NOT 仅凭 Laplacian 低直接 fail（大面积纯色图的正常特征）；Must NOT 写死 1024 尺寸阈值（统一先缩到短边 512）。
  Parallelization: Wave 2 | Blocked by: T2 | Blocks: T8 | Can parallelize with: T4,T5,T6,T7
  Acceptance criteria: `python3 -m pytest tests/test_technical.py` 全过；真实语料命中 `sd-portrait_143017312256` 与新尺寸 `463320055820` / `467228426259` / `464996401167` / `465549918224` / `457321152515` 等 near_uniform fail（6 张）；`165507825670` / `170679468047` / `472894996496` 等命中 low_contrast warn（不升级为 fail）；`144639328256` 由 layout / palette 命中；打开 `review.html` 或单张样本肉眼复核一致；不出现大面积误杀（正常图 ≤ 个位数命中并可解释）。
  QA scenarios: 纯色图 → 近纯色 fail；锐利棋盘与其高斯模糊版本 → 模糊分显著下降；全白 / 全黑 → 曝光 warn；带 alpha 的透明 PNG → 白底合成后正常计算；损坏文件 → 记录 decode 失败；真实 97 张按 512 / 768 / 1024 分档核对 → 命中集与肉眼一致；合法稀疏单花 `472894996496` 不误杀。
  Commit: Y | feat(technical): add technical quality dimension

- [x] 4. `layout` 维度：构图、边框、接缝与位置
  What to do / Must NOT do: 写测试后实现 `dimensions/layout.py`，`@register("layout")`。指标：外环带边缘能量占比（外环 4% 带梯度能量 / 全图，边框检测）、内容覆盖率 / 留白率、边缘密度、中心区（中央 40% 面积）与四角区能量占比、象限能量熵、左右对称相关、上下 / 左右循环接缝错位比（首尾列或行平均差 / 内部相邻列或行平均差）、低频渐变能量（8×8 降采样后的变化幅度）。提示词感知规则：`border-free / seamless / open layout` 对照边框与接缝；`thin / solid / wide / double border` 对照边框检测；`sparse / ample negative space` 对照边缘密度与留白；`centered / medallion` 对照中心能量，`four corner` 对照四角能量，`scattered` 对照象限分散度；`no gradients / no shadow` 对照渐变能量。缺字段跳过对应规则。阈值校准并写入 `calibration.md`。Must NOT 宣称识别母题；Must NOT 对缺 prompt 的图套用版式对照项；layout 的所有对照类 flag 默认 warn（与宽容一致），不产生 fail。
  Parallelization: Wave 2 | Blocked by: T2 | Blocks: T8 | Can parallelize with: T3,T5,T6,T7
  Acceptance criteria: `python3 -m pytest tests/test_layout.py` 全过；真实语料命中 `sd-portrait_175254863895`（厚框）、`sd-portrait_168369520651`（提示词要双层边框但无框），以及新尺寸 `468570144768` / `470809509898`（画板 / 画框）；满版密纹对照 `sparse` 的样本出现 warn；512 / 768 / 1024 三档分别核对；命中编号记录在 `calibration.md`。
  QA scenarios: 合成粗边框方形 → 边框 flag；无缝平铺图与边缘断开的图 → 接缝指标区分；纯色中央矩形与满版纹理 → 留白 / 密度区分；水平渐变图 → 渐变能量 flag；提示词只有 `border-free` 的满版图 → 命中；无 prompt 图 → 不出现 prompt 相关 flag。
  Commit: Y | feat(layout): add layout, border, seam and position dimension

- [x] 5. `palette` 维度：配色与提示词颜色一致性
  What to do / Must NOT do: 写测试后实现 `palette_names.py`（命名色表：提示词出现的 cream / oat / greige / dusty blue / terracotta / mint green / warm rust / charcoal / peach / ivory / sand 等 + 基础色，映射到 sRGB 与 CIELAB）与 `dimensions/palette.py`，`@register("palette")`。指标：中位切分量化 6 色的主色与占比（在短边 256 图上，固定参数）、每色最近命名色与 CIELAB 距离、背景 / 底色主色、平均饱和度与色度。规则：`X base` 的底色命名距离过远 → warn；`black and white` 但色度高 → fail；`muted / pastel` 但饱和度高 → warn；提示词明确列出的颜色全部缺席 → warn。Must NOT 用全局"好看"标准判配色；每条 flag 必须引用提示词字段或数值；未知颜色词进 `raw_extra` 不触发规则。阈值校准并写入 `calibration.md`。
  Parallelization: Wave 2 | Blocked by: T2 | Blocks: T8 | Can parallelize with: T3,T4,T6,T7
  Acceptance criteria: `python3 -m pytest tests/test_palette.py` 全过；真实语料命中 `sd-portrait_172946423827`（灰底对照 `off-white base`）与 `sd-portrait_165507825670`（实际青蓝 / 黄对照暖色提示词）；彩色图配 `black and white` 提示词的合成用例 fail；命中编号记录；512 / 768 / 1024 三档无系统性偏差。
  QA scenarios: 合成米色底图 + `cream base` → 通过；蓝底图 + `cream base` → 命中；高饱和图 + `black and white` → fail；`muted` + 高饱和图 → warn；未知颜色词 prompt → 跳过；无 prompt → 跳过对照。
  Commit: Y | feat(palette): add palette and prompt color dimension

- [x] 6. `metadata` 维度：元数据与文件名一致性
  What to do / Must NOT do: 写测试后实现 `dimensions/metadata.py`，`@register("metadata")`。检查：`prompt / seed / style / timestamp` 是否存在（缺 prompt → warn，其他缺 → warn）；文件名是否等于 `<style>_<seed>_<content_sha[:8]>.png`（不一致 → warn）；文件名中的 style / seed 是否与文本块一致（不一致 → warn）；`generations.log` 回填是否成功记录在 `prompt_source`。**不比对 `content_sha256` 与文件实际 SHA-256**，这一点在代码注释与 README 里写清楚原因。Must NOT 产生文件级 fail，除非实现遇到不可归类的元数据矛盾（默认全部 warn）。
  Parallelization: Wave 2 | Blocked by: T2 | Blocks: T8 | Can parallelize with: T3,T4,T5,T7
  Acceptance criteria: `python3 -m pytest tests/test_metadata.py` 全过；真实语料 97 张的元数据维度全部通过（若有不一致，列出编号与原因）；合成改文件名、改 seed 字段、缺 prompt 的样例分别命中对应 warn。
  QA scenarios: 正常真图 → 无 flag；复制并重命名文件 → 文件名不一致 warn；把文本块 seed 改成别的值 → seed 不一致 warn；无 prompt 图 → warn；`content_sha256` 与文件哈希不同 → 无 flag。
  Commit: Y | feat(metadata): add metadata consistency dimension

- [x] 7. `duplicates` 维度：重复与近重复簇
  What to do / Must NOT do: 写测试后实现 `dimensions/duplicates.py`，`@register("duplicates")`。每张图在 `measure` 里计算文件 SHA-256、8×8 dHash 64 bit（9×8 灰度 LANCZOS 后相邻像素比较）、32×32 标准化亮度签名与平均 RGB，签名放 `DimensionResult.artifacts`。跨图逻辑放 `finish_batch(records, config)`：SHA-256 精确分组；dHash 汉明距离 ≤ 阈值生成候选；候选再过两道门控：平均 RGB 欧氏距离 ≤ `color_delta_max` 且 32×32 标准化亮度签名 MAE ≤ `zmad_max`（起点 10 与 0.15，按校准调整）；全部通过才成簇，簇大小 > 1 → warn。输出簇成员、两两距离、两道门控数值、代表图（引用 technical 分数；technical 未启用时取文件名序第一张）。默认阈值写进 `DEFAULT_CONFIG`。Must NOT 仅凭 dHash 成簇；Must NOT 自动删除或移动任何文件；Must NOT 因重复簇把成员判成 fail；Must NOT 读入整像素图做全量两两比较。
  Parallelization: Wave 2 | Blocked by: T2 | Blocks: T8 | Can parallelize with: T3,T4,T5,T6
  Acceptance criteria: `python3 -m pytest tests/test_duplicates.py` 全过；真实 97 张：dHash 候选 8 对，全部被门控拒绝（实测最小 RGB 差 11.4、MAE 0.78；假阳性对 `144639328256` vs `467228426259` 不同簇），最终 0 簇；合成缩放 50% 与 JPEG q80 近重复通过门控（RGB 差 0.2 到 0.8、MAE 0.01）并同簇；初始 53 张子集 0 候选；两张无关图不同簇。
  QA scenarios: 精确相同文件 → 同簇；缩放 50% / JPEG q80 副本 → 同簇（dHash、RGB 差、MAE 全部过门控）；无关图 → 不同簇；真实假阳性对 `144639328256` vs `467228426259` → 不同簇；真实 97 张 → 最终 0 簇；阈值调小后候选减少并可全部消失。
  Commit: Y | feat(duplicates): add exact and dHash duplicate clustering

- [x] 8. 配置聚合、报告、review.html 与 `scan` CLI
  What to do / Must NOT do: 写测试后实现 `config.py`（合并全部维度 `DEFAULT_CONFIG` 与 `--config` TOML 覆盖；未知键 / 未知维度报错退出 2；输出有效配置与 SHA-256 哈希）、`report.py`（`report.json` 含 schema_version / tool_version / root / config_hash / config / images；`report.tsv` 一行一张；`review.html` 自包含，base64 160px JPEG 70 缩略图，按 verdict 与 flag 数排序，显示理由与 evidence，原生 JS 过滤，>2000 张默认只内嵌 reject + review）、`cli.py` 的 `scan` 子命令（`-o/--out` 默认 `./sieve-out`，`--config`、`--only-failed`、`--print-config`、`--quiet`；Rich 汇总：总数、三态计数、各维度命中数、Top 可疑文件；输出目录若位于扫描根目录内部则报错退出 2）。流水线按维度 `enabled` 过滤；解码失败时 `technical` 记 fail、其余视觉维度跳过；全部 `measure` 完成后调用各维度 `finish_batch(records, config)` 追加跨图 flag，再聚合 verdict 并写报告。Must NOT 在 `scan` 中搬运或改写源文件；Must NOT 访问网络；Must NOT 让损坏图导致 CLI 崩溃。
  Parallelization: Wave 3 | Blocked by: T3,T4,T5,T6,T7 | Blocks: T9
  Acceptance criteria: `python3 -m pytest tests/test_config.py tests/test_report.py tests/test_cli.py` 全过；真实语料 `sieve scan /home/opencode/oc-project/image-creator/output -o /tmp/sieve-real` 退出 0，生成三份文件；扫描前后源目录文件哈希清单一致；`review.html` 离线打开可见缩略图与 flag 理由。
  QA scenarios: 夹具目录 4 张 → 汇总计数正确；夹具含损坏图 → CLI 不崩溃，该图 reject；夹具含近重复对 → duplicates 的 finish_batch flag 出现在报告里；`report.json` 可被 `json.load` 解析且每张有 verdict 与 flags；同一输入跑两次 images 部分一致；`--config` 改阈值后结论变化；未知配置键 → exit 2；`-o` 指向源目录内部 → exit 2；`--only-failed` 只列 reject / review；`--print-config` 打印配置且不写报告；真实语料端到端通过。
  Commit: Y | feat(cli): add config, reports, review sheet and scan command

- [x] 9. `apply` 安全搬运、真实语料校准、E2E 与文档
  What to do / Must NOT do: 写测试后实现 `mover.py` 与 `apply` 子命令：读 `report.json`，对每张待搬图重新计算文件 SHA-256，与报告不一致则跳过并记录 drift；按 verdict 把 `reject` / `review` 搬进 `<dest>/待筛选_<时间戳>/{reject,review}/`，同名冲突加 `-1`、`-2` 后缀不覆盖；写 `mapping.tsv`（原路径、目标路径、verdict、dimension、code、reason）；默认 dry-run 只打印移动计划，`--yes` 才动文件；默认 `--verdict both` 两桶都搬，`--verdict reject` 或 `--verdict review` 只搬其中一个桶、另一桶留原地；源文件已不存在则跳过并记录。对真实 97 张做全量校准，更新各维度默认阈值并写 `.omo/evidence/calibration.md`。写 `README.md`（中文：安装、快速开始、维度表、配置说明、review.html 说明、安全边界）与 `AGENTS.md`。Must NOT 删除任何文件；Must NOT 搬 `keep`；Must NOT 覆盖已有文件；Must NOT 对真实源目录执行 `--yes`（只在副本上做 E2E）。
  Parallelization: Wave 4 | Blocked by: T8 | Blocks: F1 到 F4
  Acceptance criteria: `python3 -m pytest` 全绿；真实语料的**副本**上 `apply --yes` 后：keep 原地不动，reject / review 进桶，`mapping.tsv` 行数等于搬动文件数，文件哈希不变；真实源目录始终未被写入；README 命令可复制执行；`calibration.md` 含各维度分布与阈值依据。
  QA scenarios: 干跑 `apply` → 0 文件移动；`--yes` → 分桶与 mapping 正确；篡改副本中一张图后 `apply` → 该图被跳过并记 drift；同名冲突 → 序号后缀；源文件缺失 → 跳过并记录；对真实源目录跑 `scan` → 前后哈希清单一致。
  Commit: Y | feat(apply): safe verified moves, calibrate thresholds, add docs

- [x] 10. （二期可选，已批准）模型管理、`semantic` 维度与 ML 验收
  What to do / Must NOT do: 先给 `Dimension` / `pipeline` 增加可选 `measure_batch(items, config)` 钩子（按 `semantic.batch_size` 默认 4 分组，其他维度仍走 `measure`），再做 `models.py`、`dimensions/semantic.py`、`sieve models fetch / list / verify`、可选 extras `clip` 与 `ocr`（`ml` 为伞形 extra）、`pytest -m ml`。模型清单随包发布 `src/pattern_sieve/model_manifest.json`，固定 model id、kind、source URL、revision、filename、SHA-256、size、license、embedding_dim、preprocess、tokenizer 文件；`--mirror` / `--model-dir` 只改下载基址不改哈希；下载用临时文件 + 原子重命名 + 文件锁，坏包不落盘。模型调查在 97 张语料 + 人工验证集（`annotation/labels.tsv`：150 张二分类 good 65 / bad 85，11 张 pending 排除）上比较 CLIP ViT-B/32 与 ViT-B/16 的 fp32 / int8，评估标签 AUC / Spearman（含 bootstrap 95% CI，stratified 5-fold 可选）、`172946423827` 与 `165507825670` 方向、磁盘、内存与耗时，并在仅 1024×1024 子集复查以控制尺寸 / 批次混杂。用户已确认**精度优先**：优先选标签 AUC 最高且重复稳定的组合；只有 AUC 差距在 0.01 以内时才用 int8 / 更小模型省资源；资源数据照常记录。`semantic` 默认 `enabled=false`，子开关 `clip_enabled=true`、`aesthetic_enabled=true`（校准 AUC 0.906 后开启）、`ocr_enabled=true`（实验性）；`aesthetic_affects_verdict=true`（<3.5 直接 reject，3.5–4.5 review），clip / ocr 的 `affects_verdict` 仍 false 记 info。CLIP 文本支持 `full / stripped / structured` 三种模式并记录 caption 模板；按 tokenizer 计算 token 数并检测 77 token 截断；除 cosine 外提供批次内百分位与 z-score（批次样本 < 10 时跳过并标记），支持 `threshold_mode = "absolute" | "percentile"`。美学头必须与所选 CLIP 的 embedding_dim 匹配；用 150 张二分类验证集算方向与 AUC / Spearman（bootstrap 95% CI），方向正确且 AUC ≥ 0.65（阈值暂定，报告 CI）才启用，默认关闭，启用仅 warn；11 张 pending 不参与。OCR 实验性开启：用最小文本框面积比、最小置信度与最少字符数过滤，文本片段截断后写 evidence，懒加载，独立 `ocr` extra；`sieve models fetch` 一并拉取 OCR 模型（可 `--only clip|ocr`）；完成后在 161 张验证集上跑 OCR 实验，输出命中数、片段、置信度 / 面积分布、与 good / bad / pending 标签交叉、运行时间与峰值内存，写入 `annotation/docs/ocr-experiment.md`；未装 `ocr` extra 且 `ocr_enabled=true` 时中文提示安装 `pattern-sieve[ocr]` 或设 `ocr_enabled=false` 并退出 2。NSFW 不实现首轮。给 `Level` 增加 `info`，semantic 各子项支持 `affects_verdict`。单张推理异常隔离为 `semantic_inference_failed` warn，不崩溃；解码失败图跳过 semantic。文本 embedding 按唯一 prompt 缓存，session 复用，`intra_op_num_threads` 可配，仅 CPUExecutionProvider。记录 97 + 64 张 CLIP-only 耗时与峰值内存，目标 97 张 ≤ 120 秒与 ≤ 1.5GB，超出切 int8 或记录偏差。下载只拉模型文件，不上传任何图片或提示词。Must NOT 让默认安装或默认 pytest 依赖模型 / 网络；Must NOT 在 `enabled=false` 时加载模型；Must NOT 自动下载或自动安装。详细设计见 Phase 2 一节。
  Parallelization: Phase 2，F1 到 F4 之后 | Blocked by: T9 | Blocks: —
  Acceptance criteria: 默认 `pytest` 全绿且不联网；缺依赖 / 缺模型 / 哈希不符 / embedding_dim 不匹配报中文错误 exit 2；`pytest -m ml` 在模型已缓存时通过；在 97 张 + 64 张 good 上产出相似度、选型对比、耗时与峰值内存；验证集报告 AUC / Spearman 与 bootstrap 95% CI，并附 1024-only 子集结果；11 张 pending 不计入二分类指标；CLIP 相似度实测 AUC 0.554（1024-only 0.436），`sd-portrait_165507825670` 0.2831、`sd-portrait_172946423827` 0.2569 不低于 good 中位 0.258，记录数值并只作 info；美学分 AUC 0.906（1024-only 0.878），阈值 4.5；batch=4 与单张分数一致（容差 1e-4）；长提示词截断、非正方形 / alpha 预处理、只读缓存、离线缓存、坏包清理、推理异常隔离、假 embedding 融合、GB18030 标签读取单测通过；报告记录 manifest 哈希、模型 ID、文本模式与 batch size；默认 `enabled=false` / `affects_verdict=false` 时不改 verdict；T11 可读取 semantic measures。
  QA scenarios: `sieve models list` 空缓存 → 提示先 fetch；`sieve models verify` 哈希不符 → 非零退出；下载中断 → 不留下半截模型；未装对应 extra 开启子项 → exit 2 中文提示；缓存目录只读 → 明确错误；`aesthetic_enabled=false` 不加载美学头；`ocr_enabled=false` 不加载 OCR；OCR 实验性默认开启时 flag 为 info 且不改 verdict；合成含文字图能被 OCR 检出；161 张 OCR 实验报告产出；`affects_verdict=false` 时 semantic flag 为 info 且不改 verdict；批次样本 < 10 时不做百分位告警；单张图片推理抛异常 → 该图 warn 但扫描继续；batch 4 与单张结果一致；重复运行一致；1024-only 子集与全量结论有差异时写入证据。
  Commit: Y | feat(semantic): add optional CLIP, aesthetic and OCR dimension
- [x] 11. （Phase 1.5，2026-12-26 已实现）提示词闭环优化：分析报告、变体生成与前后对比
  What to do / Must NOT do: 新增 `prompt_analysis.py` 与 `sieve prompt-report`，读取 `report.json`、`annotation/labels.tsv` 或人工标注 TSV（支持 utf-8 / utf-8-sig / gb18030、CRLF；兼容 3 列旧格式与 6 列 validation 格式；`review` 待定不参与二分类、`reviwe` 归一化为 `review` 并忽略 `Zone.Identifier`）。以人工 good / bad 为主指标：按 `PromptFields` 字段 / 短语 / 模板统计 good 率、bad 率、样本量与 Wilson 95% CI，按 `source`（phase1-97 / image-dir）分层并标出“来源混杂 / 样本不足 < 5”；现有 flag 只作诊断，需额外报告 flag 与人工标签的冲突（如 `density_mismatch` 在 good 命中 74%、bad 55%，禁止把它当优化目标）。同时汇总各 label 的图像 measures 画像（edge_density、laplacian_var、saturation_mean、gradient_energy、content_coverage 等）供发现绝对密度 / 杂乱候选特征。新增 `sieve prompt-variants`，从词表 / spec 生成 baseline / 去掉 `repeating graphic pattern / repeatable / flat textile print / seamless repeat` / 否定约束移入负向 / 排除微密母题 / 保留高 good 率字段 等实验组，输出 `正向 || 反向` 格式与建议运行命令但不执行；变量文件名带组别方便后续合入标签。新增 `sieve compare`（或 `prompt-report --baseline`）对比两份 report 的 verdict 分布、标签 good 率（如提供）与 flag 变化。Must NOT 自动调用远程 SD 服务或本地生成图片；Must NOT 修改 `image-creator`；Must NOT 把真实语料或人工标注放进单元测试；Must NOT 依据单次统计自动删改用户词表，只输出候选文件；Must NOT 用 flag 命中率替代人工 good / bad 作为主指标。
  Parallelization: Phase 1.5，可在 T9 之后与 T10 并行 | Blocked by: T9 | Blocks: —
  Acceptance criteria: `python3 -m pytest` 新增分析 / 变体 / 对比测试全过且默认不联网；对现有 161 张验证集生成 `prompt-report.{md,tsv,json}`，含 good / bad 率、Wilson CI、source 分层、来源混杂 / 样本不足标记、flag 与标签冲突汇总；在 150 张二分类 + 11 张 pending 上口径正确；`prompt-variants` 生成文件符合 `正向 || 反向` 格式且包含针对高 bad 原因（密集 / 配色 / 杂乱）的变体；`compare` 对两份 report 给出 verdict、标签 good 率与 flag 比率变化；代码中无远程调用。
  QA scenarios: GB18030 + CRLF 标签、只有 good / 只有 bad / 空标注、含 U+2011 提示词、`reviwe` 拼写、`review` 待定排除；短语只出现在单一 source 时标来源混杂；样本量 < 5 标样本不足；`density_mismatch` 高但与 good 标签冲突时报告提示；基线 vs 模拟变体报告对比正确；变体文件含 `||` 回退规则；同样输入重复生成内容一致。
  Commit: Y | feat(prompts): add prompt analysis, variant generation and batch comparison
- [x] 12. （T12，2026-12-26 核心与剩余增强已实现）标注与审阅工作台：`sieve collect` + `sieve triage`（本地 Web UI + CLI 共用后端）
  What to do / Must NOT do: 实现 `collect` 与 `triage` 共用 service 层。`annotation/` 是唯一冻结标注目录：已有 161 张基准图片不可移动、改名、删除、覆盖；只允许写 `annotation/labels.tsv`（写前备份、临时文件+原子替换+文件锁）和通过 append-only `sieve collect` 追加新候选；`sieve triage` 打开 annotation 时仅开放“仅标注 + collect”，不开放移动。普通工作区 `triage/{keep,review,reject}/` 可移动，`actions.jsonl` 记录移动、batch_id、sha256 与 undo；批量移动为一个事务，撤销前校验 sha，外部改动只提示不强搬。`labels.tsv` 增加 `split` 与 `sha256` 列：现有 161 行补 `split=baseline-161` 与图片 sha256，collect 新行 `pool`；列保持 `filename,label,note,source,location,split,sieve_verdict,sha256`；状态 schema 版本化写入 `annotation/meta/schema.json`，提供 `migrate-annotation` 幂等迁移；`label` 为 good / bad / review / 空，review 待定不参与二分类；支持 UTF-8 / UTF-8 BOM / GB18030 / CRLF、`reviwe` 归一化、忽略 Zone.Identifier；外部表格编辑用 mtime / hash 检测，写入使用 If-Match 乐观并发（不一致返回 409 并提示重载），写前备份到 `annotation/meta/backups/`；写操作走 journal intent→动作→labels/日志 commit 的事务，启动时重放未完成动作；对账标签/目录/缺失/hash 冲突，不自动解决。`sieve collect --report report.json --to annotation/ --count N --strategy boundary|stratified|random --seed S [--dry-run|--yes]`：默认 dry-run 预览，`--yes` 才复制；无 semantic measures 时 boundary 降级并提示；检查 `--max-bytes` 与磁盘空间；同名不同 sha 改 `<stem>-<sha8>.png`；按 SHA-256 跳过已在 annotation/images 的图片；dHash 近重复簇每簇最多取 1 到 2 张；至少保留少量 keep 与 reject 样本；避免全同尺寸/提示词模板；复制用临时文件+原子重命名，重名加序号不覆盖；追加 labels.tsv 空白行（split=pool, source=pool-<batch>, location=pattern-sieve/annotation/images/<filename>, sieve_verdict 保留）；把选中子集 report 写到 `annotation/reports/pool-<batch>.json`；追加 `annotation/collect-log.jsonl`（来源、sha256、batch、理由）；`collect --undo --batch <id> --yes` 只撤销该批次：把新增副本移动到 `annotation/meta/collect-undo/<batch>/`（不删除）、移除对应 labels 行并先备份、写 collect-log，显式确认。`sieve triage serve` 绑定 127.0.0.1，校验 Host；一次性 bootstrap token 换 HttpOnly/SameSite cookie 或 Authorization；写接口校验 Origin/CSRF/Content-Type；文件 id 白名单且 resolve 后不允许符号链接逃逸；无 CORS/CDN/外网，本地静态资源；缩略图走按需 `/api/thumb/<id>`（160px JPEG 缓存 `.triage-cache/thumbs`、key=sha256+尺寸、懒加载、并发受限、可清理，不内嵌 base64，支持千张以上）；`/api/items` 支持服务端筛选/排序/分页；卡片显示缩略图、label/split/source、verdict、flags/evidence、美学分、CLIP 相似度、OCR 片段、prompt 字段和备注输入；筛选预设（当前目录、未标注、pool/baseline、各 flag、aesthetic_too_low/aesthetic_low、ocr_text_detected、有备注），搜索 filename/seed/提示词，排序；快捷键 G=good/keep、B=bad/reject、U=review、Z=undo、方向键切换、保存后自动跳到下一张未标注；常用原因一键追加到 note 且保留自由输入；提供“仅标注 / 标注并移动 / 仅移动”模式（annotation 仅允许仅标注+collect）；普通工作区 `triage/<name>/` 自带独立 `labels.tsv`（split=work-<name>）与 `export-validation` 生成新版本验证集；冲突页支持类型化解决动作；undo 只允许逆序或指定最近 action_id；API 遵循统一 JSON 错误与 409 revision 契约；CSP/nosniff/no-referrer 与缩略图解压炸弹保护。CLI 提供 `sieve triage serve/import/move/label/export-labels/import-labels/undo`：`import` 支持从 report 把 keep/review/reject 三类分别导入稳定三桶 `triage/{keep,review,reject}/`（默认 dry-run，`--copy` 或 `--move` 二选一，`--yes` 执行；也可接管旧 `待筛选_<ts>` 桶），`move` 支持三桶任意互移（如 review→reject、review→keep、keep→reject），与 UI 共用同一 service 与状态文件；支持从报告或现有 `待筛选_<ts>` 桶导入（`--move` / `--copy`，冻结/默认 copy）；导出 `filename,label,note,source,location,split,sieve_verdict` TSV（默认 UTF-8，可选 BOM），可直接给 T10/T11 使用；UI 内可触发 scan 并复用进度。Must NOT 自动调用远程 SD 服务；Must NOT 删除文件或覆盖已有图片；Must NOT 在 annotation 移动已有基准图；Must NOT 自动解决冲突或覆盖外部表格修改；Must NOT 自动改用户词表；Must NOT 引入外部 CDN 或云端多用户鉴权；Must NOT 把真实语料/标注写进单元测试；Must NOT 使用浏览器/CDN 外网做默认测试。与 T13 的分界：T12 只做 collect 所需的最小扫描触发，完整 scan 页面与 apply/models/T11 UI 归 T13。详细设计见 T12 一节。
  Parallelization: T12 可在 T9 之后与 T10/T11 并行 | Blocked by: T9 | Blocks: —
  Acceptance criteria: 默认 `python3 -m pytest` 全绿、不联网、不依赖浏览器；新增 store / collect / triage API 测试覆盖移动、整批 undo、hash drift、外部改表冲突、崩溃恢复、WAL 未完成动作重放、If-Match 409、GB18030 与 `reviwe`、重名、缺失文件、只读拒绝、collect 去重/策略/undo 隔离、分页/缩略图缓存、无删除调用；`sieve collect --dry-run` 不产生文件，`--yes` 只复制选中图并追加 split=pool 空白行/日志/report 子集，基线 161 字节与标签不变，重复 sha 不复制；`sieve triage serve` 本地 127.0.0.1 接口响应正常，缩略图按需返回，API 对 annotation 移动返回拒绝且文件 sha 不变；普通 triage 工作区从 report 导入三桶（keep/review/reject）与任意互移（如 review→reject、review→keep）、整批 undo、外部改动检测通过；CLI 与 UI 写同一份 labels.tsv/actions.jsonl/collect-log.jsonl；导出 TSV 可直接被 `sieve prompt-report` / T10 评估读取；README 与 `annotation/README.md` 更新，代码中无 unlink/rmtree/os.remove 或外部网络调用。
  QA scenarios: 只读验证集移动 API/CLI → 拒绝且 hash 不变；只改标签 → 备份+原子写成功；外部 Excel 在页面打开时改 labels.tsv → 页面提示重载且不覆盖；两批 collect 重名/重复 sha → 不覆盖不复制重复；boundary/stratified/random 预选结果可复现（固定 seed）；`collect --undo` 只把指定 batch 的副本移到 `annotation/meta/collect-undo/<batch>/` 并移除行，不删除文件，其他 batch 不受影响；从 report 导入三桶后 keep/review/reject 各自归位（--copy 不改源、--move 搬源）；review→reject、review→keep、keep→reject 互移与整批撤销；批量移动 10 张显示确认并整批撤销；扫描任务在 UI 中显示进度；千张缩略图懒加载；CLI 与 UI 交替操作状态一致。
  Commit: Y | feat(triage): add collect, local review workbench and annotation-safe label editing
- [x] 13. （T13，2026-12-27 已完成）CLI 全功能 UI 覆盖：所有命令与选项在本地工作台有等价入口
  What to do / Must NOT do: 在 T10/T11/T12 完成后，把现有与已规划的全部 CLI 功能接入本地工作台 UI，并保持 CLI 与 UI 共用 service 层、参数校验、默认值、状态文件与安全策略。覆盖矩阵：`--version` / `--help` / 关于页显示版本、manifest 哈希、帮助与 README 链接；`scan` 全部参数（root、out、config、only_failed、quiet、print_config）与后台进度；`apply`（report、dest、verdict both/reject/review、dry-run、--yes 确认、mapping 结果）；`models list / fetch / verify`（only、mirror、model-dir、force、quiet、状态表、下载进度、校验错误、不自动下载）；T11 `prompt-report / prompt-variants / compare`（报告/标签选择、生成结果下载、变体文件、对比表、绝不远程生成）；T12 `collect / triage import-move-label-export-import-undo`（serve 本身由 CLI 启动）；`--config`、`--print-config`、config_hash 与错误中文提示。新增侧栏页面：扫描 / 审阅与标注 / 候选采集 / 归档搬运 / 模型管理 / 提示词分析 / 配置与关于。长任务（scan、fetch、apply、collect）走后端 job + 进度轮询/SSE，返回结构化结果与等价退出码。所有 CLI 选项在 UI 的“高级选项”中都可设置，不能只做子集；高风险动作（`apply --yes`、`fetch --force`、批量移动、`collect --yes`、`collect --undo`）必须确认弹窗并显示数量/目标/哈希摘要；继承 T12 的 127.0.0.1、一次性 token、Origin 与路径白名单、无 CDN/外网、只读 annotation 规则；不删除、不覆盖、不移动冻结基准。保持 CLI 行为向后兼容，不新增 CLI 之外的功能（只是把 CLI 功能搬进 UI）。Must NOT 引入远程 SD 调用、云端鉴权、前端构建链或 CDN；Must NOT 把真实语料/标注写进单元测试；Must NOT 在 UI 中省略任何 CLI 参数或隐藏高级选项；Must NOT 自动执行下载、搬运或删除。详细设计见 T13 一节。
  Parallelization: T13 在 T10/T11/T12 完成后开始 | Blocked by: T10、T11、T12 | Blocks: —
  Acceptance criteria: `python3 -m pytest` 全绿且默认不联网；CLI 选项与 UI 控件/服务 schema 的覆盖映射表完整（每个 CLI option 都有 UI 入口或明确的 serve 启动例外）；HTTP API 对 scan / apply / models list-fetch-verify / prompt-report / prompt-variants / compare / collect / triage import-move-label-export-import-undo 全部有本地服务测试；服务层与 CLI 共用同一实现（不复制逻辑）；`--version`、`--help`、`--print-config` 在 UI 中可查看；长任务可显示进度与最终结果；危险操作确认与只读拒绝测试通过；现有 CLI 命令默认行为与输出不回归。
  QA scenarios: UI 触发 scan 并显示进度、生成报告；UI 对 apply 先 dry-run 预览，再确认执行并显示 mapping；UI 模型页 list 状态、verify 报错、fetch（本地 model_dir 或缓存）进度；T11 页面生成 prompt-report/变体文件/compare 表；T12 collect preview/undo、三桶互移与整批 undo；无网络时全部可用；UI 尝试移动 annotation 文件被拒绝且 sha 不变；高级选项面板显示全部 CLI 选项；刷新页面或服务重启后任务结果仍可查看。
  Commit: Y | feat(ui): cover all CLI commands and options in local workbench

## 阈值校准与人工复核门

- 阈值口味已确认：宽容。客观项 fail，主观 / 内容相关项 warn。
- T8 完成后，对真实 97 张跑 `sieve scan`，把 `review.html` 路径与命中摘要发给你过目，确认没有明显误杀后默认值标记 calibrated。
- 你若不回复，T9 按已确认的宽容默认值继续，不阻塞执行。

## Phase 2：ML 维度 T10（已批准，T9 与 F1 到 F4 完成后再开始）

- **依赖与开关**：`pyproject.toml` 增加可选 extras：`clip = ["onnxruntime>=1.18", "tokenizers>=0.19"]`，`ocr = ["onnxruntime>=1.18", "rapidocr-onnxruntime>=1.3"]`，`ml` 为包含两者的伞形 extra。默认安装不包含。`semantic` 默认 `enabled=false`；子开关 `clip_enabled=true`、`aesthetic_enabled=true`（校准后开启）、`ocr_enabled=true`（实验性开启）；`aesthetic_affects_verdict=true`（<3.5 fail reject，3.5–4.5 warn review），clip / ocr 的 `affects_verdict` 默认 false 记 `info`。开启 `semantic` 时默认同时启用 CLIP 与实验 OCR；只装 `clip` extra 的用户需设 `ocr_enabled=false`，否则缺依赖报中文错误 exit 2 并提示安装 `pattern-sieve[ocr]`。
- **流水线批处理**：给 `Dimension` 与 `pipeline` 增加可选 `measure_batch(items, config)` 钩子；`pipeline` 按 `semantic.batch_size`（默认 4）分组传入；未实现该钩子的维度继续走 `measure`。同一图片在 batch 内与单张推理分数一致（容差 1e-4）；解码失败的图跳过 semantic。
- **模型清单与缓存**：`src/pattern_sieve/model_manifest.json` 随包发布，固定 model id、kind、source URL、revision、filename、SHA-256、size、license、embedding_dim、preprocess、tokenizer 文件。`sieve models fetch / list / verify` 缓存到 `${XDG_CACHE_HOME:-~/.cache}/pattern-sieve/models/`；`--mirror` / `--model-dir` 只改下载基址；临时文件 + 文件锁 + 原子重命名；坏包或中断不落盘；`verify` 失败中止；模型不进 git；只拉模型，不上传图片或提示词。
- **人工验证集校准**：固定使用 `annotation/labels.tsv`：150 张二分类（good 65 / bad 85）用于 AUC / Spearman，11 张 pending（review）排除；`reviwe` 归一化、源文件 GB18030、CRLF 均需兼容。注意 good 的 64 张 `annotation/images/` 全为 1024×1024，bad 含 768/512，需额外报告仅 1024 子集的结果并说明差异；不要把尺寸 / 批次差异当质量信号。现有 `density_mismatch` 在 good 命中 74%、bad 55%，不能当标签替代或调参目标。
- **模型调查与选型（精度优先）**：在 97 张 + 64 张 good 上比较 CLIP ViT-B/32 与 ViT-B/16 的 fp32 / int8 版本，评估标签 AUC / Spearman（含 bootstrap 95% CI）、已知不匹配样本方向、磁盘、内存与 CPU 耗时；**优先选标签 AUC 最高且在 1024-only 子集上稳定的组合**，只有 AUC 差距 ≤ 0.01 时才用 int8 / 更小模型省资源；资源数据照常记录。
- **CLIP 文本与评分**：
  - 文本模式 `full`（`prompt_full` 优先，回退 `prompt_base`）、`stripped`（去掉否定约束）、`structured`（用 `PromptFields` 拼 caption），默认模式在 97 + 64 张上按标签 AUC 与已知样本方向对比后选定；实际 caption 模板记录进报告。
  - 用 tokenizer 计算 token 数，检测 77 token 截断并记 `truncated`；截断策略与 token 数写入 evidence。
  - 除 cosine 外提供批次内百分位与 z-score，批次样本 < 10 时跳过并标记；阈值支持 `threshold_mode = "absolute" | "percentile"`；evidence 记录文本 query、模式、token 数、截断标志与模型 ID。
  - 图像预处理固定 RGB（alpha 先白底合成），CLIP resize / normalize 参数写入代码与 manifest。
- **美学分**：LAION aesthetic predictor 线性头，输出 1 到 10 分；必须与所选 CLIP 的 embedding_dim 匹配，不匹配启动报错。2026-12-26 已用 150 张二分类验证集校准：AUC 0.906（bootstrap 95% CI 0.852–0.957），1024-only 0.878；good 中位 5.91，bad 4.20；阈值 4.5（good 命中 2/65，bad 命中 53/85），达到 AUC ≥ 0.65 门槛后默认 `aesthetic_enabled=true`；11 张 pending 排除；启用后仍仅 info（`aesthetic_affects_verdict=false`），不改 verdict；阈值写入 `calibration.md`。
- **OCR（实验性开启）**：RapidOCR ONNX，`ocr_enabled=true`，但在 `semantic.enabled=false` 的默认总开关下不加载；开启 `semantic` 时默认运行。最小文本框面积比、最小置信度与最少字符数过滤装饰性误报；文本片段截断后写 evidence；懒加载，`ocr_enabled=false` 时不加载；依赖放独立 `ocr` extra，`sieve models fetch` 默认拉取 OCR 模型并提供 `--only clip|ocr`。实验阶段 OCR flag 记 `info`，不改 verdict；实现后在 161 张验证集（good 65 / bad 85 / pending 11）上跑 OCR 实验，记录命中图片数、文本框数、文本片段、置信度 / 面积分布、与标签的交叉、耗时与峰值内存，写入 `annotation/docs/ocr-experiment.md`；若误报高则调整阈值或保持 info，若命中真实文字 / 水印且有价值，再决定是否打开 `affects_verdict`。NSFW 不纳入首轮，仅留扩展位。
- **模块**：新增 `models.py`（manifest 加载、缓存、下载、校验、session 复用、线程数上限）与 `dimensions/semantic.py`（`@register("semantic")`，`DEFAULT_CONFIG` 默认 `enabled=false`、子开关与 `affects_verdict=false`；阈值走同一套配置合并与报告）。首版结构里不预建这两个文件。
- **错误隔离**：启动时缺依赖 / 缺模型 / 哈希不符 / embedding_dim 不匹配 → exit 2 中文错误；单张图推理异常 → 该图产出 `semantic_inference_failed` warn 与 evidence，扫描继续；解码失败图跳过。
- **性能与资源**：图像推理小 batch（默认 4），文本 embedding 按唯一 prompt 缓存，session 复用，`intra_op_num_threads` 可配（默认 min(4, CPU 核数)），仅用 CPUExecutionProvider。97 张 CLIP-only 目标 ≤ 120 秒、峰值内存 ≤ 1.5GB；超出则切 int8 或记录原因与实测值到 `calibration.md`。
- **规则与聚合**：图文相似度低 → 默认 info（`affects_verdict=false`），校准后可按子项打开 warn；美学分低 → warn（校准后）；OCR 检出文字 → 默认 info（实验性，`affects_verdict=false`），验证有误报 / 价值后再决定是否打开 warn。给 `Level` 增加 `info`，聚合只认 fail / warn；`semantic` 各子项支持 `affects_verdict`。每条 flag 带 evidence；报告记录 manifest 哈希、模型 ID、文本模式与 batch size；`review.html` 支持按 `semantic` 过滤。
- **测试补充**：批处理钩子与 fallback、batch 与单张一致、长提示词截断、非正方形 / alpha 预处理、embedding_dim 不匹配、manifest 哈希不符、缓存目录只读、离线缓存、下载中断清理、推理异常隔离、假 embedding 融合逻辑、报告 semantic 元数据、GB18030/CRLF 标签与 `reviwe` 归一化、1024-only 子集统计；真实推理放 `pytest -m ml`；重复运行分数一致（容差 1e-4）。
- **验收**：默认 `pytest` 不依赖网络与模型；缺依赖 / 缺模型 / 哈希不符 / embedding_dim 不匹配 / `ocr_enabled=true` 缺 `ocr` extra 报中文错误 exit 2 并给出修复提示；`pytest -m ml` 在模型已缓存时通过；对 97 + 64 张产出相似度、选型对比、耗时与峰值内存；验证集报告含 150 张二分类 AUC / Spearman、bootstrap 95% CI、1024-only 子集结果，11 张 pending 排除；CLIP 相似度实测 AUC 0.554（1024-only 0.436），`165507825670` 0.2831、`172946423827` 0.2569，不低于 good 中位 0.258，记录数值并只记 info；美学分 AUC 0.906（CI 0.852–0.957，1024-only 0.878）；合成含文字图 OCR 能检出，161 张 OCR 实验报告含命中数 / 片段 / 误报检查 / 耗时与峰值内存；默认 OCR flag 为 info 且不改 verdict；`sieve models list` 显示 OCR 模型状态；T11 可读取 semantic measures。

## Phase 1.5 / T11：提示词闭环优化（2026-12-26 已实现）

**定位**：分析 → 生成对比提示词 → 人工运行生成 → 再 scan → 前后对比。**边界**：T11 只做分析、生成提示词文件与报告对比；不自动调用远程 SD、不自动生成图片、不修改 `image-creator`、不新增模型/GPU 依赖；未来 `--run-generation` 只保留想法。**非目标**：因果结论、自动改提示词上线、替代人工标注。

**已知基线事实（2026-12-26，真实数据，仅供探索性参考，不进单元测试）**：

- 标签 161 行：good 65 / bad 85 / review 11（review 不参与二分类）；source 为 phase1-97 97 张、image-dir 64 张。`report-real-97.json` 97 张，`report-good-64.json` 64 张；部分 report `prompt_full` 为空但 `prompt_base` / `meta.fields` 有值，需回退。
- flag 与人工标签冲突示例：`density_mismatch` 命中 good 48/65（74%）、bad 47/85（55%），不能当优化目标。
- 特征中位数线索：good 的 edge_density 5.16、laplacian_var 921、saturation 0.49、gradient_energy 16.8；bad 为 14.47、3086、0.38、4.3；`content_coverage` 两类接近 1，预期低分离度。
- 语料 prompt 共 168 个不同片段，13 张含 U+2011 非断行连字符；解析前必须 normalize。旧 `meta.fields` 可能与当前解析器不一致，T11 以当前解析器为准。

**数据口径**（全部命令共用 `prompt_analysis.py` service，后续 T13 复用）：

- **标签读取**：抽取共享 `labels.py`（T12 `TriageStore.load_labels` 与 T11 共用），支持 UTF-8 / UTF-8 BOM / GB18030、CRLF、旧 3 列 / 6 列 / 当前 8 列 TSV、`reviwe` 归一化、忽略 `Zone.Identifier` 与空行；保留 `filename,label,note,source,split,sieve_verdict,sha256,location`。`review` 与空标签不参与二分类但单独计数。`--labels` 可指向 `annotation/versions/<v>/labels.tsv`，同目录有 `manifest.json` 时先校验 labels sha 与文件清单（复用 `verify_validation_version`）。
- **报告读取**：`prompt-report` 与 `prompt-variants` 接受一个或多个 `report.json`（真实数据分布在 `report-real-97.json` + `report-good-64.json`）。合并时按 `sha256` 去重；同一 filename 不同 sha 列出冲突并排除歧义项，不静默选一个。
- **标签 + 报告 join**：优先用双方 `sha256` 精确匹配；无 sha 时用 filename basename；filename 匹配但 sha 不一致列入 `sha_mismatch` 并排除出标签指标；只出现在报告或只出现在标签的计入 `unlabeled_report_images` / `labels_without_report`，不得静默丢失。报告缺 prompt 文本（`prompt_full` 与 `prompt_base` 都空且 `meta.fields` 也空）计入 `no_prompt`，仍参与人工标签基线与 flag/特征诊断。
- **Prompt 解析**：统一 `parse_prompt(prompt_full or prompt_base)`（当前解析器重算，避免旧 `report.fields` 过期）；无文本但有 `meta.fields` 时用 fields；输出 `parser_version`。分组单位：
  - 字段值：`PromptFields` 的 motif / colors / base / layout / style / raw_extra；
  - 短语：`split_segments` 归一化后的每个逗号段（保留原短语文本，不合并单复数）；
  - 模板：排序后的 style + layout 短语签名；motif/colors/base 单独作为字段分析。
  - 同一张图在同一 group key 只计一次（按去重 key 集合），n 是图片数不是出现次数。

**统计口径**：

- 主指标是人工 `good / bad`，不是 flag。每组输出 `n, good, bad, good_rate`，95% Wilson CI（z=1.96，n=0 返回 null），`support_ok = n >= min_support`（默认 5）。
- 按 `source` 分层输出 `n/good/bad/good_rate`，空 source 记为 `unknown`；`source_confounded`（只在一个 source 出现且 n>=min_support）与 `source_inconsistent`（各 source good_rate 相对整体方向相反）显式标记。
- 多组比较属于探索性分析：显示样本量与 CI，低样本组单列，不把单短语差异写成结论；排序默认 Wilson 下界再按 n 降序；字段/短语/模板三类分表不混算。
- flag 诊断独立于 prompt：每个 flag code 输出 good/bad 命中率、差值（pp）、precision；`flag_conflict = good_hit_rate >= bad_hit_rate`（或 good 命中率 >=20% 且 good-bad 差值 <5pp），提示不能把该 flag 当优化目标。T10 measures 按标签输出 count/median/Q1/Q3/IQR/mean 与分离度 `abs(median_good-median_bad)/pooled_IQR`（pooled_IQR 为两类 IQR 均值，底部防 0），`low_separation` 阈值 0.2；缺失 measure 不计入对应分母。
- 冲突/改写规则表驱动（`PROMPT_CONFLICT_RULES`）：正向段中的否定约束（`no ...` / `without ...` / `not ...` / `border-free`）、互斥组合（`sparse layout` 对 `dense/busy`、`bold oversized motifs` 对 `tiny/micro/dots/plaid/checkerboard`、`border-free` 对边框类短语等）、重复段/重复叠词；每条输出命中样本数、good_rate、与整体基线差和确定性改写建议 `{rule_id, kind, target, evidence, suggestion, affected_n, good_rate}`。

**命令契约**：

- `sieve prompt-report REPORT... --labels PATH [--out DIR] [--min-support 5] [--splits ...]`：默认 `--labels annotation/labels.tsv`；`--splits` 可选过滤 split（默认全部，baseline-161 / pool 可分看）；默认输出 `sieve-prompt-out`，写 `prompt-report.md`、`prompt-report.tsv`、`prompt-report.json`，原子写，不改输入文件，不删除输出目录内未知文件。
  - JSON：`schema_version, generated_at, tool_version, inputs{reports, labels_path, labels_revision, labels_sha256, splits, min_support}, parser_version`；`summary`（标签总数、joined、good/bad/review/unlabeled/sha_mismatch/no_prompt/去重/歧义计数）；`baseline`（good/bad/good_rate/Wilson CI）；`groups{fields,phrases,templates}`（key/n/good/bad/review/good_rate/CI/support_ok/sources/source_confounded/source_inconsistent）；`flag_diagnostics`、`feature_profiles`、`conflict_rules`、`rewrite_suggestions`、`base_prompt_candidates`（去重 good 标签 prompt，按出现次数降序再文本升序，供 variants 默认选 base）、`warnings`、`excluded`。
  - TSV 一行一个 group，列固定：`kind,key,n,review,good,bad,good_rate,wilson_low,wilson_high,support_ok,source_confounded,source_inconsistent,sources_json`；rate/CI 固定 4 位小数便于 diff。
  - MD 固定章节：概要/基线、高 good 率字段/短语（support_ok 按 Wilson 下界排序）、高 bad 率、模板、source 分层、flag 冲突、图像特征、冲突规则与改写建议、低样本表、排除与警告、方法说明；开头显著标注“探索性，样本不足/来源混杂项不能直接当结论”。
- `sieve prompt-variants --prompt-report JSON [--out DIR] [--base-prompt TEXT | --base-file FILE] [--max-base 3] [--overwrite]`：
  - Base 来源互斥：`--base-prompt` 单条；`--base-file` 每行一条（支持空行/`#` 注释与 `正向 || 反向` 行）；默认取分析 JSON 的 `base_prompt_candidates` 前 `--max-base` 个。无可用 prompt 退出 2。
  - 变换表（`VARIANT_TRANSFORMS`，顺序固定，均从同一 base 独立应用）：
    1. `baseline`：原样；
    2. `drop_repeat_pattern`：删除归一化后精确匹配 `repeating graphic pattern` / `repeatable` / `flat textile print` / `seamless repeat` 的段；
    3. `negatives_to_negative`：把匹配 `^(no|without|not)\b` 或 `border-free` 的正向段按原顺序追加到反向提示（去重，已有反向保留后缀）；
    4. `drop_dense_motifs`：删除含 `tiny`/`micro`/`dots`/`plaid`/`checkerboard` 词边界的段；
    5. `keep_good_fields`：删除明确负证据段（短语/字段 n>=min_support 且 good_rate <= baseline-0.15，或命中冲突规则 `remove_phrase`），保留高 good 率与样本不足段，不强行删光中性段。
  - 变换后正向为空或与另一组结果完全相同则跳过并记录 `skipped`；manifest 每条：`base_id, variant, source_report, source_prompt, positive, negative, edits[{action, segments, reason}], output_file`。
  - 输出：`out/prompts/<base_id>/<nn>_<variant>.txt` 每文件一行 `正向 || 反向`；`out/manifest.jsonl`、`out/variants.tsv`、`out/README.md`、`out/suggested-commands.txt`。文件名固定 `<base序号>_<variant>` 便于后续标签映射；README 说明按变体目录分别运行并记录 variant 归属。
  - 输出目录不存在或为空才写；非空且无 `--overwrite` 拒绝（退出 2）；`--overwrite` 只覆盖已生成文件名，不删除未知文件；新建时写临时目录再原子 rename，覆盖时逐文件原子写。
  - `suggested-commands.txt` 只写建议命令模板（基于已知 `image-creator --prompt-file <file>`，输出目录/seed 留占位注释），不执行、不假设未确认参数。
- `sieve compare BEFORE_REPORT AFTER_REPORT [--before-labels PATH] [--after-labels PATH] [--out DIR]`：默认输出 `sieve-compare-out`，写 `compare.md`、`compare.json`、`compare.tsv`，原子写。
  - 报告比较：样本数、verdict 比例及 Wilson CI、各维度/flag 命中率与差值（pp）、measures 中位数变化；维度集合不一致给 warning 并列出缺失维度。
  - 标签比较（两边都提供时）：good/bad 率、Wilson CI、差值及 95% Newcombe CI（`diff=p2-p1; low=diff-sqrt((p2-L2)^2+(U1-p1)^2); high=diff+sqrt((U2-p2)^2+(p1-L1)^2)`），reject 变化；只提供一边时显示单边标签并警告，不做差值。
  - JSON：`{schema_version, inputs, reports:{before,after,delta}, flags:[...], measures:[...], labels:{before,after,delta,ci_method}, warnings}`；TSV 列 `section,metric,before_n,before_value,after_n,after_value,delta,delta_ci_low,delta_ci_high,note`；MD 固定 before/after/delta 表。
  - 输入校验：报告 `images` 缺失/为空、非法 JSON 报中文错误退出 2。

**实现结果（2026-12-26）**：已落地 `labels.py`（T12 共用并回归通过）、`prompt_analysis.py`、`prompt_variants.py`、CLI 三个命令与 `tests/test_prompt_t11.py`；真实数据 161 行全部 join（good65/bad85/review11），复现 `density_mismatch` good 48/65 vs bad 47/85 与 `content_coverage` 低分离度；探索结果写入 `.omo/evidence/t11-prompt-report/` 与 `.omo/evidence/t11-prompt-analysis.md`，无标签 compare demo 在 `.omo/evidence/t11-compare-demo/`。真实变体批次仍需用户生成与标注后验证。

**实现结构**：新增 `src/pattern_sieve/labels.py`（共享标签读取）、`prompt_analysis.py`（join、Wilson、分组统计、flag、特征、规则、比较）、`prompt_variants.py`（变换与文件写入）；`cli.py` 增加三个命令；只用标准库 + 现有 Pillow/numpy。`TriageStore.load_labels` 改为委托 `labels.py`，保持现有 T12 行为与测试完全不变。

**测试与验收门槛**（合成夹具，默认测试离线，不写真实语料）：

- **G1 共享标签读取**：BOM/GB18030/CRLF/3 列/6 列/8 列/`reviwe`/Zone.Identifier 与 T12 现有测试全部通过；`labels.py` 单测覆盖旧格式与错误编码。
- **G2 统计与 join**：Wilson CI 已知值、n=0/1/全 good/全 bad；同图去重计数；source 混杂/inconsistent；min_support 边界；多报告去重、sha/name join、sha_mismatch、ambiguous、unmatched、no_prompt；`meta.fields` 回退与 U+2011 normalize。
- **G3 报告诊断**：flag 冲突判定（`density_mismatch` 类）、特征 median/Q1/Q3/IQR/低分离度；冲突规则命中与改写建议；确定性排序与 JSON/TSV/MD 断言；真实数据验证 matched/各 label 计数与已知密度 flag 数字一致。
- **G4 variants**：五组变换、base 三来源互斥、无操作/重复结果跳过、正向为空、`正向 || 反向` 格式、manifest、拒绝非空目录、`--overwrite` 不删未知文件、确定性文件内容。
- **G5 compare**：verdict/flag 比例与 CI、measures 变化、两边标签 good 率与 Newcombe 差值 CI、单边标签警告、空报告/维度不一致、TSV 行格式。
- **G6 CLI/文档/证据**：CLI 冒烟与退出码；默认 `pytest`（128 + 新增）与 `-m ml`（8）通过，不依赖外网/模型；真实数据探索输出写入 `.omo/evidence/t11-prompt-report/` 与 `.omo/evidence/t11-prompt-analysis.md`，不提交真实语料进测试；计划状态与 README/AGENTS 更新。

**实施顺序与交付**：

1. `labels.py` 抽取 + T12 回归测试（先确保现有 128 测试不变）。
2. `prompt_analysis.py` join/统计/flag/特征/规则/报告输出 + 单测与 CLI `prompt-report`。
3. `prompt_variants.py` + CLI `prompt-variants` + 单测。
4. `compare` 计算 + CLI + 单测。
5. 真实 annotation/report 探索性分析与 variants 演示、证据与文档提交。
   每个单元结束跑默认 `pytest`，提交分开（共享标签读取 / 分析报告 / variants / compare / 证据文档）。

**真实数据验收命令（实现后执行）**：

```bash
sieve prompt-report annotation/reports/report-real-97.json annotation/reports/report-good-64.json \
  --labels annotation/labels.tsv -o .omo/evidence/t11-prompt-report
sieve prompt-variants --prompt-report .omo/evidence/t11-prompt-report/prompt-report.json \
  --out /tmp/opencode/t11-variants --max-base 3
sieve compare annotation/reports/report-real-97.json annotation/reports/report-good-64.json \
  --out .omo/evidence/t11-compare-demo
```

真实数据验证后，再由用户按 README 人工生成 3 到 4 组、每组 30 到 50 张并标注，用 `compare --before-labels ... --after-labels ...` 验证人工 good 率提升或 bad 率下降、reject 不增加；成功标准是人工标签改善，不是删词刷单一 flag，且提示词符合度 flag 与人工判断一致。

## T12：标注与审阅工作台（2026-12-26 核心与剩余增强已实现）

- 定位：本地工作台 `sieve triage` 把“看缩略图、标 good/bad/review、写备注、分拣 keep/review/reject、从扫描结果采集候选图进 `annotation/`”集中在一个本地 Web UI + CLI 后端；UI 与 CLI 共用同一 service 层和同一套状态文件，不出现两套状态。
- 与 T13 的边界：T12 负责工作台核心（triage / collect / label / move / undo / 只读与一致性）以及 collect 所需的最小扫描触发（选择目录并显示进度）；T13 负责把 scan / apply / models / T11 等全部 CLI 选项补齐到 UI，T12 不重复实现完整扫描页面。
- 目录与只读边界：
  - `annotation/` 是唯一冻结的标注 / 验证集目录。已有 161 张图片位于 `annotation/images/`，不允许移动、改名、删除或覆盖；只允许修改 `annotation/labels.tsv`（写前备份）和通过 append-only `sieve collect` 追加新候选；`sieve triage` 打开 annotation 时仅开放“仅标注 + collect”。
  - 普通工作区 `triage/{keep,review,reject}/` 可以自由移动；`actions.jsonl` 记录移动、batch_id、sha256 与 undo，与 annotation 解耦。要处理冻结验证集图片，先复制到工作区；更换基准生成新版本目录与标签，不原地修改 161 行基准。
  - 目前 `annotation/` 的目录、README、`labels.tsv`、`source-labels/`、`reports/`、`docs/` 已就位；T12 会为 `labels.tsv` 增加 `split` 列（现有 161 行 `baseline-161`，collect 新行 `pool`），并保持 `source` 区分批次。
- **根目录与独立状态**：
  - `annotation/`：冻结基准 + pool。`labels.tsv` 是标注权威，`images/` 只允许 collect append；只开放仅标注 + collect。
  - 普通工作区 `triage/<name>/`：自带 `keep/ review/ reject/`、`labels.tsv`（同 schema，`split=work-<name>`）、`actions.jsonl`、`reports/`；标注和移动互不强制，导出 labels 可供 T10/T11 使用；`triage export-validation --labels ...` 可生成 `annotation/versions/validation-set-<date>.tsv`（新版本验证集，不覆盖 `baseline-161`）。

  - `annotation/labels.tsv` 是标注的权威来源，列 `filename,label,note,source,location,split,sieve_verdict,sha256`；`label` 为 good / bad / review / 空，`review` 待定不参与二分类；T12 首次迁移给现有 161 行补 `split=baseline-161` 与 `sha256`（从当前图片计算），旧 4/5/6 列标签读取器保持兼容；`actions.jsonl` 记录移动，目录是位置权威，`collect-log.jsonl` 记录采集，`sha256` 是文件身份。
  - 迁移命令 `sieve triage migrate-annotation [--dry-run|--yes]`：幂等为现有 161 行补 `split=baseline-161` 与 `sha256`、写 `annotation/meta/schema.json`、备份原标签；不改图片；失败可回滚；旧 4/5/6 列读取器保持兼容。
  - 状态 schema 版本化：`annotation/meta/schema.json` 记录 labels / actions / collect-log 的 schema_version；`actions.jsonl` 每条含 `schema_version, action_id, batch_id, type, status, ts, items[{filename, sha256, from, to, old_label, new_label}]`；`collect-log.jsonl` 记录批次、来源 report、策略、seed、选中理由、sha256。
  - 启动时对账：标签与目录不一致、缺失文件、未标注新增文件、sha256 变化列成冲突，不自动解决；外部表格编辑用 mtime / hash 检测，写前提示重载，不覆盖；写标签与日志用临时文件 + 原子重命名 + 文件锁，备份放 `annotation/meta/backups/`。
  - 冲突类型固定列出：`label_dir_mismatch`、`missing_file`、`unknown_file`、`sha_changed`、`duplicate_filename`、`external_edit`、`orphan_action`；冲突页提供明确动作（以目录为准 / 以标签为准 / 按 sha 重新关联 / 标记忽略 / 复制到工作区），每次解决都写一条 action，不静默修复。
  - 所有写操作走同一事务：先写 journal intent，再（可选）移动文件，再原子写 `labels.tsv` / 日志并 commit；启动时重放未完成动作并把异常列为冲突；标签写入使用 `If-Match`（mtime+hash 组成的版本）乐观并发，外部已修改时返回 409 / 页面提示重载，不覆盖外部修改。
  - 三种模式：仅标注、标注并移动、仅移动；annotation 只允许仅标注 + collect，普通 triage 允许移动。批量移动记录为一个 `batch_id` 事务，可整批 undo；撤销前校验 sha256，文件被外部改动只提示不强行搬；undo 也写一条反向 action，不重写历史。
  - undo 顺序：只允许按全局动作逆序撤销，或显式指定最近 `action_id`；若后续动作已改动同一文件则拒绝并提示冲突；`Z` 撤销当前页面最近一步；批量 / collect 按 `batch_id` 撤销；undo 本身追加反向 action，不修改历史日志。
- `sieve collect`（CLI 与 UI 都可用）：
  - 输入 `report.json` 或扫描目录；策略 `boundary`（review、美学/相似度靠近阈值、flag 冲突）、`stratified`（verdict / flag / 尺寸 / 母题分层）、`random`；`--count`、`--seed`、`--dry-run`（默认预览）与 `--yes`；UI 内触发扫描时复用现有 scan 后端并显示进度。
  - 过滤：按 SHA-256 跳过已在 `annotation/images/` 的图片；跳过损坏图；dHash 近重复簇每簇最多取 1 到 2 张；避免全同尺寸或提示词模板（`--max-per-prompt` 可配）；保留少量 keep / reject 样本（`--min-per-verdict`），避免只采 review 造成正负偏差；策略与过滤结果可复现。
  - 选择细节：`boundary` 先按 verdict=review、`aesthetic_score` 距 3.5 或 4.5 ≤ 0.5、`clip_similarity` 距 0.22 ≤ 0.05、`semantic_inference_failed` 或 flag 冲突打分，再按 flag/尺寸/母题多样性配额；`stratified` 按 verdict × flag 组 × 尺寸 × 母题/模板分层配额；`random` 均匀抽样；`--seed` 固定可复现；`--dry-run` 返回每个候选的入选理由。
  - 降级与约束：若 report 缺少 semantic measures，`boundary` 降级为 verdict + flags 打分并在预览中提示；复制前检查 `--max-bytes` 与目标磁盘剩余空间，不足则拒绝；同名不同 sha 用 `<stem>-<sha8>.png` 改名并在日志保留 `original_name`，绝不覆盖。
  - 复制与记录：临时文件 + 原子重命名到 `annotation/images/`，重名加序号不覆盖；向 `annotation/labels.tsv` 追加空白行（`split=pool`、`source=pool-<batch>`、`location=pattern-sieve/annotation/images/<filename>`、`sieve_verdict` 保留）；把选中图片的 report 子集写到 `annotation/reports/pool-<batch>.json`；追加 `annotation/collect-log.jsonl`（来源、sha256、批次、理由）；`collect --undo --batch <id> --yes` 只撤销该批次：把新增副本移动到 `annotation/meta/collect-undo/<batch>/`（不删除，保留原件），移除对应 `labels.tsv` 行并先备份，动作写 `collect-log.jsonl`，显式确认。
  - 选择偏差提示：`boundary` 是主动学习难例池，不代表随机准确率；T10 / T11 默认仍用 `baseline-161` 统计，想看 pool 结果用显式 `--include-pool` 或升级新版本验证集。
- **scan 后三桶导入与互移**：
  - `sieve triage import --report report.json --workdir triage/ [--copy|--move] [--yes]`：把 report 里 `keep / review / reject` 三类图片分别放入 `triage/keep/`、`triage/review/`、`triage/reject/`；默认 dry-run 先预览，`--yes` 才执行；`--copy` 保留源目录，`--move` 移动源文件；复制/移动前校验 SHA-256，重名加序号不覆盖；写入 `actions.jsonl` 与导入记录；也支持从旧 `待筛选_<timestamp>/{reject,review}/` 桶接管导入。
  - 工作台与 CLI 都支持三桶任意互移：`review → reject`（主要场景）、`review → keep`、`keep → reject`、`reject → review` 等；支持单张、多选批量、整批事务与 undo；每次移动前校验 SHA-256 并写 `actions.jsonl`。
  - 仅普通 `triage/` 工作区允许三桶互移；`annotation/` 冻结目录禁止移动已有图片，只能标注和 collect 追加。
  - 现有 `sieve apply` 保持原样，用于一次性归档搬运；`triage import` 是工作区三桶模式，二者共用哈希校验与不覆盖规则，不重复造轮子。
- `sieve triage` 本地 Web UI（127.0.0.1）：
  - 绑定 `127.0.0.1` 且校验 `Host` 头（防 DNS rebinding）；CLI 打印一次性 bootstrap token，浏览器换取 HttpOnly / SameSite 会话 cookie 或使用 `Authorization` 头；写接口校验 Origin / CSRF 头 / Content-Type；只接受白名单内文件 id，`resolve()` 后检查位于允许根目录内，拒绝软链接逃逸；无 CORS、无 CDN、无外网、不自动上传。响应头加 `Content-Security-Policy: default-src 'self'`、`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`；缩略图解码设置最大像素 / 文件大小限制防解压炸弹，损坏图返回占位图。
  - 缩略图按需 `GET /api/thumb/<id>`，160px JPEG 缓存 `.triage-cache/thumbs/`，浏览器懒加载，不内嵌 base64，支持千张以上；`GET /api/items` 返回元数据。
  - `GET /api/items` 支持服务端筛选、排序、分页（默认 200/页），条目局部刷新；缩略图缓存 key=`sha256`+目标尺寸，生成并发受限、缓存可清理，避免千张以上页面卡死。
  - JSON API 契约：`GET /api/state`、`GET /api/items?query&filter&sort&page`、`GET /api/thumb/<id>`、`POST /api/collect/preview|commit|undo`、`POST /api/action`、`POST /api/undo`、`GET /api/conflicts`、`POST /api/export`；错误统一 `{ok:false, code, message}`；并发冲突返回 409 带 expected/current revision；写响应包含新 revision 与 action_id。
  - 卡片显示缩略图、当前 label/split/source、原始 verdict、flags/evidence、美学分、CLIP 相似度、OCR 文本片段、prompt 字段与备注输入；筛选预设包括当前目录、未标注、pool / baseline、各 flag、`aesthetic_too_low`、`aesthetic_low`、`ocr_text_detected`、有备注；支持搜索 filename / seed / 提示词片段与排序。
  - 快捷键 `G=good/keep`、`B=bad/reject`、`U=review`、`Z=undo`、方向键切换；标注保存后自动跳到下一张未标注；常用原因（密集 / 配色 / 脏污 / 非印刷）可一键追加 `note` 并保留自由输入。
  - 批量选择与整批确认；撤销校验 sha256；标签与目录冲突显示在“冲突”视图，不自动解决；只读验证集只显示标签与 collect 入口，移动按钮禁用且后端拒绝。
  - CLI 镜像：`sieve triage serve / import / move / label / export-labels / import-labels / undo`；与 UI 共用 service 与状态文件；支持从 report.json 或现有 `待筛选_<ts>` 桶导入（`--move` / `--copy`，冻结和默认用 copy）；导出 `filename,label,note,source,location,split,sieve_verdict` TSV（默认 UTF-8，可选 BOM，读兼容 GB18030 / CRLF / `reviwe` / 忽略 Zone.Identifier），可直接给 T10 / T11 使用；不修改 `report.json`。
- 测试与验收：
  - store / unit：移动、整批 undo 顺序与冲突、hash drift、外部改表冲突、崩溃恢复、WAL 重放、If-Match 409、迁移幂等/回滚、冲突类型与解决、编码、重名/sha8 改名、缺失文件、只读拒绝、collect 去重/策略/无 semantic 降级/磁盘上限/undo 隔离/无删除调用、API 分页与缩略图缓存、CSP 等响应头、解压炸弹拒绝。
  - HTTP API：用标准库客户端起本地服务测试，不依赖浏览器或外网；对 annotation 的移动请求返回拒绝且文件 sha 不变；缩略图按需返回。
  - UI live check：若本机可用，用 control-ui 技能驱动本地服务验证 collect 预览→确认、标注、review→reject 批量移动、undo、只读拒绝与外部改表重载，保存截图到 `.omo/evidence/`；默认 pytest 仍保持无浏览器、无外网依赖。
  - CLI 与 UI 交替操作同一份 labels.tsv / actions.jsonl / collect-log.jsonl 状态一致；read-only `annotation/` 的新候选只能通过 collect 追加，已有 161 张不可改动。
  - 文档更新 README、AGENTS、`annotation/README.md`；不把真实语料或标注文件放进单元测试；不引入外部 CDN、云端鉴权、远程 SD 调用或文件删除。
- 不做：不做云端 / 多用户鉴权（仅本机一次性 token）、不做桌面客户端、不自动改用户词表、不自动调用远程 SD 生成、不在 `annotation/` 移动已有基准图、不覆盖已有图片。

## T12 剩余增强（2026-12-26 已实现；第 7 项真实浏览器验收已完成）

> 实现记录：第 0、1、2、3、4、5、6 项已落地并有自动化测试；第 7 项 Node 脚本语法检查通过，真实浏览器因本机缺少浏览器与 Playwright/Selenium 跳过，证据见 `.omo/evidence/t12-live-report.md`。

**目标**：补齐 T12 的可恢复性、安全边界与 UI 闭环。**非目标**：远程 SD 调用、T11 提示词优化、T13 完整 scan/models UI。

**实施顺序**：0 共通约定与安全修复（先做）→ 6 测试底座（随每项补）→ 1、2（互相独立）→ 4 冲突解决 → 3 UI 批量 → 5 scan job → 7 `control-ui` 实测。每项单独可合并，结束跑默认 `pytest`；真实模型测试仍只在 `-m ml`，浏览器只在第 7 项使用。

### 0. 共通约定与安全修复（前置）

- **写锁与事务**：`TriageStore` 增加进程内 `threading.RLock`，所有写操作（label/move/import/conflict_resolve/undo/collect/backup）串行；跨进程 CLI 与 server 用 `fcntl.flock` 覆盖完整 read-check-write（当前只锁写入段，`expected_revision` 检查在锁外，存在 TOCTOU）。锁内重读 labels、校验 revision、执行文件操作、追加 action、原子替换 labels。锁文件位置与忽略规则保持不变，锁不可获取时返回可重试错误而非静默跳过。
- **统一 undo 栈**：可撤销类型为 `label`、`move`、`label_and_move`、`import`、`conflict_resolve`。`undo_last` 取最近一条 committed 且未被任何 committed `undo` 的 `undone_action` 引用的动作；没有则返回 400 `nothing_to_undo`，重复调用不能重复撤销同一动作。`undo` 本身只追加日志，不再被撤销。`undo` 前逐项校验当前状态等于动作后状态（标签/note/location/sha/目标文件），被外部改过返回 409 并列出冲突项。`collect` 撤销仍走独立批次 API，不进入通用 undo 栈。撤销 import 的 copy 模式把导入副本隔离到 `<root>/.triage-undo/<batch>/`，不删除；move 模式仅当原位置空且 sha 一致时移回。撤销 conflict_resolve 应用 action 中保存的 inverse，并恢复被归档行的原行序。`latest_action_id()` 与 `undo_last()` 共用同一套可撤销判定。
- **路径白名单**：`serve --allow-root PATH` 可重复，默认包含被 serve 的 root 与启动 cwd，启动时全部 `resolve()`。API 传入的任意路径（collect 的 report、候选源文件、job 的 root/out/config）必须 `realpath` 后落在某个 allow-root 内；拒绝 `..` 与符号链接逃逸，返回 403。写路径额外禁止落入冻结的 `annotation/images/`、`annotation/versions/`、`annotation/meta/`（store 内部管理文件除外）或任何被 serve 的 `labels.tsv` 所在根。collect report 必须是 allow-root 内普通文件，大小 ≤ 50 MB、images 条目 ≤ 20000；候选源文件必须是普通文件且不在冻结 `images/` 内；超限或越界拒绝整次请求。`/api/thumb`、`/api/action` 继续只接受 labels.tsv 白名单内的 filename。
- **认证与同源**：bootstrap URL 的 `?token=` 一次性有效（10 分钟过期），首次打开后 303 重定向到不带 token 的 `/` 并 `Set-Cookie: sieve_session=...; HttpOnly; SameSite=Strict; Path=/`；token 不复用于下次启动。`Authorization: Bearer` 继续供 CLI/测试使用。Host 必须精确等于 `127.0.0.1:<实际端口>` 或 `localhost:<实际端口>`；POST 的 Origin 若存在必须精确等于 `http://127.0.0.1:<实际端口>` 或 `http://localhost:<实际端口>`（修复当前按前缀匹配、会放行任意本地端口的问题）。Cookie 认证的 POST 必须带正确 `X-CSRF-Token`；Bearer POST 免 CSRF。CSP 改为每次页面生成 script nonce，去掉 `script-src 'unsafe-inline'`，保留 `default-src 'self'`、`img-src 'self' data:`、`nosniff`、`no-referrer`、`Cache-Control: no-store`。
- **冻结目录边界**：`annotation/` 下只允许改 `labels.tsv`、写 `meta/` 内部状态、通过 `sieve collect` append 到 `images/`、通过 `export-validation` 新建 `versions/<version>/`。`versions/` 是只读导出快照，不作为可 serve 工作区；`triage serve annotation` 与 `conflicts` 忽略 `versions/` 和 `reports/` 中的副本图片。
- **CLI 约定**：写操作默认 dry-run，`--yes` 执行；非法参数退出 2，状态冲突 409 等价退出，错误信息为中文并带机器可读 `code`（JSON 场景）。新增子命令与选项都写进 `--help`，旧 `triage import REPORT` 行为不变。

### 1. 旧 `待筛选_<timestamp>` 桶接管导入

- 扩展现有 `sieve triage import`：`REPORT` 位置参数改为可选，与 `--source-buckets DIR` 互斥（同时给或都不给退出 2）。`--workdir DIR [--move|--copy] [--yes] [--latest]`；默认 copy + dry-run。
- 源目录读取 `reject/`、`review/`（旧桶没有 keep）；目录名按 `待筛选_<timestamp>` 解析，`--latest` 只取最新一个，否则按目录名升序全部处理。以桶内实际文件为准，`mapping.tsv` 只提供元数据。
- `mapping.tsv` 匹配：解析 `source/target/verdict/dimensions/codes/reasons`，按 `target` 相对批目录路径后缀匹配，再用 filename 兜底；同一文件多行时合并 dimensions/codes/reasons；缺失或损坏时按桶名推断 `verdict`（`review`/`reject`）并记告警；兼容 UTF-8、UTF-8 BOM、GB18030、CRLF；忽略 `Zone.Identifier` 与隐藏临时文件。
- 计划项写入 `triage/import-log.jsonl`：源桶路径、mapping 来源、源文件、目标路径、原 verdict、dimensions/codes/reasons、sha256、动作结果；不把 verdict/reasons 写进 `labels.tsv` 的 note。新行：`label=""`、`source=absorb-<bucket-name>`、`location=<bucket>/<filename>`、`split=work-<workdir 目录名>`、`sieve_verdict` 取 mapping/推断值、`sha256` 计算。
- 去重与命名：按 SHA-256 跳过工作区已存在的图片并列预览；同名不同 sha 用 `<stem>-<sha8><suffix>`；缺失/损坏/无法解码文件跳过并标注原因；任何情况下不覆盖已有目标文件。
- 执行：`--yes` 前完成全部预检；单个文件失败（复制/移动错误）写入 failed action，其余项继续并按 WAL 对账，输出失败清单。导入动作写 `actions.jsonl`（`type=import`，含 copy/move 与每项 source/target）并支持统一 undo（见第 0 节）。

### 2. `triage export-validation` 生成新版本验证集

- 命令：`sieve triage export-validation ROOT --name <version> [--labels PATH] [--splits baseline-161] [--require-binary] [--copy-images] [--yes]`。`ROOT` 为 annotation 根，默认 `--labels ROOT/labels.tsv`；`<version>` 必须匹配 `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`，拒绝路径分隔符、`.`、`..` 与越界。
- 默认 `splits=baseline-161`，避免误纳入未标注 pool；`--splits` 支持逗号分隔；`--require-binary` 只保留 `good`/`bad` 且过滤 `review` 与空白标签；`--copy-images` 才复制图片，否则只引用 `ROOT/images/` 并校验。所有 row 先校验 filename 唯一、文件存在、sha256 与 `sha256` 列一致，任一失败列出全部问题并失败退出，不写半成品。
- 输出 `ROOT/versions/<version>/`：`labels.tsv`（保留原列与 split/source/sha/sieve_verdict；引用模式保留原 location；`--copy-images` 改为版本相对 `images/<filename>`）、`README.md`（版本、纳入 split、样本统计 good/bad/review、生成时间、源 labels revision 与 sha256）、`manifest.json`（version、created_at、source labels 路径/revision/sha256、splits、require_binary、copy_images、counts、`files: {filename: {path, sha256, size}}`、工具版本）。manifest 是下游定位文件的权威来源。
- 写入：检查版本目录不存在（存在即拒绝，不覆盖）；`--copy-images` 先按总大小 + 10% 余量检查磁盘空间；写临时目录完成后原子 rename 为正式目录；追加 `ROOT/versions/index.tsv`（version、created_at、splits、total、good、bad、review、copy_images、labels_sha256）。`annotation/versions/*/images/` 与临时目录写入 `.gitignore`。
- 下游：T10/T11 的 `--labels` 可指向 `annotation/versions/<version>/labels.tsv`；若同目录有 manifest，读取并重算校验文件 sha（`--copy-images` 时），不匹配失败；无 manifest 时按旧行为读取。baseline `annotation/labels.tsv` 与 `images/` 不被修改。

### 3. UI 批量多选

- 卡片增加 checkbox；支持本页全选、Shift 连选、跨分页保留选择。选择以 `(filename, sha256)` 存入 `Map`；刷新后剔除已不存在或 sha 已变化的项并显示“已失效 N 张”。提供“全选当前筛选结果”，先通过 `/api/items?ids_only=1&...` 拉取全部匹配项（上限 5000，超过要求缩小筛选），二次确认显示数量。
- 固定操作条显示“本页已选 / 总选中 N 张”、`G good / U review / B bad`、`→ keep / → review / → reject`、清空、反选；annotation 冻结时所有移动按钮禁用，后端仍 403 兜底。>10 张或任何移动/批量备注操作弹确认，列出数量、目标、冻结状态与失效项。
- `POST /api/action` 后端在写锁内先整批预检：filename 存在、文件存在、无 hash drift、冻结目录禁止 move、目标桶合法、目标路径不冲突；任一失败整批拒绝并在响应 `items` 中返回每项原因，不产生部分移动/部分标签。成功后单 `batch_id` 事务、整批 undo。批量备注只写同一 note；若选中项已有不同非空 note，默认拒绝，需 `overwrite_notes=true` 二次确认。
- 筛选/搜索/翻页不清空选择；执行后清空选择并刷新。快捷键 `G/B/U` 有选中时作用于选中集，否则作用于当前焦点项或首项；`Z` 撤销最近一批。当前页渲染保持分批，避免大筛选一次渲染全部卡片。

### 4. 冲突解决动作

- `GET /api/conflicts` 返回 `{id, type, filename, sha256, bucket, detail, options, ignored}`；`POST /api/conflicts/resolve {conflict_id, resolution, revision, confirm:true}`；CLI `triage conflicts ROOT [--show-ignored] [--resolve ID RESOLUTION --yes]`。冲突检测在锁内完成；文件 sha 校验按 `(path, mtime, size)` 做内存缓存并按 labels revision 失效。
- **ID 与忽略**：`id = sha1(canonical_json({type, filename, sha256, bucket, detail}))[:12]`，只包含该冲突自身事实。无关行的标签编辑不会改变 id；该冲突涉及的文件/标签/桶状态变化后 id 变化。`ignored-conflicts.json` 只按 id 记录（含 type、filename、sha、reason、created_at），不绑定全局 revision，因此不会被无关编辑清空；id 变化时旧忽略项自动失效并重新显示，后台可清理失效项。默认过滤 ignored，`--show-ignored` / UI 开关显示。
- 解决动作表（均在同一事务写 `actions.jsonl` 的 `conflict_resolve`，保存 inverse 供 undo；`revision` 不匹配返回 409 且不修改）：

| 类型 | 动作 | 行为 |
| --- | --- | --- |
| `missing_file` | `remove_label_to_backup` | 备份 labels，把行（含原行序）移入 `meta/orphan-rows.tsv`；undo 按原行序恢复 |
| `missing_file` | `ignore` | 写 ignored 记录 |
| `unknown_file` | `add_blank_label` | 计算 sha，追加空白行；annotation 用 `split=pool`、`source=unknown-file`，工作区用 `split=work-<name>`；undo 移除该行 |
| `unknown_file` | `ignore` | 写 ignored 记录 |
| `sha_changed` | `accept_new_sha` | 只更新该行 sha256，保留 label/note；undo 恢复旧 sha |
| `sha_changed` | `ignore` | 写 ignored 记录 |
| `label_dir_mismatch` | `trust_dir` | 仅工作区：label 按 bucket 映射（keep→good、reject→bad、review→review），保留原 note；undo 恢复 |
| `label_dir_mismatch` | `trust_label` | 仅非冻结工作区：按 label 移动文件到对应 bucket（空/review→review）；目标冲突则拒绝；冻结 annotation 不提供该选项 |
| `orphan_action` | `mark_failed` / `mark_committed` | 仅当该 action 的所有项都分别处于动作前/动作后状态时允许；否则只提供 `rollback` 或 `ignore` |
| `orphan_action` | `rollback` | 将已移动文件按 sha 校验移回原位置且目标不冲突，然后标 failed；undo 重新应用原动作需重新校验 |
| `duplicate_filename` | `keep_first` | 按行序保留第一条，其余重复行备份到 `meta/duplicate-rows-<batch>.tsv` 后移除；undo 恢复 |
| 任意 | `ignore` | 写 ignored 记录；undo 删除该 ignore |

- `external_edit` 不出现在冲突列表，只通过 409 + 重载处理。`add_blank_label`/`accept_new_sha`/`trust_dir` 属于标签修改，冻结 annotation 允许；任何移动文件的解决动作在冻结目录禁用。UI 冲突卡片按 `options` 渲染按钮，二次确认显示将改动的行/文件，409 时提示重载。

### 5. UI 内触发扫描任务

- job 存于 `<served root>/meta/jobs/<job_id>.json`（uuid4 hex），写入原子替换；记录 id、status（`queued|running|done|failed|cancelled|interrupted`）、created/started/finished、root/out/config 的 resolved 路径、allow_roots 快照、done/total/current、out_dir、report_path、error_code/error_message、cancel_requested；最多保留最近 50 个终态 job，启动时可清理更旧记录。
- 队列：服务启动时创建单 worker 线程与 FIFO 队列，同一时间只跑 1 个 scan，其余 queued。相同 `(root, out, config)` 已在 queued/running 时幂等返回已有 job id。`cancel` 置位事件，在下一张图片开始前停止并标 cancelled，不写最终 report（out 目录保留 partial 并在结果中说明）。服务重启时残留 running/queued 一律标 `interrupted`，不自动重跑。
- 管道扩展：`run_pipeline` 增加向后兼容的可选 `progress` 与 `should_cancel` 回调；scan job 用回调更新 JSON（节流到每张或每 250ms）并检查取消。T12 只暴露最小参数 `{root, out?, config?}`，其它 scan 选项归 T13。
- 路径与安全：`root/out/config` 均需通过第 0 节 allow-root 校验；`root` 必须是目录；`out` 默认 `<cwd>/triage-out/<job_id>`，若不在 allow-root 内则用第一个 allow-root；`out` 不得位于 `root` 内、不得位于冻结 `annotation/` 内（含 `images/`、`versions/`、`meta/`），否则 403。config 必须是 allow-root 内普通文件；拒绝符号链接逃逸。job 持久化不含 token。
- API：`POST /api/jobs/scan`、`GET /api/jobs/<id>`、`POST /api/jobs/<id>/cancel`、`GET /api/jobs`。UI 候选采集页增加目录/输出/配置输入、启动、进度条（500ms 轮询，页面刷新用 localStorage 中 job id 恢复）、取消；完成后显示统计与“用此报告预览采集”按钮，把 `report_path` 带入 collect 预览；错误显示中文与等价退出码。

### 6. 测试与性能补强

- 新增测试按模块组织：`tests/test_triage.py`（core 补充）、`tests/test_triage_import.py`、`tests/test_triage_jobs.py`、`tests/test_triage_server.py`（扩展）。全部使用 Pillow 合成夹具，不依赖真实语料、模型、浏览器或外网；用线程 + Event 测试并发，不用固定 sleep 赌时序。
- WAL/崩溃：intent 后文件已移动无 committed 时 reconcile 补 committed；文件未动补 failed；部分移动产生 `orphan_action`；reconcile 幂等；`mark_failed`/`mark_committed`/`rollback` 前置条件；每条 action 只处理一次。
- 锁与并发：两个线程/两个 store 用同一 `expected_revision` 并发 label，恰好一个成功另一个 409；外部改 labels 后提交 409；并发 append actions 不丢行；双请求同时 undo 只有一次成功；缩略图缓存并发生成不产生损坏文件。
- 导入：mapping 多行合并与缺失 mapping 推断、GB18030/BOM/CRLF、Zone.Identifier 忽略、SHA 去重、同名不同 sha 命名、损坏图跳过、copy/move 执行与失败的 WAL、undo 隔离/移回、dry-run 不落盘。
- export-validation：manifest 与 index 生成、`--require-binary`、`--copy-images` 路径改写与 sha 校验、dry-run 不写、已有版本拒绝、缺文件/sha 不符列出、版本名非法拒绝、下游 manifest 校验失败。
- 冲突：每种 resolution 与 undo；ignore 在无关编辑后仍有效、在该冲突状态变化后失效；冻结目录 `trust_label` 不可用；409 revision；duplicate/orphan 行归档与恢复。
- 服务与安全：错误端口 Host/Origin 拒绝；bootstrap token 只能成功一次并 303 清除 URL token；cookie 无 CSRF 拒绝；CSP 无 unsafe-inline script；请求体过大 413、非法 JSON 400；collect report/候选源越界与符号链接逃逸 403、超限拒绝；`ETag`/`If-None-Match` 304 与 revision/report mtime 缓存失效；路径含空格、中文、大小写差异。
- job：排队/幂等/取消/重启标 interrupted/保留上限；allow-root 越界、out 位于扫描源或 annotation 均拒绝；假 pipeline 注入回调测试进度与取消。
- 保留策略：`meta/backups/` 默认保留最近 20 份（测试注入较小值），超限清理最旧；缩略图缓存支持 `--thumb-cache-max-mb`（默认 200）按 mtime 驱逐，未引用/损坏图返回友好错误。`/api/items` 与 report index 按 revision/mtime/size 做有界内存缓存并加锁。

### 7. `control-ui` 实测

- 用临时工作区加固定小夹具（合成图片、小 report、预置缺失/未知/sha 变化/目录不一致冲突），启动 `sieve triage serve`，用 `control-ui` 在真实浏览器走：筛选/搜索/分页、单张 G/B/U、备注、批量选择与 Shift 连选、全选当前筛选、批量标注、review→reject 与 keep→reject 移动、整批 undo、collect 预览/确认/撤销、冲突解决与忽略（含 409 重载提示）、scan job 启动/进度/取消/刷新恢复、只读移动拒绝、键盘 G/B/U/Z。
- 每个场景保存截图 `.omo/evidence/t12-live-<scenario>.png`，并写 `.omo/evidence/t12-live-report.md`：场景、预期、实际、pass/fail、浏览器控制台报错、服务端日志摘要。本机缺浏览器或技能不可用时明确记录跳过原因，不伪造截图或结果。默认 pytest 仍不依赖浏览器与外网。

**执行方案与结果（2026-12-26 已完成：WSL 内共享 Playwright 1.66.1 + headless Chromium，10/10 场景通过）**

**目标**：在 WSL 内完成 T12 第 7 项真实浏览器验收并留下可复跑工具与证据。**非目标**：视觉像素级对比、多浏览器兼容、性能基准、生产依赖、真实语料、外网请求。

- **工具安装与共享复用（用户级，不进项目依赖）**：
  - 固定浏览器目录 `~/.local/share/playwright`，在 `~/.profile` 与 `~/.bashrc` 设置 `export PLAYWRIGHT_BROWSERS_PATH="$HOME/.local/share/playwright"`；不使用 `/tmp`，不设 `PLAYWRIGHT_BROWSERS_PATH=0`。脚本启动时显式检查该变量存在且可写，缺变量给出 export 命令并退出，不自动下载到默认位置。
  - `python3 -m pip install --break-system-packages --user playwright`；`python3 -m playwright install chromium` 一次下载到共享目录。不改 `pyproject.toml` / `package.json`，不引入 apt / snap / 宿主机浏览器 / 反向代理。安装前检查磁盘剩余空间（至少约 500 MB），记录 `playwright --version`、Chromium 可执行路径、`du -sh ~/.local/share/playwright`。
  - 验收脚本只使用现成浏览器，缺少时提示安装命令并非零退出。共用验证：连续两次启动浏览器确认第二次无下载、共享目录大小不变；可选用一个最小临时脚本以相同 `PLAYWRIGHT_BROWSERS_PATH` 启动，确认其他项目可直接复用。
- **夹具与隔离**：
  - 模板 `/tmp/opencode/t12-live-fixture/template`，全部 Pillow 合成图，不使用真实 `annotation/`、真实语料或标签；生成函数固定参数，保证每次图片 sha、report、标签完全一致，优先复用 `tests/fixtures.py`。
  - 夹具变体显式定义并由场景注册表引用：`annotation`（筛选/标注/collect/冲突/路径弹窗）、`triage`（三桶移动/目录不一致冲突）、`jobs`（扫描目录 + 足够大的合成图片集 + 可选 config）、`conflict`（缺失/未知/sha/重复）。每个场景复制模板到独立 scratch，启动独立 `sieve triage serve <scratch/...> --allow-root <scratch>` 子进程；通过场景删除 scratch，失败场景保留到 `/tmp/opencode/t12-live-failures/<scenario>/`。
- **脚本结构与可复跑性**：
  - 可复跑脚本 `.omo/tools/t12_live_browser.py`（可选工具，不进包、不被 pytest 收集），临时副本 `/tmp/opencode/t12_live.py` 仅用于调试；支持 `--only <scenario>`、`--headed`（WSLg 调试）、`--keep-fixtures`、`--update-report`，默认 headless。
  - 场景注册表每条记录 `{name, fixture, steps, expected_dialogs, expected_errors, screenshots}`；公共 helper 负责 `start_fixture_server`、`new_context`、`accept_dialog`、`assert_labels`、`assert_actions`、`shot`、`redact`。场景函数只写操作与断言，不重复启动/清理逻辑。
  - 结果写结构化 `.omo/evidence/t12-live-results.json`（场景、状态、耗时、截图列表、console/pageerror/网络错误、dialog 记录、服务端摘要），`--update-report` 生成 `.omo/evidence/t12-live-report.md`，不手工维护两套 pass/fail 文本。
- **服务、浏览器与网络**：
  - 用 `python3 -m pattern_sieve triage serve ... --port 0` 启动真实 CLI，从标准输出解析 token URL；解析失败或 10 秒内未就绪判失败并保留 stderr。服务只绑 `127.0.0.1`，浏览器与 server 同在 WSL，不改 Host/Origin 规则。
  - 首次访问 token URL 允许 303 到 `/`，后续同 context 使用 cookie；服务端 stdout/stderr 写 scratch，报告前把 token/cookie 替换为 `REDACTED`。每场景独立 browser context 避免 cookie/localStorage 串场景；验证 session cookie 为 `HttpOnly`、`SameSite=Strict`。
  - Chromium 默认 headless + 默认 sandbox；WSL 内核导致默认启动失败时先记录原始错误，再尝试 `args=["--no-sandbox"]` 并在报告注明原因，不静默降级。`context.route` abort 所有非 `127.0.0.1` / `localhost` 请求并记录，出现外部请求判失败。
  - 每场景开启 Playwright tracing，通过时丢弃，失败时保存 `/tmp/opencode/t12-live-failures/<scenario>/trace.zip`；动作默认 5 秒、场景 60 秒超时。退出时关闭 browser/context/server 并清理临时进程。
- **交互与断言**：
  - 只使用真实角色/文本/`data-*` 选择器和 Playwright 自动等待/`expect`，不写固定 `sleep`。`confirm` / `alert` 由 `page.on("dialog")` 按场景声明接受或取消，并断言文本包含数量/目标/冻结/覆盖提示；未声明 dialog 判失败。
  - 收集 `console`、`pageerror`、`requestfailed`；除显式预期的 409、确认框外出现错误判失败。预期 409 场景由脚本直接改 scratch `labels.tsv`，触发动作断言 UI 提示，再点刷新重载后重试成功。
  - 每步同时断言 UI 与磁盘真实状态：`labels.tsv`、`actions.jsonl`、文件桶位置、collect 副本与 `meta/collect-undo/<batch>`、job JSON/report 路径；不能只看 toast 或 DOM。关键状态截图保存 `.omo/evidence/t12-live-<scenario>.png`；失败另存完整 HTML、截图、trace。
- **场景清单**：
  1. 启动认证：token 303 换 cookie、刷新保持会话、cookie 属性、CSP 无违规、无外部请求。
  2. 筛选、搜索、分页、排序。
  3. 单张 G/B/U、备注保存、焦点与键盘 G/B/U/Z；导出 `labels.tsv` 下载并校验表头/行数。
  4. 批量选择、Shift 连选、全选当前筛选、清空、反选、批量标注、备注冲突与覆盖确认。
  5. 模式切换与移动：仅标注 / 标注并移动 / 仅移动，review→reject、keep→reject，整批 undo；annotation 只读移动禁用与后端拒绝。
  6. collect：预览、确认复制、`pool-<batch>` 行与文件、批次撤销与 quarantine；report 路径选择与手动回填。
  7. 冲突：缺失/未知/sha/重复/目录不一致的解决与忽略、show ignored、外部改表 409 后刷新重试。
  8. scan job：目录/输出/配置选择、启动、进度、完成、“用此报告预览采集”、刷新恢复、取消、非空 out 覆盖确认。夹具扫描集先用真实 `sieve scan` 实测单张耗时，选 N 使完整扫描至少 5 秒；取消前等状态进入 running；不把已完成任务写成 cancelled。
  9. 路径选择弹窗：允许根、面包屑、上一级、路径前往、隐藏开关、扩展名过滤、新建子目录名、越界报错、打开逐级回退、localStorage 记住目录恢复。
- **执行结果（2026-12-26）**：`PLAYWRIGHT_BROWSERS_PATH=~/.local/share/playwright`，Playwright 1.66.1，Chromium `chromium-1260` + headless shell 已安装并验证第二次启动无下载；`python3 .omo/tools/t12_live_browser.py` 10 个场景全部通过（auth、filters、single、batch、moves、collect、conflicts、triage-mismatch、jobs、picker），截图 14 张；过程中发现并修复 5 个实际问题（Shift 连选事件、备注保存 revision、路径弹窗旧列表、冲突页撤销刷新、`show_ignored=0` 解析），详见 `.omo/tools/README.md` 与 `.omo/evidence/t12-live-report.md`。
- **验收门槛**：
  - **G1 工具**：`PLAYWRIGHT_BROWSERS_PATH` 指向共享目录且可写；Playwright/Chromium 能启动；项目依赖文件无改动；第二次启动无重复下载。
  - **G2 隔离**：默认 `pytest` 仍为 127 默认 + 8 ml，不导入 Playwright；浏览器脚本不被 pytest 收集；零外部请求；除声明项外零 console/pageerror。
  - **G3 场景**：第 1 到 9 项全部 pass；关键截图存在；结果 JSON 与生成的 Markdown 一致；截图仅含合成夹具。
  - **G4 状态**：所有磁盘断言通过；失败场景有现场与 trace；进程与临时 scratch 清理完成；报告与日志无 token/cookie。
  - **G5 复用**：报告记录共享目录版本、大小与第二次复用验证结果；其他项目按同一 `PLAYWRIGHT_BROWSERS_PATH` 可直接启动浏览器。
- **失败处理与收尾**：
  - 产品缺陷：用 harness 复现后先补自动化测试并修代码，跑默认 + ml 测试，再重跑目标场景与全套。时序问题：实测并调整夹具规模或等待条件，不放宽断言、不伪造 pass。环境问题：明确记录失败/跳过原因，不把第 7 项标完成。
  - 更新 `.omo/evidence/t12-live-report.md`（由结果 JSON 生成）与计划第 7 项状态；`.omo/tools` 脚本可复跑说明写入报告或 `.omo/tools/README.md`。提交拆分：可选 harness 与结果 JSON、截图与报告、计划/文档更新。
  - 临时夹具与 server 进程退出时清理；`sieve.toml` 用户未提交改动不触碰。

### 8. 路径选择弹窗（UI 文件/目录浏览，T12 后续增强，2026-12-26 已实现）

**目标**：工作台里所有路径输入都能点“浏览”选择，不再手抄绝对路径。**非目标**：不上传文件、不在弹窗里读写内容、不新增 CLI 功能、不引入前端构建链。

**字段注册表**（一套配置驱动，不在各处重复分支）：

| 字段 | mode | 扩展名过滤 | 可清空 | 其他 |
| --- | --- | --- | --- | --- |
| `scan-root` | `dir` | 无 | 否 | 必填，必须是已存在目录 |
| `scan-out` | `dir` | 无 | 是 | 允许新建子目录名；非空目录提交需确认 |
| `scan-config` | `file` | `toml` | 是 | 选现有文件 |
| `report-path` | `file` | `json` | 是 | 选现有文件；job 完成后仍可自动回填 |

后端只增加目录/文件浏览能力；选中路径在 `JobManager.submit_scan`、collect 提交时继续按现有 allow-root 与冻结目录规则重新校验，弹窗结果不可信。

#### API 契约（单接口）

`GET /api/fs/list?path=<dir>&mode=dir|file&ext=json,toml&hidden=0|1`

- 响应：`{ok, root, path, parent, roots: [...], entries: [{name, path, type: "dir"|"file"}], truncated}`。只返回名称、解析后的路径、类型，不返回 size/mtime/内容。
- `mode` 只允许 `dir`（默认）或 `file`；`file` 模式始终返回目录（用于继续导航）加上匹配 `ext` 的文件；`ext` 大小写不敏感、可省略（省略则返回全部文件）；`dir` 模式只返回目录。移除无用的 `any` 模式，减少状态。
- 不传 `path` 时返回 `roots` 并浏览第一个允许根。允许根嵌套时取包含 `path` 的最深根，`parent` 到该根即 `null`，禁止上跳回父目录。
- 目录排序：目录优先，`localeCompare` 数字友好排序；隐藏项默认不返回，`hidden=1` 才显示。
- 错误码：未认证 401；Host 错误 403；路径不在允许根 403 `path_not_allowed`；目录不可读 403 `unreadable_dir`；不存在 404 `dir_not_found`；路径是文件 400 `not_a_directory`；非法 mode/hidden 400 `invalid_query`。
- 用 `os.scandir` 扫描，最多收集 `MAX_FS_ENTRIES + 1`（默认 2000）项后排序截断，设置 `truncated=true`；大目录不排序全量。
- 符号链接：对每个条目 `resolve()`；目标落在某个允许根内的目录/文件返回解析后的真实路径与类型；目标越界或解析失败的条目直接跳过。目录只列一层，不递归；不跟随链接递归，避免环。
- 复用现有认证与安全头（Bearer 或 session cookie、Host 校验、`no-store`、CSP）；GET 无副作用，不需要 CSRF。

#### UI 行为

- 每个字段输入框旁放“浏览”按钮；手输/粘贴仍可用，旁边按字段显示“清空”（可清空字段）。
- 打开弹窗时的起点：输入值存在且是目录则打开该目录；是文件则打开父目录并高亮该文件；不存在或越界则逐级尝试父目录，最后回退第一个允许根并提示原路径不可用。
- 弹窗内容：
  - 允许根快捷键 + 面包屑 + 上一级（到当前根禁用）。
  - 可粘贴路径的“前往”输入框，走同一个 `/api/fs/list` 校验。
  - 列表行：单击选中，目录双击或 Enter 进入；文件模式单击文件后“选择此文件”，目录模式用“选择当前目录”。
  - `scan-out` 额外显示“新建子目录名”输入，只允许单个路径段（拒绝 `/`、`\`、`.`、`..`），回填 `当前目录/名称`；若选中的已有目录非空，提交前弹确认并明确会覆盖 `report.json/report.tsv/review.html`，不删除其余文件。
  - 隐藏文件开关、“刷新”当前目录。
- 并发与状态：每次列目录递增 request id 或使用 `AbortController`，忽略过期响应；目录被删除时显示中文错误并提供返回根目录/刷新按钮。弹窗打开时锁定背景焦点，关闭恢复原焦点，Escape 关闭。
- 记忆：按字段存 `localStorage["sievePicker:<field>"]`，只存目录，不存 token；读取后若已不在允许根或无权限则忽略。
- 所有 HTML/JS 用现有单文件原生方式与 CSP nonce，继续不引入框架、CDN 或构建步骤。

#### 安全边界

- 目录浏览扩展了“可列名”的表面，但仅限 `--allow-root`；不提供新建/删除/改名的 FS API，`scan-out` 新目录仍由 job 运行时创建。
- 不返回文件内容；符号链接与 `..` 逃逸在列表与提交两处分别校验，防止列表后链接被替换。
- 隐藏文件默认不列；错误信息不泄露允许根之外的路径细节。
- 若用户要选默认根之外的目录，启动 `serve` 时显式加 `--allow-root`；弹窗显示当前允许根列表。
- `POST /api/jobs/scan` 若 `out` 已存在且非空，要求请求带 `overwrite_out=true`（否则 409 `out_not_empty`）；UI 在选择非空目录时二次确认后带上。该检查只影响 scan 报告输出，不删除任何文件。

#### 测试与验收

- 新增 `tests/test_triage_fs.py`（或并入 server 测试）：
  - 未认证 401、错误 Host 403、非法 mode/hidden 400。
  - 根内列目录、目录优先排序、`parent` 正确、嵌套允许根取最深根且根处 `parent=null`。
  - `..`、根外路径、符号链接指向根外均拒绝或跳过；根内符号链接返回解析真实路径；路径含空格/中文/大小写差异。
  - `mode=dir` 只出目录；`mode=file` 出目录 + 扩展名匹配文件；隐藏开关；`MAX_FS_ENTRIES` 截断（测试可 monkeypatch 上限）。
  - 不存在目录 404、文件传作 path 400、无读取权限目录 403（权限测试在能 chmod 的环境执行）。
  - 选中路径用于 scan job / collect 时仍受原有校验；`out_not_empty` 需 `overwrite_out`。
- 页面验收：HTML 含四个 `data-picker` 字段与弹窗结构；提取内联脚本 `node --check` 通过。真实浏览器交互按第 7 项的环境条件执行；本机无浏览器时记录跳过，不伪造截图。

#### 实施顺序

1. 后端 `list_directory` 纯函数 + `GET /api/fs/list` + `out_not_empty` 守卫 + 测试。
2. 前端字段注册表、单个弹窗组件、接入四个输入框，`node --check`。
3. README / AGENTS / 计划补充，跑默认与 ml 测试，提交。

## T13：CLI 全功能 UI 覆盖（2026-12-27 已完成）

**目标**：做到“CLI 有的，UI 都能做”，CLI 与 UI 共用 service 层、参数 schema、默认值、状态文件与安全策略；不新增 CLI 之外能力，不维护两套业务逻辑。`serve` 启动参数（`--labels / --port / --allow-root / --thumb-cache-max-mb`）是唯一明确例外。**非目标**：远程 SD、云鉴权、多用户、CDN、前端构建链、像素级视觉复刻。

**实现进度（2026-12-27）**：已完成 T13a 基础与主要页面：`errors.py`、`service_*.py`、`workspace.py`（操作锁 + ArtifactRegistry）、`ui_coverage.py` + 覆盖矩阵测试、`web/` 路由注册/中间件、通用 JobManager（scan/models-fetch/prompt-report，保持旧 job 兼容）、CLI scan/apply/models/prompt 改调 service、Legacy `/` 保留与静态 `/app` 七页面（scan/review/collect/apply/models/prompt/config）、T12 缺失工具表单与 collect 高级参数、`/api/about|config/preview|scan/config-preview|models/list|verify|jobs/models-fetch|jobs/prompt-report|apply/preview|commit|prompt/*|triage/*|actions|artifacts|static`、service/API/覆盖矩阵测试与共享 Playwright smoke（7 页 + 配置预览 + 模型列表 + apply 预览/确认 + compare 通过）。剩余增强：apply commit 默认 job 化与取消/部分成功细化、T12 legacy 全面使用操作锁、collect/export-validation 等同步产物 registry 登记、operations.jsonl 审计、静态 JobStore/UIState 完整化、T13 全量行为测试与 legacy 页面迁移决策。新增实现（2026-12-27）：CLI triage 工具改调 `service_triage`；`OperationLock` 覆盖 service_triage 与 legacy 写路由；`tests/test_cli_compat.py`、`test_t12_api_contract.py`、Node 静态 JS 单测、行为/限额/产物/审计测试；apply job `/api/jobs/apply`（进度/取消/partial mapping）；`model_status` hash 缓存与 verify fresh；ArtifactRegistry/operations 文件锁与轮转；about schema 去重缓存；`/app` CSP `style-src 'self'`；前端错字段标记/409 横幅/表单状态恢复/脏表单保护；静态 `/review` 工作台与 `/app#/review` iframe，Playwright smoke 覆盖。当前 160 默认 + 8 ml 测试通过。R4 最终收尾已完成：T12 10 场景在 `/review` 与 `/` 均通过；`/` 切静态工作台、`/legacy` 回退一版；`_html_page` 已删除并更新测试；legacy API 写路由已记录操作审计、CLI conflicts 写锁已补。`/legacy` 与 `static/legacy-workbench.html` 于 2026-12-27 清理删除，nonce CSP 分支一并移除。单入口收口：CLI 只打印 `/app?token=...`，`/` 303 重定向到 `/app`，`/review` 仅作为 `/app#/review` 的 iframe 目标保留。

### T13 剩余增强（2026-12-27 优化，约 3 到 4 天，含 R4 旧工作台迁移，可独立停点）

> 当前状态（2026-12-27 更新）：R1-R3 与 R4 静态 `/review` 主体已实现；本节 R4 最终收尾为当前剩余 T13 工作，约 0.75 到 1 天。

**范围决策**：R1 到 R3 先保留 T12 旧 `/` 审阅工作台（新 `/app` 的“审阅与标注”页放工具表单并链接旧页），不同时维护两套 T12 功能；R4 在 R1 到 R3 稳定后一次性把 T12 工作台迁入静态模块并切换 `/`，迁移前旧页只接受安全修复、功能冻结。不新增 CLI 之外功能，不重复 T14（大图预览/动态筛选）。

**R1 行为覆盖与并发锁（约 1 天）**

- `tests/test_cli_compat.py`：记录所有命令 `--help` 选项、默认值、成功输出关键字与失败退出码的关键快照；`service` 默认值 vs Typer 默认值自动比对（api_only 字段除外）。
- 覆盖矩阵从“存在性”升级为“行为性”：表驱动测试为每个非 api_only 选项发送一个非默认值，走 service/API/CLI 断言真正影响请求或校验；同时断言 API 响应包含预期字段、`exit_code`、错误 `code/http_status/field_errors`；`path=True` 字段从 dataclass metadata 推导并注入路由 `path_fields`，自动测试每个声明路径字段越界/符号链接返回 403/400；请求大小上限（config_text/base prompt/reports/filenames）覆盖 413/400。
- CLI `triage import / move / import-labels / export-labels / export-validation / verify-validation / migrate-annotation` 改调 `service_triage`（保持输出/退出码兼容）；legacy 页面路由与 CLI 共用同一锁规则。
- **操作锁全覆盖**：提供统一 `@workspace_operation(root_arg, mode)` / helper（自动解析目标 root、按 `exclusive|shared` 取锁并保证释放），service_triage 所有写操作、collect commit/undo、T12 legacy collect/conflict resolve/action/import 等写路由全部走同一封装（或迁移到 service）；锁顺序固定 `OperationLock -> TriageStore.lock`；scan 源共享锁；apply/dest、triage workspace、collect annotation 独占锁；冲突返回 409 `workspace_busy`；不可对扫描源目录创建 meta/隐藏文件（非 workspace 源用 cache 锁路径）。
- 并发测试：CLI+API 同时写同一 workspace 一个成功一个 409；scan 与 apply/collect 同源冲突；job 启动前复验路径；重复锁释放/异常释放；无死锁。
- 静态 JS 增加 Node 内置 test runner 单测（无第三方依赖）：`esc()`、路由解析/序列化、job 进度格式化、artifact URL、表单值转换；现有 `node --check` 保留。

**R2 Apply job、产物与审计（约 0.5 到 1 天）**

- `service_apply.execute_apply` 增加可选 `progress(done,total,label)` 与 `should_cancel()`；在移动每个文件前后检查取消；取消/失败写 `mapping.partial.tsv`，保留已完成文件并返回 `partial=true`/已完成 mapping artifact，不删除目标。
- **prompt-report 中途进度/取消**：`build_prompt_report` 增加向后兼容的可选 `progress`/`should_cancel` 回调，在 join、分组统计、输出阶段检查；Job 取消/失败明确 `partial` 与已生成文件状态，不把取消写成 done，测试中途取消。
- `JobManager` 增加 kind `apply`（`/api/jobs/apply`）：请求含 report/dest/verdict/yes/plan_hash/timestamp；服务端强制 confirm + plan_hash；进度单位 `files`；取消时停止后续文件并保留 partial 结果；旧 `/api/apply/commit` 同步端点保留用于兼容/测试，UI 改用 job 并显示进度/取消/部分成功。
- 预览响应限制：`/api/apply/preview` 默认只返回前 200 条 moves + `truncated/total`，完整计划可下载/登记为 artifact（或明确说明总条数），避免大报告撑爆浏览器。
- **模型列表性能**：`model_status` 当前每次对全部缓存模型文件做 SHA-256，本机实测约 10 秒；UI 打开模型页会明显阻塞。增加按 `(path, size, mtime_ns)` 的进程内/持久化校验缓存，`--verify` 仍重新计算，缓存失效或缺失时回退；模型列表首屏不阻塞其它请求，测试缓存命中与文件变化失效。
- **ArtifactRegistry 补登记**：collect commit 的 report subset、export-validation 的 manifest/labels/README/index、export-labels 的 out 文件、prompt sync 输出（已有）统一在 server 上下文登记；仍遵守 CLI 默认不写 registry、缺失/变化 410、attachment 下载。
- **操作审计**：server 上下文同步写操作追加 `meta/operations.jsonl`（ts/kind/params 摘要/exit_code/artifact_ids，脱敏，最多 500 条）；CLI 默认不写；`operations.jsonl` 与 `artifacts.json` 的 read-modify-write 统一用 workspace 操作锁或专用文件锁保护，测试同时写、异常中断、脱敏、轮转（只清理旧日志/元数据，不删业务文件），并发追加不撕裂。
- 请求上限/缓存：`/api/about` 合并重复的 `commands`/`schemas` 字段为一个 `commands` schema 并在进程内只读缓存；jobs/artifacts 列表上限；artifact registry 并发写/损坏容错补测；config preview 不写文件测试；静态 `/app` 样式迁到 CSS class 后收紧 `style-src 'self'`（旧内联页曾用独立 CSP，已随 R4 清理删除）。

**R3 前端状态与浏览器验收（约 0.5 到 1 天）**

- 前端 `UIState`：各页面表单/筛选状态写入 hash query 或 sessionStorage，刷新/返回恢复；`setDirty` 接入表单输入，脏表单切换路由时提示；`api.js` 的 401 已停止轮询并显示会话横幅，补齐 409 时“数据已变化，重新载入”全局横幅/重试。
- `JobTracker` 统一用于 scan/models/apply/prompt 页面，按 kind 保存最近 job id；404 清除本地 id 并提示；同一 job 不重复轮询；models fetch/apply job 进度使用 `progress_unit`（bytes/files/images）。
- 表单错误从 `field_errors` 标到对应输入附近：`api.js` 给匹配 `[name=field]` 的控件加 `aria-invalid` 与字段下方消息 + 顶部摘要，不只显示主 error；旧 `/` 页面不改。
- 扩展 `.omo/tools/t13_live_browser.py`：真实 headless 场景覆盖 scan job 完整运行+报告 artifact 下载、apply job/同步预览+确认/取消或 partial、models list/verify（空目录）与本地 HTTP mirror 成功/失败/force 确认（不联网外网）、prompt-report job/variants/compare artifact 下载、triage 工具表单（export/verify/migrate/undo 选择）、XSS 恶意字符串渲染安全、artifact 410、1024 宽度关键控件、Tab/Escape 焦点；截图/结果更新 `.omo/evidence/t13-live-*`；仅缺浏览器记录跳过；同时收紧 `/app` CSP `style-src 'self'`（移除内联 style 属性）。
- 文档更新 README/AGENTS/计划，记录 T13 剩余项完成状态。

**R4 最终收尾：切换静态工作台与清理（约 0.75 到 1 天，必须在 R1 到 R4 主体通过后执行）**

**最终状态（2026-12-27）**：R4 已完成。`/review` 由 `static/workbench.html + workbench.css + workbench.js` 提供，`/app` 为唯一入口，`/` 303 重定向到 `/app`，`/app#/review` 以 iframe 挂载；T12 10 场景在 `/` 与 `/review` 均通过；`/legacy`、`static/legacy-workbench.html` 与 `_html_page` 内联实现已删除，nonce CSP 分支已移除；legacy API 写路由保留操作审计，CLI conflicts 写锁已补。以下步骤保留为执行记录。

1. **静态工作台全量回归（先做，不切 `/`）**
   - 参数化 `.omo/tools/t12_live_browser.py`：支持 `--workbench-route legacy|review`（或环境变量），默认仍测 `/`；同一套 10 场景分别跑旧 `/` 与 `/review`（以及 `/app#/review` 的 frameLocator 版本），各出一组结果/截图，旧基线不动，新结果写 `.omo/evidence/t12-live-static-*`。
   - 验收：10/10 场景在新静态路由通过、零 pageerror/console error/外部请求、无 inline script；`test_t12_api_contract.py` 不变；`/review` 的 CSP 为 `script-src 'self'`、`style-src 'self' 'unsafe-inline'`（工作台仍有 style 属性）且 `frame-ancestors 'self'`。
   - 若旧工作台脚本与新壳有差异，只允许修复静态副本；旧内联页保持冻结。

2. **加 `/legacy` 回退并切换 `/`**
   - 新增认证路由 `/legacy` 返回旧内联 `_html_page`（仅过渡一版）；保持 `/?token=` bootstrap 303 到 `/`、`/app?token=` 303 到 `/app`。
   - 切换 `/` 认证后的 GET 直接返回静态工作台文档（与 `/review` 同内容，含 meta csrf，外部 script），不再输出旧内联页；这样旧 T12 浏览器脚本/书签访问 `/` 的 DOM 选择器仍可直接工作，不需要先处理 iframe；`/app#/review` 仍 iframe `/review`。
   - 更新受影响测试：`tests/test_triage_server.py` 中 `/` HTML/CSP 断言改为静态工作台（`meta csrf-token`、`/static/workbench.js`、`script-src 'self'`、不再要求 nonce）；`tests/test_triage_fs.py` 的 `_html_page` 页面契约测试改测 `/static/workbench.html`/`/review` 或静态文件；`test_t13_api` 增加 `/`、`/legacy`、`/review` 三者内容一致性与 `/legacy` 仅回退用途检查。
   - 回退条件：切换后若浏览器回归失败，直接把 `/` 指回 `/legacy`（保留一版）并回滚该提交，不改 API/数据。

3. **清理旧内联实现与遗留 API 收尾**
   - `/` 切换并通过全量回归后，下一提交删除 `triage_server._html_page` 及 `_csp_header` 中仅旧页需要的 nonce 分支/死代码；删除重复的旧 CSS/JS；`/legacy` 保留一版（明确在下一个发布周期删除），计划中记录删除 checklist；确认没有测试/文档引用 `_html_page`。
   - **旧 T12 API 路由不会随页面删除**：静态工作台仍调用 `/api/action`、`/api/undo`、`/api/conflicts/*`、`/api/collect/*`、`/api/fs/list` 等；这些路由保留并继续通过 `test_t12_api_contract.py`。给这些 legacy 写路由补 `operations.jsonl` 审计（复用 middleware 的脱敏/限额 helper，记录成功操作，参数脱敏，不记录 token），继续使用现有 `OperationLock`。
   - CLI `triage conflicts --resolve` 写路径补 `OperationLock`；检查 CLI `label/conflicts` 与 UI 写锁顺序一致。
   - 更新计划/文档：测试计数、T13 完成状态、`/legacy` 删除周期；`README` 说明 `/` 现在为静态工作台、`/app` 为新壳。

**最终收尾验收门槛（RG8）**：

- T12 10 场景在 `/review` 与切换后的 `/` 全部通过，旧基线保留在证据中；`/app#/review` iframe 场景通过；无 inline script、无 console/pageerror、零外网。
- `test_t12_api_contract.py`、全部默认 + ml 测试通过；旧 `/legacy` 认证后可用且仅过渡；`_html_page` 已删除且无引用；`/`、`/review`、`/app#/review` 引用的静态资源一致。
- legacy API 写路由有操作审计且脱敏/限额测试通过；CLI conflicts 写锁有并发测试。
- 文档/证据更新；回退路径明确（`/legacy` + 回滚提交），不长期双轨。

**剩余验收门槛**：

- **RG1**：行为覆盖测试逐选项通过；CLI compat 快照通过；path metadata 自动测试覆盖所有声明路径；请求上限测试通过；默认值一致。
- **RG2**：所有写路径有锁保护，并发测试显示一个成功一个 409/预期排队；锁顺序无死锁；JobManager 复验路径；CLI 写操作输出/退出码兼容。
- **RG3**：apply job 进度/取消/partial mapping 与 artifact 可下载；缺 confirm/plan_hash 409/400；plan_drift 409；UI 使用 job 且旧同步端点保留；apply report 源路径/冻结目录/磁盘空间检查仍通过。
- **RG4**：指定同步产物均入 registry，缺失/变化 410、重启可查、下载 attachment；operations.jsonl 脱敏/上限/CLI 不写；请求大小上限 413/400。
- **RG5**：UIState/dirty/409/401/JobTracker 行为通过 Node 单测与 Playwright smoke；7 页面回归与新增场景无 pageerror/console error、零外网；T12 legacy 回归不变。
- **RG6**：默认 pytest（151 + 新增）与 `-m ml`（8）通过，离线、不写真实语料/不下载真实模型；文档/证据更新；每阶段可独立提交与停止。
- **RG7（R4）**：T12 API 契约快照通过；T12 旧 10 场景在新 `/app#/review` 全部通过（截图/结果更新）；`/` 切换后 `/legacy` 可回退一版；`_html_page` 内联实现删除且无重复业务逻辑；新壳 CSP 无 inline script。

**非目标**：不在 R1 到 R3 期间迁移 T12 旧页（R4 一次性完成）、不做 T14 大图/动态筛选、不新增 CLI 功能、不引入远程 SD/云鉴权/多用户/CDN/前端构建链、不删除文件或自动下载模型。

**现状与缺口（按代码实际盘点）**：

- 已有 UI/API：筛选/分页/标注/备注/批量/移动/undo、collect 预览与撤销、冲突解决/忽略、scan 最小任务、路径选择弹窗、导出 labels；API 为 `/api/state|items|action|undo|conflicts*|collect/*|fs/list|jobs/scan`。
- 缺失 UI：完整 scan 选项与配置校验预览、apply、models list/fetch/verify、T11 三命令、triage `import / import-labels / export-labels --bom/-o / export-validation / verify-validation / migrate-annotation / conflicts 显式参数`、collect 高级参数、`--version/--help/--print-config` 与任务历史。
- 现有 T12 页面与 API 必须保留；T13 在现有原生页面基础上扩展侧栏与静态前端模块，不推倒重写、不改 T12 路由行为。

**前端结构与维护性（关键约束）**：

- 不把 7 个页面继续堆进 `triage_server.py` 的大 HTML 字符串。新增 `src/pattern_sieve/static/`：`index.html`、`styles.css`、`app.js`、`router.js`、`api.js`、`picker.js`、`jobs.js`、`artifacts.js` 及 `pages/{scan,review,collect,apply,models,prompt,config}.js`；服务器只读提供 `/static/*` 静态文件，禁止目录穿越/隐藏文件。
- 仍无构建链、无 CDN、无框架。使用原生 ES modules。页面不再内联脚本，CSP 脚本改为 `script-src 'self'`；`<meta name="csrf-token" content="...">` 由已认证页面输出，静态 JS 读取，token 仍不进入 URL 历史。样式集中到 `styles.css`，尽量减少 `style-src 'unsafe-inline'`（过渡期可保留，目标迁移 inline style 属性）。
- 每个静态 JS 文件纳入 Node `--check` 检查；关键组件使用 `data-testid`/`data-cli-option`，T13 浏览器 smoke 作为验收门槛。
- **T12 旧页面渐进共存**：T13a 保留现有 `/` 的 T12 工作台内联页面与所有旧测试不变，新侧栏壳先挂在 `/app`；旧页面加入新壳链接。等 T13b 将 T12 组件逐个搬入静态模块并通过浏览器回归后，再把 `/` 切到新壳并保留 `/legacy` 兼容一版，最后删除旧内联实现；任何阶段都可回退。过渡期 CSP 按路由区分：静态页 `script-src 'self'`，旧内联页继续 `'self' 'nonce-...'`，不把 `unsafe-inline` 放宽到静态页。
- 静态资源安全：`/static/*` 只读白名单目录、禁止目录列表/符号链接逃逸/`..`/隐藏文件，未认证不返回 `index.html`（带 csrf meta 的页面必须认证后输出，token 正确转义）；静态响应使用 `Cache-Control: no-cache` 或带版本查询串避免旧 JS 缓存。
- **前端共享状态**：`app.js` 提供单例 `JobStore`（统一轮询/取消/恢复 localStorage job id，避免各页重复定时器）、`WorkspaceStore`（revision/state 统一刷新）、`UIState`（筛选/分页/选择写入 URL query/hash 或 sessionStorage，切换/刷新可恢复）；切换页面时有未保存表单或运行中任务需提示/保留；多标签页写操作触发 409 时显示“数据已变化，重新载入”并刷新 state，不只在 alert 后停在旧 revision。
- **输出编码与 XSS**：动态数据（filename、note、prompt、config 错误、模型名、artifact 名）只用 `textContent` 或统一 `esc()`，禁止直接拼进 `innerHTML`；`esc()` 等 helper 单独成模块并有 Node 单测。合成测试使用含 `<img onerror=...>`、引号、`</script>`、换行的文件名/note/prompt，断言不执行、不破 DOM 结构；服务端 `field_errors` 精确标到字段。
- **静态 JS 单测**：使用 Node 内置 test runner（无第三方依赖、无构建链）测试纯 JS 模块：HTML 转义、hash 路由解析/序列化、schema 默认值格式化、job 状态格式化、artifact URL 构造、路径拼接；`node --check` 覆盖全部静态 JS；浏览器 smoke 再覆盖真实交互。
- **可访问性与布局**：侧栏/表单/dialog 加 role/label/aria-live（toast/progress）、进度条 `aria-valuenow`、Tab 顺序与焦点循环、Escape 关闭；浏览器 smoke 至少检查 1280 与 1024 宽度下关键按钮和字段可见可操作，不要求像素级视觉对齐。
- **请求上限与资源保护**：所有新接口定义并测试上限：请求体（沿用/收紧 `MAX_BODY`）、`config_text`/base prompt 字节数、report 文件数量、filenames 数量、模型镜像响应大小、job/artifact 列表与历史条数、artifact name 长度；超限返回 413/400 并有中文错误；`/api/about` 的 schema/help 按进程只读缓存，避免轮询重复拼接。

**服务层与单源参数 schema**：

- 拆分为 `service_common.py`（错误、退出码映射、请求校验工具）+ `service_scan.py`、`service_apply.py`、`service_models.py`、`service_prompt.py`、`service_triage.py`，避免 `services.py` 变成新的上帝模块；业务复用现有模块（`pipeline`、`mover`、`models`、`prompt_analysis`、`prompt_variants`、`triage`）。
- 请求 dataclass 字段携带元数据（`help`、CLI 参数名、API 字段名、默认值、`advanced`、`danger`/`confirm`）；`ui_coverage.py` 从 Click/Typer 命令树 + `COMMAND_SPECS` 注册表自动推导覆盖矩阵，不再手工维护第三份完整清单。CLI adapter 映射 Typer 参数到 dataclass 字段，映射缺口由测试发现。
- **标准控件由 schema 生成**：普通输入框/数字/checkbox/select/textarea 从 `COMMAND_SPECS` 自动渲染（label/type/default/help/advanced），只有路径选择、多文件列表、冲突卡片、大图等特殊控件手写组件；手写组件必须声明 `data-cli-option` 并过行为测试。路径选择器按字段配置支持新建子目录（scan-out、apply dest、prompt out 等），不是只给 scan-out 特判。
- **单一命令注册表 `COMMAND_SPECS`**：每个命令的选项名、默认值、service 字段、API 字段、help、advanced/danger 标记都在 spec 中定义；Typer 命令装饰器/adapter、请求 dataclass、覆盖矩阵尽量由 spec 生成或核验，减少手写映射漂移。
- 覆盖矩阵测试分两层：
  - 存在性：`typer.main.get_command(app)` 命令/选项集合必须能映射到 `COMMAND_SPECS`、service 字段与 UI 控件标记；只忽略 `--help` 通用选项，`serve` 启动参数列入固定例外表；矩阵条目的 `behavior_note` 可记录 CLI/UI 明确差异。
  - 行为性：表驱动测试为每个选项至少发送一个非默认值，通过 service/API/CLI 验证该值真正进入请求并影响结果/校验；默认值自动比较 Typer 默认值、`COMMAND_SPECS` 与 dataclass 默认值；高级选项手写控件也必须从 API 真正发送并断言影响，禁止只检查 HTML 属性。
- CLI 行为基线：重构前先补 `tests/test_cli_compat.py`，记录每个命令的 `--help` 选项、关键默认值、成功输出关键字和失败退出码；重构后逐项比对，确保现有脚本兼容。`--help` 每命令的选项说明由 `/api/about` 返回并在关于页展开显示，不遗漏为“只有摘要”。
- **`--print-config` 差异显式化**：CLI 现有实现先检查扫描目录存在再打印；UI 配置预览应允许不选目录、只校验 TOML。矩阵中该选项标 `behavior_note=ui_preview_without_root`，service 的 `config_preview` 不要求 root，`scan --print-config` CLI 兼容测试保持原行为，不偷偷改变退出码。

**任务、并发与 artifact 架构**：

- 通用化 `triage_jobs.py`：job `schema_version`、`kind` 为 `scan | models-fetch | prompt-report | apply`（apply commit 可按阈值/默认 job 化，见下）；JSON 增加 `kind/params/artifacts/exit_code/progress_unit/label/partial`（scan 用 images，fetch 用 bytes，apply 用 files，UI 正确格式化进度），保留现有 scan 字段；单 worker FIFO、幂等、取消、重启 interrupted、最多 50 条。测试加载旧 T12 job JSON 仍兼容（缺字段补默认、状态不变）。
- **同步/任务阈值**：`apply commit` 默认走 job（带 `plan_hash`/`yes`，支持进度/取消）；仅当实现阶段需要兼容同步快速路径时，计划项 <=50 且调用方显式要求才同步，否则 job。`collect commit/undo` 保持现有 T12 同步端点，但加请求超时/明确错误并限制单次数量（避免长时间阻塞），超过阈值提示拆分或后续 job 化。`prompt-variants`/`compare` 同步（数据量小），但设置输入报告/文件数上限并在超时前返回中文错误；所有同步路径有浏览器/HTTP 超时处理。
- **操作审计**：同步写操作（apply/collect/models verify/fetch/prompt、T12 工具）追加精简 `meta/operations.jsonl`（ts、kind、params 摘要、exit_code、artifact ids，不含 token/敏感内容，最多保留最近 500 条），用于排障；CLI 默认不写新审计文件（server 上下文 `register_operations=True`），保持 CLI 行为不变。
- **幂等 key**：由 `kind + 规范化后的完整请求参数 + 相关配置文件内容 sha256（如 config）+ 解析后的路径` 组成；同样参数 queued/running 返回原 job，但参数或 config 文件内容变化必须新建 job，不能误用旧任务。`params` 不存 token/敏感值。
- **操作锁**：新增 workspace 操作锁（flock/fcntl 共享/独占，锁文件固定在 workspace `meta/.triage-op.lock`，不在冻结根外写隐藏文件）。scan 对扫描源持共享锁；apply、collect、triage 写操作、导入、迁移、验证集导出、artifact 写入对目标 workspace 持独占锁；CLI 直接调用 service 也必须获取同一把锁。锁获取顺序固定 `操作锁 -> TriageStore.lock`，避免死锁；短操作非阻塞，冲突返回 409 `workspace_busy`，长任务排队或明确拒绝并提示。job 开始前重新校验路径/文件存在；结束后释放锁。取消/失败留下部分产物时 job 结果/artifact 记录 `partial=true` 与 `artifacts[]`，不把成功摘要混入失败结果；UI 明确显示部分成功/可下载的部分产物。
- **ArtifactRegistry 持久化与 CLI 副作用**：`meta/artifacts.json`（含 `schema_version`；属性：id、path 绝对 resolved、kind、job_id/command、name、size、sha256、created_at、status、partial）只在 server/UI/service `register_artifacts=True` 时登记；CLI 默认 `register_artifacts=False`，不产生额外 registry 写，保持 CLI 行为与测试不变。旧/损坏/半写 registry 文件容错为忽略损坏项并重写，写入原子替换；测试并发写与重启恢复。登记同步命令产物（apply mapping.tsv、collect report subset、prompt-report JSON/TSV/MD、variants 的 manifest/README/TSV/commands/每个 prompt 文件、compare 三件套、export-validation manifest/labels/README/index）。下载接口 `GET /api/artifacts/<artifact_id>/<name>` 只按注册表查找并验证 `realpath` 仍在 allow-root、文件 sha/size 未变化；嵌套 name 只作为登记显示名，不接受调用方路径；产物缺失或变化返回 410 `artifact_missing`。保留策略按 job 保留最近 50 个任务的全部 artifacts，同时全局最多 500 条登记，超出只清理旧登记元数据、不删除文件；同一路径被覆盖后旧 artifact 因 sha 不符返回 410。下载响应强制 `Content-Disposition: attachment`（HTML 产物不得同源内联执行，必要时加 sandbox CSP），响应头 `nosniff`。同步命令结果返回 `artifacts` 列表而不是裸路径。
- **统一错误目录 `errors.py`**：每个错误定义 `code / http_status / exit_code / message`，service/route/CLI/job 只引用目录，不散落魔法状态码；`field_errors` 结构 `{field: [message,...]}` 供 UI 精确展示。统一错误响应 `{ok:false, code, message, details?, field_errors?}`；HTTP 状态与 CLI 退出码由目录映射（参数 400/2，越权 403/2，冲突或缺少 confirm 409/2，不存在 404/2，过大 413/2；模型 verify 失败保留 CLI 非零码）；service 返回 `exit_code`。
- **路由元数据与自动安全测试**：`web/routes_*.py` 注册路由时声明 `auth / csrf / dangerous / path_fields / body_limit / confirm_field`。测试遍历所有路由自动验证：未认证 401、Host/Origin 错误 403、缺 CSRF 403、危险动作缺 confirm 409、所有声明路径字段越界/符号链接逃逸 403、超大 body 413；新增路由不愿声明元数据即测试失败。
- 路由：
  - `GET /api/about`：版本、每命令选项 schema/help、`config_hash`、`model_manifest_hash`、`allowed_roots`、覆盖矩阵摘要。
  - `POST /api/config/preview`：allow-root 内 `config_path` 或 `config_text`，只解析 TOML 返回合并配置/hash/错误，不写文件；`POST /api/scan/config-preview` 对应 `--print-config`，只预览不启动 job。
  - `POST /api/jobs/scan`（兼容旧字段并扩展 only_failed/quiet/config）、`/api/jobs/models-fetch`、`/api/jobs/prompt-report`；`GET /api/jobs`、`/api/jobs/<id>`、`/api/jobs/<id>/cancel` 沿用。
  - `POST /api/apply/preview` 返回计划 + `plan_hash`；`POST /api/apply/commit` 强制 `yes=true` + `plan_hash`。
  - `GET/POST /api/models/list|verify`（同步只读/校验）与 `/api/jobs/models-fetch`（显式确认后）。
  - `POST /api/prompt/report`（job 返回 job id）、`/api/prompt/variants`（同步）、`/api/prompt/compare`（同步），结果用 artifact 列表返回。
  - `GET /api/artifacts/<id>/<name>` 按上述 registry；`GET /api/static/*` 只读静态资源（未认证不返回带 csrf meta 的 index，静态 JS/CSS 按认证要求处理）；新增 `GET /api/actions?limit=N` 返回最近可撤销动作（action_id/type/status/ts/summary）供 `undo --action` 选择。
  - T12 补齐：`/api/triage/import`（report 或 source-buckets、workdir、latest、move、yes）、`/api/triage/import-labels`（source、revision）、`/api/triage/export-labels`（out、bom）、`/api/triage/export-validation`、`/api/triage/verify-validation`、`/api/triage/migrate-annotation`、`/api/triage/move`、`/api/triage/undo`（action）；collect 扩展 `to/count/strategy/seed/max_per_prompt/min_per_verdict/max_bytes/undo/batch/yes`。
  - 现有 T12 API 行为与状态码保持；沿用 token/cookie、Host/Origin/CSRF、CSP、no-store、`/api/fs/list` 与 `--allow-root`。
- **路由组织与 API 契约**：新增 `web/middleware.py` 统一认证/Host/Origin/CSRF/body-size/错误/退出码映射；`web/routes_*.py` 按领域注册路由；`triage_server.py` 只保留 server 启动、legacy 路由注册与静态/路由装配，不再继续堆 if/else。新增 `tests/test_t12_api_contract.py` 对现有 `/api/state|items|action|undo|conflicts*|collect/*|fs/list|jobs/scan` 的响应键、状态码、错误 `code` 做归一化快照（时间/路径/revision 除外），确保 T13 路由重构不改 T12 契约。

**安全与确认（服务端强制）**：

- 所有新路径 `realpath` 必须在 allow-root，符号链接逃逸拒绝；`apply` 除 report/dest 外，还必须校验 report 内每个计划源文件：在 allow-root 内、不是越界符号链接、不位于冻结 `annotation/images`；dest 不能与冻结目录重叠。`scan` 配置/输出沿用禁止输出进扫描源与冻结目录。
- `--mirror` 只接受 http/https、拒绝 URL 内嵌凭证，额外拒绝云元数据地址（`169.254.169.254`、`metadata.google.internal` 等 link-local 元数据目标）；私网/loopback 允许但 UI 明确提示，作为本地镜像测试路径。提示这是服务器发起网络请求。
- `models.fetch_models` 增加向后兼容的可选 `should_cancel`，在文件之间与下载流分块检查，取消/失败清理当前 `.part` 临时文件、不删除已完成模型；CLI 不传时行为不变。UI fetch job 走确认；`--force` 额外确认；模型 fetch 进度写入 job `progress_unit="bytes"`，UI 格式化字节进度。
- 默认测试用本地 stdlib HTTP fixture 覆盖：正常下载与进度、404/超时、哈希不符、取消中断并清理 `.part`、并发重复 fetch 幂等/锁、`--force` 确认；不访问外网。
- 危险动作 `yes/confirm` 服务端强制：apply commit/plan_hash、models fetch/force、collect commit/undo、variants overwrite、import move、migrate；直接绕过 UI 请求缺少确认返回 409。不删除文件、不自动下载模型、不调用远程 SD、不改冻结 annotation。
- 配置编辑只做只读校验/预览，页面明确写“配置预览/校验，不保存文件”，不显示保存按钮；成功显示复制文本/文件路径。

**逐页面契约**：

1. **扫描**：root 目录、out 目录（可新建子目录）、config 文件、配置预览/校验（只读，合并配置与 hash）、`--only-failed`、`--quiet`、启动/取消；job 进度、完成统计与 report 四件套 artifact 下载；默认值与 CLI 一致。
2. **审阅与标注**：保留 T12 工作台全部功能；补齐导出标签 `-o/--bom`、`import-labels`、旧桶/报告导入（dry-run + `--yes`）、三桶 move 表单（`--with-label/--revision`）、`migrate-annotation`、`export-validation`（先预览再确认）、`verify-validation`、`undo --action`（数据来自 `/api/actions`）；冲突页显式映射 `--show-ignored/--resolve/--resolution/--revision`。**workdir/root 语义**：T13 UI 的 triage 工具默认且只允许操作当前 served root；`--workdir/root` 在 UI 显示为只读 served root（矩阵 `behavior_note=ui_uses_served_root`），任意目录的导入/移动/标签导入仍由 CLI 完成；不提供运行时切换 served root，也不显示其他目录的误导性表单。冻结规则/备份/If-Match 不变。
3. **候选采集**：现有预览/确认/撤销 + 高级选项 `to/max-per-prompt/min-per-verdict/max-bytes/strategy/count/seed`；确认显示选中数、总字节、目标与冻结状态。
4. **归档搬运**：report、dest（可新建子目录）、verdict；dry-run 预览表；commit 二次确认显示数量/目标/哈希摘要并回传 `plan_hash`；成功显示统计 + `mapping.tsv` artifact；不删除、不覆盖同名、SHA 失败整批拒绝。
5. **模型管理**：状态表（model/status/size/path/error，覆盖 ok/cached/missing/bad/bundled/missing_extra）；`--only`/`--model-dir` 过滤；verify 同步结果与退出码；fetch 表单 `only/mirror/model_dir/force/quiet`，显式确认（force 额外确认）后 job，显示进度与结果；页面加载不自动下载。
6. **提示词分析**：prompt-report（多 report、labels、out、min-support、splits；job/进度；artifact 下载）；prompt-variants（prompt-report、out、base 三来源、max-base、overwrite 确认；written/skipped 表与 prompt/manifest artifact 下载）；compare（before/after report、before/after labels、out；差值与 CI 表、artifact 下载）。无自动生成/远程运行按钮。
7. **配置与关于**：版本、每命令 help/schema 展开、`config_hash`、`model_manifest_hash`、allowed roots、配置预览（只读）、README/计划路径说明、任务历史（kind/status/time/exit_code、结果/artifact 下载、取消运行中任务、重启可查）。

**实现结构**：新增 `src/pattern_sieve/static/`、`service_*.py`、`ui_coverage.py`、artifact registry/workspace lock（放 `triage.py` 或新 `workspace.py`）；扩展 `triage_jobs.py`、`triage_server.py`（静态路由 + API）、`cli.py` 改调 service；保留原生前端、无构建链/CDN。

**实施顺序与可停点（每阶段默认测试通过、可独立交付）**：

1. **阶段 T13a-1 基础（约 2 天）**：`test_cli_compat.py` 基线 + `test_t12_api_contract.py` 快照；拆 service 模块、CLI 改调 service；`COMMAND_SPECS` + 矩阵存在性/行为性测试；workspace 操作锁、ArtifactRegistry（CLI 默认不登记）、job 通用化与 `fetch_models should_cancel` 本地 HTTP 测试；路由注册表/中间件。现有 136 默认 + 8 ml 与 T12 测试不变。
2. **阶段 T13a-2 静态壳与基础页面（约 1.5 到 2 天）**：`static/` 文件、`/app` 壳与 hash 路由、侧栏、API helper、artifact/job 组件；about/config preview、scan 完整页、apply 页、models 页；旧 T12 `/` 页面与 `/app` 并存并互相链接；静态安全/缓存头；对应 API/service 测试与静态 JS `node --check`。提交分 API 与页面。
3. **阶段 T13b 提示词与 T12 工具（约 1 到 1.5 天）**：prompt 三面板、T12 缺失表单、collect 高级参数、配置/关于/任务历史；T12 工作台逐组件迁入静态模块并通过旧 API 契约/既有测试；决定是否将 `/` 切到新壳并保留 `/legacy` 一版；HTTP/UI 测试。
4. **阶段 T13c 验收（约 0.5 到 1 天）**：覆盖矩阵文档生成、README/AGENTS/计划更新、**必跑**共享 Playwright headless smoke：每个页面加载、关键非默认提交、错误提示、确认弹窗、job 进度/刷新恢复/取消、artifact 下载（含 HTML attachment）、T12 旧/新工作台回归、键盘 Tab/Enter/Escape 与 dialog 焦点恢复、恶意字符串 XSS 样本渲染安全、1024/1280 宽度关键控件可见；夹具用临时合成 workspace + 本地假模型目录/本地 HTTP mirror，零外网请求；截图/结果写 `.omo/evidence/t13-live-*`；仅环境确实缺浏览器时记录跳过原因，不伪造。

**验收门槛**：

- **G1 单源覆盖**：`COMMAND_SPECS` 驱动 CLI/service/API/UI 映射；自动测试证明所有 CLI 命令/选项（除 serve 启动参数）都有 UI 控件；Typer/COMMAND_SPECS/dataclass 默认值一致；每个选项至少一个非默认行为测试；矩阵文档从 spec 生成。
- **G2 共享与兼容**：CLI 与 UI 调同一 service；`test_cli_compat.py` 逐命令 help/默认值/输出关键字/退出码与重构前一致；`test_t12_api_contract.py` 现有 T12 API 响应契约不变，现有 T12 测试通过；`--print-config` UI/CLI 差异有明确 behavior_note；无重复业务逻辑。
- **G3 页面与浏览器**：7 个侧栏页面可用，刷新保持当前页；T12 旧/新工作台回归通过；静态 JS 全部 `node --check`；Playwright headless smoke 通过（含键盘/焦点、HTML artifact attachment、零外网请求）或记录环境跳过；危险动作服务端强制确认（绕过 UI 请求也 409）。
- **G4 安全**：统一错误目录/路由元数据自动遍历所有路由认证/CSRF/confirm/路径/限额；新路径 allow-root/符号链接校验；apply report 内源路径与冻结目录校验；artifact registry 白名单、缺失/变化 410、重启可查、HTML 仅 attachment/sandbox；workspace 锁覆盖 CLI+UI 并发；镜像 URL 校验（http/https、禁凭证、禁云元数据）；静态目录白名单/未认证不返回带 csrf 的 index；XSS 恶意字符串测试通过；无删除、无自动下载、无远程 SD。
- **G5 任务与结果**：scan/models-fetch/prompt-report/apply job 进度 unit/标签、取消、幂等 key（含 config 内容 hash）、重启 interrupted、最多 50 条、partial、schema_version 与旧 job 兼容；本地 HTTP mirror 测试下载/进度/404/超时/哈希/取消/清理/并发/force；collect/同步路径超时与数量上限；artifact 嵌套名称、同名、覆盖后旧 artifact 410、retention、损坏 registry 容错测试；操作审计脱敏与保留上限测试。
- **G6 测试与文档**：默认 pytest（136 + 新增）与 `-m ml`（8）通过，离线、不写真实语料、不下载真实模型；静态 JS Node 单测与 `node --check` 全部通过；矩阵文档、README/AGENTS/计划、证据更新；T13a/T13b 可独立停点。

**风险与缓解**：

- 范围大：按 A→D 阶段停点交付；优先保证服务层/矩阵/安全/artifact/锁与后端测试，再铺页面；不重写 T12 页面。
- Typer/Click 内省与行为矩阵：以 Click 命令树 + dataclass 注册表为准，例外仅 serve 启动参数；行为测试表驱动，避免只测属性存在。
- 前端文件多：小模块 + hash 路由 + Node 语法检查 + Playwright smoke；T12 旧页与新壳并存、逐组件迁移，禁止一次性重写；禁止新增构建链。
- 模型 fetch 网络：本地 stdlib HTTP fixture 测试镜像、进度、取消与失败；默认测试不联网；`--mirror` 限制 http/https 且拒绝云元数据地址；取消只清 `.part`。
- 并发：workspace 锁覆盖 CLI 与 UI 共享读/独占写、固定锁顺序、冲突 409；job 启动前复验路径；幂等 key 含 config 内容 hash。
- 路由膨胀：路由注册表/中间件 + 旧 API 契约快照，不在 `triage_server.py` 继续堆 if/else。
- 浏览器不可用：共享 Playwright 已安装，默认 T13 验收必跑；只允许明确记录环境异常跳过，不伪造结果。
- T14 边界：T14 已登记大图预览/动态筛选等体验增强，T13 不重复实现；T13 聚焦 CLI 全功能等价与稳定基础。
- 长同步操作：apply commit 默认 job；collect 保留同步但加数量/超时限制，必要时后续 job 化，避免请求长时间挂起。
- 前端状态与 XSS：JobStore/WorkspaceStore 统一管理，动态文本只用 textContent/esc 并有 Node 单测 + 浏览器恶意样本测试；表单错误按 `field_errors` 显示。
- 表单漂移：标准控件由 schema 生成，手写控件必须行为测试；不允许只用存在性矩阵。

**边界**：不新增 CLI 之外功能；不引入远程 SD、云端鉴权、多用户、CDN、前端构建链；不改变 T10/T11/T12 安全边界；不自动下载模型、不自动生成图片、不搬运或删除未确认文件。

## T14：质量评估与长期使用增强（2026-12-27 已全部完成）

**定位**：补齐 T1 到 T13 之外、实际使用中缺失的评估、回滚、增量缓存和复核体验。不自动删除、不自动生成图片、不调用远程 SD；沿用全部现有安全边界与默认离线测试要求。

**跨任务约束（审阅补充）**：

- **T15 是 T14C 硬前置**：T15 完成并提交原生审阅模块后，再做重复簇 UI、灯箱和动态筛选；不要在旧 `workbench.*` 上新增功能。
- **T13 coverage 同步**：T14 新增的 CLI 命令与选项（`eval`、`doctor`、`doctor --root/--config/--strict`、`apply --undo/--allow-unverified/--allow-partial`、`scan --cache-dir/--no-cache/--refresh/--cache-max-mb`、`triage import/import-labels --variant-map/--variant-id`、`compare --before-variants/--after-variants`）必须同步更新 `ui_coverage.py` 的 `REQUEST_SPECS`、`COMMAND_PAGES`、`COMMAND_ENDPOINTS` 与对应页面 `data-cli-command`/`data-cli-option` 标记或页面控件；`test_cli_compat.py` 的 help/默认值/退出码基线同步更新。不能只加 CLI 导致 T13 默认测试失败。
- **API 兼容**：`/api/items` 顶层字段已被 `test_t12_api_contract.py` 精确断言，动态筛选不能往它硬塞字段；新增只读 `/api/facets`（或等价独立接口）和原图端点，保留旧 `filter` 语义与 T12 契约。
- **证据边界**：真实 161 标签与真实 report 只写入 `.omo/evidence/t14-*`，单元测试只用合成夹具，默认测试不联网、不依赖模型。
- **T13 页面映射已定案**：`eval` 放审阅页 CLI 工具区的独立 eval 表单；`doctor` 放配置与关于页；`apply --undo` 放归档搬运页；`scan --cache-dir/--no-cache/--refresh/--cache-max-mb` 放扫描页；`compare --before-variants/--after-variants` 放提示词页 compare 表单；所有新选项补 `data-cli-command`/`data-cli-option` 标记与行为测试。
- **已定案（按审阅建议锁定）**：
  - `apply --undo` 保留在 `sieve apply`，`report` 与 `--dest` 改为可选并做互斥校验；新 mapping 增加 `sha256` 列；旧 mapping 无 hash 默认拒绝，只有显式 `--allow-unverified` 才允许并警告；partial mapping 默认拒绝，需显式 `--allow-partial`。
  - 重复簇不新增 `duplicate` 桶，UI 只提供簇视图与把其余成员移到 `review`；不新增 `report.md`，簇写 `report.json`、`review.html` 与独立 `duplicates.tsv`，不改旧 `report.tsv` 表头。
  - variant 归属采用 sidecar mapping 文件，不改 `labels.tsv` 列；`compare` 用显式 `--before-variants/--after-variants` 或 `labels.parent/meta/variant-map.jsonl` 读取（旧 labels 同目录文件仅作兼容 fallback）；annotation 冻结目录只写 `meta/`，不新增根目录文件。
  - 缓存采用逐维度 pre-finish 缓存 + 跨图 `finish_batch` 重跑；`--refresh` 忽略读取但写入新结果，`--no-cache` 不读不写，默认 `--cache-max-mb 512`，写入/启动时按 LRU 清理缓存目录文件。
  - 动态筛选状态以 `#/review?...` hash query 为主，复杂状态用 sessionStorage 兜底；原图端点固定 `GET /api/image/<filename>`；facets 固定 `GET /api/facets`。
  - doctor 固定独立 `GET /api/doctor`，不扩展 `/api/about`；`sieve doctor --root` 默认当前目录，`--config` 默认 `<root>/sieve.toml`（存在时）否则默认配置。

**实现记录（2026-12-27）**：T14A 已落地 `service_eval.py`（`sieve eval` 混淆矩阵、两种 bad 检出、Wilson CI、flag 诊断、source/split 分层、阈值 sweep、CSP/API/CLI/UI 表单）与 `service_apply.apply_undo`（mapping `sha256` 列、旧 mapping 策略、partial 拒绝、全量预检、重复执行幂等、undo 日志、`GET/POST /api/eval`、`POST /api/apply/undo` 与 UI 控件）。新增 `tests/test_t14_eval_undo.py`，默认 164 测试通过。

**实现记录补充（T14B/T14C 与优化）**：新增 `scan_cache.py` 并接入 `pipeline.py`/`service_scan.py`/扫描 job/CLI/UI（pre-finish 缓存、artifacts JSON 编解码、模型 fingerprint、按时间/计数清理、`--cache-dir/--no-cache/--refresh/--cache-max-mb`）；`prompt-variants` 写稳定 `variant_id` 与 `variant-map.jsonl`，`compare` 支持 variant 分组，`triage import/import-labels` 支持 `--variant-map/--variant-id` 并只写本次导入行到 `meta/variant-map.jsonl`。`report.py` 生成 `duplicates.tsv` 与共享 `duplicate_clusters`，新增 `/api/facets`、`/api/image/<filename>`（流式）、`/api/duplicates`、审阅簇视图/代表图移动/多选筛选 hash 状态/灯箱、`sieve doctor` 与 `/api/doctor` 缓存/配置页诊断；CLI `apply --undo` 与 `cache-dir` 边界保护已补。真实 161 标签 `sieve eval` 证据写入 `.omo/evidence/t14-eval/`。默认 172 测试 + 8 ml 测试通过；`Zone.Identifier` 按多余 Windows 附件处理，不作为阻塞项。

### 1. `sieve eval`：人工标签评估机器 verdict 与阈值

- 输入：`report.json`（可多份合并）+ `labels.tsv`（含版本 manifest 校验），标签读取复用 `labels.py` / `prompt_analysis.load_labels_for_analysis`；多 report 合并复用 `load_report_images` 的 sha 去重、ambiguous、sha mismatch、no_prompt 口径；支持 `REPORT...`、`--splits`、`--labels`、`--config`（可选，应用当前 TOML 阈值后对可重算阈值做说明）、`--out`（默认 `sieve-eval-out`）、`--min-support`。
- **指标口径写清**：人工 good/bad 与机器 keep/review/reject 的三类混淆矩阵；人工 review 与未标注行排除并列出计数；明确正类为 bad，同时输出 `reject` 单独与 `reject+review` 两种 bad 检出口径，以及 good 保留率、precision/recall、keep/review/reject 分布和 Wilson CI，避免“good/bad precision/recall”歧义。
- 每个维度/flag 对人工 bad 的命中率、误杀 good 率、precision、冲突标记（复用 T11 统计口径），按 source / split 分层并标记样本不足与来源混杂。
- 对可由 report measures 重算的阈值做 sweep，输出每个候选阈值的人工 good/bad 结果；复用现有维度/共享判定逻辑，不重写一套阈值实现。支持列表与 measure 映射固定为：
  - semantic：`aesthetic_threshold/aesthetic_fail_threshold -> aesthetic_score`、`clip_threshold -> clip_similarity`；`clip_percentile_warn` 依赖 `finish_batch` 跨图分位数，只做诊断不逐图 sweep。
  - technical：`luma_std_fail/low_contrast_warn -> luma_std`、`hist_peak_fail -> hist_peak`、`dark_clip_warn -> dark_clip_ratio`、`bright_clip_warn -> bright_clip_ratio`、`blur_p99_warn -> laplacian_p99`、`noise_warn -> noise_mad`、`min_side -> min_side`、`aspect_min/aspect_max -> aspect`。
  - layout：`frame_strength_min/frame_strong_min -> frame_strength`、`ring_max/thin_border_ring_max -> ring_ratio`、`sparse_coverage_warn -> content_coverage`、`center_min_warn -> center_ratio`、`corner_min_warn -> corner_ratio`、`scatter_entropy_warn -> quadrant_entropy`、`gradient_warn -> gradient_energy`、`seamless_warn -> seam_lr/seam_tb`。
  - palette/duplicates/metadata 等依赖 artifacts 或跨图信息，无法从 report measures 重算的只做诊断并明确说明，不伪造结果。
- 支持对比当前 `sieve.toml` 与默认配置下的判定变化（若 `--config` 提供），只建议不改配置。
- 产物：`eval.json` / `eval.tsv` / `eval.md`（原子写，schema_version、输入 revision/hash、config_hash、summary、confusion、flags、features、threshold_sweep、warnings）。真实 161 标签运行结果只写入 `.omo/evidence/t14-eval/`。
- 测试（合成夹具）：混淆矩阵/两种 bad 口径/指标/Wilson CI、多 report 合并、标签口径（review/未标注排除）、manifest 校验、sha mismatch/unmatched/no_prompt、阈值 sweep 边界、确定性输出、CLI 与 service 测试。
- 验收：在真实 `annotation/labels.tsv` + 两份基线 report 上能输出可复现的评估表，并给出阈值建议但不自动改 `sieve.toml`。

### 2. `sieve apply --undo mapping.tsv`：搬运回滚

- 复用 `mover.py` 的 SHA-256 校验和不覆盖原则；`sieve apply --undo MAPPING [--yes]` 保留在现有 `apply` 命令：`report` 与 `--dest` 改为可选且与 `--undo` 互斥校验；同步 `ApplyRequest`、`test_cli_compat.py` 与 T13 coverage / apply UI 入口。
- **mapping.tsv 哈希缺失**：当前 `write_mapping` 只写 `source/target/verdict/dimensions/codes/reasons`，没有 sha256。新批次 mapping 追加 `sha256` 列（apply 前记录的文件内容 hash，move 后目标仍须一致）；旧批次无 hash 默认拒绝 undo，只有显式 `--allow-unverified` 才允许并输出警告；`mapping.partial.tsv` 默认拒绝，需显式 `--allow-partial` 并同样做全量预检。
- 预检状态机：目标存在且源不存在为待回滚；目标缺失且源存在且 hash 一致视为已完成可跳过；目标/源同时存在、hash 不一致、原位置被占用、目标缺失且源缺失均列出冲突；先全量预检，任一活动冲突整批拒绝，不留半搬状态，再执行整批搬运。
- 只把文件从目标搬回 source，不删除任何文件；校验源/目标路径合法性与冻结目录保护，避免任意 mapping 把文件搬出预期目录或搬入 annotation；CLI 无 `--allow-root` 时至少校验 target 位于 mapping 所在批次目录内、source/target 不位于冻结 annotation，并拒绝符号链接逃逸；重复执行只处理已完成项并提示状态。
- `--yes` 前默认 dry-run 预览回滚计划；不修改 `report.json` 或原始 `mapping.tsv`；回滚结果写 `apply-undo` 日志或 mapping `.undo.jsonl`，并记录失败原因。
- 测试：成功回滚、目标缺失、目标 sha 变化、原位置被占用、部分失败整体拒绝、dry-run 不搬、重复执行幂等、旧 mapping 无 hash 策略、CLI/service 退出码与 T13 coverage。

### 3. 增量扫描 / 结果缓存

- **缓存层级**：只缓存 `pipeline.py` 中 `measure` / `measure_batch` 产出、`finish_batch` 之前的单图 `DimensionResult`；每次扫描仍对完整记录集重新执行 batch 维度合并与 `finish_batch`（duplicates 跨图聚类、semantic `clip_percentile/clip_z` 与 flag 不能在缓存里固化，否则会重复或丢失跨图结果）。
- **序列化与版本**：duplicates artifacts 含 numpy `zsig`/`mean_rgb`，不能直接 JSON 落盘；定义版本化缓存 schema 与 artifacts 序列化（数组/数值转 JSON 可表示类型或受控 base64），缓存项带 `cache_schema_version`、算法/维度实现版本（没有维度 `.version` 时用共享算法版本常量），损坏/不兼容自动忽略重建。
- **key 与失效**：key 包含文件绝对路径、size、mtime_ns、实际文件 sha256、config_hash、模型 manifest hash 与启用模型实际文件 hash/验证状态（含 OCR extra 变化），模型文件变化自动失效；`--no-cache` 不读不写，`--refresh` 忽略旧缓存但写入新结果，默认 `--cache-max-mb 512`，写入/启动时按 LRU 清理缓存目录文件，只清理缓存文件。
- 缓存目录默认 `~/.cache/pattern-sieve/scan-cache`，支持 `--cache-dir`；CLI/UI scan 共用并暴露到扫描页高级选项/T13 coverage。缓存不写 `annotation/`，不进入 git；不在扫描源目录内默认创建 meta/隐藏文件。
- 并发扫描同一缓存目录用跨进程锁/临时文件原子写，避免损坏；进度仍按扫描图片总数显示；`should_cancel` 检查缓存路径与 normal 路径；缓存命中仍重新生成 report 并校验文件存在。
- 测试：缓存命中跳过测量（fake/计数器）、批量维度 finish_batch 不重复、文件 mtime/sha/config/model 变化失效、损坏/旧 schema 缓存重建、`--no-cache/--refresh`、容量清理、并发写缓存不损坏、报告输出与原扫描一致、离线默认测试无模型依赖。

### 4. 重复簇工作流

- **数据结构**：当前 `duplicates.finish_batch` 只返回每图 flags（evidence 含 `cluster` 名称、`representative`、最小 `dhash/color_delta/zmad`），`pipeline.py`/`model.py`/`report.py` 没有簇结构。先定义 `duplicate_clusters` schema（cluster_id、representative、members、精确/近似、成员间距离或可得的 min 距离、成员 sha 是否相同），并决定扩展 `finish_batch`/DimensionResult 或从 flags evidence 派生；不把 numpy artifacts 写进 report。
- **输出面（已定案）**：现有 `report.py` 只写 `report.json/report.tsv/review.html`，不新增 `report.md`；`duplicate_clusters` 写入 `report.json` 顶层（由 `duplicates.py` 共享 `build_duplicate_clusters(records, config)` 从 records/artifacts 计算，不把 numpy 写进 report），`write_html(path, records, clusters)` 增加可选簇参数并展示/筛选，另写独立 `duplicates.tsv`，不改旧 `report.tsv` 表头；`write_report` 返回增加 `duplicates` 路径，`service_scan` 的 `reports` 结果与 artifact 登记同步加入第四个文件，并更新 `tests/test_report.py` 与 scan API 测试。工作台通过新增只读簇接口或 item 附加字段读取，不破坏 `/api/items` 顶层契约，`_parse_report_file` 兼容旧 report；补 report schema 向后兼容与空簇/精确/近重复确定性测试。
- **代表图与移动**：UI 显示簇 ID、代表图、成员、距离/精确重复；允许人工改选代表图，把其余成员批量移到 `review` 或独立桶；冻结 annotation 只能标注不能移动，普通 triage 工作区继续走现有批量移动/undo/WAL；不自动删除。
- **桶模型决策（已定案）**：不新增 `duplicate` 桶，保持 `BUCKETS = keep/review/reject`；T14 只提供簇视图与把非代表成员人工移到 `review`，复用现有批量移动/undo/WAL，冻结 annotation 仍只读。
- 测试：合成近重复/精确重复簇、代表图改选、移动/undo、冻结拒绝、无簇空状态、簇字段与 T12 API 兼容。

### 5. 提示词变体归属追踪

- `prompt-variants` manifest 增加 `schema_version`、稳定 `variant_id`（由 prompt 内容 hash + transform 生成，不依赖会随 base 选择/顺序变化的 `base_id` 序号）与 prompt 文件 hash；保留旧 manifest 读取兼容。
- **持久化方案（已定案）**：不改 `labels.tsv` 固定列，采用 sidecar `variant-map.jsonl`（字段至少 `variant_id/filename/sha256/source/prompt_file/prompt_file_sha256`，按 sha256 优先、filename 兜底）；`compare` 支持 `--before-variants/--after-variants` 显式路径，也支持 `labels.parent/meta/variant-map.jsonl` 自动读取（旧 labels 同目录文件仅作兼容 fallback），缺失时退化为整体并警告。
- **写入闭环**：`prompt-variants` 在输出目录生成 `variant-map.jsonl` 模板（含 `variant_id/prompt_file/prompt_file_sha256/prompt_hash/positive/negative`，图片字段留空）；`sieve triage import` / `import-labels` 新增 `--variant-map PATH` 与可选 `--variant-id ID`：按批次强制归属或按 report 图片 prompt 文本 hash 匹配模板，把命中行按 sha256/filename 合并写入 `labels.parent/meta/variant-map.jsonl`（冻结 annotation 也只在 `meta/` 内写，原子写并加锁，不污染 `note` 与人工 `label`）；处理重复 prompt 去重、skipped variant、同图多 variant、variant 缺失。
- `sieve compare` 新增 `--before-variants` / `--after-variants` 或从统一 mapping 读取归属，按 variant 分组输出人工 good 率、样本量与 Wilson CI；无归属时退化为整体对比并警告；同步 `CompareRequest`、prompt UI、T13 coverage。
- 测试：manifest 解析与稳定 ID、归属写入/读取、compare 按 variant 分组、缺失/重复归属处理、T11 现有测试回归。

### 6. 工作台大图预览与动态筛选（T15 后实施）

- **动态筛选 API**：固定新增只读 `GET /api/facets` 返回当前 report/labels 可用的 flag code、verdict、split、source、bucket、冲突类型；`/api/items` 保留旧 `filter` 语义，新增多值筛选参数并定义语义（同组 OR、组间 AND）；不改变 `/api/items` 顶层响应键，保持 `test_t12_api_contract.py` 通过。
- **状态保持（已定案）**：当前审阅工作台 filter/query/sort 只在内存；采用 `#/review?filter=...` hash query 为主状态并与分页兼容，复杂筛选/滚动位置用 sessionStorage 兜底，刷新/返回可恢复。
- **灯箱与原图**：现有 `/api/thumb/<filename>` 只有 160px 缓存图，固定新增受 allow-root、符号链接和大小/像素限制保护的只读 `GET /api/image/<filename>`，校验 MIME/缺失/越界并复用 `find_image`；不复制图片、不写 `annotation/`。灯箱支持上一张/下一张、Esc/左右键，键盘事件优先于 `G/B/U/Z`，加载失败有友好提示。
- 大图与动态筛选沿用 T15 后的 `/app` 原生审阅模块，API 只读；默认测试覆盖 API/JS 契约，真实浏览器 smoke 走共享 Playwright，缺浏览器记录跳过。
- 测试：facets 动态发现、多选组合筛选、分页/状态恢复、灯箱状态与键盘优先级、越界/缺失原图错误、T12/T15 工作台回归。

### 7. `sieve doctor` 环境与数据诊断

- 新命令检查 Python 版本、依赖（Pillow/numpy/可选 ML/OCR）、模型 manifest 与缓存文件哈希、OCR 资源、磁盘空间、`sieve.toml` 合法性与 hash、annotation labels/images sha 一致性、冲突计数、allow-root 权限、Playwright 工具是否可用（仅提示，不作为运行依赖）；明确 `--root`、`--config`、`--strict` 参数和默认检查目录。
- **性能边界（已定案）**：`/app` 加载会调用 `/api/about` 取版本，不要把昂贵的模型哈希/磁盘/annotation sha 扫描塞进 `/api/about`；固定新增独立 `GET /api/doctor` 并缓存，`/api/about` 保持轻量；配置与关于页展示诊断摘要并纳入 T13 coverage。
- 输出分级 `ok / warn / error` 中文原因与建议命令；明确判级（缺可选 OCR/Playwright 为 warn，标签 sha/结构破坏为 error，模型缺失按运行必要性分级）；退出码：全部 ok 0，有 warn 0（`--strict` 非零），有 error 1；只读检查，不自动修复、不下载模型、不改配置或标注。
- 测试：正常/缺配置/模型哈希错误/标签 sha 不一致/磁盘或权限异常/Playwright 缺失合成场景；不访问网络；`/api/doctor` 不阻塞 `/api/about`；补 `/api/doctor` 认证/Host/allow-root/路径越界/只读与错误映射测试，确认 `/api/about` 响应仍保持轻量。

### T14 优化与收尾清单（审阅建议）

- **正确性优先**
  - `scan --cache-dir` 显式拒绝位于被扫描根目录内部、冻结 annotation 内或 allow-root 之外的缓存目录，保持缓存不写入扫描源/冻结目录。
  - `_write_import_variant_map` 只映射本次实际导入/新增的行（按 source/filename 精确匹配），避免再次导入时把旧批次错误归到新 `variant_id`。
  - CLI `apply --undo` 默认传入冻结目录保护（至少禁止涉及 `annotation/images`），与 web 路由保持一致。
  - `write_html(path, records, duplicate_clusters)` 要么真正渲染簇 badge/筛选，要么删除未使用参数并明确簇只在工作台展示。
- **性能优化**
  - 抽取 duplicates 共享聚类结果，避免 `finish_batch` 与 `report.build_report` 重复做两次 O(n²) 聚类。
  - `ScanCache.cleanup()` 改为按写入计数/时间间隔触发或使用索引，避免每次扫描遍历整个缓存目录。
  - `/api/doctor` 增加短时缓存或 `refresh` 参数；模型/annotation 哈希检查按需执行并复用结果，避免页面每次点击重复大文件哈希。
  - `/api/image/<filename>` 增加严格大小上限与流式/缓存响应，避免一次性读入大图内存。
- **T14C 体验补齐**
  - 工作台重复簇列表/筛选视图、代表图选择、其余成员人工移动到 `review`，冻结 annotation 保持只读。
  - 多选组合筛选 UI：同组 OR、组间 AND，并把状态写入 `#/review?...` hash query 与 sessionStorage。
  - `/api/facets` 已返回 `verdicts`，审阅页筛选下拉也要追加 `sieve_verdict:<verdict>` 选项，不能只追加 flag/source/split。
  - 配置页 doctor 表单的 root/config/strict 字段要真正接入 `/api/doctor` query 参数（或明确标注为 CLI 专用）；不能只是有 `data-cli-option` 标记但点击时忽略。
  - `prompt.js` compare 结果要展示 `labels.before/after.variants` 的 variant 分组 good 率表与样本量，和 compare.tsv/compare.md 保持一致。
- **验证补齐（已完成）**
  - `eval`、`apply undo`、lightbox、multi-filter、doctor 已纳入 T13 浏览器 smoke；facets/image/duplicates/doctor 有 HTTP 测试。
  - 在真实 161 标签 + 两份基线 report 上运行 `sieve eval`，证据写入 `.omo/evidence/t14-eval/`。
  - 复跑默认与 `-m ml` 全量测试（`Zone.Identifier` 视为多余 Windows 附件，不作为阻塞项）。

**优化收尾结果（2026-12-27）**：已删除 `service_eval.opt_eval` 未使用代码；`/api/image` 流式响应改为单一 `Cache-Control` 覆盖；`sieve doctor` 在 semantic 未启用时跳过模型文件哈希；T13 smoke 增加簇视图冻结保护、多选筛选项、灯箱、eval、apply undo、doctor 覆盖；默认 173 测试 + 8 ml 测试通过。

### 依赖与实施顺序

- **T14A（评估与回滚，约 2 天）**：`eval` + `apply --undo`；依赖 T9/T10/T11/T12 现有标签/报告/搬运；先更新 CLI 兼容与 T13 coverage。
- **T14B（缓存与实验归属，约 2 到 2.5 天）**：增量扫描缓存 + variant 归属追踪；依赖 T11 variants manifest、T13 服务层；先定缓存序列化/版本与 variant 持久化方案。
- **T14C（复核体验与诊断，约 2.5 到 3 天）**：重复簇工作流 + 大图预览/动态筛选 + `doctor`；**硬依赖 T15 完成并提交**，避免修改将被删除的旧 workbench；动态筛选先加 facets API/原图端点再接 UI。
- 每阶段独立可停点，默认 `pytest` + `-m ml` 通过；不引入远程 SD、云鉴权、多用户、CDN、前端构建链；不删除原图或自动修改配置/标签。

## T16：标注页与三桶分拣页拆分（T14 后续，2026-12-27 已实现）

**定位**：把当前 `/app#/review` 中混在一起的“改标签”和“移动图片文件”拆成两个页面：`/app#/review` 负责标注与查看，`/app#/sort` 负责 `keep / review / reject` 三桶分拣。共享后端 API 与前端核心模块，保留旧 `/api/action`、`label_and_move`、CLI `triage label/move` 兼容，不引入前端框架或构建链。

**实现结果（2026-12-27，含后续解耦修复）**：分拣工作区独立于标注根：新增 `/api/sort/workspace|state|items|facets|duplicates|action|undo|thumb|image`、`--sort-root` 与目录选择（无 `labels.tsv` 自动初始化），sort 页使用独立 API 路径；`/app#/review` 标注仍只读 annotation，但 `/app#/sort` 可在任意允许根目录分拣，annotation 不能设为分拣工作区。拆分完成：`/app#/review` 只标注/查看（冲突 `trust_label` 保留修复例外），新 `/app#/sort` 分拣 `keep/review/reject`；共享 `pages/review-core.js` 与 `workbench.css`，删除 `review-workbench.js/css`；CLI `triage move`/`triage undo` 表单迁到 sort 页；`/api/items?filters=bucket:<bucket>` 物理桶语义、同桶跳过、选中清理、冻结只读横幅、重复簇只读链接与 `#/sort?cluster=` 定位、hash query/sessionStorage 分页状态、8 页 T13 smoke 通过；默认 175 + 8 ml 测试通过。

**现状耦合点（已核对代码与测试）**：
- `review-workbench.js` 同时包含：`#mode`（`label / label_and_move / move`）、批量标注 `data-bulk`、三桶移动 `data-bulk`+`data-move-bulk`、卡片 `data-move`、`label_and_move` 分支、重复簇“其余成员移到 review”、冲突解决、灯箱、多选筛选与 `G/B/U/Z` 快捷键。
- `pages/review.js` 的 CLI 工具页签同时有 `triage move` 与 `triage undo` 表单；`ui_coverage.py` 当前把 `triage move`、`triage undo` 映射到 `review`，且 `COMMAND_PAGES["triage move"]` 也会生成动态要求行。
- 测试直接耦合旧结构：`t12_live_browser.py` 依赖 `#mode`、`button[data-act]`、`button[data-move]`、`[data-bulk]`、`#review-workbench`、`#state-info`、`wait_revision` 的 `#review-workbench` 选择器、`h1` 文本“审阅工作台”；`t13_live_browser.py` 依赖 `#review-workbench #items .card` 与 `#multi-filter`；`test_t13_coverage.py` 读取 `pages/review-workbench.js`；`test_t13_api.py` / `test_triage_enhancements.py` / `test_triage_fs.py` 请求 `/static/pages/review-workbench.js` 与 `/static/review-workbench.css`。
- 筛选状态写死 `sessionStorage["sieveReviewFilters"]` 与 `#/review?filters=...`；`router.js` 的 `t13:form:v2:<route>` 表单恢复和 dirty 检测以 `#page` 为范围，两页若共用会串状态。
- 冲突页不是纯标签操作：`triage.py` 的 `label_dir_mismatch/trust_label` 在非冻结工作区会把图片移到对应桶（`file_moves`），冻结时抛 `ReadOnlyError`。

**页面职责（精确）**：

- **`/app#/review` 标注页**（页面标题“审阅与标注”，工作台 `h1` 保持“审阅工作台”不变，避免无谓改动测试断言）
  - 卡片、筛选/多选筛选/搜索/排序/分页、备注、批量备注、`G/B/U` 标注、`Z` 撤销最近动作、灯箱、冲突页签、重复簇只读视图、CLI 工具页签保留：`eval`、`triage export-labels`、`triage import-labels`、`triage import`、`triage migrate-annotation`、`triage export-validation`、`triage verify-validation`。
  - 移除 `#mode`、批量/卡片三桶移动按钮与 `label_and_move`/`move` 分支；快捷键和标注按钮只发 `action: "label"`（备注 `action: "note"`）。
  - **冲突页明确例外**：冲突解决保留在标注页；其中 `trust_label` 在非冻结 triage 工作区会移动文件，作为“冲突修复”例外路径，保留确认弹窗与冻结拒绝；不作为日常分拣入口。UI 需在冲突页显示该动作会移动文件的提示。
  - 冻结 annotation 下标注正常可用；页面不出现 `data-move` / `data-move-bulk` 三桶移动控件。
- **`/app#/sort` 分拣页**（页面标题“三桶分拣”，工作台 `h1`“三桶分拣”；`#state-info` 显示总张数与冻结状态，桶计数可选不阻塞）
  - 桶选择/筛选（全部、keep、review、reject）：使用 `/api/items?filters=bucket:<bucket>` 的物理桶语义（`store.bucket_of`），不要用 `filter=keep`（后者是 `bucket == f or sieve_verdict == f`，会把 verdict 与物理桶混在一起）；支持 `#/sort?bucket=review` 深链，非法 bucket 回退 all；支持搜索/排序/分页、卡片网格与灯箱、多选筛选（与标注页相同的 facets 来源但独立状态 key）。
  - 冻结 annotation 的 `bucket_of` 返回 `images`，分拣页默认显示全部并禁用/隐藏 keep/review/reject 桶切换与移动按钮，只显示只读横幅。
  - 单张移动：卡片 `data-move="keep|review|reject"`；批量移动：勾选后 `data-move-bulk`（只使用该属性，不再复用 `data-bulk`）；每次确认显示数量与目标桶；不使用 `G/B/U` 快捷键做移动。**已在实际桶的项不能作为目标再次移动**：`move_items` 对同桶会生成 `<stem>-1.png` 重命名路径，因此 sort 页要按 item.bucket 禁用/省略当前桶按钮；批量目标中先过滤 `item.bucket === target` 的项，剩余为空时提示“已在目标桶”，确认数量只计实际要移动的项。
  - core 在 `mode === "move"` 时禁用 label 快捷键（`G/B/U/Z`），只保留灯箱 Esc/左右键；键盘监听只在 workbench 可见（未被 CLI 工具页签隐藏）时生效；`#undo` 按钮在两页共用同一 id，由 core 绑定点击并执行 `/api/undo`→`reload()`→toast，文案可由页面配置（review“撤销 Z”，sort“撤销最近动作”），页面通过 `onMutation(kind)` 回调刷新冲突/重复簇视图。
  - 撤销按钮调用 `/api/undo`（全局最近动作），按钮/提示显示最近动作类型；不新增按类型撤销 API。
  - 冻结 annotation（`state.frozen`）显示只读横幅（`#sort-frozen-banner`，文案含“冻结只读，不能移动文件”）并禁用全部移动按钮与物理桶 tabs（默认 all，仍可用 search/multi-filter 查看）；后端 `read_only` 403 仍是最终防线。
  - 重复簇分拣：显示重复簇列表、代表图选择、“其余成员移到 review”动作，支持 `#/sort?cluster=<cluster_id>`：读取 hash 参数后自动切到重复簇页签并定位/高亮对应 `[data-cluster-id]`，不存在时提示并显示全部簇；标注页重复簇页签只读并给出跳转链接 `#/sort?cluster=<cluster_id>`（每行链接带簇 id）。
  - CLI 工具页签（折叠）：仅 `triage move` 与 `triage undo` 表单；从 `pages/review.js` 整体迁移 `triage move` 表单（含 `data-cli-option="--to"`、`filenames`、`--revision`、`--with-label`、`--yes`）与 `triage undo` 表单（`data-cli-option="--action"`），命令标记与这些选项标记都落在 `pages/sort.js`，确保 T13 覆盖测试在 sort 页能匹配到全部 `triage move`/`triage undo` 选项。
- 两个页面均保留“CLI 工具”切换按钮，但工具表单只归属各自页面；工具区放在 `data-no-form-state` 工作台容器之外，保留 `t13:form:v2:<route>` 恢复能力。
- 具体迁移 `pages/review.js` 的 `triage move` 表单 handler（`#mv-run` 构造 `{to, filenames, with_label, yes, revision}` 调 `/api/triage/move`）与 `triage undo` 表单 handler（`#undo-refresh` 调 `/api/actions` 填充 `#undo-action`，`#undo-run` 调 `/api/triage/undo`）到 `pages/sort.js`；review.js 删除对应 handler 与 DOM，避免重复 id 和死代码。

**选择器与前端模块契约（兼容旧测试）**：

- 标注页专用：`data-act`、`data-bulk`、`data-label-bulk`（如需区分）、`#review-workbench`（或统一 `[data-workbench]` 根）。
- 分拣页专用：`data-move`、`data-move-bulk`、`#sort-workbench`；两页根节点都带 `data-workbench` 与 `dataset.revision`，`t12_live_browser.py` 的 `wait_revision` 改为查询 `[data-workbench]`。
- 两页 `#items`、`.card`、`#pager`、`#multi-filter`、`#lightbox`、`#toast` 等选择器一致，测试改用页面根前缀（如 `#sort-workbench #items`）避免跨页歧义。
- 命令标记归属锁定：`data-cli-command="triage label"`、`triage conflicts` 只出现在 `pages/review.js` 页面壳/表单中，`triage move`、`triage undo` 只出现在 `pages/sort.js`；`review-core.js` 不包含 `data-cli-command`，避免覆盖测试因读取 core 而让错误页面误通过。选项标记 `data-cli-option` 可在 core 的筛选/操作控件上，但需由页面级断言验证操作按钮归属。
- `review-core.js` 导出 `mountReviewCore(root, options)`（替代 `mountReviewWorkbench`），负责共享卡片、筛选/facets、多选筛选、分页、选择/Shift 连选、灯箱、toast、事件绑定、cleanup、`dataset.revision`、`dataset.frozen`，并统一调用一次 `/api/state`（通过回调把 state 交给页面，去掉 `/api/state` 重复请求）；页面传入 `{ root, page: "review"|"sort", storageKey: "sieveReviewFilters"|"sieveSortFilters", hashPrefix: "#/review"|"#/sort", heading: "pattern-sieve 审阅工作台"|"pattern-sieve 三桶分拣", mode: "label"|"move", frozen, tabs: ["review","duplicates","conflicts"] | ["sort","duplicates"], baseFilters: () => [], facetsExclude: ["bucket"], cardActions: (item, ctx) => string|Node, markers: { conflicts?: "triage conflicts" } }`；review 根节点锁定 `id="review-workbench" data-workbench`，sort 根节点 `id="sort-workbench" data-workbench`。
- 面板/tab ID 锁定：review 主面板 `#panel-review`（`data-tab="review"`）、sort 主面板 `#panel-sort`（`data-tab="sort"`）、共享重复簇 `#panel-duplicates`（`data-tab="duplicates"`）、review 冲突 `#panel-conflicts`（`data-tab="conflicts"`）；core 按 `tabs` 配置渲染 tab 按钮与 panel 外壳，页面把主面板内容填入对应 slot。
- 筛选预设分页配置：review 保留现有 `#filter` 预设（all/unlabeled/pool/baseline/has_note/conflicts/flag:*）与 bucket 多选；sort 的 `#filter` 收敛为 all/has_note/conflicts，桶用独立 bucket tabs，multi-filter 里 `bucket:` 被排除，`sieve_verdict:` 选项文案标为“机器 verdict: <v>”以区别物理桶。
- 冲突交互由 review 页负责：`#conflicts-btn`、`#show-ignored`、`data-resolution` 点击继续归 review 页；core 只提供 `#panel-conflicts` 容器/列表渲染，不处理冲突按钮。
- 共享 core 暴露明确方法给页面，页面不直接操作内部状态：`reload()`、`getSelected()`、`clearSelection()`、`onState(callback)`、`closeLightbox()`；标注/分拣按钮只在页面层绑定，`bulk` 操作通过 core 的选中集与 `reload()` 完成。`reload()` 每次读取最新 `baseFilters` 并默认回到第 1 页。
- 分拣页 `baseFilters` 返回 `bucket:<bucket>`（或 all 时为空），`facetsExclude=["bucket"]` 避免多选筛选里再出现桶维度；标注页保留 bucket 多选筛选。标注页保留现有跨筛选选择语义（T12 `batch` 场景依赖切换 `filter=unlabeled` 后已选 3 张仍保留），不要改为切筛选清选择；分拣页切换 bucket、成功移动或批量移动后调用 `clearSelection()`（分拣页不清除会保留隐藏桶中的选择，当前 `pruneSelection` 按全量 items 校验会继续保留这些选中项，可能导致误移），并保持 `#selected-info` 显示当前总选中数。
- 命令标记写法：`review-core.js` 模板里不写 `data-cli-command` 字面量；`pages/review.js` 在页面壳上写 `data-cli-command="triage label"`，并让冲突面板/命令字面量 `data-cli-command="triage conflicts"` 出现在 review.js 源文件中（`test_t13_coverage` 用字符串包含 `data-cli-command="..."` 断言，仅传 `markers: {conflicts: "triage conflicts"}` 值不会匹配），例如在 `#review-workbench` 外层或冲突容器模板属性上保留字面量；`pages/sort.js` 同样以字面量写 `data-cli-command="triage move"`、`triage undo`；`data-cli-option` 仍可在 core 的共享控件（filenames/label/note/action/resolution/show_ignored/resolve）。
- 迁移 `triage move` 表单后，`review` 页的 `triage label`/`triage conflicts` 的 `revision` 选项标记仍由保留的 `triage import-labels` 表单 `data-cli-option="--revision"` 满足；实现后跑 `tests/test_t13_coverage.py` 确认所有选项行仍能匹配，若不足则在 review 页筛选/表单补 `data-cli-option="revision"` 标记（不能只在 core 放命令字面量）。
- 路由参数保护：更新筛选/桶时用 `history.replaceState` 合并已有 query 参数（保留 `cluster`/`bucket`），不要整串覆盖丢失深链；page 切换或切到 CLI 工具页签时关闭灯箱；筛选 hash 用 `encodeURIComponent(JSON.stringify(values))`，解析失败回退 sessionStorage/空。
- 动作按钮由页面层渲染/绑定：core 提供 `cardActions(item, { frozen })` 回调与 `#bulk-actions` 插槽（core 只渲染空槽/卡片外壳），标注页注入 `data-act`/`data-bulk` 按钮，分拣页注入 `data-move`/`data-move-bulk` 按钮与桶控件；core 的 click 只处理选择 checkbox、卡片聚焦、灯箱与选中状态，页面层用各自根节点委托监听绑定 `data-act`/`data-bulk`/`data-move`/`data-move-bulk`/冲突按钮并调用 core 方法，core 内不保留 `label_and_move` 或 mode 分支。
- `review-workbench.js` 直接删除（全部引用在同次提交内迁移到 `review-core.js`/`review.js`/`sort.js`，不保留双实现）；`review-workbench.css` 重命名为 `workbench.css`，模板与 CSS 中 `.review-workbench` 类名同步改为 `.workbench`（含 JS 里创建的 `.review-workbench` 容器/卡片类），更新 `index.html` 与 `tests/test_t13_api.py` 中 `.review-workbench` 断言、`test_triage_fs.py` 旧文件断言；新文件需在 `static` 目录白名单下可访问，旧路径 `/static/pages/review-workbench.js` 与 `/static/review-workbench.css` 返回 404。
- 错误处理：标注页保持 `silentConflict:true` 的 API 包装，用 `#selection-errors` 展示标注冲突；分拣页使用默认 `api`，409/revision 冲突触发全局 conflict banner 并重新拉取列表/状态，冻结 `read_only` 显示只读提示，不静默丢弃选择。
- 异步回调与 page 切换：当前 `review.js` 的 `api("/api/state").then(...)` 直接写 `#t12-root`，路由切走后会空引用；core 与两个 page 的异步回调统一先检查 `disposed`/元素存在再写 DOM，`render` 返回的 cleanup 同时清理 core 与 page 自身 `document` 监听（keydown）、`dialog` 与自身事件，切换 workbench/CLI 工具页签时调用 `closeLightbox()`；core 的 `mountReviewCore` 返回 cleanup 函数。
- 确认文案与测试：单张移动增加确认（`确认将 1 张从 <bucket> 移动到 <bucket>？`），批量移动沿用 `确认将 N 张移动到 <bucket>？`；T12 `click_card_move`/`moves` 需补 `expect_dialog`（单张匹配“确认将 1 张从 review 移动到 reject”，批量匹配“确认将 1 张移动到 reject”），T13 smoke 在冻结页只读不触发移动确认，避免 unexpected dialog。
- 路由与壳：`index.html` 侧栏新增“三桶分拣”`href="#/sort"`，顶部 `workbench-link` 文案改“标注工作台”指向 `#/review`；`app.js` 注册 `sort` 页面；`router.js` 保持 hash 参数解析；两页工作台容器 `data-no-form-state`，CLI 工具区不加，避免状态串扰；view 切换按钮 review 用 `data-review-view`、sort 用 `data-sort-view`，各自切换时关闭灯箱。
- 两个页面 `render(root, params)` 必须把 `params` 传给 core（`filters`、`bucket`、`cluster`）；`sort` 页的 `bucket` 参数只接受 `keep|review|reject`，其它值忽略并回到 all；`review` 页忽略未知参数但保留 hash 中其它键。页面 `render` 返回 cleanup，同时清理 core、page 自身事件与 `document` keydown。

**覆盖矩阵与测试迁移清单（必须逐项更新）**：
- `ui_coverage.py`：`COMMAND_PAGES["triage move"]="sort"`；`MANUAL_ROWS` 中 `triage move` 的 `root` 行与 `triage undo` 的 `root`/`action_id` 行改 `ui_page="sort"`、`ui_control` 改成 `triage-move`/`triage-undo` 对应 sort 页；`triage label`、`triage conflicts` 仍为 `review`。
- `tests/test_t13_coverage.py`：静态页面标记读取支持 `review` 读取 `pages/review.js` + 共享 core、`sort` 读取 `pages/sort.js` + core；新增断言 `sort.js` 存在、`review` 页面不含 `data-move`/`data-move-bulk` 标记（含 `#mode`，防止残留旧分支）、`sort` 含 `triage move`/`triage undo` 标记；页面级命令标记归属按上条锁定。
- `tests/test_t13_api.py`、`tests/test_triage_enhancements.py`、`tests/test_triage_fs.py`：静态文件引用从 `review-workbench.js/css` 改为新模块名/核心文件，断言新模块可访问、CSP 无 inline；验证 `/static/pages/sort.js`、`/static/pages/review-core.js` 与 `/static/workbench.css` 可访问（认证后），旧路径返回 404。具体断言 `test_t13_api.py`/`test_triage_fs.py` 中 `mountReviewWorkbench` 改为 `mountReviewCore`，CSS 断言 `.review-workbench` 改为 `.workbench`，`test_triage_enhancements.py` 的 `"批量"` 文本断言改到 label 页/core 对应文件；`test_triage_fs.py` 不再引用 `review-workbench.js` 且断言旧 `review-workbench.css/js` 不存在。
- T12 `t12_live_browser.py`：场景路由表调整 `moves` → `#/sort`；`new_page` 的 route 就绪判断增加 `sort`（等待 `[data-workbench] #state-info` 含“张”），不再走 `#page h2` 兜底；`moves` 流程改为 sort 页单张移动确认（`expect_dialog`）→undo→批量移动确认→undo，再切 `#/review` 做 `label` 验证；`click_card_move` 需配合 dialog 断言；服务层 `label_and_move` 由 `tests/test_triage.py::test_triage_move_label_and_move_undo` 保留，UI 不测试 `#mode`；`single` 冻结断言改为 review 页 `button[data-move]` 为 0、sort 页只读横幅与禁用按钮；`wait_revision` 用 `[data-workbench]`；`h1` 文本断言同步（review 为“审阅工作台”，sort 为“三桶分拣”）。
- T13 `t13_live_browser.py`：页面加载从 7 页增加到 8 页（`scan/review/sort/collect/apply/models/prompt/config`），新增 `t13-live-sort.png`；原生审阅选择器从 `#review-workbench` 改为 `[data-workbench]` / `#review-workbench` 页面根前缀并更新 `#multi-filter` 断言；**T13 夹具是冻结 annotation**，所以 T13 smoke 在 sort 页只验证只读横幅、禁用移动按钮和桶筛选，不验证移动成功/undo（成功路径由 T12 `moves` 非冻结 triage 夹具覆盖；如需在 T13 验证成功路径，另起第二个普通 triage server fixture，成本更高，先不加）；覆盖 review 无移动按钮、review 重复簇页签只读且显示跳转链接、点击跳转 `#/sort?cluster=dup-test` 后 sort 定位高亮该簇并显示只读横幅/禁用移动按钮、两页筛选状态互不串、零 pageerror/console error、零外网；checks 列表更新并记录 8 页数量。
- 默认 `pytest` + `-m ml`、Node `node --check` / 现有 JS helper 单测、T12/T13 smoke 证据更新；`test_cli_compat.py` 不因 T16 变化（无 CLI 改动）；README（第 213 行起的侧栏 7 页面说明、第 221 行 `review-workbench.js` 引用）、AGENTS（第 87 行 `/app#/review` 引用）、计划执行状态同步为 8 页面并说明 `/app#/sort`、`workbench.css`、`review-core.js`。

**数据与兼容语义**：
- 只为 `/api/action` 发 `label`/`note`（标注页）或 `move`（分拣页）；`label_and_move` 仅保留 API/CLI 兼容，不在 UI 出现。
- 撤销跨页共享同一 undo 栈（`/api/undo` 全局最近动作）；分拣后撤销恢复文件位置及相关 label（如有）；标注撤销只回退最近标注。
- `TriageStore`、三桶 `BUCKETS`、冻结判定、`/api/items`、`/api/fs/list`、`/api/conflicts*`、`/api/duplicates`、`/api/thumb`、`/api/image` 不变；标注与图片工作区路径解耦归 T17。
- 不改旧 CLI；`triage serve` 与 `--allow-root` 不变。

**非目标**：
- 不改 `LabelWorkspace`/`ImageWorkspace` 路径解耦（T17）。
- 不引入 React/Vue/构建链/CDN。
- 不新增后端 API、不改变 `/api/action` 现有错误码与契约、不自动移动冻结 annotation。
- 不重做 `/app#/collect`、`/app#/apply`、`/app#/scan` 页面。

**实施顺序与停点**：
1. 抽 `review-core.js`（仅结构移动，行为不变），现有 T12/T13 回归通过；提交可独立回滚。
2. 拆 `review.js` 为纯标注/查看页，移除 `#mode` 与三桶移动控件；新增 `sort.js`（移动/桶筛选/undo/重复簇分拣/CLI 表单）；删旧 `review-workbench.js` 或保留转发。
3. 迁移 `ui_coverage.py`、T12/T13 与静态契约测试，更新 README/AGENTS/截图证据；默认 `pytest` + `-m ml`、Node 测试、T12/T13 smoke 全绿后提交。
4. 冻结 annotation、状态隔离、重复簇跳转与 CLI 标记回归通过后收尾。

## T15：审阅工作台完全并入 `/app`（T13 收尾跟进，2026-12-27 已实现）

**定位**：把 `/review` iframe 里的旧 T12 工作台拆成 `/app` 原生静态模块，直接挂到 `/app#/review`，最终删除 `/review` 路由、`static/workbench.html|css|js` 与重复的旧界面代码。保留 T12 API 路由与后端契约，不新增功能，不引入构建链或 CDN，不删除用户文件；T14C 的工作台体验增强在 T15 之后进行，避免修改将被删除的旧页面。

**现状与边界**：`/app` 已是唯一入口；`/app#/review` 通过 iframe 挂载 `/review`，`workbench.html` 仍包含审阅标注、批量、快捷键、冲突、扫描任务、候选采集与旧路径选择器；其中扫描/采集与 `/app#/scan`、`/app#/collect` 重复；`/api/action|undo|conflicts*|collect/*|fs/list|thumb/*|labels/export` 等旧 API 仍被工作台使用；`ui_coverage.py` 仍有 `ui_page: "legacy"` 命名。旧工作台的扫描/采集 tab 不迁入审阅模块，统一使用 `/app#/scan` 与 `/app#/collect` 的现有页面与 job/API。

**实现结果（2026-12-27）**：已新增 `static/pages/review-workbench.js` 与 `static/review-workbench.css`，`/app#/review` 原生挂载审阅/冲突/批量/快捷键/撤销；删除 `/review` 路由、`workbench.html|css|js`、iframe 与 nonce/旧 helper。`picker.js` 补面包屑/截断/提示/目录记忆，扫描页补“用此报告预览采集”，采集页补预填自动预览与结果摘要；`ui_coverage.py` 的 `legacy` 映射改为 `review` 并移除测试特例。T12 10 场景、T13 smoke、默认 160 测试与 8 个 ml 测试通过，证据见 `.omo/evidence/t12-live-static-*` 与 `.omo/evidence/t13-live-*`。

**实施步骤（三轮优化后）**：

1. **新路由基线与行为矩阵（先做，不删旧页）**
   - 将 `.omo/tools/t12_live_browser.py` 从 `/review` 迁到 `/app` 路由，按场景映射：auth → `/app?token=` bootstrap；filters/single/batch/moves/conflicts/triage-mismatch → `/app#/review`；collect → `/app#/collect`；jobs → `/app#/scan`；picker → `/app#/scan` 与 `/app#/collect`。
   - **iframe 阶段顺序修正**：现有 `t12_live_browser.py` 的 `new_page()` 在页面顶层等待 `#state-info`，场景函数也全部直接调用 `page.locator`，无法直接对 `/app#/review` iframe 内 DOM 复用。第 1 步只把 auth/app shell、collect、jobs、picker 场景迁到 `/app` 路由并跑通，审阅类场景暂留 `/review`；同步改 `new_page()` 的中心等待与标题断言按路由适配（`/app` 页不等待 `#state-info`，改用页面标记/就绪条件）。第 2 步原生模块挂载 `/app#/review` 后，再用完整 10/10 场景跑原生 DOM；保留旧 `/review` 证据，新证据写 `.omo/evidence/t12-live-app-*`。
   - **token/hash 导航修正**：`t12_live_browser.py` 当前 `FixtureServer.navigate_url` 直接请求 `/{route}?token=`；删除 `/review` 后必须先访问 `/app?token=` 完成 cookie 交换，再进入 `#/review`（避免 303 重定向丢失 hash；或验证浏览器保留 hash 后写成明确测试）。`triage_server.py` 的 bootstrap 白名单同步移除 `/review`，测试 `/review?token=` 不再换 cookie。
   - **先补新页面 parity 缺口（已核对代码）**：
     - `/app#/scan` 当前没有旧工作台 `#use-report`“用此报告预览采集”链路，`t12_live_browser.py` 的 jobs 场景依赖它；在扫描页补跨页动作，跳 `#/collect` 并预填 report 路径（hash query 或 sessionStorage 均可），保留旧任务完成后的提示与按钮语义。
     - T12 场景不能只替换路由：旧 jobs 场景依赖 `#job-status`、`#job-detail`、`#use-report`，新 scan 页使用 `renderJobBox` 的 `#scan-job` 结构且没有 use-report；旧 collect 场景依赖 `#collect-result .list-item`、`#undo-batch`，新 collect 页是 `col-*` 与 `<pre>` JSON。需要明确 canonical DOM/UX，更新场景或在新页面补稳定 id/动作，覆盖任务恢复、报告跳采集与撤销输入。
     - `/app#/collect` 字段为 `col-*`，提交/撤销前要求勾选 `col-yes`，旧场景依赖 `#report-path`、`#undo-batch` 与直接确认；统一 canonical 行为并更新场景，不削弱确认与撤销安全边界。
     - `/app` picker 当前只有精简版，缺旧 workbench 的 `#picker-crumbs`、`#picker-truncated`、`#picker-hint` 与 `data-picker` 语义，T12 picker 场景使用 `#picker-crumbs` 并依赖旧 `data-picker` 属性；还缺清除按钮 `data-picker-clear`，且 `picker.js` 只读 `sievePicker:<field>` 从不写入（旧 workbench 每次导航都会写），重开时不能记住目录。补齐共享 picker 能力（crumbs/truncated/hint/选择持久化/清除按钮），测试改走新 `data-pick`/共享 dialog，保留目录/文件/新建子目录/越界错误检查。旧 workbench picker 不再迁入审阅模块，避免维护两套。
   - 建立 T12 控件/快捷键/错误码与 `/app` 页面的对照清单，确认新扫描页覆盖旧扫描 tab 的启动/取消/任务恢复/用此报告，新采集页覆盖预览/确认复制/撤销批次，picker 覆盖目录/文件/新建子目录/越界错误。

2. **原样拆出审阅模块并接入 `/app#/review`（旧 `/review` 暂留回退）**
   - 把审阅卡片、筛选/搜索/分页、快捷键、批量标注、冲突页、三桶移动、撤销与状态轮询提取为 `/app` 原生 ES 模块与独立 CSS，直接挂到 `review.js`，去掉 iframe；保留原有 DOM id/class 作为兼容契约，直到浏览器场景通过。
   - **CSP 与样式隔离**：旧 workbench 的 inline `style=` 属性不能带入 `/app`（`style-src 'self'`），全部改为静态 CSS class/变量；`workbench.css` 与 `styles.css` 的 `.card`、`.row`、`.field`、`.muted`、`.error`、`.grid`、`body`、`button`、`h1` 等选择器语义不同，必须全部限定在审阅根节点下或改独立命名空间，禁止全局覆盖；用 Playwright 检查其它 6 个 `/app` 页面在加载审阅页前后样式不变，并验证脚本设置 `element.style.*` 在 CSP 下可用或改为 class 切换。
   - **重复 ID 与 picker 统一**：`index.html` 已有 `#picker-dialog`、`#picker-list`、`#picker-jump` 等，旧工作台 HTML 也有同组 ID；迁移时删除工作台自带的 picker 标记与实现，统一复用 `/app` 的 `picker.js`，先补齐 parity 缺口（含 crumbs/truncated/hint 等）。检查 `#toast` 等其它 ID 无重复后再挂载模块；旧 `data-picker` 选择器只保留在迁移前测试，不进入新模块。
   - **生命周期与事件**：模块 `render` 返回 cleanup，路由切换时清理定时器、轮询、事件监听、dialog 与 `AbortController` 进行中的请求；快捷键只在审阅路由生效，输入框、textarea、select、按钮、dialog 或 contenteditable 聚焦时不触发；保留 `G/B/U/Z`、方向键、冲突弹窗、409 重载与 `REVISION` 行为。测试连续切走再切回两次，确认无重复监听、重复提交或轮询泄漏。
   - **DOM 查询作用域**：旧 JS 多处 `document.querySelectorAll(".card")`、`.tabs`、`.panel` 与全局 `getElementById` 会命中 `/app` 壳、侧栏或隐藏的 CLI 工具表单；全部改为 `root.querySelector...` / 模块根作用域查询，模块不读写模块外节点（CSRF meta 除外）。
   - **状态与兼容读取**：`workbench.js` 的全局 `REVISION`/全局函数改为模块状态或 DOM data 属性，`t12_live_browser.py` 的等待逻辑同步更新；localStorage 的 `sieveJob` 与 `sieveJob:scan` 做兼容读取与键名隔离，避免旧任务恢复丢失或串到新扫描页。
   - **共享前端边界**：优先复用 `/app` 的 `api.js`、错误与 401/409/field_errors 处理、`jobs.js` 轮询和 CSRF meta；旧 workbench 的 `REVISION`/本地状态保留兼容映射；不复制第二套 fetch/错误解析。
   - **与 `/app` 壳事件协调**：`router.js` 当前对 `#page` 内任意 input/change 设 dirty，并在路由切换时保存/恢复 `t13:form:<route>`；审阅页有筛选、搜索、卡片备注等高频输入，直接复用会误弹“未提交修改”确认或覆盖模块状态。需要为 review 路由的审阅部分禁用/适配表单状态保存与脏切页确认（或让模块显式接管），同时保留 review 路由下 CLI 工具表单的 T13 状态恢复能力，并测试筛选/备注后切页行为。
   - **401/409 双反馈检查**：`api.js` 401 会触发 `sieve:unauthorized` 横幅并 `jobTracker.stopAll()`，409 会触发全局 conflict 横幅；审阅模块原有 409 重载 dialog / 错误显示必须与全局事件协调，避免一次冲突出现两层弹窗或覆盖状态，明确只保留一套可见反馈。
   - **顶层初始化清理**：`workbench.js` 的所有顶层 DOM 写入与绑定（包括 `$("filter").innerHTML`、全局 `document` click/change/keydown 监听、picker 初始化与 `loadItems()`/`pollJob()` 立即调用）都要迁入 `mount/cleanup`，不得在模块 import 时执行；删除旧扫描/采集/picker 的 DOM 引用和函数（`#scan-root`、`#job-*`、`#use-report`、`#picker-*` 等），避免缺失节点触发 null 或监听泄漏；加载失败改为写模块内错误容器，不向 `document.body` 注入错误 `<pre>`。
   - **DOM/行为契约清单**：迁移前从旧 `workbench.html` 与 JS 提取关键 ID/动作并做自动检查（Node/静态测试或 Playwright 断言），至少覆盖 `select-filtered`、`invert-page`、`clear-selection`、批量标注/三桶移动、冲突页、`undo`、labels 导出、`G/B/U/Z` 与方向键、picker、`use-report` 与 409 重载。
   - 旧工作台扫描/采集 tab 不进入模块；需要跳转时用 `/app` 路由 (`#/scan`、`#/collect`)，保留"用此报告预览采集"等跨页动作通过 URL/hash 或本地状态衔接。

3. **切换、删除旧路由与清理命名**
   - `/app#/review` 原生模块通过 10/10 T12 场景与 T13 smoke 后，再删除 `/review` 路由、`workbench_document`、`WORKBENCH_CSP`、`static/workbench.html|css|js`、iframe 与 `.workbench-frame`；`/` 继续 303 到 `/app`，未知 `/review` 与旧静态文件返回 404。
   - 保留并继续测试 T12 API 契约：`/api/state|items|action|undo|conflicts*|collect/*|fs/list|thumb/*|labels/export`；不改变状态格式、操作审计与安全边界；在 `test_t12_api_contract.py` 覆盖新模块实际调用的全部端点。
   - **呼叫方清点后再删代码**：删除旧 workbench JS 前逐一 grep 其调用/使用的 API 路径与 helper，确认新审阅模块、`/app#/scan|collect` 与 `jobs.js` 已覆盖；被用的 T12 API 不在 T15 顺手删除，仅删除无调用者的旧页面 helper/路由/静态文件。
   - 清理 `ui_coverage.py` 的 `ui_page: "legacy"`、`legacy-label`、`legacy-conflicts` 命名，改为实际 `/app` 页面映射；移除 `test_t13_coverage.py` 的 `legacy` 特例并校验覆盖矩阵仍完整。注意现有 `pages/review.js` 没有 `triage label`/`triage conflicts` 的 `data-cli-command`/`data-cli-option` 标记，不能只把 `legacy` 改名为 `review`；要么在新审阅模块中提供可校验的控制标记/映射，要么让覆盖测试按新模块的实际 DOM/行为校验 `label`/`conflicts` 入口。`_record_legacy_operation` 可重命名但审计参数脱敏/保留上限不变。
   - 更新 `tests/test_triage_fs.py` 的页面契约：picker 字段/`PICKER_FIELDS` 改测 `/app` 的 `index.html` + `picker.js` + `scan.js`/`collect.js`，不再要求出现在审阅模块内；新增 `/review`、`/review?token=`、`/static/workbench.html|css|js` 返回 404 或 401 断言；更新 `test_triage_server.py`/`test_triage_enhancements.py` 中 `/review` 响应断言为 `/app` 壳 + 模块文件；`t13_live_browser.py` 去掉直接访问 `/review`，改为断言 `/app#/review` 无 iframe、单 picker dialog、卡片与关键交互存在。
   - 更新 `pages/review.js` 的说明文案：当前 CLI 工具页写着 `<a href="/">审阅工作台</a>`，`/` 已重定向到 `/app` 默认扫描页，需改为指向本页审阅 tab 或直接说明；更新 README、AGENTS、T13/T15 状态与证据说明；grep 确认无 `/review`、`workbench.*`、`ui_page: "legacy"`、`.workbench-frame` 残留引用（历史计划文本除外）。
   - **静态质量闸门**：新审阅模块 HTML/JS 模板中无 inline `style=`（包括 JS 拼接的 `style="..."`），模块顶层无 `document.addEventListener`/立即 `loadItems`，无 `window.REVISION` 依赖，全部 `node --check` 通过；`t13_live_browser.py` 不再使用 `frame_locator`，并断言 `/app#/review` 页面中 iframe 数量为 0。

**验收门槛**：

- **行为回归**：第 1 步 `/app` 的 auth/collect/jobs/picker 场景通过；第 2 步 T12 10 场景全部在 `/app` 路由通过（审阅、批量、快捷键、冲突 409、三桶移动、undo、扫描 job 与 use-report、采集 preview/commit/undo、picker），场景断言已更新为新页面 DOM，不残留 `#job-status`、`#undo-batch`、`data-picker` 等旧选择器，不把 iframe 内场景伪装成顶层 page 测试；零 pageerror/console error、零外网；其中快捷键需验证输入框/dialog 聚焦不误触、路由切走再回来无重复监听/定时器泄漏；`/app#/review` 在 1024/1280 宽度关键控件可见且不与 topbar 重叠。
- **Parity 与布局**：新扫描页具备“用此报告预览采集”链路，新采集页提交/撤销确认完整，共享 picker 覆盖目录/文件/新建子目录/越界错误/清除按钮与 `sievePicker:` 持久化；审阅模块加载前后其它 6 个 `/app` 页面样式无回归；`/app` DOM 中 picker 等关键 ID 不重复；审阅页长列表滚动时 selection-bar sticky 偏移正确、卡片网格与 1024/1280 宽度布局正常。
- **安全与 CSP**：`/app` 仍为 `script-src 'self'`、`style-src 'self'`，审阅模块无 inline `style=`/inline script；CSRF、401、409 revision、field_errors、allow-root、冻结 annotation 只读与操作审计测试通过。
- **删除完整**：`/review`、`/review?token=` 与 `workbench.html/css/js` 返回 404/不换 cookie 且无引用；`/app#/review` 无 iframe；扫描/采集只有 `/app#/scan` 与 `/app#/collect` 单一入口；覆盖矩阵无 `legacy` 特例；`test_t12_api_contract.py` 不变；T12 工具导航先 token 后 hash 可稳定到达 `#/review`。
- **测试与证据**：默认 `pytest` + `-m ml`、Node 单测、`node --check`、T13 smoke 与 T12 10 场景全部通过；`t13_live_browser.py` 断言 `/app#/review` 无 iframe 且不再使用 `frame_locator`；新证据写入 `.omo/evidence/t12-live-app-*` / `.omo/evidence/t13-live-*`；旧 `/review` 证据保留用于对照。

**交付顺序与回退**：

- 第 1 步只改测试/工具，可独立提交；第 2 步新增原生模块并切换 `review.js`，旧 `/review` 路由与静态文件保留，出问题可直接把 `review.js` 改回 iframe 或回滚该提交；第 3 步再删除旧路由与文件，失败回滚删除提交即可恢复，不影响 T12 API/数据。
- 每步默认测试与浏览器 smoke 全绿后再进入下一步；T15 期间冻结审阅 UI 新功能，不混入 T14C 灯箱/动态筛选；不长期保留两套审阅实现，不把 `workbench.*` 作为后续 T14C 改动入口；不引入懒加载或构建链，模块体积小，先保证行为等价。

## T17：架构优化与边界收敛（已登记，待实现）

**定位**：在不引入数据库、前端框架或构建链的前提下，收敛当前本地单机架构的维护边界；与 T16 页面拆分协同，保持 CLI/API/文件状态兼容。

1. **拆分 `triage_server.py` 路由与中间件职责**
   - 将 `/api/state`、`/api/items`、`/api/fs/list`、`/api/thumb`、`/api/image`、`/api/jobs/*`、`/api/collect/*` 等拆入 `web/routes_*.py`；server 只保留启动、生命周期与路由装配。
   - 中间件集中执行 `path_fields`/`confirm_field`/`dangerous`、allow-root、错误映射和审计；减少 handler 内重复校验。
2. **统一路径与工作区抽象**
   - 新增 `RuntimePaths`/`WorkspaceLayout` 统一计算 labels/images/buckets/meta/reports/cache/jobs/artifacts 路径；集中冻结判定、路径白名单与缓存目录保护。
   - 在 T16 之后推进 `LabelWorkspace` 与 `ImageWorkspace` 路径独立，支持标签文件与图片目录分离；保留旧工作区兼容。
3. **统一异常模型**
   - 收敛 `ServiceError`、`TriageError`、`PromptAnalysisError`、`ModelError` 到统一 code/message/http_status/exit_code/field_errors/details 映射。
   - 减少宽泛 `except Exception` 包装，只转换明确边界异常；新增错误目录回归测试。
4. **统一 action/journal/undo 模型**
   - 统一 action_id、type、before/after、batch_id、artifacts 结构；明确 label、move、collect、apply undo 的独立撤销语义。
   - `label_and_move` 仅作为兼容组合动作；跨 labels 与文件移动的半成功/回滚测试。
5. **统一缓存与 fingerprint 管理**
   - 抽取共享缓存管理器和 model fingerprint，供扫描缓存、模型状态、doctor、缩略图复用；统一 schema 版本、锁、LRU、损坏清理。
   - 避免 doctor/模型列表/annotation 检查重复哈希大文件，补缓存命中与失效测试。
6. **前端公共模块与覆盖矩阵**
   - 配合 T16 抽 `review-core.js` 等公共组件、统一 hash query/状态解析、表单字段尽量由 `REQUEST_SPECS` 驱动。
   - 保留原生 HTML/CSS/ES modules，不引入 npm、构建链、CDN 或前端框架；补充 API 响应契约快照与 T12/T13/T14 回归。
7. **测试分层**
   - 固定纯单测、service 测试、HTTP/API 测试、Playwright smoke 四层；默认离线测试不依赖真实模型/浏览器。
   - 验收：默认 `pytest` + `-m ml`、Node JS 单测、T13 smoke 通过；无行为回归、无新增运行时依赖；T16 完成后回归 8 页面。

## T18：Docker 打包与部署（已登记，待实现，约 1 到 1.5 天）

**定位**：让 `pattern-sieve` 可通过 wheel 打包并在 Docker 中运行本地 CLI/Web 工作台；保持默认安全边界（不公网暴露、不自动下载模型、不写入用户数据到镜像）。

**前置修复**：
- 修复 `pyproject.toml` package-data，使 wheel 包含 `static/*.html`、`static/*.css`、`static/*.js`、`static/pages/*.js`；构建后断言 wheel 内静态资源数量完整。
- 为 `triage serve` 增加 `--host`/允许访问 host 或 public-port 配置；默认仍绑定 `127.0.0.1`，Docker 下可显式绑定 `0.0.0.0`，同时保持 Host/Origin/CSRF 校验，文档要求使用宿主机 loopback 端口映射（如 `-p 127.0.0.1:8765:8765`）。

**Docker 方案**：
- 基于 `python:3.12-slim`，非 root 用户运行并支持 UID/GID 匹配；默认只安装基础依赖，ML/OCR 作为可选 build arg/独立镜像，不安装 dev 依赖和 Playwright。
- 入口 `sieve`，支持 `scan/apply/triage serve/models/doctor`；不把 token、annotation、模型、缓存或用户配置打进镜像。
- 文档化 volume：项目工作区、`annotation`（labels/meta 可写，images 只读）、普通 `triage` 工作区、模型缓存（`~/.cache/pattern-sieve`）；尽量保持宿主机/容器相同绝对路径，避免 report/labels 路径失效。
- 提供 Dockerfile 与可选 compose 示例；说明本地单用户安全边界，不默认暴露公网。

**验收**：
- wheel 构建后包含完整 `static/`；`sieve triage serve` 容器内可加载 `/app`、静态资源和 `/api/*`。
- Docker 本地构建与 loopback 端口访问通过；Host/Origin/CSRF/allow-root 测试不回归；容器内 `sieve doctor` 可运行。
- 默认测试仍不依赖 Docker；文档明确数据挂载、权限、模型缓存与离线使用方式。

## Final verification wave
> Runs in parallel after ALL todos. ALL must APPROVE.
- [x] F1. 计划合规审计：核对 T1 到 T9 全部完成、测试全绿、首版无范围蔓延（首版无 ML、无删除、无 GUI）；T10 是已批准的二期权项，T11 是已登记的提示词优化项，完成后单独核对。
- [x] F2. 代码质量：`ruff check src/ tests/`（若可用）、公开函数类型注解齐全、无死代码、无调试输出、无 `unlink / rmtree / os.remove`。
- [x] F3. 真实语料 QA：`sieve scan /home/opencode/oc-project/image-creator/output -o /tmp/sieve-final`，打开 `review.html` 人工核对：近纯色样本命中、`sd-portrait_175254863895` 边框命中、`sd-portrait_168369520651` 缺边框命中、`sd-portrait_172946423827` 与 `sd-portrait_165507825670` 配色命中、dHash 假阳性对经门控后无最终簇、元数据无告警；按 1024 / 768 / 512 分档核对无系统性误报；`report.json` 中每条 flag 都有 reason 与 evidence；真实目录扫描前后哈希清单一致。
- [x] F4. 场景与边界审计：`apply` 只调用 `shutil.move`、默认 dry-run、搬运前校验 SHA-256、不覆盖同名；代码无网络调用；`image-creator` 与 `pic_purge` 未被修改。

## 风险与缓解
| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 传统 CV 阈值对未见风格误判 | 正常图被大量标 review | 客观项才 fail；内容相关项默认 warn；阈值全部可配；在 97 张真实图（含 768 / 512 尺寸）校准并留证据 |
| 提示词词典覆盖有限 | 部分图片的字段识别不到 | 未知词保留到 `raw_extra` 且不触发规则；词典集中常量化便于扩充；解析覆盖率写进证据日志 |
| 配色命名主观（cream 与 beige 接近） | 配色误报 | CIELAB 距离 + 容忍度；只对照提示词颜色，不做全局审美判断；默认 warn |
| `sha256` 字段被误当文件哈希 | 全部图片误报 | 已实测 97/97 并写入计划：只核对文件名 / seed / style；文件哈希另行计算，注释与 README 写清 |
| `generations.log` 可能不完整（初始阶段 26/53，现 97/97） | 依赖 log 的规则缺口 | PNG 内嵌元数据为主，log 只回填完整提示词；缺字段跳过对应规则 |
| dHash 低对比假阳性或漏掉改色 / 镜像重复 | 重复误报或漏报 | 实测 8 对 ≤10/64 全为假阳性；dHash 仅做候选，加 RGB 差与 32×32 结构 MAE 门控后才成簇；只报告不删；阈值可调；二期可加翻转比对 |
| 提示词含 U+2011 连字符 / 168 片段词表覆盖 | 字段解析漏词 | 解析前统一连字符；词表集中在 `prompt_terms.py`；168 片段归类覆盖表 + 不丢弃属性测试 |
| 768 档整体更低对比（luma std 中位 32.1） | 技术质量维度对 768 误报增多 | 指标统一缩到短边 512；阈值全局一致；512 / 768 / 1024 分档核对；稀疏合法图不因峰占比高 fail |
| 大语料 `review.html` 体积大 | 浏览器卡顿 | 160px JPEG 70 缩略图、懒加载、超过 2000 张默认只嵌 reject 与 review |
| `apply` 误搬 / 搬过期文件 | 文件被放到错误位置 | 默认 dry-run；`--yes`；搬运前 SHA-256 校验；只搬不删；写 `mapping.tsv`；同名不覆盖 |
| `venv` 缺 ensurepip | 安装失败 | 用 `pip --break-system-packages -e '.[dev]'`；README 写清；兜底 `PYTHONPATH=src` |
| pip 下载 numpy 超时（实测 ReadTimeoutError） | 依赖装不上，T1 卡住 | 重试 `--timeout 120 --retries 5`；`-i` 换镜像或本地 wheel 离线安装；不依赖 sudo |
| 二期模型下载受限或体积大 | T10 失败或耗时 | 默认关闭不影响首版；`--mirror` / `--model-dir` 本地目录；清单随包固定哈希；临时文件 + 原子重命名 + 文件锁；模型不进 git；缺模型或哈希不符报错退出 |
| CLIP 模型 / 量化选型失准 | 相似度方向不对或资源浪费 | 先做 ViT-B/32 与 ViT-B/16、fp32 与 int8 对比；按 97 张得分方向与资源选型；manifest 固定模型版本与哈希 |
| 批处理与单张分数不一致 / 主流水线无批钩子 | T10 性能与结果不稳定 | 给 Dimension / pipeline 增加可选 measure_batch 钩子；batch=4 与单张对比容差 1e-4 进测试 |
| 美学头与 CLIP embedding 维度不匹配 | 启动失败或分数错误 | manifest 声明 embedding_dim；启动时强校验，不匹配报错退出 |
| 单张图推理异常或坏图导致扫描失败 | 整批任务中断 | 解码失败图跳过；单图异常隔离为 semantic_inference_failed warn，扫描继续 |
| 长提示词截断、否定约束干扰 CLIP | 相似度虚低或失真 | 三种文本模式 `full / stripped / structured` 对比；检测并记录 token 截断；evidence 记录文本 query 与模式 |
| LAION 美学头域外偏差 | 平铺图案被误判低分 | 验证集校准 AUC 0.906（CI 0.852–0.957）后默认启用；只记 info，不改 verdict；阈值 4.5 保守；1024-only 0.878 复查 |
| OCR 误报装饰性字符、依赖重 | review 噪声或安装体积大 | 独立 `ocr` extra；实验性开启但 flag 默认 info 不改 verdict；最小文本框面积 / 置信度 / 字符数阈值；161 张上先测误报；懒加载；evidence 给出文本片段 |
| semantic warn 让 review 更满 | keep 进一步减少 | 阈值保守；子项 `affects_verdict=false` 时记 info 不参与 verdict；先观察分布再决定是否计入 |

| 标注与目录冲突 / 外部表格编辑覆盖 | 标签或移动状态丢失 | labels.tsv 权威 + actions 分离；mtime/hash 检测；写前备份、原子写；冲突视图不自动解决 |
| 冻结验证集被误移动或删除 | T10/T11 基准失效 | annotation 只读路径校验；UI/CLI 共用策略函数；移动前 sha；复制到工作区替代移动；只读拒绝测试 |
| 批量移动 / undo 出错 | 文件位置与标签不一致 | batch_id 事务日志；撤销前 sha 校验；外部改动只提示；整批撤销 |
| 千张以上缩略图卡顿 | 审阅台不可用 | 按需 thumbnail API + 磁盘缓存 + 懒加载；不内嵌 base64 |
| 本地服务被外部页面误调用 | 误写标签或移动 | 仅绑定 127.0.0.1；一次性 token；Origin 与路径白名单；拒绝目录穿越 |
| collect 选择偏差或候选混入基准 | 指标不可比 | split=pool/baseline 分离；boundary 不做准确率估计；T10/T11 默认 baseline，显式 include-pool 或 v2 |
| collect 复制占磁盘 / 重名 | 冗余或覆盖 | 默认 dry-run；count 限制；sha 去重；重名序号不覆盖 |

| UI 与 CLI 功能漂移 | UI 少实现选项或行为不一致 | CLI 与 UI 共用 service/参数 schema；维护覆盖矩阵并有自动校验；每个 CLI option 有 UI 入口或明确例外 |
| 页面过重 / 危险操作误触 | 误搬运、误下载、误覆盖 | 侧栏分区 + 高级选项折叠；apply/fetch/force/批量移动/collect/undo 全部确认弹窗；冻结目录后端强制只读 |
| 后台任务进度或结果丢失 | 长任务不可见或重复执行 | job id + 轮询/SSE + 结构化结果持久化；页面刷新/服务重启可恢复；任务不可重复提交 |
| 无前端构建链带来的兼容性 | 页面在部分浏览器异常 | 原生静态 JS/CSS、本地静态资源；不需 npm/CDN；HTTP API 自动化测试覆盖 |
| T11/T12 未完成阻塞 UI | T13 无法收尾 | T13 明确依赖 T10/T11/T12；页面随依赖完成接入；先做 service + CLI 映射再补 UI 页 |

| UI/CLI 写状态写到一半崩溃 | 文件移动了但标签没写或反之 | journal intent → 动作 → labels/日志 commit；启动重放未完成动作并列入冲突；备份 labels；undo 写反向 action |
| 外部表格与页面并发修改 | 覆盖手改标注 | mtime+hash 版本与 If-Match 乐观并发；不一致返回 409 / 页面提示重载；写前备份，不静默覆盖 |
| 千张以上列表 / 缩略图缓存失控 | 页面卡顿或磁盘涨 | /api/items 分页与局部刷新；缩略图按 sha256+尺寸缓存、限并发、可清理；懒加载 |
| collect undo 误删或误伤其他批次 | 候选图丢失或标签乱 | undo 只移动指定 batch 的副本到 collect-undo 隔离目录，不删除；校验 sha 与 batch_id；先备份再改 labels |
| T12 与 T13 范围重叠 | 重复实现或 UI 分歧 | T12 仅做 workbench 核心 + collect 最小扫描触发；完整 scan/apply/models/T11 UI 归 T13；共享 service |

| report 缺 semantic measures 仍运行 boundary | 选样质量下降或报错 | boundary 降级为 verdict+flags 并在预览提示；建议先按 semantic 配置扫描；记录实际策略与 reasons |
| labels 迁移升级出错 | 现有 161 基线标签损坏 | migrate-annotation 默认 dry-run、幂等、写前备份 schema.json、失败回滚；旧格式读取兼容测试 |
| 同名不同 sha / 磁盘不足 | 覆盖或复制失败 | 名称加 `-<sha8>` 并记录 original_name；复制前算总大小 + 检查剩余空间 + `--max-bytes`；不覆盖 |
| 恶意/异常图片触发解压炸弹 | 服务内存暴涨 | Pillow 最大像素/文件大小限制；缩略图生成异常返回占位图；限制请求大小；仅本地 token 访问 |

## Commit strategy
- 每个 todo 一个 commit：首版 T1 到 T9 共 9 个，二期 T10 为可选第 10 个；Conventional Commits：`type(scope): summary`。
- 测试与实现同一 commit。
- 提交 `src/`、`tests/`、`README.md`、`AGENTS.md`、`.omo/plans/`、`.omo/evidence/`；不提交 `sieve-out/`、`待筛选_*/`、模型文件等运行产物。

## Success criteria
- [x] `python3 -m pytest` 全部通过（单元 + 配置 + 报告 + CLI + E2E）。
- [x] `sieve scan` 对 97 张真实 SD1.5 图片（含新增 768 / 512 尺寸）一次跑通，输出 `report.json`、`report.tsv`、`review.html`。
- [x] 人工抽查 `review.html`：近纯色、厚框、缺框、配色不符等明显问题样本被命中，理由可读、可追溯到 evidence 与阈值或提示词字段；元数据维度无误报。
- [x] 重复维度在合成夹具上正确分簇；真实 97 张的 8 对 dHash ≤10/64 候选经颜色与结构门控全部过滤，最终 0 簇；合成缩放 / JPEG 近重复通过门控。
- [x] 提示词 97 张 168 个片段全部归类且无丢弃；U+2011 变体与 ASCII 版本解析一致。
- [x] 新尺寸 768 / 512 样本在技术质量、构图、配色三维分别核对无系统性误报。
- [x] `sieve apply` 默认 dry-run；`--yes` 只搬 reject / review，搬运前校验 SHA-256，只搬不删，产出完整 `mapping.tsv`，同名不覆盖。
- [x] 阈值默认值集中在代码内，`sieve.toml` 只做覆盖；未知配置键报错；报告记录 `config_hash`。
- [x] `scan` 前后源目录文件列表与文件 SHA-256 完全一致；`-o` 指向源目录内部被拒绝。
- [x] README 与 AGENTS.md 就位，命令可复制即用。
- [x] （二期 T10，可选）`sieve models fetch / verify` 校验哈希并缓存模型（含 OCR 模型），下载中断不留半包；模型选型、文本模式、batch 与单张一致性、OCR 实验结果、耗时与峰值内存记录在 `calibration.md`；在 150 张二分类验证集上报告 AUC / Spearman、bootstrap 95% CI 与 1024-only 子集结果，11 张 pending 排除；CLIP 相似度实测弱只记 info，美学分校准 AUC 0.906 默认启用；`affects_verdict` 默认 false 即 info 不参与 verdict；单图推理异常不崩溃；默认安装与默认测试不受影响。
- [x] （T11，2026-12-26 已实现）`sieve prompt-report` 在 161 张验证集上输出 good / bad 率、Wilson CI、source 分层与 flag 标签冲突；`sieve prompt-variants` 生成 `正向 || 反向` 实验文件但不自动生成图片或调用远程服务；`sieve compare` 支持标签口径的前后对比。
- [x] （T12，已实现）`sieve collect` 默认 dry-run、`--yes` 只复制选中候选到 `annotation/images/` 并追加 `split=pool` 空白行、report 子集与 `collect-log.jsonl`，已有 161 基准不变；`sieve triage import` 可把 report 的 keep/review/reject 导入 `triage/{keep,review,reject}/`（dry-run 默认，--copy/--move，--yes）；工作台与 CLI 支持三桶任意互移（review→reject、review→keep、keep→reject）、整批 undo；`sieve triage serve` 本地 127.0.0.1 可用，支持仅标注/标注并移动/仅移动、标注重载、按需缩略图与只读拒绝；CLI 与 UI 共用状态文件。
- [x] （T13，2026-12-27 已完成）所有 CLI 命令与选项在本地工作台有 UI 入口：scan、apply、models list/fetch/verify、prompt-report/prompt-variants/compare、collect、triage import/move/label/export/import/undo、version/help/config 诊断；CLI 与 UI 共用 service 与参数 schema，覆盖矩阵自动校验，危险动作确认与只读规则一致，默认测试离线可用。

## 待补充的验证样本（已记录，后续可由用户提供）

2026-12-26 用户已在同一目录补充其他尺寸的图片，97 张语料已包含 20×768 与 20×512 新样本。其他类型暂未提供，后续可补：
- [ ] 带人工“好 / 坏”标注的边界样本，约 20 到 30 张
- [ ] 不同格式与无元数据图片：JPG / WebP、无提示词文本块
- [ ] 其他 SD1.5 风格 / 提示词模板（当前全部 `sd-portrait`）
- [ ] 容易误杀的正面样本：提示词本身要求粗边框、黑白、大面积留白、极简大色块
- [ ] 已知坏样本：糊、重影、文字 / 水印、近纯色、缺边框、配色不符
- [ ] 跨批次近重复对（当前 97 张已有 8 对 dHash 候选，可直接人工标注）

清单与使用方式见 `.omo/evidence/pending-inputs.md`。提供后只用于真实语料校准与复核，单元测试仍用合成夹具。

## 已确认决定（2026-12-25）
1. **阈值口味：宽容。** 客观坏图进 reject，主观 / 内容相关项进 review。想更严格在 `sieve.toml` 里调整即可。
2. **二期 ML 维度：允许。** 见 Phase 2 与 T10，首版不装模型依赖，T9 完成后再做。
3. **apply 目标结构：默认两桶都搬。** “两个桶”是 `待筛选_<时间戳>/reject/` 与 `待筛选_<时间戳>/review/` 两个子目录。默认 `--verdict both` 两桶都搬；`--verdict reject` 或 `--verdict review` 只搬其中一个桶，另一个桶留在原地。
4. **筛选范围：用 CLI 参数指定目录。** `sieve scan <DIR>`、`-o <OUT>`、`sieve apply <report> --dest <DIR>`；无提示词的图片走通用阈值；代码不写死目录。

## T10 已确认决定（2026-12-26）
1. **模型选型精度优先。** 优先选验证集标签 AUC 最高且稳定的组合；AUC 差距 ≤ 0.01 时才优先 int8 / 更小模型。
2. **semantic verdict 影响先默认关闭。** `affects_verdict=false`，flag 记 `info` 不影响 keep / review / reject；T10 完成后看测试集结果再决定是否打开。
3. **OCR 实验性开启。** `semantic` 总开关默认仍关闭；开启 `semantic` 后 `ocr_enabled=true`（实验性），flags 默认 info 不改 verdict；独立 `ocr` extra；T10 在 161 张验证集上做 OCR 实验并记录误报 / 耗时，之后再决定是否打开 `affects_verdict`；缺 `ocr` extra 时中文提示安装或关闭该子项。
4. **NSFW 不纳入 T10 首轮。** 只保留扩展位。
5. **T10 实施结果（2026-12-26）。** 选用 `clip_vit_b32_quantized` + LAION ViT-B/32 美学头；美学 AUC 0.906，默认 `aesthetic_enabled=true`；于 2026-12-26 后续调整中提高美学重要性：`aesthetic_affects_verdict=true`，`aesthetic_fail_threshold=3.5`，`aesthetic_threshold=4.5`（验证集 good 0/65 reject、bad 16/85 reject；good 2/65 review、bad 53/85 review）；CLIP 相似度 AUC 0.554 只记 info；OCR 实验命中 2/161 且记 info；`semantic.enabled=false` 总开关不变；clip/ocr 仍 info；90 个测试通过。
