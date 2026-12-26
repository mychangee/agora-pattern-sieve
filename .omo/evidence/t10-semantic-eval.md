# T10 semantic 维度实施与校准记录（2026-12-26）

验证集：`.omo/evidence/validation-set-161.tsv`。150 张二分类（good 65 / bad 85）用于 AUC / 阈值；11 张 `review` 待定不参与二分类。标签原始编码 GB18030 / CRLF，已归一化读取。

## 模型选型（精度优先）

| 模型 | 磁盘（视觉+文本+tokenizer） | 161 张嵌入耗时 | 美学 AUC | 美学 1024-only AUC | CLIP 相似度 AUC (full) | 1024-only | 结论 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `clip_vit_b32_quantized` | 约 156MB | 21.3 到 26.1s | **0.906** CI 0.852–0.957 | 0.878 | **0.554** | 0.436 | **选中** |
| `clip_vit_b16_quantized` | 约 155MB | 48.8s | 不合法配对（美学头属于 B/32） | n/a | 0.307 | n/a | 不选 |
| `clip_vit_b32_fp32` | 约 608MB | 23.9s | 0.909 | 0.886 | 0.362 | 0.453 | 不选（AUC 差 0.003 ≤ 0.01，资源更大） |
| `clip_vit_b16_fp32` | 约 601MB | 63.0s | 不合法配对 | n/a | 0.483 | n/a | 不选 |

- 精度优先规则落地：B/32 fp32 的美学 AUC 比 B/32 int8 高 0.003（≤ 0.01），按规则改用更小的 int8；B/16 族的美学头不配对只能在 family 校验下拒绝，CLIP 相似度也弱于 B/32。
- 已加 `clip_family` 校验：美学头必须与 CLIP 同一 family，不只检查 embedding_dim。
- 默认组合：`clip_model = clip_vit_b32_quantized`，`aesthetic_model = aesthetic_laion_vit_b_32`。

## CLIP 相似度

B/32 quantized，三种文本模式（150 张二分类）：

| 文本模式 | AUC | 95% bootstrap CI | good 中位数 | bad 中位数 |
| --- | ---: | --- | ---: | ---: |
| `full` | 0.554 | 0.467–0.650 | 0.257 | 0.254 |
| `stripped` | 0.579 | 0.497–0.665 | 0.265 | 0.258 |
| `structured` | 0.478 | 0.388–0.563 | 0.263 | 0.261 |

- 三种模式 95% CI 高度重叠，`structured` 更差；默认选择 `full`，即原始提示词。
- 当前语料 token 长度 42 到 57，无 77 token 截断；截断逻辑已实现并有单测。
- 已知不匹配样本没有低于 good 中位数：`165507825670` 0.2831，`172946423827` 0.2569，good 中位数 0.258；CLIP 相似度在本语料不能作为质量判据。默认 `clip_threshold = 0.22`（good 0/65 命中、bad 6/85 命中），只记 `info`，`clip_affects_verdict = false`。

## 美学分

- LAION `sa_0_4_vit_b_32_linear.pth` 线性头 + B/32 quantized CLIP 图像 embedding（归一化）。
- AUC 0.906，95% bootstrap CI 0.852–0.957；good 中位 5.91，bad 中位 4.20。
- 1024-only 子集（good 65 / bad 50）AUC 0.878，95% CI 0.805–0.937，方向稳定。
- 阈值：warn 4.5（good 命中 2/65，bad 命中 53/85）；fail 3.5（good 命中 0/65，bad 命中 16/85；pending 0/11）。5.0 为 good 9/65、bad 70/85。
- 2026-12-26 用户要求提高美学分重要性：`aesthetic_affects_verdict = true`，低于 fail 阈值 3.5 记 `aesthetic_too_low` 并 **直接 reject**；3.5 到 4.5 记 `aesthetic_low` 并 **review**；不低于 4.5 不影响 verdict。校准集上 0 张 good 被 reject，16 张 bad 被 reject，2 张 good 进 review；clip / ocr 仍为 info，`*_affects_verdict = false`。

## OCR 实验

- 161 张逐一跑 RapidOCR；命中 2 张：bad `sd-portrait_101021057031_dc59221b.png` 4 处 `米米`（置信度 0.89 到 0.933，框面积比 0.044 到 0.066）；good `sd-portrait_700915188913_e4b3a7cb.png` 1 处 `米粥`（置信度 0.603，框面积比 0.0285，低于默认 `ocr_min_confidence=0.7` 因此默认不报）。
- 这些命中很可能是装饰图形被 OCR 误读成汉字；现有语料没有真实文字 / 水印标注。OCR 仅实验性开启，flag 默认 `info`，`ocr_affects_verdict = false`，不改 verdict。
- 详见 `.omo/evidence/ocr-experiment.md`。

## 性能与资源

- B/32 quantized，161 张 CLIP 图像嵌入约 21.3 到 26.1s；OCR 161 张约 143.4s（约 0.9s/张）。
- 64 张 good 图开启完整 semantic（CLIP + 美学 + OCR）实际 `sieve scan`：耗时 68.44s，峰值 RSS 615132KB（约 615MB）。
- 评估脚本 161 张含 OCR 与全部 embedding 峰值 RSS 1483MB。
- 满足 97 张 CLIP-only ≤ 120s / ≤ 1.5GB 目标；OCR 是主要耗时项，默认开启但可 `ocr_enabled=false` 关闭。
- 文本 embedding 缓存、ONNX session 复用、`intra_op_num_threads` 可配、CPUExecutionProvider 已实现。

## 最终默认配置（`semantic`）

- `enabled = false`（总开关默认关，不影响首版）
- `clip_enabled = true`
- `aesthetic_enabled = true`（校准后默认开）
- `ocr_enabled = true`（实验性）
- `clip_model = clip_vit_b32_quantized`
- `clip_text_mode = full`
- `clip_threshold = 0.22` / `clip_threshold_mode = absolute`
- `aesthetic_threshold = 4.5`
- `ocr_min_confidence = 0.7` / `ocr_min_text_box_area_ratio = 0.01` / `ocr_min_chars = 2`
- `clip_affects_verdict = false`、`ocr_affects_verdict = false`（仍记 info）；`aesthetic_affects_verdict = true`（fail < 3.5 → reject，warn < 4.5 → review）

## 验收与测试

- 默认 `pytest` 82 passed（离线、不加载模型）；`pytest -m ml` 7 passed（真实模型推理、batch/单张一致、长提示词截断、alpha/非正方形预处理、CLIP 家族不匹配、合成文字 OCR）。
- `sieve models list / verify / fetch --only clip` 实测通过；`sieve scan image --config` 开启 semantic 后 64 张 good 的 verdict 保持 review 57 / keep 7 / reject 0，semantic flags 全为 info，不改 verdict。
- 报告已记录 `model_manifest_hash`、语义配置和 info flag；`review.html` 支持 info 样式与 semantic 过滤。
