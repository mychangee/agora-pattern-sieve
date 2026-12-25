# pattern-sieve

按多个维度筛选 SD1.5 生成图片的命令行工具。默认只读扫描，产出 JSON / TSV 报告和自包含的缩略图总览；需要时按报告做哈希校验后安全搬运，只搬不删。

首版 5 个维度：技术质量、构图与边框、配色、元数据、重复。二期 `semantic`（CLIP / 美学 / OCR）只在计划里预留，代码尚未实现。

## 安装

本机 `python3 -m venv` 缺 `ensurepip`，直接用：

```bash
pip install --break-system-packages -e '.[dev]'
```

网络慢时加 `--timeout 120 --retries 5` 或换镜像：

```bash
pip install --break-system-packages --no-build-isolation \
  -i https://mirrors.aliyun.com/pypi/simple/ -e '.[dev]'
```

安装后命令是 `sieve`（在 `~/.local/bin`）。如果当前 shell 找不到，可用 `python3 -m pattern_sieve` 或把 `~/.local/bin` 加进 `PATH`。

## 快速开始

```bash
# 只读扫描（输出到 ./sieve-out）
sieve scan /path/to/images

# 指定输出目录与配置
sieve scan /path/to/images -o /path/to/out --config sieve.toml

# 只看 reject 与 review
sieve scan /path/to/images -o /path/to/out --only-failed

# 查看合并后的有效配置与 config_hash（不写报告）
sieve scan /path/to/images --print-config

# 搬运预览（dry-run，不创建目录、不动文件）
sieve apply /path/to/out/report.json --dest /path/to/dest

# 真正搬运 reject 与 review 两个桶
sieve apply /path/to/out/report.json --dest /path/to/dest --yes

# 只搬 review（或只搬 reject）
sieve apply /path/to/out/report.json --dest /path/to/dest --verdict review --yes
```

## 输出

- `report.json`：完整记录，含 `schema_version`、`tool_version`、`root`、`config_hash`、`config`、`images`。每张图有 metadata、各维度 measures、flags（含中文理由与 evidence）。
- `report.tsv`：一行一张，路径、verdict、命中维度 / code、提示词 base / motif 与关键 measure。
- `review.html`：单文件自包含，缩略图 base64 内嵌，不访问网络。按 reject / review / keep 与 flag 数排序，可按 verdict 和维度筛选。超过 2000 张时默认只内嵌 reject 与 review 的缩略图。

## 判定

- 任一 `fail` → `reject`；否则任一 `warn` → `review`；否则 `keep`。
- 口径偏宽容：只有客观项 fail，包括解码失败、过小、近纯色、黑白提示词配彩色图；其余可疑项都是 warn。

| 维度 | 测什么 | 主要规则 |
| --- | --- | --- |
| `technical` 技术质量 | 坏图、分辨率、近纯色、模糊、曝光、噪点、对比度 | 解码失败 / 最小边 < 128px → fail；luma std < 7 且直方图峰占比 ≥ 0.45 → near_uniform fail；低对比 < 16、Laplacian p99 < 5、剪切 > 35%、噪声 MAD > 15 → warn |
| `layout` 构图与边框 | 边框、留白、疏密、接缝、渐变、位置分布 | 对照提示词：要边框但检测不到、要无边框却有框、要细边框但外环异常、无缝平铺断缝、sparse 但内容覆盖高、centered / four corner 偏弱、no gradients 但低频变化大 → 全部 warn |
| `palette` 配色 | 量化主色（6 色）、命名色 CIELAB 匹配、饱和度、色度 | 提示词 `X base` 与图中配色最近 Lab 距离 > 24 → warn；`black and white` 但 chroma > 0.10 → fail；`muted / pastel` 且饱和度高 → warn；提示词列出的颜色全部缺席 → warn |
| `metadata` 元数据 | prompt / seed / style / timestamp / sha256 字段、文件名一致性 | 缺 prompt 或字段、文件名与 `<style>_<seed>_<sha8>.png` 不一致 → warn |
| `duplicates` 重复 | 精确重复与近重复簇 | SHA-256 精确分组；8×8 dHash ≤ 10 只生成候选，再要求平均 RGB 差 ≤ 10 且 32×32 标准化亮度 MAE ≤ 0.15 才成簇 → warn；只报告不删 |

### 元数据说明

- PNG 文本块里的 `sha256` 是 `image-creator` 写入文本块**之前**的内存 PNG 字节哈希，不是文件字节哈希。它只用于核对文件名 `<style>_<seed>_<sha8>.png`、seed、style 的一致性；文件实际 SHA-256 由 `sieve` 自己计算并用于 `apply` 前校验。
- 提示词优先读同目录 `generations.log` 的完整提示词；没有日志时退回 PNG 内嵌提示词。
- 提示词里的非断行连字符（U+2010 到 U+2015）会先规范化为 ASCII `-`。

## 配置

默认值在各维度模块的 `DEFAULT_CONFIG` 里，`sieve.toml` 只写覆盖项。未知维度 / 未知键 / 类型错误直接退出 2。

```toml
[technical]
luma_std_fail = 7.0
hist_peak_fail = 0.45

[layout]
sparse_coverage_warn = 0.65

[duplicates]
dhash_max = 10
color_delta_max = 10.0
zmad_max = 0.15
```

任何维度设 `enabled = false` 即可关闭。有效配置的 SHA-256 记录在报告 `config_hash`。

## 安全边界

- `scan` 只读；输出目录不允许位于被扫描目录内部。
- `apply` 默认 dry-run；加 `--yes` 才动文件。搬运前重新计算文件 SHA-256，与报告不一致就跳过并报告。
- 只调用 `shutil.move`，只搬 `reject` 与 `review`，`keep` 留在原地，不覆盖已存在文件（重名加 `-1`、`-2` 后缀），不删除任何文件。
- 目标目录是 `<dest>/待筛选_<时间戳>/{reject,review}/`，同目录写 `mapping.tsv`（源、目标、verdict、dimensions、codes、reasons）。默认 `--verdict both` 两桶都搬；`--verdict reject` 或 `--verdict review` 只搬一个桶。

## 测试

```bash
python3 -m pytest
```

单元测试与 E2E 只用 Pillow 合成夹具，不依赖真实语料、网络或模型权重。真实 97 张 SD1.5 语料的校准记录见 `.omo/evidence/calibration.md`。

## 项目文档

- 实施计划与调研证据：`.omo/plans/pattern-sieve.md`、`.omo/evidence/`
- 二期模型清单与待补验证样本：`.omo/evidence/pending-inputs.md`
