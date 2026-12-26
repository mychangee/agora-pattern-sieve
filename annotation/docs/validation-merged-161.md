# 合并验证集基线（161 张，2026-12-26）

## 来源与口径

- 97 张来自一期生成语料的人工标注：`annotation/source-labels/phase1-97.tsv`（GB18030/GBK，已归一化到 `annotation/source-labels/phase1-97.normalized.tsv`）。
- 64 张来自用户提供的 `pattern-sieve/annotation/images/`，按用户说明视为 **good**。忽略同目录 64 个 `*.png:Zone.Identifier` Windows 附加流文件（不是图片，scanner 按扩展名跳过）。全部 1024×1024、全部有提示词元数据；60 RGB + 4 RGBA。
- 口径确认：`review` 为待定，不参与二分类；`reviwe` 拼写按 `review` 处理。
- 合并清单：`annotation/labels.tsv`（filename、label、note、source、location、sieve_verdict）。
- 基线报告：`annotation/reports/report-real-97.json`（原 97 张）、`annotation/reports/report-good-64.json`（新 64 张）。

## 分布

- 合并后：**good 65，bad 85，review 11（待定）**。
- 二分类口径（排除 review）：**good 65，bad 85，合计 150**。两类都有足够样本，可用于首轮校准。
- 97 张与 image/ 64 张文件名无重叠。
- good 的 64 张新图中，一期 verdict 为 review 57、keep 7、reject 0。
- 合并 label × verdict：

| 人工标签 | keep | review | reject | 合计 |
| --- | ---: | ---: | ---: | ---: |
| good | 7 | 58 | 0 | 65 |
| bad | 8 | 71 | 6 | 85 |
| review（待定） | 1 | 10 | 0 | 11 |

观察：一期 reject 精确率 6/6，但 good 召回成 keep 仅 7/65（11%）；review 桶里既有大量 good 也有大量 bad。当前 verdict 更像“安全拦截器”，不是“质量排序器”。

## Flag 命中率（二分类 150 张）

| flag | good（65） | bad（85） |
| --- | ---: | ---: |
| density_mismatch | 48（74%） | 47（55%） |
| gradient_unexpected | 23（35%） | 10（12%） |
| base_mismatch | 15（23%） | 27（32%） |
| border_missing | 14（22%） | 39（46%） |
| saturation_high | 3 | 0 |
| colors_absent | 1 | 2 |
| border_too_thick | 1 | 1 |
| low_contrast | 1 | 7 |
| near_uniform | 0 | 6 |
| noisy | 0 | 9 |
| center_weak | 0 | 7 |
| corners_weak | 0 | 2 |
| seam_broken | 0 | 2 |
| bright_clipped | 1 | 3 |
| dark_clipped | 0 | 1 |

重要：`density_mismatch` 在 good 中命中率（74%）反而高于 bad（55%）。它衡量的是“提示词要求 sparse 而内容覆盖率高”，而 good 图里也有很多满版大花图案被该规则命中。它不能直接当质量判据，只能作为提示词符合度提示。

## 指标中位数对比（good vs bad）

| 指标 | good | bad |
| --- | ---: | ---: |
| edge_density | 5.16 | 14.47 |
| laplacian_var | 920.8 | 3086.3 |
| luma_std | 56.7 | 49.5 |
| saturation_mean | 0.49 | 0.38 |
| top_share | 0.32 | 0.25 |
| gradient_energy | 16.8 | 4.3 |
| content_coverage | 0.97 | 1.0 |

观察：用户口中的“密集”不是单纯内容覆盖率高。good 图也多为满版图案，但线条更粗、边缘密度更低、大色块更明确、饱和度更高；bad 图的 edge_density / laplacian_var 明显更高，更像细碎纹理。后续若要加“绝对密度 / 杂乱”指标，优先考虑边缘密度、线条尺度、高频能量比例，而不是单一 coverage。`content_coverage` 两类都接近 1，区分度低。

## 对 T10 / T11 的更新

- T10 美学分校准现在有 65 good vs 85 bad（150 张二分类），可以计算方向、AUC / Spearman；11 张 pending 按约定排除。
- T11 提示词分析可同时用 85 bad 做失败归因、65 good 做正例对照；“density_mismatch” 是提示词符合度指标，不能直接当 good/bad 标签替代。
- 新的高收益特征方向（待验证）：edge_density、高频细碎程度、线条尺度、饱和度 / 配色和谐、脏污检测；避免再用 `content_coverage` 单独判密集。
- 下一步建议：把这 161 张固定为 `validation-set-161` 基线，所有阈值 / T10 模型 / T11 变体对比都在这份清单上报告 before / after。


## 2026-12-26 恢复记录

- 用户误删了原一期移动目录 `sieve-out/dest/待筛选_*` 下的 97 张图；已从早先 T9 E2E 的 `/tmp/opencode/sieve-apply-copy` 与 `/tmp/opencode/sieve-apply-dest/待筛选_20261226_003318/` 备份恢复，共 97 张，SHA-256 与 `annotation/reports/report-real-97.json` 一致。
- 恢复目录：`pattern-sieve/annotation/images/`（未进 git）；`annotation/labels.tsv` 的 `location` 已更新为 `pattern-sieve/annotation/images/<filename>`，161 行全部指向存在的文件。
- `image-creator/output/` 现有 100 张新生成图（1024×1024、30 个不同提示词），未标注；已扫描建立基线（review 95 / keep 3 / reject 2）并生成可选标注模板 `annotation/source-labels/regen-100.template.tsv`。不需要重新标注旧 97 张；新 100 张仅在需要扩充验证集或准备 T11 实验时再标。
