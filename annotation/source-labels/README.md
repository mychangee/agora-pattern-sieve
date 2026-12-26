# 人工标注说明（旧模板说明）

原始 97 张标注保留为 `phase1-97.tsv`（GB18030 + CRLF）与 `phase1-97.normalized.tsv`（UTF-8）。当前权威合并清单是上级目录的 `annotation/labels.tsv`，图片在 `annotation/images/`。

- `label` 填 `good` 或 `bad`，`review` 表示待定；空白表示未标注。
- `note` 可选，记录原因或类别。
- 新 100 张模板见 `regen-100.template.tsv`，对应图片仍在 `image-creator/output/`。
- 本目录图片是冻结验证集，只能改标签，不能移动或删除。
