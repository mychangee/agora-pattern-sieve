# 人工标注说明（phase1-97.tsv）

文件：`labels/phase1-97.tsv`，UTF-8，制表符分隔。

列定义：

- `filename`：图片文件名，已预填，不要改。
- `label`：填 `good` 或 `bad`，不填即视为未标注，分析时跳过。
- `note`：可选，备注原因或类别，例如 `border`、`color`、`duplicate-pair-1`。
- `location`：当前所在路径，已预填，仅供找图参考。
- `sieve_verdict`：一期筛出的目录分类（review / keep / reject），已预填。

建议：

- 优先标 `review` 里的边界样本，20 到 40 张就够；`keep` 与 `reject` 可以抽标或留空。
- `good` 表示你愿意留下，`bad` 表示你不想要；按你的主观最终判断即可。
- 用 Excel / LibreOffice 打开时选“制表符分隔”，保存时保持 UTF-8 TSV，不要改表头列名。
- 如果同一批图有近重复对，在 `note` 里写 `pair-1`、`pair-2` 这样的标记。

标注完成后会用于 `.omo/evidence/calibration.md` 与 T10 / T11 的验证，不会放入单元测试，也不会上传。
