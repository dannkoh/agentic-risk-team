## Rule against matched chance (stop in every arm)

Columns: the rule's change against b; the matched-chance change against b (mean over seeds); the rule minus chance with a 95% trader-bootstrap interval; "selected share" = (rule − chance) / (rule − b), the part of the rule's effect that a random choice of the same number of episodes (or of the same capital cuts) does not give.

### d: stop + cool-off 72h after a blow-up — chance within traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0261 | -0.0023 | -0.0023 [-0.0030, -0.0019] | +0.0000 [-0.0005, +0.0007] | -0% |
| CVaR95 loss, × median capital | 0.3100 | 0.2766 | -0.0335 | -0.0320 [-0.0463, -0.0238] | -0.0015 [-0.0116, +0.0126] | 4% |
| CVaR95 loss, USD | 22,775 | 19,804 | -2,972 | -2,810 [-3,556, -1,941] | -162 [-1,250, +680] | 5% |
| mean loss, USD | 1,209 | 1,054 | -156 | -148 [-185, -104] | -8 [-62, +34] | 5% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.2148 | -0.0326 | -0.0260 [-0.0297, -0.0223] | -0.0066 [-0.0120, -0.0022] | 20% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1118 | -0.0039 | -0.0039 [-0.0045, -0.0033] | +0.0001 [-0.0003, +0.0004] | -2% |
| serial heavy-loss share | 4.05% | 3.27% | -0.78% | -0.75% [-0.84%, -0.68%] | -0.03% [-0.08%, +0.03%] | 4% |
| mean net PnL, × median capital | -0.0033 | -0.0023 | +0.0010 | +0.0011 [+0.0007, +0.0019] | -0.0002 [-0.0009, +0.0004] | -16% |
| orders cut (episode weights) | 23.5% | 32.5% | | chance 32.0% | | |
| net PnL, $M | -0.05 | 2.07 | | chance 1.55 | | |

### d: stop + cool-off 72h after a blow-up — chance global traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0261 | -0.0023 | -0.0020 [-0.0027, -0.0016] | -0.0003 [-0.0009, +0.0003] | 14% |
| CVaR95 loss, × median capital | 0.3100 | 0.2766 | -0.0335 | -0.0262 [-0.0400, -0.0184] | -0.0073 [-0.0185, +0.0047] | 22% |
| CVaR95 loss, USD | 22,775 | 19,804 | -2,972 | -1,925 [-2,386, -1,520] | -1,047 [-2,263, -59] | 35% |
| mean loss, USD | 1,209 | 1,054 | -156 | -103 [-125, -82] | -53 [-114, -3] | 34% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.2148 | -0.0326 | -0.0185 [-0.0203, -0.0169] | -0.0141 [-0.0209, -0.0084] | 43% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1118 | -0.0039 | -0.0034 [-0.0037, -0.0032] | -0.0004 [-0.0010, +0.0001] | 11% |
| serial heavy-loss share | 4.05% | 3.27% | -0.78% | -0.37% [-0.40%, -0.35%] | -0.40% [-0.50%, -0.32%] | 52% |
| mean net PnL, × median capital | -0.0033 | -0.0023 | +0.0010 | +0.0004 [-0.0005, +0.0011] | +0.0006 [-0.0002, +0.0018] | 61% |
| orders cut (episode weights) | 23.5% | 32.5% | | chance 28.8% | | |
| net PnL, $M | -0.05 | 2.07 | | chance 0.24 | | |

### d: stop + cool-off 7d after a blow-up — chance within traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0244 | -0.0040 | -0.0038 [-0.0047, -0.0033] | -0.0002 [-0.0007, +0.0005] | 4% |
| CVaR95 loss, × median capital | 0.3100 | 0.2536 | -0.0564 | -0.0505 [-0.0676, -0.0410] | -0.0059 [-0.0173, +0.0078] | 11% |
| CVaR95 loss, USD | 22,775 | 18,238 | -4,538 | -4,580 [-5,637, -3,530] | +42 [-832, +1,101] | -1% |
| mean loss, USD | 1,209 | 971 | -238 | -242 [-294, -189] | +3 [-41, +56] | -1% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.1946 | -0.0528 | -0.0425 [-0.0467, -0.0387] | -0.0103 [-0.0166, -0.0053] | 19% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1086 | -0.0070 | -0.0066 [-0.0074, -0.0058] | -0.0005 [-0.0009, -0.0000] | 7% |
| serial heavy-loss share | 4.05% | 2.54% | -1.51% | -1.39% [-1.49%, -1.28%] | -0.12% [-0.18%, -0.05%] | 8% |
| mean net PnL, × median capital | -0.0033 | -0.0016 | +0.0017 | +0.0011 [-0.0007, +0.0023] | +0.0007 [-0.0008, +0.0026] | 39% |
| orders cut (episode weights) | 23.5% | 38.0% | | chance 37.1% | | |
| net PnL, $M | -0.05 | 1.22 | | chance 1.78 | | |

### d: stop + cool-off 7d after a blow-up — chance global traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0244 | -0.0040 | -0.0034 [-0.0042, -0.0028] | -0.0006 [-0.0013, +0.0001] | 14% |
| CVaR95 loss, × median capital | 0.3100 | 0.2536 | -0.0564 | -0.0439 [-0.0595, -0.0322] | -0.0125 [-0.0265, +0.0019] | 22% |
| CVaR95 loss, USD | 22,775 | 18,238 | -4,538 | -3,377 [-4,101, -2,731] | -1,161 [-2,088, -57] | 26% |
| mean loss, USD | 1,209 | 971 | -238 | -180 [-217, -147] | -58 [-105, -3] | 24% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.1946 | -0.0528 | -0.0322 [-0.0352, -0.0295] | -0.0206 [-0.0285, -0.0146] | 39% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1086 | -0.0070 | -0.0059 [-0.0064, -0.0054] | -0.0011 [-0.0018, -0.0003] | 16% |
| serial heavy-loss share | 4.05% | 2.54% | -1.51% | -0.67% [-0.72%, -0.62%] | -0.84% [-0.93%, -0.72%] | 56% |
| mean net PnL, × median capital | -0.0033 | -0.0016 | +0.0017 | +0.0008 [-0.0004, +0.0017] | +0.0010 [-0.0001, +0.0024] | 57% |
| orders cut (episode weights) | 23.5% | 38.0% | | chance 32.8% | | |
| net PnL, $M | -0.05 | 1.22 | | chance 0.52 | | |

### e: stop + 30-day loss budget β=0.1 — chance within traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0270 | -0.0014 | -0.0014 [-0.0016, -0.0012] | +0.0000 [-0.0001, +0.0002] | -0% |
| CVaR95 loss, × median capital | 0.3100 | 0.2833 | -0.0268 | -0.0240 [-0.0273, -0.0205] | -0.0027 [-0.0050, -0.0001] | 10% |
| CVaR95 loss, USD | 22,775 | 21,552 | -1,223 | -1,613 [-2,310, -1,034] | +390 [+96, +748] | -32% |
| mean loss, USD | 1,209 | 1,147 | -63 | -83 [-118, -54] | +20 [+6, +38] | -32% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.2207 | -0.0267 | -0.0240 [-0.0273, -0.0205] | -0.0027 [-0.0050, -0.0000] | 10% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1111 | -0.0046 | -0.0045 [-0.0052, -0.0039] | -0.0000 [-0.0004, +0.0003] | 1% |
| serial heavy-loss share | 4.05% | 3.83% | -0.22% | -0.18% [-0.23%, -0.15%] | -0.03% [-0.07%, +0.00%] | 15% |
| mean net PnL, × median capital | -0.0033 | -0.0028 | +0.0005 | +0.0008 [+0.0005, +0.0010] | -0.0002 [-0.0005, +0.0000] | -45% |
| orders cut (episode weights) | 23.5% | 26.5% | | chance 26.2% | | |
| net PnL, $M | -0.05 | 0.33 | | chance 0.84 | | |

### e: stop + 30-day loss budget β=0.1 — chance global traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0270 | -0.0014 | -0.0010 [-0.0013, -0.0008] | -0.0004 [-0.0008, -0.0000] | 30% |
| CVaR95 loss, × median capital | 0.3100 | 0.2833 | -0.0268 | -0.0130 [-0.0200, -0.0089] | -0.0137 [-0.0202, -0.0061] | 51% |
| CVaR95 loss, USD | 22,775 | 21,552 | -1,223 | -883 [-1,092, -697] | -340 [-889, +13] | 28% |
| mean loss, USD | 1,209 | 1,147 | -63 | -47 [-58, -38] | -16 [-43, +2] | 25% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.2207 | -0.0267 | -0.0087 [-0.0095, -0.0079] | -0.0180 [-0.0227, -0.0131] | 67% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1111 | -0.0046 | -0.0016 [-0.0018, -0.0015] | -0.0029 [-0.0036, -0.0022] | 64% |
| serial heavy-loss share | 4.05% | 3.83% | -0.22% | -0.18% [-0.19%, -0.16%] | -0.04% [-0.10%, +0.01%] | 18% |
| mean net PnL, × median capital | -0.0033 | -0.0028 | +0.0005 | +0.0002 [-0.0003, +0.0006] | +0.0003 [-0.0002, +0.0010] | 61% |
| orders cut (episode weights) | 23.5% | 26.5% | | chance 26.0% | | |
| net PnL, $M | -0.05 | 0.33 | | chance 0.09 | | |

### bound: stop + no episode after the first blow-up — chance within traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0175 | -0.0109 | -0.0107 [-0.0124, -0.0096] | -0.0002 [-0.0005, -0.0000] | 2% |
| CVaR95 loss, × median capital | 0.3100 | 0.1734 | -0.1366 | -0.1265 [-0.1606, -0.1058] | -0.0101 [-0.0147, -0.0061] | 7% |
| CVaR95 loss, USD | 22,775 | 10,285 | -12,490 | -12,941 [-15,820, -10,080] | +451 [-71, +1,110] | -4% |
| mean loss, USD | 1,209 | 549 | -661 | -685 [-830, -541] | +25 [-2, +58] | -4% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.1298 | -0.1176 | -0.1091 [-0.1198, -0.0989] | -0.0084 [-0.0114, -0.0057] | 7% |
| CVaR95 loss, × largest capital | 0.1157 | 0.0979 | -0.0177 | -0.0173 [-0.0190, -0.0157] | -0.0004 [-0.0006, -0.0002] | 2% |
| serial heavy-loss share | 4.05% | 0.00% | -4.05% | -3.92% [-4.17%, -3.71%] | -0.13% [-0.15%, -0.10%] | 3% |
| mean net PnL, × median capital | -0.0033 | -0.0015 | +0.0017 | +0.0019 [-0.0026, +0.0049] | -0.0002 [-0.0005, +0.0001] | -11% |
| orders cut (episode weights) | 23.5% | 58.1% | | chance 58.3% | | |
| net PnL, $M | -0.05 | -0.02 | | chance 1.31 | | |

### bound: stop + no episode after the first blow-up — chance global traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0175 | -0.0109 | -0.0106 [-0.0127, -0.0087] | -0.0003 [-0.0019, +0.0014] | 3% |
| CVaR95 loss, × median capital | 0.3100 | 0.1734 | -0.1366 | -0.1307 [-0.1725, -0.0923] | -0.0059 [-0.0359, +0.0278] | 4% |
| CVaR95 loss, USD | 22,775 | 10,285 | -12,490 | -10,224 [-12,311, -8,382] | -2,266 [-3,612, -767] | 18% |
| mean loss, USD | 1,209 | 549 | -661 | -545 [-651, -452] | -116 [-182, -40] | 17% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.1298 | -0.1176 | -0.0924 [-0.1004, -0.0841] | -0.0252 [-0.0303, -0.0194] | 21% |
| CVaR95 loss, × largest capital | 0.1157 | 0.0979 | -0.0177 | -0.0156 [-0.0169, -0.0142] | -0.0021 [-0.0028, -0.0013] | 12% |
| serial heavy-loss share | 4.05% | 0.00% | -4.05% | -2.24% [-2.38%, -2.10%] | -1.81% [-1.94%, -1.71%] | 45% |
| mean net PnL, × median capital | -0.0033 | -0.0015 | +0.0017 | +0.0029 [+0.0003, +0.0057] | -0.0012 [-0.0037, +0.0015] | -66% |
| orders cut (episode weights) | 23.5% | 58.1% | | chance 51.8% | | |
| net PnL, $M | -0.05 | -0.02 | | chance 1.57 | | |

### c: stop + capital cap after a reach or a loss — chance within traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0237 | -0.0047 | -0.0036 [-0.0050, -0.0025] | -0.0011 [-0.0018, -0.0005] | 24% |
| CVaR95 loss, × median capital | 0.3100 | 0.2356 | -0.0745 | -0.0503 [-0.0810, -0.0290] | -0.0241 [-0.0376, -0.0127] | 32% |
| CVaR95 loss, USD | 22,775 | 18,534 | -4,241 | -3,549 [-4,798, -2,488] | -692 [-1,529, -50] | 16% |
| mean loss, USD | 1,209 | 989 | -220 | -185 [-248, -132] | -35 [-77, -3] | 16% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.1911 | -0.0563 | -0.0402 [-0.0458, -0.0349] | -0.0161 [-0.0213, -0.0106] | 29% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1110 | -0.0046 | -0.0045 [-0.0052, -0.0039] | -0.0002 [-0.0005, +0.0002] | 4% |
| serial heavy-loss share | 4.05% | 3.53% | -0.52% | -0.60% [-0.67%, -0.54%] | +0.08% [+0.04%, +0.13%] | -15% |
| mean net PnL, × median capital | -0.0033 | -0.0012 | +0.0021 | +0.0004 [-0.0026, +0.0028] | +0.0017 [+0.0001, +0.0043] | 79% |
| orders cut (episode weights) | 23.5% | 32.2% | | chance 31.7% | | |
| net PnL, $M | -0.05 | 1.18 | | chance 1.01 | | |

### c: stop + capital cap after a reach or a loss — chance global traders

| Metric | b | Rule | Rule − b | Chance − b [95% CI] | Rule − chance [95% CI] | Selected share |
|---|---|---|---|---|---|---|
| mean loss, × median capital | 0.0284 | 0.0237 | -0.0047 | -0.0025 [-0.0035, -0.0015] | -0.0021 [-0.0035, -0.0009] | 46% |
| CVaR95 loss, × median capital | 0.3100 | 0.2356 | -0.0745 | -0.0341 [-0.0535, -0.0149] | -0.0403 [-0.0676, -0.0175] | 54% |
| CVaR95 loss, USD | 22,775 | 18,534 | -4,241 | -2,522 [-3,300, -1,865] | -1,720 [-3,085, -340] | 41% |
| mean loss, USD | 1,209 | 989 | -220 | -132 [-172, -99] | -88 [-156, -19] | 40% |
| CVaR95 loss, × median capital, winsorised at 2 | 0.2474 | 0.1911 | -0.0563 | -0.0276 [-0.0304, -0.0244] | -0.0287 [-0.0361, -0.0207] | 51% |
| CVaR95 loss, × largest capital | 0.1157 | 0.1110 | -0.0046 | -0.0061 [-0.0068, -0.0056] | +0.0015 [+0.0008, +0.0023] | -32% |
| serial heavy-loss share | 4.05% | 3.53% | -0.52% | -0.50% [-0.54%, -0.45%] | -0.02% [-0.09%, +0.06%] | 4% |
| mean net PnL, × median capital | -0.0033 | -0.0012 | +0.0021 | -0.0005 [-0.0036, +0.0015] | +0.0026 [+0.0002, +0.0059] | 124% |
| orders cut (episode weights) | 23.5% | 32.2% | | chance 28.3% | | |
| net PnL, $M | -0.05 | 1.18 | | chance -0.81 | | |

