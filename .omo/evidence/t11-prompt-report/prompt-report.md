# 提示词分析报告

> 探索性分析：样本量不足（support_ok=false）或来源混杂（source_confounded=true）的条目不能直接当作结论；主指标是人工 good/bad，不是 flag。

## 概要

- 生成时间：2026-12-26T15:49:52Z
- 标签：共 161（good 65, bad 85, review 11, 未标注 0）
- joined：161；unlabeled report：0；labels without report：0；sha_mismatch：0；ambiguous：0；no_prompt：0
- 二分类基线：good 65 / bad 85，good_rate 43.3%，95% Wilson [0.357, 0.513]
- min_support：5；splits：全部

## 字段分组（support_ok）

| key | n | good | bad | good_rate | Wilson 95% | sources 标记 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| raw_extra:large simple shapes | 64 | 64 | 0 | 100.0% | [0.943, 1.000] | source_confounded |
| raw_extra:children book illustration | 20 | 20 | 0 | 100.0% | [0.839, 1.000] | source_confounded |
| raw_extra:large blank negative-space in center | 12 | 12 | 0 | 100.0% | [0.757, 1.000] | source_confounded |
| raw_extra:geometric thin frame borderplaced diagonally at four corners | 10 | 10 | 0 | 100.0% | [0.722, 1.000] | source_confounded |
| raw_extra:vintage retro print | 10 | 10 | 0 | 100.0% | [0.722, 1.000] | source_confounded |
| raw_extra:ranunculus | 9 | 9 | 0 | 100.0% | [0.701, 1.000] | source_confounded |
| raw_extra:thin vintage scroll border | 9 | 9 | 0 | 100.0% | [0.701, 1.000] | source_confounded |
| base:navy midnight-blue | 7 | 7 | 0 | 100.0% | [0.646, 1.000] | source_confounded |
| raw_extra:symmetrical four-corner motif border | 7 | 7 | 0 | 100.0% | [0.646, 1.000] | source_confounded |
| colors:peach | 11 | 10 | 1 | 90.9% | [0.623, 0.984] | source_inconsistent |
| layout:sparse layout | 90 | 64 | 26 | 71.1% | [0.610, 0.795] | source_inconsistent |
| raw_extra:hibiscus | 6 | 6 | 0 | 100.0% | [0.610, 1.000] | source_confounded |
| raw_extra:lisianthus | 6 | 6 | 0 | 100.0% | [0.610, 1.000] | source_confounded |
| raw_extra:peony | 6 | 6 | 0 | 100.0% | [0.610, 1.000] | source_confounded |
| colors:coral | 5 | 5 | 0 | 100.0% | [0.566, 1.000] | source_confounded |
| raw_extra:gradient ombre | 5 | 5 | 0 | 100.0% | [0.566, 1.000] | source_confounded |
| raw_extra:sunset orange | 5 | 5 | 0 | 100.0% | [0.566, 1.000] | source_confounded |
| style:flat vector illustration | 15 | 12 | 3 | 80.0% | [0.548, 0.930] | source_inconsistent |
| style:pastel illustration | 8 | 7 | 1 | 87.5% | [0.529, 0.978] | source_inconsistent |
| layout:ample empty negative space | 110 | 65 | 45 | 59.1% | [0.497, 0.678] | source_inconsistent |
| layout:bold oversized motifs | 110 | 65 | 45 | 59.1% | [0.497, 0.678] | source_inconsistent |
| style:flat print | 110 | 65 | 45 | 59.1% | [0.497, 0.678] | source_inconsistent |
| layout:border-free seamless repeat | 7 | 6 | 1 | 85.7% | [0.487, 0.974] | source_inconsistent |
| style:folk art | 7 | 6 | 1 | 85.7% | [0.487, 0.974] | source_inconsistent |
| layout:empty solid-color negative space at center | 9 | 7 | 2 | 77.8% | [0.453, 0.937] | source_inconsistent |
| base:pale oat | 5 | 4 | 1 | 80.0% | [0.376, 0.964] | source_inconsistent |
| motif:scallop shell | 5 | 4 | 1 | 80.0% | [0.376, 0.964] | source_inconsistent |
| base:dusty mauve | 7 | 5 | 2 | 71.4% | [0.359, 0.918] | source_inconsistent |
| base:pale apricot | 7 | 5 | 2 | 71.4% | [0.359, 0.918] | source_inconsistent |
| style:no shadow | 150 | 65 | 85 | 43.3% | [0.357, 0.513] | source_inconsistent |
| base:cream-greige | 8 | 5 | 3 | 62.5% | [0.306, 0.863] | source_inconsistent |
| base:warm charcoal | 6 | 4 | 2 | 66.7% | [0.300, 0.903] | source_inconsistent |
| base:greige cream | 7 | 4 | 3 | 57.1% | [0.250, 0.842] | source_inconsistent |
| base:deep moss green | 5 | 3 | 2 | 60.0% | [0.231, 0.882] | source_inconsistent |
| base:taupe | 5 | 3 | 2 | 60.0% | [0.231, 0.882] | source_inconsistent |
| motif:rainbow | 5 | 3 | 2 | 60.0% | [0.231, 0.882] | source_inconsistent |
| style:bold graphic design | 8 | 4 | 4 | 50.0% | [0.215, 0.785] | source_inconsistent |
| layout:double thin border | 19 | 7 | 12 | 36.8% | [0.191, 0.590] | source_inconsistent |
| base:warm beige | 6 | 3 | 3 | 50.0% | [0.188, 0.812] | source_inconsistent |
| style:minimalist flat design | 20 | 6 | 14 | 30.0% | [0.145, 0.519] | source_inconsistent |
| layout:neat solid border | 23 | 6 | 17 | 26.1% | [0.125, 0.465] | source_inconsistent |
| base:off-white | 5 | 2 | 3 | 40.0% | [0.118, 0.769] | source_inconsistent |
| base:cream | 15 | 2 | 13 | 13.3% | [0.037, 0.379] | source_inconsistent |
| colors:mint green | 5 | 1 | 4 | 20.0% | [0.036, 0.624] | source_inconsistent |
| layout:few large motifs | 20 | 1 | 19 | 5.0% | [0.009, 0.236] | source_confounded |
| layout:sparse composition | 44 | 1 | 43 | 2.3% | [0.004, 0.118] | source_confounded |
| style:no gradients | 86 | 1 | 85 | 1.2% | [0.002, 0.063] | source_confounded |
| layout:balanced | 40 | 0 | 40 | 0.0% | [0.000, 0.088] | source_confounded |
| layout:clean composition | 40 | 0 | 40 | 0.0% | [0.000, 0.088] | source_confounded |
| layout:repeatable | 40 | 0 | 40 | 0.0% | [0.000, 0.088] | source_confounded |
| layout:repeating graphic pattern | 26 | 0 | 26 | 0.0% | [0.000, 0.129] | source_confounded |
| layout:medium balanced composition | 16 | 0 | 16 | 0.0% | [0.000, 0.194] | source_confounded |
| layout:border free seamless repeat | 15 | 0 | 15 | 0.0% | [0.000, 0.204] | source_confounded |
| base:light taupe | 14 | 0 | 14 | 0.0% | [0.000, 0.215] | source_confounded |
| base:warm off-white | 14 | 0 | 14 | 0.0% | [0.000, 0.215] | source_confounded |
| motif:arabesque + tiny dots | 13 | 0 | 13 | 0.0% | [0.000, 0.228] | source_confounded |
| colors:muted peach cream light brown | 10 | 0 | 10 | 0.0% | [0.000, 0.278] | source_confounded |
| colors:dusty blue sage green off-white | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| style:ethnic flat graphic design | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| style:flat textile print | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| style:vintage boho flat illustration | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| colors:burgundy taupe cream | 8 | 0 | 8 | 0.0% | [0.000, 0.324] | source_confounded |
| colors:dusty navy off-white soft gold | 7 | 0 | 7 | 0.0% | [0.000, 0.354] | source_confounded |
| motif:leaf vine + subtle swirl | 7 | 0 | 7 | 0.0% | [0.000, 0.354] | source_confounded |
| motif:small wild flowers + thin curved lines | 7 | 0 | 7 | 0.0% | [0.000, 0.354] | source_confounded |
| raw_extra:terracotta cream olive green | 6 | 0 | 6 | 0.0% | [0.000, 0.390] | source_confounded |
| base:warm terracotta | 5 | 0 | 5 | 0.0% | [0.000, 0.434] | source_confounded |
| motif:paisley + micro leaf | 5 | 0 | 5 | 0.0% | [0.000, 0.434] | source_confounded |
| style:geometric shape + tiny dots | 5 | 0 | 5 | 0.0% | [0.000, 0.434] | source_confounded |

### 字段低样本（support_ok=false）

| key | n | good | bad | good_rate |
| --- | ---: | ---: | ---: | ---: |
| base:ivory | 4 | 4 | 0 | 100.0% |
| base:muted burnt-sienna | 4 | 4 | 0 | 100.0% |
| raw_extra:pastel | 4 | 4 | 0 | 100.0% |
| base:warm taupe | 3 | 3 | 0 | 100.0% |
| raw_extra:forest green | 3 | 3 | 0 | 100.0% |
| base:butter cream | 2 | 2 | 0 | 100.0% |
| colors:cream ivory | 2 | 2 | 0 | 100.0% |
| colors:navy blue | 2 | 2 | 0 | 100.0% |
| colors:vintage retro | 2 | 2 | 0 | 100.0% |
| colors:vintage warm | 2 | 2 | 0 | 100.0% |
| raw_extra:brush stroke | 2 | 2 | 0 | 100.0% |
| raw_extra:calendula | 2 | 2 | 0 | 100.0% |
| raw_extra:cherry blossom | 2 | 2 | 0 | 100.0% |
| raw_extra:earth tone neutral | 2 | 2 | 0 | 100.0% |
| raw_extra:gerbera | 2 | 2 | 0 | 100.0% |
| raw_extra:vintage tea rose | 2 | 2 | 0 | 100.0% |
| colors:baby pink | 4 | 3 | 1 | 75.0% |
| colors:rose gold | 4 | 3 | 1 | 75.0% |
| colors:sky blue | 4 | 3 | 1 | 75.0% |
| colors:blush pink | 3 | 2 | 1 | 66.7% |
| colors:dusty pink | 3 | 2 | 1 | 66.7% |
| motif:galaxy celestial | 3 | 2 | 1 | 66.7% |
| motif:marble | 3 | 2 | 1 | 66.7% |
| base:milk-tea beige | 1 | 1 | 0 | 100.0% |
| colors:beige | 1 | 1 | 0 | 100.0% |
| colors:burgundy | 1 | 1 | 0 | 100.0% |
| colors:mustard yellow | 1 | 1 | 0 | 100.0% |
| colors:rose | 1 | 1 | 0 | 100.0% |
| motif:big lotus motif | 1 | 1 | 0 | 100.0% |
| raw_extra:berber tribal vintage geometric | 1 | 1 | 0 | 100.0% |
| raw_extra:dahlia | 1 | 1 | 0 | 100.0% |
| raw_extra:honeycomb hexagon | 1 | 1 | 0 | 100.0% |
| raw_extra:ocean waves | 1 | 1 | 0 | 100.0% |
| raw_extra:quatrefoil geometric motif | 1 | 1 | 0 | 100.0% |
| raw_extra:sunburst geometric motif | 1 | 1 | 0 | 100.0% |
| raw_extra:tie dye | 1 | 1 | 0 | 100.0% |
| raw_extra:vibrant colorful | 1 | 1 | 0 | 100.0% |
| raw_extra:zinnia | 1 | 1 | 0 | 100.0% |
| base:terracotta beige | 4 | 2 | 2 | 50.0% |
| raw_extra:ocean blue | 4 | 2 | 2 | 50.0% |
| base:oat-beige cream | 2 | 1 | 1 | 50.0% |
| base:olive green | 2 | 1 | 1 | 50.0% |
| colors:charcoal grey | 2 | 1 | 1 | 50.0% |
| layout:thin ornamental trim | 2 | 1 | 1 | 50.0% |
| motif:eucalyptus branch | 2 | 1 | 1 | 50.0% |
| motif:lavender | 2 | 1 | 1 | 50.0% |
| raw_extra:terracotta | 2 | 1 | 1 | 50.0% |
| style:kawaii | 2 | 1 | 1 | 50.0% |
| colors:black and white | 3 | 1 | 2 | 33.3% |
| colors:emerald green | 3 | 1 | 2 | 33.3% |
| motif:floral bouquet | 3 | 1 | 2 | 33.3% |
| motif:monstera leaf | 3 | 1 | 2 | 33.3% |
| layout:bordered square composition | 4 | 1 | 3 | 25.0% |
| base:sand camel | 4 | 0 | 4 | 0.0% |
| colors:olive green | 4 | 0 | 4 | 0.0% |
| style:flat silhouette | 4 | 0 | 4 | 0.0% |
| style:geometric poster style | 4 | 0 | 4 | 0.0% |
| style:retro graphic | 4 | 0 | 4 | 0.0% |
| colors:warm camel | 3 | 0 | 3 | 0.0% |
| layout:balanced negative space | 3 | 0 | 3 | 0.0% |
| layout:scattered large motifs | 3 | 0 | 3 | 0.0% |
| layout:sparse scattered motifs | 3 | 0 | 3 | 0.0% |
| layout:symmetrical layout | 3 | 0 | 3 | 0.0% |
| layout:wide outer border | 3 | 0 | 3 | 0.0% |
| motif:plaid tartan | 3 | 0 | 3 | 0.0% |
| motif:tiny rose + fine petal fragment | 3 | 0 | 3 | 0.0% |
| style:clean vector | 3 | 0 | 3 | 0.0% |
| style:large scale botanical | 3 | 0 | 3 | 0.0% |
| style:minimal graphic | 3 | 0 | 3 | 0.0% |
| base:deep olive | 2 | 0 | 2 | 0.0% |
| base:light grey | 2 | 0 | 2 | 0.0% |
| colors:earthy red clay | 2 | 0 | 2 | 0.0% |
| colors:turquoise | 2 | 0 | 2 | 0.0% |
| colors:warm rust | 2 | 0 | 2 | 0.0% |
| colors:warm sepia | 2 | 0 | 2 | 0.0% |
| layout:centered composition | 2 | 0 | 2 | 0.0% |
| layout:double-layer border | 2 | 0 | 2 | 0.0% |
| layout:four corner layout | 2 | 0 | 2 | 0.0% |
| layout:geometric thin frame border | 2 | 0 | 2 | 0.0% |
| layout:large central motif | 2 | 0 | 2 | 0.0% |
| motif:bold postage stamp motif | 2 | 0 | 2 | 0.0% |
| motif:checkerboard | 2 | 0 | 2 | 0.0% |
| motif:chevron zigzag | 2 | 0 | 2 | 0.0% |
| motif:clouds | 2 | 0 | 2 | 0.0% |
| motif:moon and stars | 2 | 0 | 2 | 0.0% |
| style:bold folk art | 2 | 0 | 2 | 0.0% |
| style:cutout style | 2 | 0 | 2 | 0.0% |
| style:silhouette style | 2 | 0 | 2 | 0.0% |
| style:vintage graphic print | 2 | 0 | 2 | 0.0% |
| style:vintage stamp style | 2 | 0 | 2 | 0.0% |
| base:dusty blue | 1 | 0 | 1 | 0.0% |
| base:soft khaki | 1 | 0 | 1 | 0.0% |
| base:warm grey | 1 | 0 | 1 | 0.0% |
| base:warm sand | 1 | 0 | 1 | 0.0% |
| colors:blue green teal | 1 | 0 | 1 | 0.0% |
| colors:cool neutral | 1 | 0 | 1 | 0.0% |
| colors:deep teal | 1 | 0 | 1 | 0.0% |
| colors:lilac | 1 | 0 | 1 | 0.0% |
| colors:sage green | 1 | 0 | 1 | 0.0% |
| colors:vintage sepia | 1 | 0 | 1 | 0.0% |
| colors:warm neutral | 1 | 0 | 1 | 0.0% |
| layout:central medallion layout | 1 | 0 | 1 | 0.0% |
| layout:large spaced motifs | 1 | 0 | 1 | 0.0% |
| layout:narrow inner border | 1 | 0 | 1 | 0.0% |
| layout:open layout | 1 | 0 | 1 | 0.0% |
| layout:oversized repeat | 1 | 0 | 1 | 0.0% |
| layout:round medallion layout | 1 | 0 | 1 | 0.0% |
| layout:single central medallion | 1 | 0 | 1 | 0.0% |
| layout:square frame layout | 1 | 0 | 1 | 0.0% |
| layout:triple border layout | 1 | 0 | 1 | 0.0% |
| motif:big scale retro geometric | 1 | 0 | 1 | 0.0% |
| motif:bold 70s geometric | 1 | 0 | 1 | 0.0% |
| motif:bold cactus motif | 1 | 0 | 1 | 0.0% |
| motif:bold chevron | 1 | 0 | 1 | 0.0% |
| motif:bold cloud motif | 1 | 0 | 1 | 0.0% |
| motif:bold terrazzo dots | 1 | 0 | 1 | 0.0% |
| motif:diamond lattice | 1 | 0 | 1 | 0.0% |
| motif:large crescent motif | 1 | 0 | 1 | 0.0% |
| motif:large minimalist motif | 1 | 0 | 1 | 0.0% |
| motif:large palm silhouette | 1 | 0 | 1 | 0.0% |
| motif:large scale coin motif | 1 | 0 | 1 | 0.0% |
| motif:large scale gingham | 1 | 0 | 1 | 0.0% |
| motif:large wave pattern | 1 | 0 | 1 | 0.0% |
| motif:oversized floral silhouettes | 1 | 0 | 1 | 0.0% |
| motif:polka dot | 1 | 0 | 1 | 0.0% |
| motif:sunflower | 1 | 0 | 1 | 0.0% |
| motif:tropical palm leaf | 1 | 0 | 1 | 0.0% |
| motif:vintage houndstooth | 1 | 0 | 1 | 0.0% |
| motif:zebra stripes | 1 | 0 | 1 | 0.0% |
| style:bold block print | 1 | 0 | 1 | 0.0% |
| style:bold flat graphic | 1 | 0 | 1 | 0.0% |
| style:bold vintage label pattern | 1 | 0 | 1 | 0.0% |
| style:cute cartoon | 1 | 0 | 1 | 0.0% |
| style:limited palette | 1 | 0 | 1 | 0.0% |
| style:minimal botanical | 1 | 0 | 1 | 0.0% |
| style:retro color block | 1 | 0 | 1 | 0.0% |
| style:strong outline style | 1 | 0 | 1 | 0.0% |
| style:three tone color block | 1 | 0 | 1 | 0.0% |
| style:two tone color block | 1 | 0 | 1 | 0.0% |
| layout:diagonal layout | 0 | 0 | 0 | n/a |
| layout:oversized geometric blocks | 0 | 0 | 0 | n/a |
| motif:nautical anchor | 0 | 0 | 0 | n/a |
| style:rich jewel tones | 0 | 0 | 0 | n/a |

## 短语分组（support_ok）

| key | n | good | bad | good_rate | Wilson 95% | sources 标记 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| large simple shapes | 64 | 64 | 0 | 100.0% | [0.943, 1.000] | source_confounded |
| children book illustration | 20 | 20 | 0 | 100.0% | [0.839, 1.000] | source_confounded |
| large blank negative-space in center | 12 | 12 | 0 | 100.0% | [0.757, 1.000] | source_confounded |
| geometric thin frame borderplaced diagonally at four corners | 10 | 10 | 0 | 100.0% | [0.722, 1.000] | source_confounded |
| vintage retro print | 10 | 10 | 0 | 100.0% | [0.722, 1.000] | source_confounded |
| ranunculus | 9 | 9 | 0 | 100.0% | [0.701, 1.000] | source_confounded |
| thin vintage scroll border | 9 | 9 | 0 | 100.0% | [0.701, 1.000] | source_confounded |
| navy midnight-blue base | 7 | 7 | 0 | 100.0% | [0.646, 1.000] | source_confounded |
| symmetrical four-corner motif border | 7 | 7 | 0 | 100.0% | [0.646, 1.000] | source_confounded |
| peach | 11 | 10 | 1 | 90.9% | [0.623, 0.984] | source_inconsistent |
| sparse layout | 90 | 64 | 26 | 71.1% | [0.610, 0.795] | source_inconsistent |
| hibiscus | 6 | 6 | 0 | 100.0% | [0.610, 1.000] | source_confounded |
| lisianthus | 6 | 6 | 0 | 100.0% | [0.610, 1.000] | source_confounded |
| peony | 6 | 6 | 0 | 100.0% | [0.610, 1.000] | source_confounded |
| coral | 5 | 5 | 0 | 100.0% | [0.566, 1.000] | source_confounded |
| gradient ombre | 5 | 5 | 0 | 100.0% | [0.566, 1.000] | source_confounded |
| sunset orange | 5 | 5 | 0 | 100.0% | [0.566, 1.000] | source_confounded |
| flat vector illustration | 15 | 12 | 3 | 80.0% | [0.548, 0.930] | source_inconsistent |
| pastel illustration | 8 | 7 | 1 | 87.5% | [0.529, 0.978] | source_inconsistent |
| ample empty negative space | 110 | 65 | 45 | 59.1% | [0.497, 0.678] | source_inconsistent |
| bold oversized motifs | 110 | 65 | 45 | 59.1% | [0.497, 0.678] | source_inconsistent |
| flat print | 110 | 65 | 45 | 59.1% | [0.497, 0.678] | source_inconsistent |
| border-free seamless repeat | 7 | 6 | 1 | 85.7% | [0.487, 0.974] | source_inconsistent |
| folk art | 7 | 6 | 1 | 85.7% | [0.487, 0.974] | source_inconsistent |
| empty solid-color negative space at center | 9 | 7 | 2 | 77.8% | [0.453, 0.937] | source_inconsistent |
| pale oat base | 5 | 4 | 1 | 80.0% | [0.376, 0.964] | source_inconsistent |
| scallop shell | 5 | 4 | 1 | 80.0% | [0.376, 0.964] | source_inconsistent |
| dusty mauve base | 7 | 5 | 2 | 71.4% | [0.359, 0.918] | source_inconsistent |
| pale apricot base | 7 | 5 | 2 | 71.4% | [0.359, 0.918] | source_inconsistent |
| no shadow | 150 | 65 | 85 | 43.3% | [0.357, 0.513] | source_inconsistent |
| cream-greige base | 8 | 5 | 3 | 62.5% | [0.306, 0.863] | source_inconsistent |
| warm charcoal base | 6 | 4 | 2 | 66.7% | [0.300, 0.903] | source_inconsistent |
| greige cream base | 7 | 4 | 3 | 57.1% | [0.250, 0.842] | source_inconsistent |
| deep moss green base | 5 | 3 | 2 | 60.0% | [0.231, 0.882] | source_inconsistent |
| rainbow | 5 | 3 | 2 | 60.0% | [0.231, 0.882] | source_inconsistent |
| taupe base | 5 | 3 | 2 | 60.0% | [0.231, 0.882] | source_inconsistent |
| bold graphic design | 8 | 4 | 4 | 50.0% | [0.215, 0.785] | source_inconsistent |
| double thin border | 19 | 7 | 12 | 36.8% | [0.191, 0.590] | source_inconsistent |
| warm beige base | 6 | 3 | 3 | 50.0% | [0.188, 0.812] | source_inconsistent |
| minimalist flat design | 20 | 6 | 14 | 30.0% | [0.145, 0.519] | source_inconsistent |
| neat solid border | 23 | 6 | 17 | 26.1% | [0.125, 0.465] | source_inconsistent |
| off-white base | 5 | 2 | 3 | 40.0% | [0.118, 0.769] | source_inconsistent |
| cream base | 15 | 2 | 13 | 13.3% | [0.037, 0.379] | source_inconsistent |
| mint green | 5 | 1 | 4 | 20.0% | [0.036, 0.624] | source_inconsistent |
| few large motifs | 20 | 1 | 19 | 5.0% | [0.009, 0.236] | source_confounded |
| sparse composition | 44 | 1 | 43 | 2.3% | [0.004, 0.118] | source_confounded |
| no gradients | 86 | 1 | 85 | 1.2% | [0.002, 0.063] | source_confounded |
| balanced | 40 | 0 | 40 | 0.0% | [0.000, 0.088] | source_confounded |
| clean composition | 40 | 0 | 40 | 0.0% | [0.000, 0.088] | source_confounded |
| repeatable | 40 | 0 | 40 | 0.0% | [0.000, 0.088] | source_confounded |
| repeating graphic pattern | 26 | 0 | 26 | 0.0% | [0.000, 0.129] | source_confounded |
| medium balanced composition | 16 | 0 | 16 | 0.0% | [0.000, 0.194] | source_confounded |
| border free seamless repeat | 15 | 0 | 15 | 0.0% | [0.000, 0.204] | source_confounded |
| light taupe base | 14 | 0 | 14 | 0.0% | [0.000, 0.215] | source_confounded |
| warm off-white base | 14 | 0 | 14 | 0.0% | [0.000, 0.215] | source_confounded |
| arabesque + tiny dots | 13 | 0 | 13 | 0.0% | [0.000, 0.228] | source_confounded |
| muted peach cream light brown | 10 | 0 | 10 | 0.0% | [0.000, 0.278] | source_confounded |
| dusty blue sage green off-white | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| ethnic flat graphic design | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| flat textile print | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| vintage boho flat illustration | 9 | 0 | 9 | 0.0% | [0.000, 0.299] | source_confounded |
| burgundy taupe cream | 8 | 0 | 8 | 0.0% | [0.000, 0.324] | source_confounded |
| dusty navy off-white soft gold | 7 | 0 | 7 | 0.0% | [0.000, 0.354] | source_confounded |
| leaf vine + subtle swirl | 7 | 0 | 7 | 0.0% | [0.000, 0.354] | source_confounded |
| small wild flowers + thin curved lines | 7 | 0 | 7 | 0.0% | [0.000, 0.354] | source_confounded |
| terracotta cream olive green | 6 | 0 | 6 | 0.0% | [0.000, 0.390] | source_confounded |
| geometric shape + tiny dots | 5 | 0 | 5 | 0.0% | [0.000, 0.434] | source_confounded |
| paisley + micro leaf | 5 | 0 | 5 | 0.0% | [0.000, 0.434] | source_confounded |
| warm terracotta base | 5 | 0 | 5 | 0.0% | [0.000, 0.434] | source_confounded |

### 短语低样本（support_ok=false）

| key | n | good | bad | good_rate |
| --- | ---: | ---: | ---: | ---: |
| ivory base | 4 | 4 | 0 | 100.0% |
| muted burnt-sienna base | 4 | 4 | 0 | 100.0% |
| pastel | 4 | 4 | 0 | 100.0% |
| forest green | 3 | 3 | 0 | 100.0% |
| warm taupe base | 3 | 3 | 0 | 100.0% |
| brush stroke | 2 | 2 | 0 | 100.0% |
| butter cream base | 2 | 2 | 0 | 100.0% |
| calendula | 2 | 2 | 0 | 100.0% |
| cherry blossom | 2 | 2 | 0 | 100.0% |
| cream ivory | 2 | 2 | 0 | 100.0% |
| earth tone neutral | 2 | 2 | 0 | 100.0% |
| gerbera | 2 | 2 | 0 | 100.0% |
| navy blue | 2 | 2 | 0 | 100.0% |
| vintage retro | 2 | 2 | 0 | 100.0% |
| vintage tea rose | 2 | 2 | 0 | 100.0% |
| vintage warm | 2 | 2 | 0 | 100.0% |
| baby pink | 4 | 3 | 1 | 75.0% |
| rose gold | 4 | 3 | 1 | 75.0% |
| sky blue | 4 | 3 | 1 | 75.0% |
| blush pink | 3 | 2 | 1 | 66.7% |
| dusty pink | 3 | 2 | 1 | 66.7% |
| galaxy celestial | 3 | 2 | 1 | 66.7% |
| marble | 3 | 2 | 1 | 66.7% |
| beige | 1 | 1 | 0 | 100.0% |
| berber tribal vintage geometric | 1 | 1 | 0 | 100.0% |
| big lotus motif | 1 | 1 | 0 | 100.0% |
| burgundy | 1 | 1 | 0 | 100.0% |
| dahlia | 1 | 1 | 0 | 100.0% |
| honeycomb hexagon | 1 | 1 | 0 | 100.0% |
| milk-tea beige base | 1 | 1 | 0 | 100.0% |
| mustard yellow | 1 | 1 | 0 | 100.0% |
| ocean waves | 1 | 1 | 0 | 100.0% |
| quatrefoil geometric motif | 1 | 1 | 0 | 100.0% |
| rose | 1 | 1 | 0 | 100.0% |
| sunburst geometric motif | 1 | 1 | 0 | 100.0% |
| tie dye | 1 | 1 | 0 | 100.0% |
| vibrant colorful | 1 | 1 | 0 | 100.0% |
| zinnia | 1 | 1 | 0 | 100.0% |
| ocean blue | 4 | 2 | 2 | 50.0% |
| terracotta beige base | 4 | 2 | 2 | 50.0% |
| charcoal grey | 2 | 1 | 1 | 50.0% |
| eucalyptus branch | 2 | 1 | 1 | 50.0% |
| kawaii | 2 | 1 | 1 | 50.0% |
| lavender | 2 | 1 | 1 | 50.0% |
| oat-beige cream base | 2 | 1 | 1 | 50.0% |
| olive green base | 2 | 1 | 1 | 50.0% |
| terracotta | 2 | 1 | 1 | 50.0% |
| thin ornamental trim | 2 | 1 | 1 | 50.0% |
| black and white | 3 | 1 | 2 | 33.3% |
| emerald green | 3 | 1 | 2 | 33.3% |
| floral bouquet | 3 | 1 | 2 | 33.3% |
| monstera leaf | 3 | 1 | 2 | 33.3% |
| bordered square composition | 4 | 1 | 3 | 25.0% |
| flat silhouette | 4 | 0 | 4 | 0.0% |
| geometric poster style | 4 | 0 | 4 | 0.0% |
| olive green | 4 | 0 | 4 | 0.0% |
| retro graphic | 4 | 0 | 4 | 0.0% |
| sand camel base | 4 | 0 | 4 | 0.0% |
| balanced negative space | 3 | 0 | 3 | 0.0% |
| clean vector | 3 | 0 | 3 | 0.0% |
| large scale botanical | 3 | 0 | 3 | 0.0% |
| minimal graphic | 3 | 0 | 3 | 0.0% |
| plaid tartan | 3 | 0 | 3 | 0.0% |
| scattered large motifs | 3 | 0 | 3 | 0.0% |
| sparse scattered motifs | 3 | 0 | 3 | 0.0% |
| symmetrical layout | 3 | 0 | 3 | 0.0% |
| tiny rose + fine petal fragment | 3 | 0 | 3 | 0.0% |
| warm camel | 3 | 0 | 3 | 0.0% |
| wide outer border | 3 | 0 | 3 | 0.0% |
| bold folk art | 2 | 0 | 2 | 0.0% |
| bold postage stamp motif | 2 | 0 | 2 | 0.0% |
| centered composition | 2 | 0 | 2 | 0.0% |
| checkerboard | 2 | 0 | 2 | 0.0% |
| chevron zigzag | 2 | 0 | 2 | 0.0% |
| clouds | 2 | 0 | 2 | 0.0% |
| cutout style | 2 | 0 | 2 | 0.0% |
| deep olive base | 2 | 0 | 2 | 0.0% |
| double-layer border | 2 | 0 | 2 | 0.0% |
| earthy red clay | 2 | 0 | 2 | 0.0% |
| four corner layout | 2 | 0 | 2 | 0.0% |
| geometric thin frame border | 2 | 0 | 2 | 0.0% |
| large central motif | 2 | 0 | 2 | 0.0% |
| light grey base | 2 | 0 | 2 | 0.0% |
| moon and stars | 2 | 0 | 2 | 0.0% |
| silhouette style | 2 | 0 | 2 | 0.0% |
| turquoise | 2 | 0 | 2 | 0.0% |
| vintage graphic print | 2 | 0 | 2 | 0.0% |
| vintage stamp style | 2 | 0 | 2 | 0.0% |
| warm rust | 2 | 0 | 2 | 0.0% |
| warm sepia | 2 | 0 | 2 | 0.0% |
| big scale retro geometric | 1 | 0 | 1 | 0.0% |
| blue green teal | 1 | 0 | 1 | 0.0% |
| bold 70s geometric | 1 | 0 | 1 | 0.0% |
| bold block print | 1 | 0 | 1 | 0.0% |
| bold cactus motif | 1 | 0 | 1 | 0.0% |
| bold chevron | 1 | 0 | 1 | 0.0% |
| bold cloud motif | 1 | 0 | 1 | 0.0% |
| bold flat graphic | 1 | 0 | 1 | 0.0% |
| bold terrazzo dots | 1 | 0 | 1 | 0.0% |
| bold vintage label pattern | 1 | 0 | 1 | 0.0% |
| central medallion layout | 1 | 0 | 1 | 0.0% |
| cool neutral | 1 | 0 | 1 | 0.0% |
| cute cartoon | 1 | 0 | 1 | 0.0% |
| deep teal | 1 | 0 | 1 | 0.0% |
| diamond lattice | 1 | 0 | 1 | 0.0% |
| dusty blue base | 1 | 0 | 1 | 0.0% |
| large crescent motif | 1 | 0 | 1 | 0.0% |
| large minimalist motif | 1 | 0 | 1 | 0.0% |
| large palm silhouette | 1 | 0 | 1 | 0.0% |
| large scale coin motif | 1 | 0 | 1 | 0.0% |
| large scale gingham | 1 | 0 | 1 | 0.0% |
| large spaced motifs | 1 | 0 | 1 | 0.0% |
| large wave pattern | 1 | 0 | 1 | 0.0% |
| lilac | 1 | 0 | 1 | 0.0% |
| limited palette | 1 | 0 | 1 | 0.0% |
| minimal botanical | 1 | 0 | 1 | 0.0% |
| narrow inner border | 1 | 0 | 1 | 0.0% |
| open layout | 1 | 0 | 1 | 0.0% |
| oversized floral silhouettes | 1 | 0 | 1 | 0.0% |
| oversized repeat | 1 | 0 | 1 | 0.0% |
| polka dot | 1 | 0 | 1 | 0.0% |
| retro color block | 1 | 0 | 1 | 0.0% |
| round medallion layout | 1 | 0 | 1 | 0.0% |
| sage green | 1 | 0 | 1 | 0.0% |
| single central medallion | 1 | 0 | 1 | 0.0% |
| soft khaki base | 1 | 0 | 1 | 0.0% |
| square frame layout | 1 | 0 | 1 | 0.0% |
| strong outline style | 1 | 0 | 1 | 0.0% |
| sunflower | 1 | 0 | 1 | 0.0% |
| three tone color block | 1 | 0 | 1 | 0.0% |
| triple border layout | 1 | 0 | 1 | 0.0% |
| tropical palm leaf | 1 | 0 | 1 | 0.0% |
| two tone color block | 1 | 0 | 1 | 0.0% |
| vintage houndstooth | 1 | 0 | 1 | 0.0% |
| vintage sepia | 1 | 0 | 1 | 0.0% |
| warm grey base | 1 | 0 | 1 | 0.0% |
| warm neutral | 1 | 0 | 1 | 0.0% |
| warm sand base | 1 | 0 | 1 | 0.0% |
| zebra stripes | 1 | 0 | 1 | 0.0% |
| diagonal layout | 0 | 0 | 0 | n/a |
| nautical anchor | 0 | 0 | 0 | n/a |
| oversized geometric blocks | 0 | 0 | 0 | n/a |
| rich jewel tones | 0 | 0 | 0 | n/a |

## 模板分组（support_ok）

| key | n | good | bad | good_rate | Wilson 95% | sources 标记 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| style=[flat print,no shadow];layout=[ample empty negative space,bold oversized motifs,sparse layout] | 16 | 16 | 0 | 100.0% | [0.806, 1.000] | source_confounded |
| style=[flat print,flat vector illustration,no shadow];layout=[ample empty negative space,bold oversized motifs,sparse layout] | 7 | 7 | 0 | 100.0% | [0.646, 1.000] | source_confounded |
| style=[flat print,no shadow,pastel illustration];layout=[ample empty negative space,bold oversized motifs,sparse layout] | 6 | 6 | 0 | 100.0% | [0.610, 1.000] | source_confounded |

### 模板低样本（support_ok=false）

| key | n | good | bad | good_rate |
| --- | ---: | ---: | ---: | ---: |
| style=[flat print,no shadow];layout=[ample empty negative space,bold oversized motifs,empty solid-color negative space at center,sparse layout] | 4 | 4 | 0 | 100.0% |
| style=[bold graphic design,flat print,no shadow];layout=[ample empty negative space,bold oversized motifs,sparse layout] | 3 | 3 | 0 | 100.0% |
| style=[flat print,folk art,no shadow];layout=[ample empty negative space,bold oversized motifs,sparse layout] | 3 | 3 | 0 | 100.0% |
| style=[flat print,no shadow];layout=[ample empty negative space,bold oversized motifs,border-free seamless repeat,sparse layout] | 3 | 3 | 0 | 100.0% |
| style=[flat print,no shadow];layout=[ample empty negative space,bold oversized motifs,double thin border,sparse layout] | 3 | 3 | 0 | 100.0% |
| style=[flat print,no shadow];layout=[ample empty negative space,bold oversized motifs,neat solid border,sparse layout] | 3 | 3 | 0 | 100.0% |
| style=[flat print,flat vector illustration,no shadow];layout=[ample empty negative space,bold oversized motifs,double thin border,sparse layout] | 2 | 2 | 0 | 100.0% |
| style=[flat print,flat vector illustration,no shadow];layout=[ample empty negative space,bold oversized motifs,neat solid border,sparse layout] | 2 | 2 | 0 | 100.0% |
| style=[flat print,minimalist flat design,no shadow];layout=[ample empty negative space,bold oversized motifs,sparse layout] | 2 | 2 | 0 | 100.0% |
| style=[bold graphic design,flat print,no shadow];layout=[ample empty negative space,bold oversized motifs,empty solid-color negative space at center,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,flat vector illustration,no shadow];layout=[ample empty negative space,bold oversized motifs,border-free seamless repeat,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,folk art,no shadow];layout=[ample empty negative space,bold oversized motifs,border-free seamless repeat,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,folk art,no shadow];layout=[ample empty negative space,bold oversized motifs,double thin border,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,folk art,no shadow];layout=[ample empty negative space,bold oversized motifs,empty solid-color negative space at center,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,kawaii,no shadow];layout=[ample empty negative space,bold oversized motifs,double thin border,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,minimalist flat design,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,bordered square composition,few large motifs,sparse composition] | 1 | 1 | 0 | 100.0% |
| style=[flat print,minimalist flat design,no shadow];layout=[ample empty negative space,bold oversized motifs,border-free seamless repeat,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,minimalist flat design,no shadow];layout=[ample empty negative space,bold oversized motifs,empty solid-color negative space at center,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[flat print,minimalist flat design,no shadow];layout=[ample empty negative space,bold oversized motifs,sparse layout,thin ornamental trim] | 1 | 1 | 0 | 100.0% |
| style=[flat print,no shadow,pastel illustration];layout=[ample empty negative space,bold oversized motifs,neat solid border,sparse layout] | 1 | 1 | 0 | 100.0% |
| style=[minimalist flat design,no gradients,no shadow];layout=[balanced,clean composition,neat solid border,repeatable,sparse composition] | 4 | 0 | 4 | 0.0% |
| style=[ethnic flat graphic design,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,medium balanced composition,repeatable] | 3 | 0 | 3 | 0.0% |
| style=[no gradients,no shadow,vintage boho flat illustration];layout=[balanced,clean composition,neat solid border,repeatable,sparse composition] | 3 | 0 | 3 | 0.0% |
| style=[ethnic flat graphic design,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,repeatable,sparse composition] | 2 | 0 | 2 | 0.0% |
| style=[flat textile print,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,repeatable,sparse composition] | 2 | 0 | 2 | 0.0% |
| style=[flat textile print,no gradients,no shadow];layout=[balanced,clean composition,double thin border,repeatable,sparse composition] | 2 | 0 | 2 | 0.0% |
| style=[minimalist flat design,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,repeatable,sparse composition] | 2 | 0 | 2 | 0.0% |
| style=[minimalist flat design,no gradients,no shadow];layout=[balanced,clean composition,double thin border,medium balanced composition,repeatable] | 2 | 0 | 2 | 0.0% |
| style=[minimalist flat design,no gradients,no shadow];layout=[balanced,clean composition,medium balanced composition,neat solid border,repeatable] | 2 | 0 | 2 | 0.0% |
| style=[no gradients,no shadow,vintage boho flat illustration];layout=[balanced,border free seamless repeat,clean composition,repeatable,sparse composition] | 2 | 0 | 2 | 0.0% |
| style=[no gradients,no shadow,vintage boho flat illustration];layout=[balanced,clean composition,medium balanced composition,neat solid border,repeatable] | 2 | 0 | 2 | 0.0% |
| style=[bold block print,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,bordered square composition,few large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[bold flat graphic,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,narrow inner border,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[bold folk art,flat print,no gradients,no shadow];layout=[ample empty negative space,balanced negative space,bold oversized motifs,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[bold folk art,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,neat solid border,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[bold graphic design,cute cartoon,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,empty solid-color negative space at center,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[bold graphic design,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,central medallion layout,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[bold graphic design,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,open layout,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[bold graphic design,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,neat solid border,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[bold vintage label pattern,flat print,folk art,no gradients,no shadow];layout=[ample empty negative space,balanced negative space,bold oversized motifs,few large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[clean vector,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,bordered square composition,few large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[clean vector,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,sparse scattered motifs] | 1 | 0 | 1 | 0.0% |
| style=[clean vector,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,triple border layout] | 1 | 0 | 1 | 0.0% |
| style=[cutout style,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,centered composition,few large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[cutout style,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,symmetrical layout] | 1 | 0 | 1 | 0.0% |
| style=[ethnic flat graphic design,geometric shape + tiny dots,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,medium balanced composition,repeatable] | 1 | 0 | 1 | 0.0% |
| style=[ethnic flat graphic design,no gradients,no shadow];layout=[balanced,clean composition,double thin border,medium balanced composition,repeatable] | 1 | 0 | 1 | 0.0% |
| style=[ethnic flat graphic design,no gradients,no shadow];layout=[balanced,clean composition,medium balanced composition,neat solid border,repeatable] | 1 | 0 | 1 | 0.0% |
| style=[ethnic flat graphic design,no gradients,no shadow];layout=[balanced,clean composition,neat solid border,repeatable,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,flat silhouette,no gradients,no shadow,three tone color block];layout=[ample empty negative space,balanced negative space,bold oversized motifs,few large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,flat silhouette,no gradients,no shadow,two tone color block];layout=[ample empty negative space,bold oversized motifs,large central motif,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,flat silhouette,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,scattered large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,flat silhouette,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,wide outer border] | 1 | 0 | 1 | 0.0% |
| style=[flat print,flat vector illustration,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,four corner layout,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,flat vector illustration,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,sparse composition,wide outer border] | 1 | 0 | 1 | 0.0% |
| style=[flat print,flat vector illustration,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,four corner layout,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,geometric poster style,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,large spaced motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,geometric poster style,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,sparse composition,wide outer border] | 1 | 0 | 1 | 0.0% |
| style=[flat print,geometric poster style,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,single central medallion,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,geometric poster style,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,symmetrical layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,kawaii,minimalist flat design,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,square frame layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,large scale botanical,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,double thin border,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,large scale botanical,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,sparse scattered motifs] | 1 | 0 | 1 | 0.0% |
| style=[flat print,large scale botanical,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,symmetrical layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,limited palette,no gradients,no shadow,strong outline style];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,round medallion layout,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,minimal botanical,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,neat solid border,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,minimal graphic,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,border-free seamless repeat,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,minimal graphic,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,double-layer border,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,minimal graphic,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,sparse composition,sparse scattered motifs] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,pastel illustration];layout=[ample empty negative space,bold oversized motifs,centered composition,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,retro color block,vintage stamp style];layout=[ample empty negative space,bold oversized motifs,double-layer border,few large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,retro graphic];layout=[ample empty negative space,bold oversized motifs,bordered square composition,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,retro graphic];layout=[ample empty negative space,bold oversized motifs,few large motifs,scattered large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,retro graphic];layout=[ample empty negative space,bold oversized motifs,geometric thin frame border,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,retro graphic];layout=[ample empty negative space,bold oversized motifs,repeating graphic pattern,sparse layout,thin ornamental trim] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,silhouette style];layout=[ample empty negative space,bold oversized motifs,empty solid-color negative space at center,few large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,silhouette style];layout=[ample empty negative space,bold oversized motifs,few large motifs,geometric thin frame border,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,vintage graphic print];layout=[ample empty negative space,bold oversized motifs,few large motifs,scattered large motifs,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,vintage graphic print];layout=[ample empty negative space,bold oversized motifs,oversized repeat,repeating graphic pattern,sparse layout] | 1 | 0 | 1 | 0.0% |
| style=[flat print,no gradients,no shadow,vintage stamp style];layout=[ample empty negative space,bold oversized motifs,few large motifs,large central motif,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat textile print,geometric shape + tiny dots,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,repeatable,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[flat textile print,geometric shape + tiny dots,no gradients,no shadow];layout=[balanced,clean composition,double thin border,medium balanced composition,repeatable] | 1 | 0 | 1 | 0.0% |
| style=[flat textile print,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,medium balanced composition,repeatable] | 1 | 0 | 1 | 0.0% |
| style=[flat textile print,no gradients,no shadow];layout=[balanced,clean composition,double thin border,medium balanced composition,repeatable] | 1 | 0 | 1 | 0.0% |
| style=[flat textile print,no gradients,no shadow];layout=[balanced,clean composition,neat solid border,repeatable,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[geometric shape + tiny dots,minimalist flat design,no gradients,no shadow];layout=[balanced,clean composition,double thin border,repeatable,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[geometric shape + tiny dots,no gradients,no shadow,vintage boho flat illustration];layout=[balanced,clean composition,double thin border,repeatable,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[minimalist flat design,no gradients,no shadow];layout=[balanced,border free seamless repeat,clean composition,medium balanced composition,repeatable] | 1 | 0 | 1 | 0.0% |
| style=[minimalist flat design,no gradients,no shadow];layout=[balanced,clean composition,double thin border,repeatable,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[no gradients,no shadow,vintage boho flat illustration];layout=[balanced,clean composition,double thin border,repeatable,sparse composition] | 1 | 0 | 1 | 0.0% |
| style=[bold block print,flat print,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,few large motifs,large spaced motifs,sparse composition] | 0 | 0 | 0 | n/a |
| style=[ethnic flat graphic design,no gradients,no shadow];layout=[balanced,clean composition,double thin border,repeatable,sparse composition] | 0 | 0 | 0 | n/a |
| style=[flat print,flat silhouette,no gradients,no shadow,rich jewel tones];layout=[ample empty negative space,bold oversized motifs,few large motifs,round medallion layout,sparse composition] | 0 | 0 | 0 | n/a |
| style=[flat print,large scale botanical,no gradients,no shadow];layout=[ample empty negative space,bold oversized motifs,diagonal layout,oversized geometric blocks,repeating graphic pattern,sparse layout] | 0 | 0 | 0 | n/a |
| style=[flat print,no gradients,no shadow,retro graphic,three tone color block];layout=[ample empty negative space,bold oversized motifs,empty solid-color negative space at center,few large motifs,sparse composition] | 0 | 0 | 0 | n/a |
| style=[flat print,no gradients,no shadow,vintage graphic print];layout=[ample empty negative space,bold oversized motifs,few large motifs,four corner layout,sparse composition] | 0 | 0 | 0 | n/a |

## flag 诊断（人工标签对照）

| code | good 命中 | good 率 | bad 命中 | bad 率 | 差值(pp) | precision | flag_conflict |
| --- | --- | ---: | --- | ---: | ---: | ---: | --- |
| base_mismatch | 15/65 | 23.1% | 27/85 | 31.8% | -8.7 | 35.7% | 是 |
| border_missing | 14/65 | 21.5% | 39/85 | 45.9% | -24.3 | 26.4% | 是 |
| border_too_thick | 1/65 | 1.5% | 1/85 | 1.2% | 0.4 | 50.0% | 是 |
| bright_clipped | 1/65 | 1.5% | 3/85 | 3.5% | -2.0 | 25.0% | 否 |
| center_weak | 0/65 | 0.0% | 7/85 | 8.2% | -8.2 | 0.0% | 否 |
| colors_absent | 1/65 | 1.5% | 2/85 | 2.4% | -0.8 | 33.3% | 否 |
| corners_weak | 0/65 | 0.0% | 2/85 | 2.4% | -2.4 | 0.0% | 否 |
| dark_clipped | 0/65 | 0.0% | 1/85 | 1.2% | -1.2 | 0.0% | 否 |
| density_mismatch | 48/65 | 73.8% | 47/85 | 55.3% | 18.6 | 50.5% | 是 |
| gradient_unexpected | 23/65 | 35.4% | 10/85 | 11.8% | 23.6 | 69.7% | 是 |
| low_contrast | 1/65 | 1.5% | 7/85 | 8.2% | -6.7 | 12.5% | 否 |
| near_uniform | 0/65 | 0.0% | 6/85 | 7.1% | -7.1 | 0.0% | 否 |
| noisy | 0/65 | 0.0% | 9/85 | 10.6% | -10.6 | 0.0% | 否 |
| saturation_high | 3/65 | 4.6% | 0/85 | 0.0% | 4.6 | 100.0% | 是 |
| seam_broken | 0/65 | 0.0% | 2/85 | 2.4% | -2.4 | 0.0% | 否 |

## 图像特征画像

| measure | good n | good 中位 | bad n | bad 中位 | good IQR | bad IQR | separation | low_separation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| aspect | 65 | 1.000 | 85 | 1.000 | 0.000 | 0.000 | 0.00 | 是 |
| blank_ratio | 65 | 0.033 | 85 | 0.000 | 0.375 | 0.574 | 0.07 | 是 |
| bright_clip_ratio | 65 | 0.001 | 85 | 0.009 | 0.007 | 0.076 | 0.20 | 否 |
| center_ratio | 65 | 0.162 | 85 | 0.160 | 0.022 | 0.007 | 0.14 | 是 |
| chroma_mean | 65 | 0.301 | 85 | 0.184 | 0.162 | 0.169 | 0.70 | 否 |
| content_coverage | 65 | 0.967 | 85 | 1.000 | 0.375 | 0.574 | 0.07 | 是 |
| corner_ratio | 65 | 0.160 | 85 | 0.159 | 0.022 | 0.008 | 0.08 | 是 |
| dark_clip_ratio | 65 | 0.000 | 85 | 0.000 | 0.000 | 0.000 | 0.00 | 是 |
| dhash_value | 65 | 0.000 | 85 | 0.000 | 0.000 | 0.000 | 0.00 | 是 |
| edge_density | 65 | 5.162 | 85 | 14.472 | 4.387 | 15.635 | 0.93 | 否 |
| frame_strength | 65 | 1.689 | 85 | 1.336 | 0.494 | 0.270 | 0.92 | 否 |
| gradient_energy | 65 | 16.750 | 85 | 4.307 | 12.101 | 7.788 | 1.25 | 否 |
| has_border | 65 | 0.000 | 85 | 0.000 | 0.000 | 0.000 | 0.00 | 是 |
| height | 65 | 1024.000 | 85 | 1024.000 | 0.000 | 256.000 | 0.00 | 是 |
| hist_peak | 65 | 0.403 | 85 | 0.297 | 0.187 | 0.289 | 0.45 | 否 |
| laplacian_p99 | 65 | 134.000 | 85 | 162.000 | 72.000 | 121.000 | 0.29 | 否 |
| laplacian_var | 65 | 920.759 | 85 | 3086.321 | 1306.311 | 5016.370 | 0.69 | 否 |
| luma_mean | 65 | 128.272 | 85 | 134.193 | 17.369 | 19.877 | 0.32 | 否 |
| luma_std | 65 | 56.673 | 85 | 49.523 | 22.923 | 42.858 | 0.22 | 否 |
| margin_edge_ratio | 65 | 0.941 | 85 | 1.006 | 0.173 | 0.089 | 0.50 | 否 |
| min_side | 65 | 1024.000 | 85 | 1024.000 | 0.000 | 256.000 | 0.00 | 是 |
| near_median_ratio | 65 | 0.536 | 85 | 0.416 | 0.419 | 0.582 | 0.24 | 否 |
| noise_mad | 65 | 1.000 | 85 | 3.000 | 1.000 | 9.000 | 0.40 | 否 |
| quadrant_entropy | 65 | 0.999 | 85 | 1.000 | 0.003 | 0.000 | 0.84 | 否 |
| ring_ratio | 65 | 0.993 | 85 | 0.997 | 0.081 | 0.045 | 0.06 | 是 |
| saturation_mean | 65 | 0.488 | 85 | 0.376 | 0.204 | 0.209 | 0.54 | 否 |
| seam_lr | 65 | 7.615 | 85 | 2.337 | 6.740 | 2.734 | 1.11 | 否 |
| seam_tb | 65 | 7.312 | 85 | 2.702 | 4.998 | 3.070 | 1.14 | 否 |
| symmetry | 65 | 0.027 | 85 | 0.041 | 0.084 | 0.186 | 0.11 | 是 |
| top_nearest_distance | 65 | 11.035 | 85 | 10.929 | 6.655 | 6.297 | 0.02 | 是 |
| top_share | 65 | 0.316 | 85 | 0.247 | 0.093 | 0.063 | 0.87 | 否 |
| width | 65 | 1024.000 | 85 | 1024.000 | 0.000 | 256.000 | 0.00 | 是 |

## 冲突规则与改写建议

| kind | target | n | good_rate | Δpp | suggestion |
| --- | --- | ---: | ---: | ---: | --- |
| resolve_conflict_pair | bold oversized motifs + tiny/micro/dots/plaid/checkerboard | 6 | 0.0% | -43.3 | 避免同时要求 bold oversized motifs 与微密母题 |
| move_negative | negative constraints | 150 | 43.3% | 0.0 | 把正向提示中的否定约束移到反向提示 |
| remove_phrase | no gradients | 86 | 1.2% | -42.2 | 考虑删除或改写低 good 率短语：no gradients |
| remove_phrase | no gradients | 86 | 1.2% | -42.2 | 考虑删除或改写低 good 率字段：no gradients |
| remove_phrase | sparse composition | 44 | 2.3% | -41.1 | 考虑删除或改写低 good 率短语：sparse composition |
| remove_phrase | sparse composition | 44 | 2.3% | -41.1 | 考虑删除或改写低 good 率字段：sparse composition |
| remove_phrase | balanced | 40 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：balanced |
| remove_phrase | balanced | 40 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：balanced |
| remove_phrase | clean composition | 40 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：clean composition |
| remove_phrase | clean composition | 40 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：clean composition |
| remove_phrase | repeatable | 40 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：repeatable |
| remove_phrase | repeatable | 40 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：repeatable |
| remove_phrase | repeating graphic pattern | 26 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：repeating graphic pattern |
| remove_phrase | repeating graphic pattern | 26 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：repeating graphic pattern |
| remove_phrase | neat solid border | 23 | 26.1% | -17.2 | 考虑删除或改写低 good 率短语：neat solid border |
| remove_phrase | neat solid border | 23 | 26.1% | -17.2 | 考虑删除或改写低 good 率字段：neat solid border |
| remove_phrase | few large motifs | 20 | 5.0% | -38.3 | 考虑删除或改写低 good 率短语：few large motifs |
| remove_phrase | few large motifs | 20 | 5.0% | -38.3 | 考虑删除或改写低 good 率字段：few large motifs |
| remove_phrase | medium balanced composition | 16 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：medium balanced composition |
| remove_phrase | medium balanced composition | 16 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：medium balanced composition |
| remove_phrase | border free seamless repeat | 15 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：border free seamless repeat |
| remove_phrase | border free seamless repeat | 15 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：border free seamless repeat |
| remove_phrase | cream | 15 | 13.3% | -30.0 | 考虑删除或改写低 good 率字段：cream |
| remove_phrase | cream base | 15 | 13.3% | -30.0 | 考虑删除或改写低 good 率短语：cream base |
| remove_phrase | light taupe | 14 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：light taupe |
| remove_phrase | light taupe base | 14 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：light taupe base |
| remove_phrase | warm off-white | 14 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：warm off-white |
| remove_phrase | warm off-white base | 14 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：warm off-white base |
| remove_phrase | arabesque + tiny dots | 13 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：arabesque + tiny dots |
| remove_phrase | arabesque + tiny dots | 13 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：arabesque + tiny dots |
| remove_phrase | muted peach cream light brown | 10 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：muted peach cream light brown |
| remove_phrase | muted peach cream light brown | 10 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：muted peach cream light brown |
| remove_phrase | dusty blue sage green off-white | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：dusty blue sage green off-white |
| remove_phrase | dusty blue sage green off-white | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：dusty blue sage green off-white |
| remove_phrase | ethnic flat graphic design | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：ethnic flat graphic design |
| remove_phrase | ethnic flat graphic design | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：ethnic flat graphic design |
| remove_phrase | flat textile print | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：flat textile print |
| remove_phrase | flat textile print | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：flat textile print |
| remove_phrase | vintage boho flat illustration | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：vintage boho flat illustration |
| remove_phrase | vintage boho flat illustration | 9 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：vintage boho flat illustration |
| remove_phrase | burgundy taupe cream | 8 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：burgundy taupe cream |
| remove_phrase | burgundy taupe cream | 8 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：burgundy taupe cream |
| remove_phrase | dusty navy off-white soft gold | 7 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：dusty navy off-white soft gold |
| remove_phrase | dusty navy off-white soft gold | 7 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：dusty navy off-white soft gold |
| remove_phrase | leaf vine + subtle swirl | 7 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：leaf vine + subtle swirl |
| remove_phrase | leaf vine + subtle swirl | 7 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：leaf vine + subtle swirl |
| remove_phrase | small wild flowers + thin curved lines | 7 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：small wild flowers + thin curved lines |
| remove_phrase | small wild flowers + thin curved lines | 7 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：small wild flowers + thin curved lines |
| remove_phrase | terracotta cream olive green | 6 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：terracotta cream olive green |
| remove_phrase | terracotta cream olive green | 6 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：terracotta cream olive green |
| remove_phrase | geometric shape + tiny dots | 5 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：geometric shape + tiny dots |
| remove_phrase | geometric shape + tiny dots | 5 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：geometric shape + tiny dots |
| remove_phrase | mint green | 5 | 20.0% | -23.3 | 考虑删除或改写低 good 率短语：mint green |
| remove_phrase | mint green | 5 | 20.0% | -23.3 | 考虑删除或改写低 good 率字段：mint green |
| remove_phrase | paisley + micro leaf | 5 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：paisley + micro leaf |
| remove_phrase | paisley + micro leaf | 5 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：paisley + micro leaf |
| remove_phrase | warm terracotta | 5 | 0.0% | -43.3 | 考虑删除或改写低 good 率字段：warm terracotta |
| remove_phrase | warm terracotta base | 5 | 0.0% | -43.3 | 考虑删除或改写低 good 率短语：warm terracotta base |
| keep_phrase | ample empty negative space | 110 | 59.1% | 15.8 | 保留高 good 率短语：ample empty negative space |
| keep_phrase | ample empty negative space | 110 | 59.1% | 15.8 | 保留高 good 率字段：ample empty negative space |
| keep_phrase | bold oversized motifs | 110 | 59.1% | 15.8 | 保留高 good 率短语：bold oversized motifs |
| keep_phrase | bold oversized motifs | 110 | 59.1% | 15.8 | 保留高 good 率字段：bold oversized motifs |
| keep_phrase | flat print | 110 | 59.1% | 15.8 | 保留高 good 率短语：flat print |
| keep_phrase | flat print | 110 | 59.1% | 15.8 | 保留高 good 率字段：flat print |
| keep_phrase | sparse layout | 90 | 71.1% | 27.8 | 保留高 good 率短语：sparse layout |
| keep_phrase | sparse layout | 90 | 71.1% | 27.8 | 保留高 good 率字段：sparse layout |
| keep_phrase | large simple shapes | 64 | 100.0% | 56.7 | 保留高 good 率短语：large simple shapes |
| keep_phrase | large simple shapes | 64 | 100.0% | 56.7 | 保留高 good 率字段：large simple shapes |
| keep_phrase | children book illustration | 20 | 100.0% | 56.7 | 保留高 good 率短语：children book illustration |
| keep_phrase | children book illustration | 20 | 100.0% | 56.7 | 保留高 good 率字段：children book illustration |
| keep_phrase | flat vector illustration | 15 | 80.0% | 36.7 | 保留高 good 率短语：flat vector illustration |
| keep_phrase | flat vector illustration | 15 | 80.0% | 36.7 | 保留高 good 率字段：flat vector illustration |
| keep_phrase | large blank negative-space in center | 12 | 100.0% | 56.7 | 保留高 good 率短语：large blank negative-space in center |
| keep_phrase | large blank negative-space in center | 12 | 100.0% | 56.7 | 保留高 good 率字段：large blank negative-space in center |
| keep_phrase | peach | 11 | 90.9% | 47.6 | 保留高 good 率短语：peach |
| keep_phrase | peach | 11 | 90.9% | 47.6 | 保留高 good 率字段：peach |
| keep_phrase | geometric thin frame borderplaced diagonally at four corners | 10 | 100.0% | 56.7 | 保留高 good 率短语：geometric thin frame borderplaced diagonally at four corners |
| keep_phrase | geometric thin frame borderplaced diagonally at four corners | 10 | 100.0% | 56.7 | 保留高 good 率字段：geometric thin frame borderplaced diagonally at four corners |
| keep_phrase | vintage retro print | 10 | 100.0% | 56.7 | 保留高 good 率短语：vintage retro print |
| keep_phrase | vintage retro print | 10 | 100.0% | 56.7 | 保留高 good 率字段：vintage retro print |
| keep_phrase | empty solid-color negative space at center | 9 | 77.8% | 34.4 | 保留高 good 率短语：empty solid-color negative space at center |
| keep_phrase | empty solid-color negative space at center | 9 | 77.8% | 34.4 | 保留高 good 率字段：empty solid-color negative space at center |
| keep_phrase | ranunculus | 9 | 100.0% | 56.7 | 保留高 good 率短语：ranunculus |
| keep_phrase | ranunculus | 9 | 100.0% | 56.7 | 保留高 good 率字段：ranunculus |
| keep_phrase | thin vintage scroll border | 9 | 100.0% | 56.7 | 保留高 good 率短语：thin vintage scroll border |
| keep_phrase | thin vintage scroll border | 9 | 100.0% | 56.7 | 保留高 good 率字段：thin vintage scroll border |
| keep_phrase | cream-greige | 8 | 62.5% | 19.2 | 保留高 good 率字段：cream-greige |
| keep_phrase | cream-greige base | 8 | 62.5% | 19.2 | 保留高 good 率短语：cream-greige base |
| keep_phrase | pastel illustration | 8 | 87.5% | 44.2 | 保留高 good 率短语：pastel illustration |
| keep_phrase | pastel illustration | 8 | 87.5% | 44.2 | 保留高 good 率字段：pastel illustration |
| keep_phrase | border-free seamless repeat | 7 | 85.7% | 42.4 | 保留高 good 率短语：border-free seamless repeat |
| keep_phrase | border-free seamless repeat | 7 | 85.7% | 42.4 | 保留高 good 率字段：border-free seamless repeat |
| keep_phrase | dusty mauve | 7 | 71.4% | 28.1 | 保留高 good 率字段：dusty mauve |
| keep_phrase | dusty mauve base | 7 | 71.4% | 28.1 | 保留高 good 率短语：dusty mauve base |
| keep_phrase | folk art | 7 | 85.7% | 42.4 | 保留高 good 率短语：folk art |
| keep_phrase | folk art | 7 | 85.7% | 42.4 | 保留高 good 率字段：folk art |
| keep_phrase | navy midnight-blue | 7 | 100.0% | 56.7 | 保留高 good 率字段：navy midnight-blue |
| keep_phrase | navy midnight-blue base | 7 | 100.0% | 56.7 | 保留高 good 率短语：navy midnight-blue base |
| keep_phrase | pale apricot | 7 | 71.4% | 28.1 | 保留高 good 率字段：pale apricot |
| keep_phrase | pale apricot base | 7 | 71.4% | 28.1 | 保留高 good 率短语：pale apricot base |
| keep_phrase | symmetrical four-corner motif border | 7 | 100.0% | 56.7 | 保留高 good 率短语：symmetrical four-corner motif border |
| keep_phrase | symmetrical four-corner motif border | 7 | 100.0% | 56.7 | 保留高 good 率字段：symmetrical four-corner motif border |
| keep_phrase | hibiscus | 6 | 100.0% | 56.7 | 保留高 good 率短语：hibiscus |
| keep_phrase | hibiscus | 6 | 100.0% | 56.7 | 保留高 good 率字段：hibiscus |
| keep_phrase | lisianthus | 6 | 100.0% | 56.7 | 保留高 good 率短语：lisianthus |
| keep_phrase | lisianthus | 6 | 100.0% | 56.7 | 保留高 good 率字段：lisianthus |
| keep_phrase | peony | 6 | 100.0% | 56.7 | 保留高 good 率短语：peony |
| keep_phrase | peony | 6 | 100.0% | 56.7 | 保留高 good 率字段：peony |
| keep_phrase | warm charcoal | 6 | 66.7% | 23.3 | 保留高 good 率字段：warm charcoal |
| keep_phrase | warm charcoal base | 6 | 66.7% | 23.3 | 保留高 good 率短语：warm charcoal base |
| keep_phrase | coral | 5 | 100.0% | 56.7 | 保留高 good 率短语：coral |
| keep_phrase | coral | 5 | 100.0% | 56.7 | 保留高 good 率字段：coral |
| keep_phrase | deep moss green | 5 | 60.0% | 16.7 | 保留高 good 率字段：deep moss green |
| keep_phrase | deep moss green base | 5 | 60.0% | 16.7 | 保留高 good 率短语：deep moss green base |
| keep_phrase | gradient ombre | 5 | 100.0% | 56.7 | 保留高 good 率短语：gradient ombre |
| keep_phrase | gradient ombre | 5 | 100.0% | 56.7 | 保留高 good 率字段：gradient ombre |
| keep_phrase | pale oat | 5 | 80.0% | 36.7 | 保留高 good 率字段：pale oat |
| keep_phrase | pale oat base | 5 | 80.0% | 36.7 | 保留高 good 率短语：pale oat base |
| keep_phrase | rainbow | 5 | 60.0% | 16.7 | 保留高 good 率短语：rainbow |
| keep_phrase | rainbow | 5 | 60.0% | 16.7 | 保留高 good 率字段：rainbow |
| keep_phrase | scallop shell | 5 | 80.0% | 36.7 | 保留高 good 率短语：scallop shell |
| keep_phrase | scallop shell | 5 | 80.0% | 36.7 | 保留高 good 率字段：scallop shell |
| keep_phrase | sunset orange | 5 | 100.0% | 56.7 | 保留高 good 率短语：sunset orange |
| keep_phrase | sunset orange | 5 | 100.0% | 56.7 | 保留高 good 率字段：sunset orange |
| keep_phrase | taupe | 5 | 60.0% | 16.7 | 保留高 good 率字段：taupe |
| keep_phrase | taupe base | 5 | 60.0% | 16.7 | 保留高 good 率短语：taupe base |

## 排除与警告

- sha_mismatch：0
- ambiguous：0
- unlabeled_report_images：0
- labels_without_report：0

## 方法说明

- 标签读取与 T12 共用 `labels.py`；主指标是人工 good/bad，review 与空标签不进入二分类。
- 报告按 sha256 优先、filename 兜底 join；sha 不一致与歧义项被排除并列出。
- Wilson 95% CI，z=1.96；组 n 为图片数，同图同 key 只计一次。
- 结果仅为探索性提示，需要受控生成批次与人工标注确认。
