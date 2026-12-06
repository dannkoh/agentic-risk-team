# Final test: monitoring agent with episodic memory, January-August 2026

Scored: every 2026 episode of a stratified trader sample (returning traders also traded in 2025; new traders did not). Memory: episodes starting in 2025. Model: Qwen (thinking off). Episodes weighted min(1, 10/trader episodes); 95% intervals from 200 paired whole-trader bootstrap draws.

## All traders: 2147 episodes, 550 traders (no monitor: $2,506,269 collateral lost, 896 liquidations, weighted)

| Arm | Liquidations avoided | Collateral lost (% of no monitor) | Exposure removed | Collateral lost vs rule (pp) | Liquidations avoided vs rule (pp) | Exposure removed vs rule (pp) | Net P&L vs rule (USD) |
|---|---|---|---|---|---|---|---|
| No monitor | 0.0% [0.0, 0.0] | 100.0% [100.0, 100.0] | 0.0% [0.0, 0.0] | | | | |
| Rule-based monitor (gamma 0.05, 120 min) | 67.2% [53.5, 79.6] | 90.6% [78.6, 96.4] | 15.0% [7.1, 26.6] | | | | |
| Agent, memory: none | 66.9% [53.3, 79.3] | 90.9% [79.9, 96.4] | 15.2% [7.2, 26.7] | +0.4 [-0.0, 1.3] | -0.2 [-0.6, 0.0] | +0.2 [0.0, 0.5] | -10,829 [-30,525, +552] |
| Agent, memory: raw | 67.2% [53.5, 79.6] | 90.6% [78.8, 96.4] | 14.9% [7.1, 26.5] | +0.0 [-0.1, 0.2] | +0.0 [0.0, 0.0] | -0.1 [-0.2, -0.0] | -107 [-3,460, +2,736] |
| Agent, memory: reflected | 67.1% [53.5, 79.5] | 90.7% [78.8, 96.4] | 14.9% [7.1, 26.5] | +0.1 [0.0, 0.2] | -0.1 [-0.4, 0.0] | -0.1 [-0.2, -0.0] | +2,483 [-794, +8,760] |

## Returning traders: 1630 episodes, 350 traders (no monitor: $2,296,980 collateral lost, 617 liquidations, weighted)

| Arm | Liquidations avoided | Collateral lost (% of no monitor) | Exposure removed | Collateral lost vs rule (pp) | Liquidations avoided vs rule (pp) | Exposure removed vs rule (pp) | Net P&L vs rule (USD) |
|---|---|---|---|---|---|---|---|
| No monitor | 0.0% [0.0, 0.0] | 100.0% [100.0, 100.0] | 0.0% [0.0, 0.0] | | | | |
| Rule-based monitor (gamma 0.05, 120 min) | 77.3% [70.1, 84.5] | 91.7% [79.1, 97.5] | 15.1% [6.9, 27.1] | | | | |
| Agent, memory: none | 77.1% [70.0, 83.8] | 92.0% [80.3, 97.5] | 15.3% [7.1, 27.2] | +0.3 [-0.1, 1.2] | -0.2 [-0.6, 0.0] | +0.2 [-0.0, 0.5] | -9,766 [-29,804, +1,370] |
| Agent, memory: raw | 77.3% [70.1, 84.5] | 91.7% [79.3, 97.6] | 15.1% [6.9, 27.0] | +0.0 [-0.1, 0.2] | +0.0 [0.0, 0.0] | -0.1 [-0.2, -0.0] | -286 [-3,468, +2,537] |
| Agent, memory: reflected | 77.1% [70.0, 83.8] | 91.8% [79.3, 97.6] | 15.1% [6.9, 27.0] | +0.1 [0.0, 0.3] | -0.2 [-0.6, 0.0] | -0.1 [-0.2, -0.0] | +2,392 [-791, +8,626] |

## New traders: 517 episodes, 200 traders (no monitor: $209,289 collateral lost, 279 liquidations, weighted)

| Arm | Liquidations avoided | Collateral lost (% of no monitor) | Exposure removed | Collateral lost vs rule (pp) | Liquidations avoided vs rule (pp) | Exposure removed vs rule (pp) | Net P&L vs rule (USD) |
|---|---|---|---|---|---|---|---|
| No monitor | 0.0% [0.0, 0.0] | 100.0% [100.0, 100.0] | 0.0% [0.0, 0.0] | | | | |
| Rule-based monitor (gamma 0.05, 120 min) | 44.8% [29.2, 70.0] | 78.1% [65.8, 89.6] | 12.6% [6.2, 23.5] | | | | |
| Agent, memory: none | 44.5% [29.2, 69.7] | 79.2% [66.5, 90.0] | 12.9% [6.4, 23.6] | +1.1 [-0.0, 3.3] | -0.4 [-1.6, 0.0] | +0.3 [-0.2, 1.6] | -1,063 [-3,296, +93] |
| Agent, memory: raw | 44.8% [29.2, 70.0] | 78.1% [65.7, 89.5] | 12.5% [6.1, 23.4] | -0.1 [-0.2, 0.1] | +0.0 [0.0, 0.0] | -0.0 [-0.1, -0.0] | +179 [-83, +573] |
| Agent, memory: reflected | 44.8% [29.2, 70.0] | 78.1% [65.7, 89.6] | 12.5% [6.0, 23.3] | -0.0 [-0.1, 0.1] | +0.0 [0.0, 0.0] | -0.1 [-0.4, -0.0] | +90 [-64, +232] |

## Agent decisions

| Arm | Calls | Status | Actions | Rule -> agent | Qwen requests | Tokens in / out |
|---|---|---|---|---|---|---|
| none | 3517 | {'screened': 115574, 'ok': 3468, 'UsageLimitExceeded': 49} | {'reduce': 3430, 'continue': 1218, 'close': 78} | {'close->close': 41, 'continue->close': 17, 'continue->continue': 1073, 'reduce->close': 20, 'reduce->continue': 145, 'reduce->reduce': 3430} | 10,244 | 13,103,123 / 960,506 |
| raw | 3590 | {'ok': 3590, 'screened': 115543} | {'reduce': 3330, 'continue': 1558, 'close': 50} | {'close->close': 41, 'continue->close': 8, 'continue->continue': 1142, 'reduce->close': 1, 'reduce->continue': 416, 'reduce->reduce': 3330} | 19,175 | 41,214,368 / 2,281,459 |
| reflected | 3594 | {'screened': 115523, 'ok': 3594} | {'reduce': 3349, 'continue': 1562, 'close': 53} | {'close->close': 41, 'continue->close': 11, 'continue->continue': 1163, 'reduce->close': 1, 'reduce->continue': 399, 'reduce->reduce': 3349} | 19,117 | 42,103,366 / 2,271,084 |
