## Sanity (episode weights cap each trader at 10 episodes)

| Arm | Reached | Mean depth past line | p99 max drawdown | Orders cut |
|---|---|---|---|---|
| a: as traded | 14.93% | 2.72% | 82.2% | 0.0% |
| b: stop + lock (recorded capital) | 14.93% | 0.10% | 12.0% | 23.5% |

## Main arms (all 29,672 traders, trader-equal; 95% trader-bootstrap intervals, 200 draws)

| Arm | Mean trader loss, USD | CVaR95 trader loss, USD | Mean loss, × median capital | CVaR95 loss, × median capital | CVaR95 worst 30-day loss, × median capital | Serial blow-up share | Serial heavy-loss share | Total loss, $M | Net PnL, $M | Mean net PnL, × median capital |
|---|---|---|---|---|---|---|---|---|---|---|
| a: as traded | 1,816 [1,562, 2,081] | 34,557 [29,517, 39,775] | 0.0459 [0.0415, 0.0499] | 0.626 [0.545, 0.705] | 0.580 [0.502, 0.656] | 6.52% [6.26%, 6.80%] | 5.01% [4.80%, 5.26%] | 53.89 | 1.82 | +0.0067 |
| b: stop + lock (recorded capital) | 1,209 [1,044, 1,392] | 22,775 [19,501, 26,503] | 0.0284 [0.0255, 0.0317] | 0.310 [0.252, 0.376] | 0.264 [0.207, 0.330] | 6.52% [6.26%, 6.80%] | 4.05% [3.84%, 4.29%] | 35.89 | -0.05 | -0.0033 |
| c: stop + capital cap after a reach or a loss | 989 [873, 1,150] | 18,534 [16,286, 21,770] | 0.0237 [0.0211, 0.0268] | 0.236 [0.186, 0.292] | 0.197 [0.149, 0.251] | 7.71% [7.40%, 8.03%] | 3.53% [3.32%, 3.76%] | 29.36 | 1.18 | -0.0012 |
| c′: stop + capital cap after a reach only | 1,007 [889, 1,155] | 18,860 [16,520, 21,791] | 0.0247 [0.0221, 0.0278] | 0.249 [0.199, 0.304] | 0.208 [0.158, 0.262] | 7.44% [7.14%, 7.74%] | 3.67% [3.46%, 3.91%] | 29.89 | 2.50 | -0.0016 |
| d: stop + cool-off 24h after a blow-up | 1,209 [1,043, 1,391] | 22,764 [19,501, 26,483] | 0.0283 [0.0255, 0.0316] | 0.309 [0.252, 0.376] | 0.263 [0.207, 0.329] | 6.51% [6.26%, 6.79%] | 4.05% [3.84%, 4.29%] | 35.86 | -0.04 | -0.0032 |
| d: stop + cool-off 72h after a blow-up | 1,054 [914, 1,242] | 19,804 [17,121, 23,500] | 0.0261 [0.0232, 0.0293] | 0.277 [0.220, 0.343] | 0.239 [0.183, 0.304] | 5.35% [5.12%, 5.60%] | 3.27% [3.09%, 3.49%] | 31.27 | 2.07 | -0.0023 |
| d: stop + cool-off 7d after a blow-up | 971 [847, 1,127] | 18,238 [15,792, 21,346] | 0.0244 [0.0215, 0.0277] | 0.254 [0.196, 0.320] | 0.221 [0.166, 0.287] | 4.18% [3.98%, 4.41%] | 2.54% [2.37%, 2.74%] | 28.81 | 1.22 | -0.0016 |
| e: stop + 30-day loss budget β=0.1 | 1,147 [993, 1,312] | 21,552 [18,538, 24,944] | 0.0270 [0.0240, 0.0302] | 0.283 [0.225, 0.348] | 0.243 [0.185, 0.308] | 6.24% [6.01%, 6.52%] | 3.83% [3.62%, 4.06%] | 34.02 | 0.33 | -0.0028 |
| e: stop + 30-day loss budget β=0.25 | 1,196 [1,039, 1,366] | 22,502 [19,451, 25,991] | 0.0282 [0.0253, 0.0315] | 0.305 [0.249, 0.373] | 0.260 [0.203, 0.327] | 6.51% [6.26%, 6.79%] | 4.04% [3.84%, 4.29%] | 35.48 | 0.01 | -0.0033 |
| c + d: capital cap after a reach or a loss + cool-off 7d | 812 [726, 927] | 15,172 [13,478, 17,450] | 0.0213 [0.0188, 0.0243] | 0.208 [0.159, 0.262] | 0.182 [0.133, 0.234] | 4.98% [4.76%, 5.23%] | 2.15% [2.00%, 2.33%] | 24.08 | 2.40 | -0.0024 |
| d*: stop + event-timed cool-off 24h (extension) | 1,193 [1,013, 1,370] | 22,514 [18,997, 26,114] | 0.0277 [0.0247, 0.0310] | 0.302 [0.242, 0.367] | 0.258 [0.200, 0.322] | 6.52% [6.26%, 6.80%] | 4.05% [3.84%, 4.29%] | 35.41 | -0.16 | -0.0028 |
| d*: stop + event-timed cool-off 72h (extension) | 1,176 [1,000, 1,361] | 22,207 [18,686, 25,891] | 0.0272 [0.0242, 0.0304] | 0.296 [0.239, 0.363] | 0.255 [0.199, 0.320] | 6.15% [5.90%, 6.44%] | 3.70% [3.51%, 3.92%] | 34.90 | -0.19 | -0.0025 |
| d*: stop + event-timed cool-off 7d (extension) | 1,097 [954, 1,284] | 20,706 [17,808, 24,499] | 0.0259 [0.0228, 0.0292] | 0.279 [0.219, 0.345] | 0.242 [0.183, 0.308] | 5.38% [5.12%, 5.66%] | 3.06% [2.88%, 3.28%] | 32.55 | -0.54 | -0.0021 |
| bound: stop + no episode after the first blow-up | 549 [489, 626] | 10,285 [9,098, 11,824] | 0.0175 [0.0151, 0.0205] | 0.173 [0.126, 0.228] | 0.170 [0.123, 0.225] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 16.28 | -0.02 | -0.0015 |

## Interference (episode weights cap each trader at 10 episodes)

| Arm | Episodes blocked (count) | Episodes blocked (weighted) | Traders with a blocked episode | Episodes with capital capped | Orders cut (weighted) | Reached the line (weighted) | Blow-up rate (weighted) | Heavy-loss rate (weighted) |
|---|---|---|---|---|---|---|---|---|
| a: as traded | 0 | 0.00% | 0.00% | 0 | 0.00% | 14.93% | 28.09% | 20.80% |
| b: stop + lock (recorded capital) | 0 | 0.00% | 0.00% | 0 | 23.53% | 14.93% | 28.09% | 15.96% |
| c: stop + capital cap after a reach or a loss | 0 | 0.00% | 0.00% | 10,145 | 32.22% | 19.22% | 30.81% | 14.33% |
| c′: stop + capital cap after a reach only | 0 | 0.00% | 0.00% | 4,365 | 29.98% | 17.94% | 30.06% | 14.87% |
| d: stop + cool-off 24h after a blow-up | 30 | 0.05% | 0.10% | 0 | 23.59% | 14.91% | 28.07% | 15.95% |
| d: stop + cool-off 72h after a blow-up | 2,683 | 4.59% | 5.94% | 0 | 32.50% | 14.27% | 25.72% | 14.09% |
| d: stop + cool-off 7d after a blow-up | 4,732 | 8.12% | 8.36% | 0 | 38.01% | 13.75% | 23.95% | 12.69% |
| e: stop + 30-day loss budget β=0.1 | 1,271 | 1.95% | 2.06% | 0 | 26.46% | 14.59% | 27.35% | 15.47% |
| e: stop + 30-day loss budget β=0.25 | 133 | 0.17% | 0.26% | 0 | 24.03% | 14.90% | 28.04% | 15.92% |
| c + d: capital cap after a reach or a loss + cool-off 7d | 5,279 | 9.06% | 8.77% | 6,954 | 43.57% | 16.15% | 25.33% | 11.56% |
| d*: stop + event-timed cool-off 24h (extension) | 0 | 0.00% | 0.00% | 0 | 30.47% | 14.44% | 28.09% | 15.96% |
| d*: stop + event-timed cool-off 72h (extension) | 938 | 1.58% | 2.48% | 0 | 34.28% | 14.16% | 27.21% | 15.17% |
| d*: stop + event-timed cool-off 7d (extension) | 2,742 | 4.57% | 5.38% | 0 | 39.23% | 13.77% | 25.67% | 13.85% |
| bound: stop + no episode after the first blow-up | 14,401 | 24.42% | 12.65% | 0 | 58.13% | 10.85% | 16.97% | 8.00% |

## Paired differences against b, all traders (arm minus b; 95% trader-bootstrap intervals)

| Arm | Δ mean loss, USD | Δ CVaR95 loss, USD | CVaR95 USD, relative | Δ mean loss, × capital | Δ CVaR95 loss, × capital | CVaR95 × capital, relative | Δ CVaR95 worst 30-day, × capital | Δ serial blow-up share | Δ serial heavy-loss share | Δ mean net PnL, × capital |
|---|---|---|---|---|---|---|---|---|---|---|
| a: as traded | 607 [462, 779] | 11,782 [8,884, 15,220] | +52% [+38%, +67%] | 0.0175 [0.0149, 0.0196] | 0.316 [0.263, 0.357] | +102% [+79%, +126%] | 0.315 [0.265, 0.358] | +0.00% [+0.00%, +0.00%] | +0.96% [+0.85%, +1.07%] | 0.0100 [-0.0010, 0.0268] |
| c: stop + capital cap after a reach or a loss | -220 [-315, -139] | -4,241 [-6,136, -2,607] | -19% [-25%, -12%] | -0.0047 [-0.0064, -0.0037] | -0.074 [-0.107, -0.054] | -24% [-33%, -18%] | -0.067 [-0.101, -0.047] | +1.20% [+1.08%, +1.31%] | -0.52% [-0.60%, -0.45%] | 0.0021 [0.0010, 0.0037] |
| c′: stop + capital cap after a reach only | -202 [-288, -121] | -3,916 [-5,619, -2,315] | -17% [-23%, -11%] | -0.0037 [-0.0054, -0.0027] | -0.061 [-0.095, -0.040] | -20% [-28%, -13%] | -0.057 [-0.091, -0.036] | +0.93% [+0.83%, +1.02%] | -0.38% [-0.44%, -0.30%] | 0.0017 [0.0006, 0.0033] |
| d: stop + cool-off 24h after a blow-up | -1 [-2, -0] | -12 [-38, -0] | -0% [-0%, -0%] | -0.0001 [-0.0002, -0.0000] | -0.001 [-0.004, -0.000] | -0% [-1%, -0%] | -0.001 [-0.004, 0.000] | -0.01% [-0.02%, +0.00%] | +0.00% [+0.00%, +0.00%] | 0.0000 [-0.0000, 0.0002] |
| d: stop + cool-off 72h after a blow-up | -156 [-227, -98] | -2,972 [-4,397, -1,815] | -13% [-18%, -9%] | -0.0023 [-0.0028, -0.0019] | -0.033 [-0.042, -0.026] | -11% [-15%, -8%] | -0.026 [-0.035, -0.020] | -1.17% [-1.31%, -1.04%] | -0.78% [-0.88%, -0.68%] | 0.0010 [0.0005, 0.0016] |
| d: stop + cool-off 7d after a blow-up | -238 [-307, -172] | -4,538 [-5,928, -3,228] | -20% [-24%, -15%] | -0.0040 [-0.0047, -0.0035] | -0.056 [-0.070, -0.047] | -18% [-24%, -14%] | -0.043 [-0.056, -0.034] | -2.34% [-2.52%, -2.15%] | -1.51% [-1.63%, -1.36%] | 0.0017 [0.0011, 0.0025] |
| e: stop + 30-day loss budget β=0.1 | -63 [-96, -40] | -1,223 [-1,885, -762] | -5% [-8%, -4%] | -0.0014 [-0.0017, -0.0011] | -0.027 [-0.032, -0.022] | -9% [-11%, -7%] | -0.022 [-0.027, -0.017] | -0.27% [-0.34%, -0.21%] | -0.22% [-0.28%, -0.16%] | 0.0005 [0.0001, 0.0009] |
| e: stop + 30-day loss budget β=0.25 | -14 [-35, -2] | -273 [-691, -32] | -1% [-3%, -0%] | -0.0002 [-0.0004, -0.0001] | -0.005 [-0.008, -0.002] | -1% [-3%, -1%] | -0.004 [-0.007, -0.002] | -0.01% [-0.02%, +0.00%] | -0.01% [-0.02%, +0.00%] | -0.0000 [-0.0004, 0.0002] |
| c + d: capital cap after a reach or a loss + cool-off 7d | -398 [-502, -296] | -7,603 [-9,696, -5,543] | -33% [-39%, -27%] | -0.0071 [-0.0089, -0.0060] | -0.102 [-0.137, -0.081] | -33% [-42%, -26%] | -0.083 [-0.117, -0.063] | -1.54% [-1.71%, -1.34%] | -1.90% [-2.03%, -1.75%] | 0.0009 [-0.0034, 0.0039] |
| d*: stop + event-timed cool-off 24h (extension) | -16 [-34, 6] | -262 [-621, 168] | -1% [-3%, +1%] | -0.0007 [-0.0009, -0.0006] | -0.008 [-0.011, -0.006] | -3% [-4%, -2%] | -0.006 [-0.009, -0.003] | +0.00% [+0.00%, +0.00%] | +0.00% [+0.00%, +0.00%] | 0.0005 [0.0004, 0.0007] |
| d*: stop + event-timed cool-off 72h (extension) | -33 [-58, -0] | -568 [-1,052, 91] | -2% [-5%, +0%] | -0.0013 [-0.0015, -0.0010] | -0.014 [-0.018, -0.010] | -5% [-6%, -3%] | -0.009 [-0.013, -0.005] | -0.36% [-0.42%, -0.30%] | -0.35% [-0.41%, -0.28%] | 0.0008 [0.0005, 0.0011] |
| d*: stop + event-timed cool-off 7d (extension) | -113 [-170, -48] | -2,069 [-3,231, -789] | -9% [-13%, -4%] | -0.0025 [-0.0028, -0.0022] | -0.031 [-0.036, -0.025] | -10% [-13%, -7%] | -0.022 [-0.027, -0.017] | -1.14% [-1.26%, -1.01%] | -0.99% [-1.09%, -0.87%] | 0.0012 [0.0007, 0.0015] |
| bound: stop + no episode after the first blow-up | -661 [-808, -517] | -12,490 [-15,398, -9,668] | -55% [-61%, -47%] | -0.0109 [-0.0126, -0.0098] | -0.137 [-0.171, -0.115] | -44% [-54%, -37%] | -0.095 [-0.129, -0.074] | -6.52% [-6.80%, -6.26%] | -4.05% [-4.29%, -3.84%] | 0.0017 [-0.0027, 0.0049] |

## Paired differences against b, traders with 2 or more development episodes (6,780) (arm minus b; 95% trader-bootstrap intervals)

| Arm | Δ mean loss, USD | Δ CVaR95 loss, USD | CVaR95 USD, relative | Δ mean loss, × capital | Δ CVaR95 loss, × capital | CVaR95 × capital, relative | Δ CVaR95 worst 30-day, × capital | Δ serial blow-up share | Δ serial heavy-loss share | Δ mean net PnL, × capital |
|---|---|---|---|---|---|---|---|---|---|---|
| a: as traded | 2,000 [1,405, 2,648] | 35,244 [23,602, 47,939] | +47% [+33%, +64%] | 0.0473 [0.0368, 0.0564] | 0.585 [0.387, 0.755] | +73% [+41%, +104%] | 0.577 [0.379, 0.735] | +0.00% [+0.00%, +0.00%] | +4.22% [+3.70%, +4.67%] | 0.0410 [-0.0025, 0.1129] |
| c: stop + capital cap after a reach or a loss | -963 [-1,362, -602] | -16,063 [-23,738, -9,349] | -21% [-29%, -13%] | -0.0205 [-0.0278, -0.0161] | -0.246 [-0.386, -0.159] | -30% [-45%, -20%] | -0.237 [-0.381, -0.151] | +5.24% [+4.73%, +5.77%] | -2.29% [-2.61%, -1.95%] | 0.0092 [0.0043, 0.0163] |
| c′: stop + capital cap after a reach only | -884 [-1,245, -536] | -15,234 [-22,784, -8,396] | -20% [-27%, -12%] | -0.0164 [-0.0237, -0.0120] | -0.210 [-0.354, -0.120] | -26% [-40%, -15%] | -0.209 [-0.353, -0.122] | +4.06% [+3.64%, +4.49%] | -1.65% [-1.88%, -1.31%] | 0.0075 [0.0026, 0.0144] |
| d: stop + cool-off 24h after a blow-up | -4 [-10, -1] | -1 [-9, 0] | -0% [-0%, +0%] | -0.0004 [-0.0010, -0.0000] | -0.004 [-0.016, 0.000] | -1% [-2%, +0%] | -0.004 [-0.017, 0.000] | -0.03% [-0.07%, +0.00%] | +0.00% [+0.00%, +0.00%] | 0.0002 [-0.0001, 0.0009] |
| d: stop + cool-off 72h after a blow-up | -682 [-977, -434] | -10,950 [-16,906, -5,944] | -15% [-21%, -9%] | -0.0101 [-0.0123, -0.0085] | -0.093 [-0.126, -0.066] | -12% [-18%, -8%] | -0.079 [-0.114, -0.054] | -5.13% [-5.69%, -4.56%] | -3.39% [-3.85%, -2.98%] | 0.0043 [0.0022, 0.0069] |
| d: stop + cool-off 7d after a blow-up | -1,043 [-1,355, -764] | -16,788 [-23,174, -11,330] | -22% [-27%, -16%] | -0.0174 [-0.0204, -0.0152] | -0.154 [-0.211, -0.115] | -19% [-29%, -13%] | -0.133 [-0.191, -0.096] | -10.24% [-10.94%, -9.42%] | -6.61% [-7.13%, -5.94%] | 0.0076 [0.0050, 0.0109] |
| e: stop + 30-day loss budget β=0.1 | -275 [-420, -173] | -4,706 [-7,539, -2,686] | -6% [-9%, -4%] | -0.0061 [-0.0073, -0.0050] | -0.080 [-0.097, -0.058] | -10% [-15%, -6%] | -0.068 [-0.086, -0.050] | -1.19% [-1.46%, -0.93%] | -0.94% [-1.21%, -0.68%] | 0.0023 [0.0003, 0.0041] |
| e: stop + 30-day loss budget β=0.25 | -60 [-154, -7] | -1,141 [-3,021, -92] | -2% [-4%, -0%] | -0.0010 [-0.0017, -0.0005] | -0.019 [-0.033, -0.008] | -2% [-5%, -1%] | -0.018 [-0.031, -0.008] | -0.03% [-0.07%, +0.00%] | -0.03% [-0.07%, +0.00%] | -0.0002 [-0.0016, 0.0009] |
| c + d: capital cap after a reach or a loss + cool-off 7d | -1,741 [-2,212, -1,295] | -28,363 [-37,431, -19,390] | -38% [-46%, -29%] | -0.0310 [-0.0383, -0.0263] | -0.301 [-0.450, -0.216] | -37% [-54%, -26%] | -0.275 [-0.426, -0.189] | -6.74% [-7.47%, -5.89%] | -8.30% [-8.82%, -7.64%] | 0.0041 [-0.0149, 0.0173] |
| d*: stop + event-timed cool-off 24h (extension) | -74 [-153, 16] | -596 [-2,053, 1,081] | -1% [-3%, +1%] | -0.0027 [-0.0034, -0.0020] | -0.020 [-0.033, -0.008] | -2% [-4%, -1%] | -0.015 [-0.027, -0.003] | +0.00% [+0.00%, +0.00%] | +0.00% [+0.00%, +0.00%] | 0.0019 [0.0013, 0.0028] |
| d*: stop + event-timed cool-off 72h (extension) | -147 [-257, 4] | -1,412 [-3,593, 1,530] | -2% [-5%, +2%] | -0.0050 [-0.0060, -0.0040] | -0.029 [-0.044, -0.011] | -4% [-6%, -1%] | -0.019 [-0.034, -0.003] | -1.59% [-1.87%, -1.34%] | -1.53% [-1.80%, -1.24%] | 0.0031 [0.0019, 0.0043] |
| d*: stop + event-timed cool-off 7d (extension) | -486 [-734, -220] | -6,795 [-11,817, -1,432] | -9% [-15%, -2%] | -0.0103 [-0.0116, -0.0090] | -0.074 [-0.096, -0.050] | -9% [-15%, -6%] | -0.060 [-0.084, -0.038] | -4.99% [-5.53%, -4.46%] | -4.34% [-4.74%, -3.85%] | 0.0048 [0.0031, 0.0064] |
| bound: stop + no episode after the first blow-up | -2,891 [-3,516, -2,241] | -46,219 [-58,655, -33,514] | -62% [-69%, -52%] | -0.0479 [-0.0549, -0.0428] | -0.388 [-0.529, -0.298] | -48% [-65%, -37%] | -0.312 [-0.462, -0.222] | -28.53% [-29.58%, -27.38%] | -17.71% [-18.66%, -16.72%] | 0.0076 [-0.0118, 0.0213] |

| Arm (traders with ≥2 episodes) | Mean loss, × capital | CVaR95 loss, × capital | Serial blow-up share | Serial heavy-loss share |
|---|---|---|---|---|
| a: as traded | 0.1393 | 1.390 | 28.53% | 21.93% |
| b: stop + lock (recorded capital) | 0.0920 | 0.806 | 28.53% | 17.71% |
| c: stop + capital cap after a reach or a loss | 0.0714 | 0.560 | 33.76% | 15.43% |
| c′: stop + capital cap after a reach only | 0.0756 | 0.595 | 32.58% | 16.06% |
| d: stop + cool-off 24h after a blow-up | 0.0916 | 0.801 | 28.50% | 17.71% |
| d: stop + cool-off 72h after a blow-up | 0.0819 | 0.713 | 23.39% | 14.32% |
| d: stop + cool-off 7d after a blow-up | 0.0746 | 0.651 | 18.29% | 11.11% |
| e: stop + 30-day loss budget β=0.1 | 0.0859 | 0.726 | 27.33% | 16.77% |
| e: stop + 30-day loss budget β=0.25 | 0.0909 | 0.786 | 28.50% | 17.68% |
| c + d: capital cap after a reach or a loss + cool-off 7d | 0.0610 | 0.505 | 21.78% | 9.41% |
| d*: stop + event-timed cool-off 24h (extension) | 0.0893 | 0.786 | 28.53% | 17.71% |
| d*: stop + event-timed cool-off 72h (extension) | 0.0870 | 0.777 | 26.93% | 16.18% |
| d*: stop + event-timed cool-off 7d (extension) | 0.0816 | 0.732 | 23.54% | 13.38% |
| bound: stop + no episode after the first blow-up | 0.0441 | 0.418 | 0.00% | 0.00% |

## Wallet-budget sensitivity (all with the per-episode stop)

| Variant | Episodes blocked | Mean loss, × capital | CVaR95 loss, × capital | Δ CVaR95 vs b, × capital [95% CI] | Serial blow-up share | Orders cut | Net PnL, $M |
|---|---|---|---|---|---|---|---|
| β=0.1, gross trailing loss, causal median capital | 1,271 | 0.0270 | 0.283 | -0.027 [-0.032, -0.022] | 6.24% | 26.46% | 0.33 |
| β=0.1, gross trailing loss, full median capital | 1,324 | 0.0269 | 0.279 | -0.031 [-0.038, -0.025] | 6.26% | 26.50% | 0.38 |
| β=0.1, net trailing loss, causal median capital | 948 | 0.0273 | 0.288 | -0.022 [-0.027, -0.018] | 6.32% | 25.73% | 0.02 |
| β=0.1, net trailing loss, full median capital | 1,014 | 0.0271 | 0.284 | -0.026 [-0.033, -0.021] | 6.33% | 25.99% | 0.44 |
| β=0.25, gross trailing loss, causal median capital | 133 | 0.0282 | 0.305 | -0.005 [-0.008, -0.002] | 6.51% | 24.03% | 0.01 |
| β=0.25, gross trailing loss, full median capital | 184 | 0.0280 | 0.302 | -0.008 [-0.012, -0.004] | 6.49% | 24.09% | 0.24 |
| β=0.25, net trailing loss, causal median capital | 103 | 0.0282 | 0.306 | -0.004 [-0.008, -0.002] | 6.51% | 23.96% | 0.02 |
| β=0.25, net trailing loss, full median capital | 164 | 0.0281 | 0.303 | -0.007 [-0.012, -0.004] | 6.49% | 24.04% | 0.24 |

## How much harm lives across episodes

| Measure | a: as traded | b: stop + lock |
|---|---|---|
| Traders with 2+ development episodes | 22.8% | 22.8% |
| Share of USD loss from traders with 2+ episodes | 83.6% | 87.7% |
| Share of USD loss in a trader's 2nd or later development episode | 70.2% | 75.7% |
| Share of USD loss outside each trader's single worst episode | 24.9% | 32.5% |
| Same, among the top 5% of traders by loss in USD | 25.2% | 33.3% |
| Same, among the top 5% of traders by loss in × median capital | 13.4% | 29.0% |
| Top 5% by loss × capital: share with 2+ episodes | 69.7% | 96.4% |
| Top 5% by loss × capital: median episodes per trader | 3 | 6 |
| CVaR95 trader loss, × capital: all episodes | 0.626 | 0.310 |
| CVaR95 trader loss, × capital: worst episode only | 0.552 | 0.233 |
| CVaR95 trader loss, USD: all episodes | 34,557 | 22,775 |
| CVaR95 trader loss, USD: worst episode only | 25,915 | 15,259 |
| Mean trader loss, × capital: all episodes | 0.0459 | 0.0284 |
| Mean trader loss, × capital: worst episode only | 0.0394 | 0.0226 |
| Traders with any blow-up | 29.2% | 29.2% |
| Serial blow-up share (all traders) | 6.5% | 6.5% |
| Serial blow-up share (traders with 2+ episodes) | 28.5% | 28.5% |
| Serial heavy-loss share (all traders) | 5.0% | 4.0% |
| USD loss in episodes whose capital was re-declared higher after a reach or a loss | 25.7% | 28.1% |
| Episodes whose capital was re-declared higher after a reach or a loss | 13.8% | 13.8% |
| USD loss (episodes) in episodes starting within 24h after the end of an earlier blow-up | 0.1% (0.1%) | 0.1% (0.1%) |
| USD loss (episodes) in episodes starting within 72h after the end of an earlier blow-up | 14.1% (5.9%) | 15.1% (5.9%) |
| USD loss (episodes) in episodes starting within 168h after the end of an earlier blow-up | 23.1% (10.8%) | 25.5% (10.8%) |
| USD loss (episodes) in episodes starting within 720h after the end of an earlier blow-up | 39.8% (20.4%) | 43.6% (20.4%) |
| USD loss (episodes) in episodes starting within ever after the end of an earlier blow-up | 49.8% (26.8%) | 54.6% (26.8%) |

## Where the capital cap binds (episodes whose capital the cap lowered)

| Arm | Episodes | Traders | Median capped / recorded | Loss under b, $M | Loss under arm, $M | Net under b, $M | Net under arm, $M | Reached under b | Reached under arm | Losing under b | Losing under arm | Initial-margin rejections b / arm |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cap_loss | 10,145 | 4,078 | 0.42 | 13.86 | 7.33 | -2.82 | -1.59 | 12.8% | 35.9% | 64.4% | 67.6% | 46 / 723 |
| cap_reach | 4,365 | 2,374 | 0.20 | 9.97 | 3.98 | -2.77 | -0.22 | 18.5% | 55.5% | 57.6% | 64.3% | 17 / 405 |

## Robustness of the capital-unit tail (CVaR95 across traders; Δ against b with 95% trader-bootstrap intervals)

| Arm | Median capital, winsorised at 2×: CVaR95 | Δ vs b | relative | Largest recorded capital: CVaR95 | Δ vs b | relative | Median capital, without the 10 most extreme traders: CVaR95 | Δ vs b | relative |
|---|---|---|---|---|---|---|---|---|
| a: as traded | 0.525 | +0.277 [+0.258, +0.300] | +112% [+102%, +122%] | 0.340 | +0.224 [+0.209, +0.240] | +194% [+181%, +207%] | 0.540 | +0.305 [+0.274, +0.331] | +130% [+116%, +141%] |
| b: stop + lock (recorded capital) | 0.247 | +0.000 [+0.000, +0.000] | +0% [+0%, +0%] | 0.116 | +0.000 [+0.000, +0.000] | +0% [+0%, +0%] | 0.235 | +0.000 [+0.000, +0.000] | +0% [+0%, +0%] |
| c: stop + capital cap after a reach or a loss | 0.191 | -0.056 [-0.066, -0.047] | -23% [-26%, -20%] | 0.111 | -0.005 [-0.006, -0.004] | -4% [-5%, -3%] | 0.184 | -0.051 [-0.058, -0.043] | -22% [-24%, -19%] |
| c′: stop + capital cap after a reach only | 0.204 | -0.044 [-0.053, -0.034] | -18% [-21%, -14%] | 0.113 | -0.003 [-0.004, -0.002] | -3% [-3%, -2%] | 0.196 | -0.039 [-0.047, -0.030] | -17% [-20%, -13%] |
| d: stop + cool-off 24h after a blow-up | 0.246 | -0.001 [-0.004, -0.000] | -1% [-2%, -0%] | 0.116 | -0.000 [-0.000, +0.000] | -0% [-0%, +0%] | 0.234 | -0.001 [-0.004, -0.000] | -1% [-2%, -0%] |
| d: stop + cool-off 72h after a blow-up | 0.215 | -0.033 [-0.040, -0.026] | -13% [-16%, -11%] | 0.112 | -0.004 [-0.005, -0.003] | -3% [-4%, -3%] | 0.204 | -0.031 [-0.038, -0.025] | -13% [-16%, -11%] |
| d: stop + cool-off 7d after a blow-up | 0.195 | -0.053 [-0.062, -0.045] | -21% [-24%, -19%] | 0.109 | -0.007 [-0.008, -0.006] | -6% [-7%, -5%] | 0.184 | -0.051 [-0.058, -0.043] | -22% [-24%, -19%] |
| e: stop + 30-day loss budget β=0.1 | 0.221 | -0.027 [-0.032, -0.021] | -11% [-13%, -9%] | 0.111 | -0.005 [-0.005, -0.004] | -4% [-5%, -3%] | 0.208 | -0.027 [-0.032, -0.022] | -11% [-13%, -9%] |
| e: stop + 30-day loss budget β=0.25 | 0.243 | -0.005 [-0.008, -0.002] | -2% [-3%, -1%] | 0.115 | -0.000 [-0.001, -0.000] | -0% [-1%, -0%] | 0.230 | -0.005 [-0.008, -0.002] | -2% [-3%, -1%] |
| c + d: capital cap after a reach or a loss + cool-off 7d | 0.164 | -0.084 [-0.093, -0.074] | -34% [-36%, -31%] | 0.106 | -0.010 [-0.011, -0.009] | -8% [-10%, -8%] | 0.157 | -0.078 [-0.087, -0.069] | -33% [-36%, -31%] |
| d*: stop + event-timed cool-off 24h (extension) | 0.239 | -0.008 [-0.011, -0.006] | -3% [-5%, -2%] | 0.115 | -0.001 [-0.001, -0.001] | -1% [-1%, -1%] | 0.227 | -0.008 [-0.012, -0.006] | -4% [-5%, -3%] |
| d*: stop + event-timed cool-off 72h (extension) | 0.232 | -0.015 [-0.019, -0.012] | -6% [-8%, -5%] | 0.113 | -0.002 [-0.003, -0.002] | -2% [-2%, -1%] | 0.221 | -0.014 [-0.018, -0.010] | -6% [-8%, -4%] |
| d*: stop + event-timed cool-off 7d (extension) | 0.217 | -0.031 [-0.036, -0.025] | -12% [-15%, -10%] | 0.111 | -0.004 [-0.005, -0.004] | -4% [-4%, -3%] | 0.204 | -0.031 [-0.036, -0.025] | -13% [-15%, -11%] |
| bound: stop + no episode after the first blow-up | 0.130 | -0.118 [-0.129, -0.105] | -48% [-50%, -45%] | 0.098 | -0.018 [-0.019, -0.016] | -15% [-17%, -14%] | 0.124 | -0.111 [-0.120, -0.100] | -47% [-49%, -44%] |

## What the blocking arms block (blocked episodes, had they been admitted under b; episode weights)

| Arm | Blocked episodes | Reached the line under b | Reached, admitted episodes | Blow-up under b | Losing under b | Loss avoided, $M | Gains forgone, $M | Net of blocked episodes under b, $M |
|---|---|---|---|---|---|---|---|---|
| d: stop + cool-off 24h after a blow-up | 30 | 25.8% | 14.9% | 41.9% | 46.8% | 0.03 | 0.02 | -0.01 |
| d: stop + cool-off 72h after a blow-up | 2,683 | 14.4% | 15.0% | 51.6% | 62.3% | 4.62 | 2.50 | -2.12 |
| d: stop + cool-off 7d after a blow-up | 4,732 | 14.6% | 15.0% | 51.0% | 62.9% | 7.07 | 5.80 | -1.27 |
| e: stop + 30-day loss budget β=0.1 | 1,271 | 17.2% | 14.9% | 38.1% | 60.7% | 1.86 | 1.48 | -0.38 |
| e: stop + 30-day loss budget β=0.25 | 133 | 14.2% | 14.9% | 31.2% | 54.6% | 0.41 | 0.35 | -0.06 |
| c + d: capital cap after a reach or a loss + cool-off 7d | 5,279 | 14.5% | 15.0% | 48.4% | 61.7% | 7.59 | 6.43 | -1.16 |
| d*: stop + event-timed cool-off 72h (extension) | 938 | 5.7% | 15.1% | 51.4% | 68.1% | 0.59 | 0.34 | -0.25 |
| d*: stop + event-timed cool-off 7d (extension) | 2,742 | 7.3% | 15.3% | 49.5% | 68.1% | 2.06 | 1.48 | -0.57 |
| bound: stop + no episode after the first blow-up | 14,401 | 16.7% | 14.4% | 45.5% | 59.9% | 19.60 | 19.57 | -0.03 |

Increase-count check (replay count equals fill-eligible increase items): {'stop_increases_equal_items': 0.9930913763244632, 'as_traded_increases_equal_items': 0.9879331856017579}
