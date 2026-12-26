# 标注与验证集目录

本目录集中存放标注相关的图片、标签、基线报告和说明文档。`annotation/` 是**唯一冻结的标注 / 验证集目录**；后续 `sieve triage` 审阅台只允许改标签，不允许移动、改名或删除 `annotation/images/` 下的图片。其他目录（`image-creator/output/`、`triage/` 等）都是普通工作目录，可以自由移动和整理。

## 内容

```text
annotation/
├── README.md
├── images/                       # 161 张验证集图片，扁平存放（未进 git）
├── labels.tsv                    # 统一标注清单：161 行（filename, label, note, source, location, sieve_verdict）
├── source-labels/
│   ├── phase1-97.tsv             # 原始 97 张标注（保留 GB18030 + CRLF）
│   ├── phase1-97.normalized.tsv  # UTF-8 归一化副本，location 已更新
│   ├── regen-100.template.tsv    # 新 100 张（仍在 image-creator/output/）的可选标注模板
│   └── README.md                 # 旧标注说明
├── reports/
│   ├── report-real-97.json       # 原 97 张基线扫描
│   ├── report-good-64.json       # 64 张 good 基线扫描
│   └── review-real-97.html       # 97 张缩略图墙
├── docs/
│   ├── validation-merged-161.md  # 合并验证集分析
│   ├── validation-97-labels.md   # 97 张标注基线
│   ├── t10-semantic-eval.md      # T10 模型选型与校准
│   └── ocr-experiment.md         # OCR 实验
└── meta/windows-zone-identifiers/ # 64 个 Windows Zone.Identifier 附件（忽略，不参与扫描）
```

## 标注统计

`labels.tsv` 当前口径：

- 总行数 161：good 65（其中 64 张来自旧 `image/`，1 张来自 97 张标注）、bad 85、review 11（待定，不参与二分类）。
- `review` / `reviwe` 均为待定；`reviwe` 已是归一化前的历史拼写。
- 标签格式：UTF-8 TSV；原始 `source-labels/phase1-97.tsv` 为 GB18030 + CRLF，兼容读取。
- 标签列：`filename`、`label`、`note`、`source`、`location`、`split`、`sieve_verdict`、`sha256`。`split` 现有 161 行为 `baseline-161`，`sieve collect` 新候选为 `pool`；`location` 相对 `/home/opencode/oc-project`，当前全部为 `pattern-sieve/annotation/images/<filename>`。
- `meta/schema.json` 记录 schema 版本；写标签前备份落在 `meta/backups/`（未进 git）。

## 只读规则

- `annotation/images/` 下 161 张图片不可移动、改名、删除或覆盖。
- 允许修改 `labels.tsv`；操作台 / 表格编辑写入前应先备份到 `annotation/source-labels/` 或版本化文件。
- 如果确实想整理某张验证集图片，把它**复制**到普通工作区（如 `triage/session/`）再处理，原图留在本目录。
- 需要更换验证集时，生成新的版本目录和新的 `labels.tsv`，不要原地修改这一份基准。

## 用途

- T10 semantic 校准：150 张二分类（good 65 / bad 85）算 AUC / Spearman，11 张 pending 排除；详见 `docs/t10-semantic-eval.md`。
- T11 提示词优化：按人工 good / bad 率分析提示词字段、短语与模板；见 `.omo/plans/pattern-sieve.md` 的 T11。
- 所有改动前后的指标记录在 `.omo/evidence/calibration.md`；不要把真实语料或本目录图片放进单元测试。
- `sieve triage` 审阅台与 `sieve collect` 候选采集（T12）已实现：`sieve triage serve annotation` 打开工作台；`sieve collect` 默认 dry-run，`--yes` 才复制并追加 `split=pool` 空白行；新候选只能走 append-only `sieve collect`，已有图片保持只读。
- 新验证集版本通过 `sieve triage export-validation annotation --name <version> ...` 生成到 `annotation/versions/<version>/`，含 `labels.tsv`、`README.md`、`manifest.json`；`versions/` 是只读导出快照，不是可编辑工作区。运行期状态（`meta/backups/`、`meta/jobs/`、`meta/collect-undo/`、`meta/orphan-rows.tsv`、`meta/duplicate-rows-*.tsv`、`meta/ignored-conflicts.json`）不进 git。
