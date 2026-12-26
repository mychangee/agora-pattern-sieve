# T11 基线提示词分析（探索性）

日期：2026-12-26

## 输入与命令

```bash
sieve prompt-report annotation/reports/report-real-97.json annotation/reports/report-good-64.json \
  --labels annotation/labels.tsv -o .omo/evidence/t11-prompt-report
sieve prompt-variants --prompt-report .omo/evidence/t11-prompt-report/prompt-report.json \
  --out /tmp/opencode/t11-variants --max-base 3
sieve compare annotation/reports/report-real-97.json annotation/reports/report-good-64.json \
  --out .omo/evidence/t11-compare-demo
```

完整产物：`.omo/evidence/t11-prompt-report/prompt-report.{md,tsv,json}`；变体演示在 `/tmp/opencode/t11-variants`（不提交临时文件）；无标签的报告对比 demo 在 `.omo/evidence/t11-compare-demo/`。真实数据只用于探索性证据，未写入单元测试。

## 数据 join（实测）

- 标签 161 行：good 65 / bad 85 / review 11；joined 161，good 65 / bad 85 / review 11。
- `unlabeled_report_images=0`、`labels_without_report=0`、`sha_mismatch=0`、`ambiguous=0`、`no_prompt=0`。
- 二分类基线 good 率 43.3%，95% Wilson [0.3567, 0.5133]（150 张）。

## 关键观察（探索性，不能直接当结论）

- 人工标签与 flag 冲突：`density_mismatch` 命中 good 48/65（73.8%）、bad 47/85（55.3%），差值 +18.6pp，`flag_conflict=true`。其它命中 good 率不低于 bad 的 flag 还有 `base_mismatch`、`border_missing`、`border_too_thick`、`gradient_unexpected`、`saturation_high`。
- 特征分离度：edge_density 中位 good 5.162 / bad 14.472（separation 0.93）；gradient_energy 16.75 / 4.307（1.25）；laplacian_var 920.759 / 3086.321（0.69）；saturation_mean 0.488 / 0.376（0.54）；`content_coverage` 0.967 / 1.0（0.07，`low_separation=true`）。
- 支持度足够的高 good 率短语（示例）：`large simple shapes` n=64 good 64、`children book illustration` n=20 good 20、`large blank negative-space in center` n=12 good 12；这些短语被标记 `source_confounded=true`，主要来自单一 source，需要按 source 分层和受控批次复核。
- `peach` 同时出现在两个 source，good 10/11，`source_inconsistent=true`，说明来源差异会影响短语结论。
- 冲突规则命中：`negative_in_positive` 命中 150 张（所有 prompt 都含 `no shadow` / `no gradients` 等否定约束，good 率等于基线）；`bold_vs_micro` 命中 6 张，good 0/6。改写建议共 126 条：`keep_phrase` 68、`remove_phrase` 56、`resolve_conflict_pair` 1、`move_negative` 1。
- `base_prompt_candidates` 共 65 条（good 标签 prompt 去重），默认取前 3 个生成变体。

## 变体演示结果

`/tmp/opencode/t11-variants`：3 个 base，共 15 个变体条目，8 个写入、7 个跳过。

- 写入：3 个 `baseline`、3 个 `negatives_to_negative`、2 个 `keep_good_fields`。
- 跳过：3 个 `drop_repeat_pattern`（`no_matching_segments`）、3 个 `drop_dense_motifs`（`no_dense_motif_segments`）、1 个 `keep_good_fields`（`no_low_good_segments`）。
- 说明默认高 good 率 base prompt 本身不含重复纹样/微密母题短语；需要验证这些组别时，可用 `--base-file` 传入含相应短语的 baseline prompt。

## 下一步

以上只是探索性假设；需要人工按变体文件生成 3 到 4 组、每组 30 到 50 张，用 T12 标注后执行：

```bash
sieve compare before.json after.json --before-labels before-labels.tsv --after-labels after-labels.tsv -o compare-out
```

以人工 good 率提升或 bad 率下降、reject 不增加、flag 解释与人工判断一致作为结论标准。
