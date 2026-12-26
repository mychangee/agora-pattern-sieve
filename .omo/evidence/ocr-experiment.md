# OCR 实验记录（2026-12-26，161 张验证集）

- 引擎：`rapidocr-onnxruntime` 1.4.4，包内自带 ONNX 模型（det 4.7MB、rec 10.9MB、cls 0.6MB），manifest 记录 SHA-256 并校验。
- 配置：`ocr_enabled=true`（实验性），`ocr_min_text_box_area_ratio=0.01`，`ocr_min_confidence=0.7`，`ocr_min_chars=2`，flag 默认 `info`，`ocr_affects_verdict=false`。
- 运行：161 张共约 143.4s（约 0.9s/张）。

## 命中结果

| 文件 | 人工标签 | 文本框数 | 文本片段 | 置信度 | 框面积比 | 备注 |
| --- | --- | ---: | --- | --- | --- | --- |
| `sd-portrait_101021057031_dc59221b.png` | bad | 4 | 米米 ×4 | 0.890 到 0.933 | 0.044 到 0.066 | 装饰元素被识别成汉字，疑似误报 |
| `sd-portrait_700915188913_e4b3a7cb.png` | good | 1 | 米粥 | 0.603 | 0.0285 | 低于默认置信度 0.7，默认不报 |

- 161 张中命中 2 张（1 good，1 bad），其余 159 张 0 命中；没有真实文字 / 水印标注可以确认这些命中是真文字还是误报。
- 现有提示词里没有要求文字；人工备注也没有提到文字，倾向判为装饰图案误读。

## 结论

1. OCR 作为实验性功能可运行且可按阈值过滤，但当前语料没有足够真实文字样本，不能校准或宣称识别率。
2. 默认只记 `info`，不影响 verdict；默认置信度取 0.7，避免低置信度 good 样本误报。
3. 下一步需要 2 到 5 张带真实文字 / 水印的图，再看误报与召回，再决定是否打开 `ocr_affects_verdict`。
4. OCR 耗时占 semantic 的主要部分；不需要文字检测的用户可在 `sieve.toml` 设置 `[semantic] ocr_enabled=false`。
