# 阈值校准记录（2026-12-26，97 张真实语料）

语料：`/home/opencode/oc-project/image-creator/output/`，97 张 PNG：57×1024、20×768、20×512，全部 `sd-portrait`，全部有提示词元数据。所有视觉指标先缩到短边 512 再计算，阈值不按尺寸分叉。

运行结果（`sieve scan`，config_hash `45528cfa7e99...`）：**reject 6，review 82，keep 9**，耗时约 18 秒（含 review.html 缩略图生成）。

## technical

| 配置项 | 值 |
| --- | --- |
| min_side | 128 |
| aspect_min / max | 0.5 / 2.0 |
| luma_std_fail | 7.0 |
| hist_peak_fail | 0.45 |
| low_contrast_warn | 16.0 |
| blur_p99_warn | 5.0 |
| dark_clip_warn / bright_clip_warn | 0.35 / 0.35 |
| noise_warn | 15.0 |

依据：
- luma std 最低的样本：463320055820 (3.2)、467228426259 (4.0)、464996401167 (4.8)、465549918224 (4.9)、457321152515 (5.5)、143017312256 (6.6)，全部同时直方图峰占比 ≥ 0.45，判 near_uniform fail（6 张）。
- 8 色量化主色占比在近纯色图上只有 0.15 到 0.42，已弃用；改用 luma std 加 32 bin 直方图峰占比。
- 合法稀疏图 472894996496 luma std 8.7、峰占比 0.97：不触发 near_uniform，只触发 low_contrast warn，符合宽容口径。
- 真实语料 Laplacian p99 最低为 11.0，blur_p99_warn=5.0 在 97 张上不产生 blur 误报；合成模糊图 p99 显著低于锐利图。
- 命中统计：near_uniform fail 6；low_contrast warn 7；noisy warn 9；bright_clipped warn 3；dark_clipped warn 1；blur_suspect 0。

## layout

| 配置项 | 值 |
| --- | --- |
| frame_strength_min | 4.0 |
| frame_strong_min | 10.0 |
| ring_max | 0.85 |
| thin_border_ring_max | 0.9 |
| seamless_warn | 8.0 |
| sparse_coverage_warn | 0.65 |
| center_min_warn | 0.25 |
| corner_min_warn | 0.20 |
| scatter_entropy_warn | 0.55 |
| gradient_warn | 20.0 |

依据：
- 97 张中 frame_strength ≥ 4 的只有 5 张：103255572491 (22.0)、175254863895 (15.6)、472238063629 (14.3)、468570144768 (7.4)、470809509898 (6.8)；其余 92 张 ≤ 2.6。这 5 张正好是带边框 / 画框的样本。边框检测由 frame_strength 与 ring_ratio 组合判定：`frame_strength >= 10` 或 (`>= 4` 且 `ring_ratio <= 0.85`)。
- 175254863895 提示词要 `geometric thin frame border`，实测 ring_ratio 1.42，命中 `border_too_thick` warn。
- 168369520651 提示词要 `double-layer border`，frame_strength 1.03，命中 `border_missing` warn。
- 内容覆盖率分布：25 分位 0.46，中位 1.0，90 分位 1.0；大量 `sparse` 提示词产出了满版密纹图，density_mismatch warn 56 张是真实的提示词偏离，保留为 warn 不升级。
- 命中统计：density_mismatch 56；border_missing 44；border_too_thick 1；gradient_unexpected 11；center_weak 8；corners_weak 3；seam_broken 3；border_unexpected 0。全部 warn，无 fail。

## palette

| 配置项 | 值 |
| --- | --- |
| num_colors | 6 |
| base_distance_warn | 24.0 |
| present_distance | 32.0 |
| chroma_bw_max | 0.10 |
| sat_muted_warn | 0.50 |

依据：
- 底色匹配：把提示词 `X base` 的全部命名色锚点与图中 6 个量化主色逐一算 CIELAB 距离取最小。分布：10 分位 6.5、25 分位 11.0、中位 14.9、75 分位 31.3、90 分位 39.3、最大 55.6（另一版按主色单点对比，中位 44.5，过严已弃用）。
- 已知偏差样本：172946423827 `off-white base` 最小距离 26.4；165507825670 `pale apricot` 最小距离 46.2，均命中 base_mismatch warn。
- 黑白：97 张中 `black and white` 提示词 2 张，chroma 分别为 0.0046 与 0.0759，阈值 0.10 下均不判 fail；合成高饱和彩色图测试用例 fail。
- muted / pastel 提示词的样本饱和度最高 0.44，阈值 0.50 下无 warn；合成高饱和图测试用例 warn。
- 命中统计：base_mismatch 33；colors_absent 2；bw_violation 0；saturation_high 0。

## metadata

| 配置项 | 值 |
| --- | --- |
| enabled | true |

- 97/97 的 prompt / seed / style / timestamp / sha256 字段齐全；文件名全部等于 `<style>_<seed>_<sha8>.png`；元数据维度 0 告警。
- 97/97 的 PNG `sha256` 字段与文件实际 SHA-256 不同（生成器在嵌入文本块之前计算），因此不拿该字段比对文件哈希。

## duplicates

| 配置项 | 值 |
| --- | --- |
| dhash_max | 10 |
| color_delta_max | 10.0 |
| zmad_max | 0.15 |

依据：
- 97 张中 8×8 dHash 汉明距离 ≤ 10/64 的候选 8 对，全部是低对比假阳性。最小一对 `144639328256`（1024，密集土黄纹理）与 `467228426259`（768，近纯米色）距离 6/64，平均 RGB 差 11.4，32×32 标准化亮度 MAE 0.85。
- 8 对候选的 RGB 差 11.4 到 105.3，MAE 0.78 到 1.11；全部被门控拒绝。
- 合成缩放 50% 近重复：RGB 差 0.2，MAE 0.01；JPEG q80 近重复：RGB 差 0.8，MAE 0.01；dHash 0/64；均通过门控成簇。
- 真实语料最终 0 个重复簇。

## 已知阈值口味与待调项

- 当前为宽容档：客观坏图 reject，其余全部 review。
- review 比例偏高（82/97）主要来自 `density_mismatch`（56）与 `border_missing`（44）以及 `base_mismatch`（33）；这是语料中提示词与生成结果真实的偏离，如需减少 review 可在 `sieve.toml` 提高相应阈值。
- 新增带人工好 / 坏标注的样本后，应优先复核 `sparse_coverage_warn`、`base_distance_warn`、`frame_strength_min` 三个阈值。


## T10 semantic 维度（2026-12-26 实施）

- 验证集：150 张二分类（good 65 / bad 85），11 张 `review` pending 排除；详见 `annotation/docs/t10-semantic-eval.md`。
- 选型（精度优先）：`clip_vit_b32_quantized` + LAION ViT-B/32 aesthetic linear head。B/32 fp32 美学 AUC 0.909 仅比 int8 0.906 高 0.003（≤ 0.01），按规则用更小模型；B/16 族美学头不配对且 CLIP 相似度更弱。
- 美学分：AUC 0.906（CI 0.852–0.957），1024-only 0.878；good 中位 5.91，bad 4.20；默认阈值 4.5（good 2/65、bad 53/85 命中），`aesthetic_enabled=true`，flag 仍 `info`。
- CLIP 图文相似度：`full` AUC 0.554，`stripped` 0.579，`structured` 0.478；默认 `full`，阈值 0.22（good 0/65、bad 6/85），仅作提示；已知不匹配样本 165507825670 = 0.283、172946423827 = 0.257，均不低于 good 中位 0.258，不能当质量判据。
- OCR（实验）：161 张命中 2 张，疑似装饰图案误读；默认 `ocr_enabled=true`、置信度阈值 0.7，flag 记 `info`，详见 `annotation/docs/ocr-experiment.md`。
- semantic 总开关仍 `enabled=false`；全部子项 `*_affects_verdict=false`，开启后不改 verdict。实测 64 张 good 开启 semantic 后 verdict 保持 review 57 / keep 7 / reject 0，耗时 68.44s、峰值 RSS 615MB；161 张 CLIP 嵌入约 21.3 到 26.1s，OCR 约 143.4s。
- 默认：`clip_enabled=true`、`aesthetic_enabled=true`、`ocr_enabled=true`、`clip_model=clip_vit_b32_quantized`、`clip_text_mode=full`、`clip_threshold=0.22`、`aesthetic_threshold=4.5`。

### 2026-12-26 美学分重要性调整
- 新增 `aesthetic_fail_threshold = 3.5`；`aesthetic_affects_verdict = true`（仅影响美学子项，clip / ocr 仍为 info）。
- 验证集 150 张二分类：低于 3.5 的 good 0/65、bad 16/85（直接 reject，pending 0/11）；低于 4.5 的 good 2/65、bad 53/85（review）。原 4.5 以下全部 info 的默认已替换为 fail/warn 两级。
- `sieve.toml` 与 `semantic.DEFAULT_CONFIG` 已同步；重新跑 `sieve.toml` 的 scan 时美学低分将直接进入 reject / review。
