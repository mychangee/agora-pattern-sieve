# 图案密集不可用的原因分析（基于 97 张语料，2026-12-26）

数据来源：`annotation/reports/report-real-97.json` 的 measures、`PromptFields` 与 flags；`image-creator` 源码与 wordlists 注释。

## 观测统计

- 97 张中 `density_mismatch`（内容覆盖率 > 0.65）56 张。
- 按尺寸：1024 档 39/57，768 档 10/20，512 档 7/20。
- 按提示词短语统计（有该短语的图片中命中 density_mismatch 的数量）：
  - `repeating graphic pattern`：24/27（89%）
  - `sparse layout`：24/27
  - `sparse composition`：32/54（59%）
  - `ample empty negative space`：39/51（76%）
  - `bold oversized motifs`：39/51
  - `clean composition`：17/46（37%）
  - `medium balanced composition`：0/16（0%）
- 按母题（出现次数 ≥ 2）：
  - `arabesque + tiny dots`：6/13
  - `small wild flowers + thin curved lines`：3/8
  - `paisley + micro leaf`：3/7
  - `plaid tartan`、`monstera leaf`、`chevron zigzag`、`bold postage stamp motif`、`floral bouquet`、`large scale coin motif`、`moon and stars` 均 2/2 或 3/3
  - 反例：`clouds` 0/2、`rainbow` 0/2

## 提示词与生成器侧事实

- `image_creator/cli.py:194` 的 `--sd-negative` 默认是空字符串。
- `sd-offline-staging/sd_server.py:35` 的 `DEFAULT_NEGATIVE` 只有 `nude, nsfw, gore, violence, blood, ugly, blurry, low quality`，不含 dense / crowded / tiny elements。
- wordlists 注释里推荐过密集负向词：`intricate details, micro details, fragmented shapes, splintered fragments, tiny pieces, tiny lines, dense clutter, overdetailed, ...`，但不是自动生效项。
- `generations.log` 不记录 negative prompt 与 CFG / steps，无法从现有结果反推当时是否传了负向提示词与参数。
- `my-spec-7.txt` 头部注释：硬性参数 CFG=7、steps=30、512x512，禁止直出 768/960，关闭 tiling、hires-fix；并写明“必须启用脚本前置 prompt 过滤规则，否则格纹/犬牙/波点仍会出现密纹坏图”。
- `my-spec-8.txt` 的母题列表天然偏密：`paisley + micro leaf`、`tiny rose + fine petal fragment`、`arabesque + tiny dots`、`geometric shape + tiny dots`、`small wild flowers + thin curved lines`。
- 模板里同时写了 `sparse layout / ample empty negative space / bold oversized motifs` 和 `repeating graphic pattern / repeatable / seamless repeat`，存在直接冲突。

## 归因判断

1. 提示词内部冲突和强触发词是最直接的可控因素。`repeating / repeatable / seamless / textile print / pattern` 与具体母题（plaid、monstera、tiny dots）里的密度语义比 `sparse` 更强，SD1.5 对抽象留白约束和否定约束跟随弱。
2. 负向提示词很可能没有生效或不够强。`--sd-negative` 默认空，服务器默认负向只做安全 / 画质；wordlists 里推荐的密集负向词需要显式传参。
3. 部分母题本身微小重复（tiny / micro / dots / plaid / checkerboard），与 sparse 目标冲突。
4. SD1.5 基模偏好 all-over 印花 / wallpaper 先验，`pattern / print / repeat` 词向量强关联满版重复；CFG、steps、分辨率也会影响，但当前日志无法核实。
5. 需用受控小批量 A/B 验证：固定母题与颜色，比较删除 `repeating graphic pattern / repeatable`、把微小心 motifs 换大色块、传密集负向词、改参数等方案，用 `density_mismatch` 命中率与人工 good / bad 判断效果。

## T11 直接可用的候选方向

- 从 sparse 模板移除 `repeating graphic pattern`、`repeatable`、`seamless repeat`、`flat textile print` 类触发词。
- 把 `no shadow / no gradients` 等否定约束移入负向提示词，正向只保留具体可见元素与版式。
- 按母题密度给词表打标签；sparse 模板只取大母题（clouds、rainbow、monstera、大色块等）或把微小母题换成单个大元素描述。
- 负向提示词模板固定加入 `dense clutter, crowded, many small motifs, tiny elements, micro details, wallpaper, all-over pattern, busy pattern`，并记录 negative prompt 以便复现。
