# 提示词词表实测（97 张语料，2026-12-26）

- 提示词总数：97（全部非空）。
- 按逗号切分的不同片段数：168。
- 模板：51 张以 `flat print, no shadow` 开头；46 张以 `no shadow, no gradients` 开头。
- 含 `... base` 片段：97 个片段（每张 1 个底色词）。
- 含 `border` 的片段：64。含 layout / composition / repeat 类词：253。`no shadow` 97 次，`no gradients` 97 次。
- 13 张提示词含 U+2011 非断行连字符（`cream‑greige`、`off‑white`、`border‑free`、`double‑layer`、`oat‑beige`）。解析前必须把 U+2010 到 U+2015 统一替换为 ASCII `-`，否则词表匹配会漏。

## 全部片段与出现次数

| 次数 | 片段 |
| ---: | --- |
| 97 | `no shadow` |
| 97 | `no gradients` |
| 54 | `sparse composition` |
| 51 | `flat print` |
| 51 | `ample empty negative space` |
| 51 | `bold oversized motifs` |
| 46 | `clean composition` |
| 46 | `balanced` |
| 46 | `repeatable` |
| 27 | `repeating graphic pattern` |
| 27 | `sparse layout` |
| 24 | `few large motifs` |
| 18 | `neat solid border` |
| 18 | `minimalist flat design` |
| 17 | `warm off-white base` |
| 16 | `double thin border` |
| 16 | `border free seamless repeat` |
| 16 | `medium balanced composition` |
| 15 | `cream base` |
| 15 | `light taupe base` |
| 13 | `arabesque + tiny dots` |
| 11 | `muted peach cream light brown` |
| 11 | `ethnic flat graphic design` |
| 10 | `vintage boho flat illustration` |
| 10 | `dusty blue sage green off-white` |
| 9 | `flat textile print` |
| 9 | `burgundy taupe cream` |
| 8 | `dusty navy off-white soft gold` |
| 8 | `terracotta cream olive green` |
| 8 | `small wild flowers + thin curved lines` |
| 7 | `paisley + micro leaf` |
| 7 | `leaf vine + subtle swirl` |
| 6 | `warm terracotta base` |
| 6 | `tiny rose + fine petal fragment` |
| 5 | `retro graphic` |
| 5 | `flat silhouette` |
| 5 | `geometric shape + tiny dots` |
| 4 | `geometric poster style` |
| 4 | `bold graphic design` |
| 4 | `bordered square composition` |
| 4 | `olive green` |
| 4 | `large scale botanical` |
| 4 | `sand camel base` |
| 4 | `mint green` |
| 4 | `warm charcoal base` |
| 3 | `warm beige base` |
| 3 | `cream‑greige base` |
| 3 | `sparse scattered motifs` |
| 3 | `clean vector` |
| 3 | `plaid tartan` |
| 3 | `minimal graphic` |
| 3 | `warm camel` |
| 3 | `off‑white base` |
| 3 | `empty solid‑color negative space at center` |
| 3 | `wide outer border` |
| 3 | `four corner layout` |
| 3 | `flat vector illustration` |
| 3 | `pale oat base` |
| 3 | `symmetrical layout` |
| 3 | `balanced negative space` |
| 3 | `vintage graphic print` |
| 3 | `greige cream base` |
| 3 | `scattered large motifs` |
| 3 | `monstera leaf` |
| 2 | `floral bouquet` |
| 2 | `emerald green` |
| 2 | `deep moss green base` |
| 2 | `earthy red clay` |
| 2 | `terracotta beige base` |
| 2 | `double‑layer border` |
| 2 | `checkerboard` |
| 2 | `large central motif` |
| 2 | `centered composition` |
| 2 | `dusty mauve base` |
| 2 | `diamond lattice` |
| 2 | `black and white` |
| 2 | `deep olive base` |
| 2 | `warm sepia` |
| 2 | `cool neutral` |
| 2 | `taupe base` |
| 2 | `bold folk art` |
| 2 | `chevron zigzag` |
| 2 | `ocean blue` |
| 2 | `light grey base` |
| 2 | `bold postage stamp motif` |
| 2 | `cutout style` |
| 2 | `peach` |
| 2 | `pale apricot base` |
| 2 | `geometric thin frame border` |
| 2 | `round medallion layout` |
| 2 | `turquoise` |
| 2 | `dusty pink` |
| 2 | `large spaced motifs` |
| 2 | `bold block print` |
| 2 | `dusty blue base` |
| 2 | `clouds` |
| 2 | `rainbow` |
| 2 | `warm rust` |
| 2 | `three tone color block` |
| 2 | `moon and stars` |
| 2 | `large scale coin motif` |
| 2 | `vintage stamp style` |
| 2 | `silhouette style` |
| 1 | `sunflower` |
| 1 | `lavender` |
| 1 | `warm sand base` |
| 1 | `single central medallion` |
| 1 | `central medallion layout` |
| 1 | `large wave pattern` |
| 1 | `large palm silhouette` |
| 1 | `terracotta` |
| 1 | `lilac` |
| 1 | `big scale retro geometric` |
| 1 | `rose gold` |
| 1 | `two tone color block` |
| 1 | `olive green base` |
| 1 | `tropical palm leaf` |
| 1 | `oat‑beige cream base` |
| 1 | `pastel illustration` |
| 1 | `bold cloud motif` |
| 1 | `warm neutral` |
| 1 | `thin ornamental trim` |
| 1 | `cute cartoon` |
| 1 | `vintage sepia` |
| 1 | `narrow inner border` |
| 1 | `bold flat graphic` |
| 1 | `marble` |
| 1 | `vintage houndstooth` |
| 1 | `polka dot` |
| 1 | `oversized repeat` |
| 1 | `bold chevron` |
| 1 | `sage green` |
| 1 | `large scale gingham` |
| 1 | `border‑free seamless repeat` |
| 1 | `bold 70s geometric` |
| 1 | `charcoal grey` |
| 1 | `minimal botanical` |
| 1 | `limited palette` |
| 1 | `strong outline style` |
| 1 | `oversized geometric blocks` |
| 1 | `diagonal layout` |
| 1 | `triple border layout` |
| 1 | `zebra stripes` |
| 1 | `deep teal` |
| 1 | `kawaii` |
| 1 | `square frame layout` |
| 1 | `nautical anchor` |
| 1 | `oversized floral silhouettes` |
| 1 | `galaxy celestial` |
| 1 | `rich jewel tones` |
| 1 | `eucalyptus branch` |
| 1 | `retro color block` |
| 1 | `bold cactus motif` |
| 1 | `blush pink` |
| 1 | `bold terrazzo dots` |
| 1 | `blue green teal` |
| 1 | `baby pink` |
| 1 | `warm grey base` |
| 1 | `scallop shell` |
| 1 | `open layout` |
| 1 | `large crescent motif` |
| 1 | `sky blue` |
| 1 | `soft khaki base` |
| 1 | `big lotus motif` |
| 1 | `navy blue` |
| 1 | `bold vintage label pattern` |
| 1 | `folk art` |
| 1 | `large minimalist motif` |
