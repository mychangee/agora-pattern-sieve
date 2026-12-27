# pattern-sieve 人工标签评估

- 样本：记录 161，good 65，bad 85，review 11，未标注 0
- 标签 manifest 校验：False
- config_hash：c49cf43c90480a85e7b5f3f2e2f713b5bd6ebb71190d758d5c0eb8f946306180

## 混淆矩阵（人工 × 机器）

| 人工 | keep | review | reject | total |
| --- | ---: | ---: | ---: | ---: |
| human_good | 7 | 58 | 0 | 65 |
| human_bad | 8 | 71 | 6 | 85 |
| human_review | 1 | 10 | 0 | 11 |
| human_unlabeled | 0 | 0 | 0 | 0 |

## 指标

| 指标 | 值 | n | Wilson 95% CI |
| --- | ---: | ---: | --- |
| bad_detection_reject.bad_recall | 0.071 | 150 | 0.033 - 0.146 |
| bad_detection_reject.bad_precision | 1.000 | 150 | 0.610 - 1.000 |
| bad_detection_reject_or_review.bad_recall | 0.906 | 150 | 0.825 - 0.952 |
| bad_detection_reject_or_review.bad_precision | 0.570 | 150 | 0.486 - 0.651 |
| good_keep.rate | 0.108 | 65 | 0.053 - 0.206 |

## 阈值 sweep

- `semantic.aesthetic_threshold`：跳过（measure_missing）
- `semantic.aesthetic_fail_threshold`：跳过（measure_missing）
- `semantic.clip_threshold`：跳过（measure_missing）
- `technical.luma_std_fail`（luma_std，默认 7.0）：候选 21 个
- `technical.low_contrast_warn`（luma_std，默认 16.0）：候选 21 个
- `technical.hist_peak_fail`（hist_peak，默认 0.45）：候选 21 个
- `technical.dark_clip_warn`（dark_clip_ratio，默认 0.35）：候选 21 个
- `technical.bright_clip_warn`（bright_clip_ratio，默认 0.35）：候选 21 个
- `technical.blur_p99_warn`（laplacian_p99，默认 5.0）：候选 21 个
- `technical.noise_warn`（noise_mad，默认 15.0）：候选 21 个
- `technical.min_side`（min_side，默认 128）：候选 4 个
- `technical.aspect_min`（aspect，默认 0.5）：候选 2 个
- `technical.aspect_max`（aspect，默认 2.0）：候选 2 个
- `layout.frame_strength_min`（frame_strength，默认 4.0）：候选 21 个
- `layout.frame_strong_min`（frame_strength，默认 10.0）：候选 21 个
- `layout.ring_max`（ring_ratio，默认 0.85）：候选 21 个
- `layout.thin_border_ring_max`（ring_ratio，默认 0.9）：候选 21 个
- `layout.sparse_coverage_warn`（content_coverage，默认 0.65）：候选 21 个
- `layout.center_min_warn`（center_ratio，默认 0.25）：候选 21 个
- `layout.corner_min_warn`（corner_ratio，默认 0.2）：候选 21 个
- `layout.scatter_entropy_warn`（quadrant_entropy，默认 0.55）：候选 21 个
- `layout.gradient_warn`（gradient_energy，默认 20.0）：候选 21 个
- `layout.seamless_warn`（seam_max，默认 8.0）：候选 21 个
