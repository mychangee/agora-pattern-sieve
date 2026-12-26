# 报告前后对比

- 生成时间：2026-12-26T15:49:53Z
- before：/home/opencode/oc-project/pattern-sieve/annotation/reports/report-real-97.json（97 张）
- after：/home/opencode/oc-project/pattern-sieve/annotation/reports/report-good-64.json（64 张）

## Verdict 对比

| verdict | before | before 率 | after | after 率 | 差值(pp) |
| --- | ---: | ---: | ---: | ---: | ---: |
| keep | 9 | 9.3% | 7 | 10.9% | 1.7 |
| reject | 6 | 6.2% | 0 | 0.0% | -6.2 |
| review | 82 | 84.5% | 57 | 89.1% | 4.5 |

## Flag 命中率对比

| code | before 命中 | before 率 | after 命中 | after 率 | 差值(pp) |
| --- | ---: | ---: | ---: | ---: | ---: |
| base_mismatch | 33/97 | 34.0% | 15/64 | 23.4% | -10.6 |
| border_missing | 44/97 | 45.4% | 13/64 | 20.3% | -25.0 |
| border_too_thick | 1/97 | 1.0% | 1/64 | 1.6% | 0.5 |
| bright_clipped | 3/97 | 3.1% | 1/64 | 1.6% | -1.5 |
| center_weak | 8/97 | 8.2% | 0/64 | n/a |  |
| colors_absent | 2/97 | 2.1% | 1/64 | 1.6% | -0.5 |
| corners_weak | 3/97 | 3.1% | 0/64 | n/a |  |
| dark_clipped | 1/97 | 1.0% | 0/64 | n/a |  |
| density_mismatch | 56/97 | 57.7% | 47/64 | 73.4% | 15.7 |
| gradient_unexpected | 11/97 | 11.3% | 23/64 | 35.9% | 24.6 |
| low_contrast | 7/97 | 7.2% | 1/64 | 1.6% | -5.7 |
| near_uniform | 6/97 | 6.2% | 0/64 | n/a |  |
| noisy | 9/97 | 9.3% | 0/64 | n/a |  |
| saturation_high | 0/97 | n/a | 3/64 | 4.7% |  |
| seam_broken | 3/97 | 3.1% | 0/64 | n/a |  |

## Measures 中位数对比

| measure | before n | before 中位 | after n | after 中位 | 差值 |
| --- | ---: | ---: | ---: | ---: | ---: |
| aspect | 97 | 1.000 | 64 | 1.000 | 0.000 |
| blank_ratio | 97 | 0.000 | 64 | 0.039 | 0.039 |
| bright_clip_ratio | 97 | 0.003 | 64 | 0.001 | -0.003 |
| center_ratio | 97 | 0.160 | 64 | 0.162 | 0.003 |
| chroma_mean | 97 | 0.180 | 64 | 0.301 | 0.121 |
| content_coverage | 97 | 1.000 | 64 | 0.961 | -0.039 |
| corner_ratio | 97 | 0.159 | 64 | 0.159 | 0.000 |
| dark_clip_ratio | 97 | 0.000 | 64 | 0.000 | 0.000 |
| dhash_value | 97 | 0.000 | 64 | 0.000 | 0.000 |
| edge_density | 97 | 12.826 | 64 | 5.124 | -7.702 |
| frame_strength | 97 | 1.369 | 64 | 1.685 | 0.316 |
| gradient_energy | 97 | 5.053 | 64 | 17.077 | 12.024 |
| has_border | 97 | 0.000 | 64 | 0.000 | 0.000 |
| height | 97 | 1024.000 | 64 | 1024.000 | 0.000 |
| hist_peak | 97 | 0.301 | 64 | 0.403 | 0.102 |
| laplacian_p99 | 97 | 161.000 | 64 | 131.000 | -30.000 |
| laplacian_var | 97 | 2899.505 | 64 | 887.634 | -2011.871 |
| luma_mean | 97 | 132.940 | 64 | 128.236 | -4.704 |
| luma_std | 97 | 50.866 | 64 | 56.035 | 5.169 |
| margin_edge_ratio | 97 | 1.007 | 64 | 0.939 | -0.068 |
| min_side | 97 | 1024.000 | 64 | 1024.000 | 0.000 |
| near_median_ratio | 97 | 0.427 | 64 | 0.536 | 0.109 |
| noise_mad | 97 | 2.000 | 64 | 1.000 | -1.000 |
| quadrant_entropy | 97 | 1.000 | 64 | 0.999 | -0.001 |
| ring_ratio | 97 | 0.998 | 64 | 0.991 | -0.007 |
| saturation_mean | 97 | 0.376 | 64 | 0.488 | 0.112 |
| seam_lr | 97 | 2.540 | 64 | 7.564 | 5.025 |
| seam_tb | 97 | 2.997 | 64 | 7.076 | 4.078 |
| symmetry | 97 | 0.035 | 64 | 0.028 | -0.007 |
| top_nearest_distance | 97 | 10.793 | 64 | 11.290 | 0.496 |
| top_share | 97 | 0.250 | 64 | 0.318 | 0.068 |
| width | 97 | 1024.000 | 64 | 1024.000 | 0.000 |

## 标签对比（人工 good/bad）

- 未提供标签，仅比较报告指标。

## 警告

- 无
