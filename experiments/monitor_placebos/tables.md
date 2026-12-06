# Generated tables (summarize.py)

## Sanity baselines

| Arm | Metric | Briefing value | Reproduced | Match at the briefing's precision |
|---|---|---|---|---|
| as_traded | reached | 14.93% | 14.928% | yes |
| as_traded | depth | 2.72% | 2.720% | yes |
| as_traded | p99 | 82.2% | 82.25% | yes |
| stop | reached | 14.93% | 14.928% | yes |
| stop | depth | 0.10% | 0.101% | yes |
| stop | p99 | 12.0% | 11.98% | yes |
| stop | orders_cut | 23.5% | 23.53% | yes |

All reproduced: True

## Every arm

| Arm | Reached [95% CI] | Depth past line | p90 dd | p99 dd [95% CI] | Exposure removed | Orders cut | Acted reviews / ep | Reviews / ep | Sold by monitor (share of incr. notional) | Sold by monitor (pooled share) | Sold by monitor (× capital) | Sold by monitor + stop (× capital) | Stopped | Mean return |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| As traded (no stop) | 14.93% [14.61%, 15.22%] | 2.720% | 14.9% | 82.2% [79.7%, 84.6%] | 0.0% | 0.0% | 0.00 | 0.0 | 0.00% | 0.00% | 0.000 | 0.000 | 0.00% | +0.20% |
| Stop + lock only | 14.93% [14.61%, 15.22%] | 0.101% | 10.2% | 12.0% [11.9%, 12.1%] | 49.4% | 23.5% | 0.00 | 0.0 | 0.00% | 0.00% | 0.000 | 0.709 | 14.89% | +0.00% |
| CPPI monitor γ=1%, 120-min reviews | 8.37% [8.10%, 8.62%] | 0.068% | 9.8% | 11.9% [11.8%, 12.1%] | 49.7% | 19.4% | 0.63 | 33.1 | 8.31% | 8.56% | 0.465 | 0.974 | 8.31% | -0.01% |
| CPPI monitor γ=5%, 120-min reviews | 10.43% [10.13%, 10.69%] | 0.074% | 10.0% | 11.9% [11.7%, 12.0%] | 49.9% | 20.8% | 0.45 | 30.4 | 6.54% | 6.41% | 0.367 | 0.895 | 10.35% | +0.01% |
| CPPI monitor γ=20%, 120-min reviews | 13.13% [12.84%, 13.38%] | 0.082% | 10.1% | 11.8% [11.7%, 11.9%] | 49.0% | 22.4% | 0.22 | 26.8 | 3.89% | 3.64% | 0.227 | 0.802 | 13.05% | +0.02% |
| Event-triggered CPPI γ=1% (5-min checks) | 3.07% [2.93%, 3.22%] | 0.035% | 9.0% | 10.7% [10.6%, 10.8%] | 51.1% | 14.6% | 2.61 | 950.3 | 13.01% | 19.32% | 1.377 | 1.671 | 2.98% | -0.09% |
| Event-triggered CPPI γ=5% (5-min checks) | 4.40% [4.23%, 4.58%] | 0.039% | 9.5% | 10.8% [10.7%, 10.9%] | 50.4% | 16.0% | 2.49 | 908.3 | 11.85% | 16.67% | 1.222 | 1.530 | 4.31% | -0.08% |
| Event-triggered CPPI γ=20% (5-min checks) | 6.52% [6.31%, 6.71%] | 0.042% | 9.9% | 10.9% [10.9%, 11.1%] | 49.8% | 18.3% | 2.22 | 846.2 | 10.45% | 13.15% | 1.010 | 1.324 | 6.38% | -0.05% |
| Vol-free cushion, gross ≤ 50× cushion, review every 5 min | 6.36% [6.12%, 6.57%] | 0.044% | 9.8% | 11.0% [10.9%, 11.1%] | 49.4% | 16.6% | 2.75 | 849.1 | 10.83% | 15.33% | 1.231 | 1.532 | 6.22% | -0.06% |
| Size only, gross ≤ 1× capital, review every 5 min | 8.32% [8.08%, 8.55%] | 0.051% | 8.9% | 11.1% [11.0%, 11.2%] | 50.7% | 13.7% | 1.30 | 756.6 | 14.59% | 27.75% | 1.845 | 2.144 | 8.30% | -0.04% |
| Constant trim, keep 0.99 | 10.37% [10.13%, 10.64%] | 0.085% | 10.0% | 12.0% [11.9%, 12.1%] | 58.4% | 21.8% | 31.19 | 31.2 | 10.65% | 5.83% | 0.174 | 0.816 | 10.33% | -0.04% |
| Constant trim, keep 0.97 | 7.58% [7.35%, 7.80%] | 0.076% | 8.1% | 12.0% [11.8%, 12.1%] | 69.7% | 19.9% | 35.83 | 35.8 | 19.27% | 12.76% | 0.366 | 0.970 | 7.55% | -0.16% |
| Constant trim, keep 0.95 | 6.50% [6.27%, 6.70%] | 0.072% | 7.0% | 12.0% [11.8%, 12.1%] | 75.5% | 18.4% | 37.45 | 37.4 | 23.84% | 17.33% | 0.490 | 1.070 | 6.47% | -0.21% |
| Constant trim, keep 0.9 | 5.26% [5.05%, 5.45%] | 0.069% | 5.8% | 12.0% [11.8%, 12.2%] | 82.6% | 16.7% | 39.09 | 39.1 | 30.10% | 24.96% | 0.695 | 1.247 | 5.24% | -0.27% |
| Constant trim, keep 0.8 | 4.18% [4.00%, 4.34%] | 0.063% | 4.7% | 11.8% [11.7%, 12.0%] | 88.7% | 14.7% | 40.37 | 40.4 | 36.08% | 33.41% | 0.940 | 1.458 | 4.16% | -0.30% |
| Constant trim, keep 0.7 | 3.68% [3.51%, 3.84%] | 0.060% | 4.1% | 11.8% [11.6%, 12.0%] | 91.6% | 14.0% | 40.94 | 40.9 | 39.34% | 38.61% | 1.099 | 1.604 | 3.66% | -0.32% |
| Constant trim, keep 0.5 | 3.13% [2.97%, 3.28%] | 0.057% | 3.5% | 11.8% [11.7%, 12.0%] | 94.5% | 12.9% | 41.56 | 41.6 | 43.20% | 45.42% | 1.321 | 1.807 | 3.11% | -0.33% |
| Size only, gross ≤ 3× capital | 14.20% [13.88%, 14.47%] | 0.090% | 10.2% | 11.8% [11.7%, 12.0%] | 49.4% | 22.3% | 0.09 | 25.0 | 1.34% | 2.54% | 0.261 | 0.863 | 14.16% | -0.00% |
| Size only, gross ≤ 2× capital | 13.35% [13.01%, 13.61%] | 0.087% | 10.1% | 11.9% [11.8%, 12.0%] | 46.3% | 20.6% | 0.20 | 25.8 | 2.80% | 6.06% | 0.415 | 0.992 | 13.31% | -0.01% |
| Size only, gross ≤ 1.5× capital | 12.32% [11.99%, 12.58%] | 0.083% | 10.1% | 11.8% [11.7%, 12.0%] | 47.4% | 19.1% | 0.32 | 26.8 | 4.52% | 9.59% | 0.543 | 1.096 | 12.28% | -0.01% |
| Size only, gross ≤ 1× capital | 9.83% [9.58%, 10.09%] | 0.073% | 9.9% | 12.0% [11.8%, 12.1%] | 50.1% | 16.8% | 0.75 | 30.4 | 9.66% | 16.21% | 0.775 | 1.293 | 9.81% | +0.01% |
| Size only, gross ≤ 0.5× capital | 4.48% [4.28%, 4.65%] | 0.060% | 6.2% | 11.8% [11.6%, 12.0%] | 65.0% | 13.5% | 1.22 | 38.6 | 24.65% | 31.58% | 1.184 | 1.667 | 4.45% | -0.15% |
| Random trim, 1× CPPI-5% rate (20 seeds; reached 11.92%–12.13%) | 12.02% [11.76%, 12.26%] | 0.091% | 10.1% | 12.0% [11.9%, 12.1%] | 55.0% | 22.6% | 0.42 | 28.4 | 6.73% | 3.42% | 0.102 | 0.775 | 11.99% | -0.02% |
| Random trim, 2× CPPI-5% rate (5 seeds; reached 10.42%–10.52%) | 10.48% [10.25%, 10.72%] | 0.086% | 10.1% | 12.0% [11.9%, 12.1%] | 60.4% | 21.8% | 0.89 | 30.2 | 10.86% | 6.12% | 0.178 | 0.829 | 10.44% | -0.06% |
| Random trim, 4× CPPI-5% rate (5 seeds; reached 8.87%–8.99%) | 8.92% [8.68%, 9.13%] | 0.082% | 9.2% | 12.0% [11.9%, 12.1%] | 67.2% | 20.8% | 1.87 | 31.7 | 16.06% | 9.96% | 0.288 | 0.918 | 8.89% | -0.13% |
| Random trim, 8× CPPI-5% rate (5 seeds; reached 7.19%–7.32%) | 7.27% [7.05%, 7.48%] | 0.077% | 7.7% | 12.0% [11.9%, 12.1%] | 74.5% | 19.3% | 3.79 | 32.0 | 22.16% | 15.79% | 0.437 | 1.041 | 7.25% | -0.20% |
| Vol-free cushion, gross ≤ 100× cushion | 14.27% [13.95%, 14.54%] | 0.087% | 10.1% | 11.9% [11.7%, 12.0%] | 49.3% | 22.7% | 0.15 | 25.2 | 2.20% | 2.68% | 0.194 | 0.786 | 14.18% | -0.00% |
| Vol-free cushion, gross ≤ 70× cushion | 13.35% [13.05%, 13.62%] | 0.081% | 10.1% | 11.8% [11.7%, 11.9%] | 49.4% | 21.8% | 0.28 | 26.1 | 3.68% | 4.04% | 0.285 | 0.837 | 13.27% | +0.00% |
| Vol-free cushion, gross ≤ 50× cushion | 11.54% [11.24%, 11.78%] | 0.076% | 10.0% | 11.8% [11.7%, 12.0%] | 48.5% | 20.5% | 0.51 | 28.4 | 5.60% | 6.14% | 0.386 | 0.913 | 11.47% | +0.01% |
| Vol-free cushion, gross ≤ 35× cushion | 9.09% [8.83%, 9.32%] | 0.072% | 9.9% | 11.9% [11.8%, 12.0%] | 49.0% | 18.9% | 0.83 | 32.0 | 7.72% | 8.63% | 0.517 | 1.032 | 9.02% | +0.01% |
| Vol-free cushion, gross ≤ 20× cushion | 5.92% [5.72%, 6.11%] | 0.064% | 9.1% | 11.8% [11.7%, 12.0%] | 51.5% | 15.8% | 1.34 | 36.6 | 10.91% | 14.29% | 0.726 | 1.224 | 5.89% | -0.00% |
| CPPI γ=1%, review every 480 min | 12.43% [12.13%, 12.65%] | 0.087% | 10.1% | 12.0% [11.8%, 12.1%] | 50.6% | 22.1% | 0.20 | 6.8 | 3.93% | 3.40% | 0.165 | 0.783 | 12.38% | +0.01% |
| CPPI γ=1%, review every 1106 min | 14.04% [13.74%, 14.31%] | 0.094% | 10.2% | 12.0% [11.8%, 12.1%] | 50.0% | 23.0% | 0.08 | 2.6 | 1.69% | 1.39% | 0.067 | 0.738 | 14.00% | +0.00% |
| CPPI γ=1%, review every 1440 min | 14.19% [13.86%, 14.44%] | 0.096% | 10.2% | 12.0% [11.8%, 12.1%] | 49.6% | 22.9% | 0.06 | 1.9 | 1.39% | 1.38% | 0.059 | 0.734 | 14.15% | +0.01% |
| CPPI γ=1%, review every 2880 min | 14.62% [14.31%, 14.90%] | 0.099% | 10.2% | 12.0% [11.8%, 12.1%] | 49.1% | 23.2% | 0.03 | 0.9 | 0.63% | 0.64% | 0.022 | 0.717 | 14.58% | +0.00% |
| CPPI γ=1%, review every 5760 min | 14.84% [14.52%, 15.14%] | 0.100% | 10.2% | 12.0% [11.9%, 12.1%] | 49.2% | 23.4% | 0.01 | 0.3 | 0.23% | 0.27% | 0.008 | 0.712 | 14.80% | +0.00% |
| CPPI γ=5%, review every 15 min | 5.75% [5.54%, 5.94%] | 0.049% | 9.6% | 11.3% [11.1%, 11.4%] | 50.5% | 17.1% | 1.63 | 292.1 | 10.77% | 13.76% | 0.950 | 1.333 | 5.68% | -0.05% |
| CPPI γ=5%, review every 30 min | 7.04% [6.81%, 7.27%] | 0.059% | 9.8% | 11.6% [11.4%, 11.8%] | 50.5% | 18.3% | 1.12 | 139.7 | 9.71% | 11.53% | 0.750 | 1.183 | 6.96% | -0.04% |
| CPPI γ=5%, review every 60 min | 8.71% [8.47%, 8.96%] | 0.067% | 9.9% | 11.8% [11.6%, 11.9%] | 49.3% | 19.7% | 0.73 | 65.8 | 8.23% | 8.76% | 0.545 | 1.022 | 8.64% | -0.01% |
| CPPI γ=5%, review every 240 min | 12.25% [11.94%, 12.50%] | 0.084% | 10.1% | 12.0% [11.8%, 12.1%] | 49.5% | 22.0% | 0.25 | 13.9 | 4.42% | 4.08% | 0.211 | 0.803 | 12.20% | +0.01% |
| CPPI γ=5%, review every 480 min | 13.63% [13.33%, 13.88%] | 0.091% | 10.1% | 12.0% [11.8%, 12.1%] | 49.6% | 22.7% | 0.12 | 6.3 | 2.48% | 2.13% | 0.108 | 0.750 | 13.60% | +0.01% |
| CPPI γ=5%, review every 960 min | 14.32% [14.01%, 14.57%] | 0.097% | 10.2% | 12.0% [11.8%, 12.1%] | 49.3% | 23.1% | 0.05 | 3.0 | 1.20% | 1.06% | 0.047 | 0.727 | 14.28% | +0.01% |
| CPPI γ=5%, review every 1124 min | 14.51% [14.19%, 14.79%] | 0.098% | 10.2% | 12.0% [11.9%, 12.1%] | 49.2% | 23.2% | 0.04 | 2.5 | 1.02% | 0.68% | 0.041 | 0.727 | 14.46% | +0.01% |
| CPPI γ=5%, review every 1440 min | 14.55% [14.23%, 14.82%] | 0.098% | 10.2% | 12.0% [11.8%, 12.1%] | 49.4% | 23.2% | 0.04 | 1.9 | 0.81% | 0.75% | 0.037 | 0.724 | 14.51% | +0.01% |
| CPPI γ=5%, review every 2880 min | 14.77% [14.44%, 15.05%] | 0.100% | 10.2% | 12.0% [11.9%, 12.1%] | 49.3% | 23.4% | 0.02 | 0.8 | 0.36% | 0.32% | 0.013 | 0.714 | 14.73% | +0.00% |
| CPPI γ=20%, review every 480 min | 14.50% [14.20%, 14.78%] | 0.096% | 10.2% | 12.0% [11.8%, 12.1%] | 49.3% | 23.2% | 0.05 | 6.1 | 1.11% | 1.06% | 0.054 | 0.728 | 14.46% | +0.01% |
| CPPI γ=20%, review every 1224 min | 14.81% [14.50%, 15.10%] | 0.100% | 10.2% | 12.0% [11.8%, 12.1%] | 49.3% | 23.5% | 0.02 | 2.2 | 0.40% | 0.41% | 0.018 | 0.715 | 14.78% | +0.00% |
| CPPI γ=20%, review every 1440 min | 14.82% [14.52%, 15.10%] | 0.100% | 10.2% | 12.0% [11.9%, 12.1%] | 49.2% | 23.4% | 0.02 | 1.9 | 0.35% | 0.31% | 0.019 | 0.717 | 14.78% | +0.00% |
| CPPI γ=20%, review every 2880 min | 14.89% [14.57%, 15.18%] | 0.101% | 10.2% | 12.0% [11.9%, 12.1%] | 49.2% | 23.5% | 0.01 | 0.8 | 0.15% | 0.12% | 0.006 | 0.712 | 14.85% | +0.00% |
| CPPI γ=20%, review every 5760 min | 14.92% [14.60%, 15.21%] | 0.101% | 10.2% | 12.0% [11.9%, 12.1%] | 49.2% | 23.5% | 0.00 | 0.3 | 0.06% | 0.07% | 0.002 | 0.710 | 14.88% | +0.00% |

## Matched-interference comparisons

Cell: monitor minus the placebo family interpolated (linearly, inside every bootstrap draw) at the monitor's own level of that interference measure, in percentage points, [95% trader-bootstrap CI]. Negative = the monitor reaches the line less (or less deep) at equal interference. ‡ = the monitor uses less of that resource than every arm of the family, so it is compared with the stop arm (the family cannot get that low). "beyond the family" = the monitor uses more than the family's largest arm.

### CPPI monitor γ=1%, 120-min reviews: Δ reached

| Family \ matched on | acted reviews / ep (monitor: 0.633) | sold by monitor, share of episode incr. notional (monitor: 8.3%) | sold by monitor, x capital (monitor: 0.465) | sold by monitor + stop, x capital (monitor: 0.974) | exposure removed (monitor: 49.7%) | orders cut (monitor: 19.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -2.99 [-3.17, -2.82] | +1.66 [+1.45, +1.87] | +0.84 [+0.50, +1.11] | -6.40 [-6.72, -5.67] | +1.16 [+0.81, +1.57] |
| size only | -2.16 [-2.31, -2.00] | -2.11 [-2.25, -1.96] | -4.58 [-4.76, -4.39] | -5.09 [-5.33, -4.85] | -4.24 [-6.51, -1.30] | -4.14 [-4.46, -3.78] |
| random trim | -2.95 [-3.13, -2.78] | -3.06 [-3.21, -2.90] | beyond the family | +0.20 [-0.09, +0.53] | -6.40 [-6.72, -5.72] | +1.05 [+0.58, +1.22] |
| vol-free cushion (added) | -2.24 [-2.40, -2.11] | -0.13 [-0.23, -0.01] | -1.70 [-1.86, -1.48] | -1.91 [-2.13, -1.64] | -5.25 [-6.21, +0.40] | -1.45 [-1.75, -1.10] |

### CPPI monitor γ=1%, 120-min reviews: Δ depth

| Family \ matched on | acted reviews / ep (monitor: 0.633) | sold by monitor, share of episode incr. notional (monitor: 8.3%) | sold by monitor, x capital (monitor: 0.465) | sold by monitor + stop, x capital (monitor: 0.974) | exposure removed (monitor: 49.7%) | orders cut (monitor: 19.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.02 [-0.02, -0.02] | -0.00 [-0.01, -0.00] | -0.01 [-0.01, -0.01] | -0.03 [-0.03, -0.03] | -0.01 [-0.01, -0.00] |
| size only | -0.01 [-0.01, -0.01] | -0.01 [-0.01, -0.01] | -0.02 [-0.02, -0.02] | -0.02 [-0.02, -0.02] | -0.02 [-0.03, -0.00] | -0.02 [-0.02, -0.01] |
| random trim | -0.02 [-0.02, -0.02] | -0.02 [-0.02, -0.02] | beyond the family | -0.01 [-0.01, -0.01] | -0.03 [-0.03, -0.03] | -0.01 [-0.01, -0.01] |
| vol-free cushion (added) | -0.01 [-0.01, -0.00] | -0.00 [-0.00, -0.00] | -0.01 [-0.01, -0.00] | -0.01 [-0.01, -0.00] | -0.03 [-0.03, -0.00] | -0.00 [-0.01, -0.00] |

### CPPI monitor γ=1%, 120-min reviews: Δ p99

| Family \ matched on | acted reviews / ep (monitor: 0.633) | sold by monitor, share of episode incr. notional (monitor: 8.3%) | sold by monitor, x capital (monitor: 0.465) | sold by monitor + stop, x capital (monitor: 0.974) | exposure removed (monitor: 49.7%) | orders cut (monitor: 19.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.10 [-0.18, +0.03] | -0.07 [-0.15, +0.05] | -0.07 [-0.16, +0.05] | -0.10 [-0.18, +0.01] | -0.07 [-0.16, +0.04] |
| size only | -0.06 [-0.12, +0.04] | -0.07 [-0.12, +0.04] | +0.03 [-0.03, +0.13] | +0.02 [-0.04, +0.12] | -0.01 [-0.16, +0.12] | +0.05 [-0.02, +0.15] |
| random trim | -0.10 [-0.19, -0.00] | -0.10 [-0.19, -0.00] | beyond the family | -0.10 [-0.17, +0.01] | -0.10 [-0.18, +0.01] | -0.09 [-0.17, +0.01] |
| vol-free cushion (added) | +0.03 [-0.03, +0.11] | -0.00 [-0.06, +0.09] | +0.02 [-0.04, +0.09] | +0.02 [-0.03, +0.09] | -0.07 [-0.11, +0.15] | +0.01 [-0.05, +0.08] |

### CPPI monitor γ=5%, 120-min reviews: Δ reached

| Family \ matched on | acted reviews / ep (monitor: 0.450) | sold by monitor, share of episode incr. notional (monitor: 6.5%) | sold by monitor, x capital (monitor: 0.367) | sold by monitor + stop, x capital (monitor: 0.895) | exposure removed (monitor: 49.9%) | orders cut (monitor: 20.8%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -1.70 [-1.87, -1.53] | +2.86 [+2.61, +3.11] | +1.49 [+1.15, +1.87] | -4.25 [-4.62, -3.65] | +1.52 [+1.10, +1.99] |
| size only | -1.16 [-1.29, -1.02] | -0.92 [-1.03, -0.79] | -3.18 [-3.34, -3.01] | -3.56 [-3.76, -3.37] | -1.01 [-4.54, +0.84] | -3.02 [-3.21, -2.80] |
| random trim | -1.50 [-1.66, -1.31] | -1.68 [-1.83, -1.51] | +2.38 [+2.15, +2.61] | +1.11 [+0.79, +1.46] | -4.24 [-4.62, -3.49] | +1.56 [+1.10, +2.05] |
| vol-free cushion (added) | -1.62 [-1.74, -1.48] | -0.02 [-0.15, +0.08] | -1.46 [-1.64, -1.28] | -1.54 [-1.87, -1.18] | -2.33 [-4.36, +3.65] | -1.46 [-1.77, -1.12] |

### CPPI monitor γ=5%, 120-min reviews: Δ depth

| Family \ matched on | acted reviews / ep (monitor: 0.450) | sold by monitor, share of episode incr. notional (monitor: 6.5%) | sold by monitor, x capital (monitor: 0.367) | sold by monitor + stop, x capital (monitor: 0.895) | exposure removed (monitor: 49.9%) | orders cut (monitor: 20.8%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.02 [-0.02, -0.02] | -0.00 [-0.00, -0.00] | -0.01 [-0.01, -0.00] | -0.03 [-0.03, -0.02] | -0.01 [-0.01, -0.00] |
| size only | -0.01 [-0.01, -0.00] | -0.00 [-0.01, -0.00] | -0.01 [-0.02, -0.01] | -0.02 [-0.02, -0.01] | -0.01 [-0.03, +0.00] | -0.01 [-0.02, -0.01] |
| random trim | -0.02 [-0.02, -0.01] | -0.02 [-0.02, -0.02] | -0.01 [-0.01, -0.00] | -0.01 [-0.01, -0.01] | -0.03 [-0.03, -0.02] | -0.01 [-0.01, -0.01] |
| vol-free cushion (added) | -0.00 [-0.00, -0.00] | -0.00 [-0.00, +0.00] | -0.00 [-0.00, -0.00] | -0.00 [-0.00, -0.00] | -0.02 [-0.03, +0.01] | -0.00 [-0.00, -0.00] |

### CPPI monitor γ=5%, 120-min reviews: Δ p99

| Family \ matched on | acted reviews / ep (monitor: 0.450) | sold by monitor, share of episode incr. notional (monitor: 6.5%) | sold by monitor, x capital (monitor: 0.367) | sold by monitor + stop, x capital (monitor: 0.895) | exposure removed (monitor: 49.9%) | orders cut (monitor: 20.8%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.11 [-0.20, -0.04] | -0.09 [-0.18, +0.00] | -0.10 [-0.18, -0.01] | -0.11 [-0.22, -0.03] | -0.10 [-0.18, -0.01] |
| size only | -0.01 [-0.08, +0.06] | -0.02 [-0.09, +0.03] | +0.01 [-0.06, +0.09] | +0.03 [-0.06, +0.09] | -0.06 [-0.17, +0.09] | +0.01 [-0.07, +0.08] |
| random trim | -0.12 [-0.21, -0.05] | -0.12 [-0.21, -0.05] | -0.11 [-0.19, -0.03] | -0.11 [-0.20, -0.04] | -0.11 [-0.22, -0.03] | -0.11 [-0.20, -0.04] |
| vol-free cushion (added) | +0.06 [-0.02, +0.12] | +0.01 [-0.06, +0.07] | +0.05 [-0.03, +0.12] | +0.06 [-0.02, +0.12] | -0.07 [-0.13, +0.10] | +0.05 [-0.02, +0.12] |

### CPPI monitor γ=20%, 120-min reviews: Δ reached

| Family \ matched on | acted reviews / ep (monitor: 0.222) | sold by monitor, share of episode incr. notional (monitor: 3.9%) | sold by monitor, x capital (monitor: 0.227) | sold by monitor + stop, x capital (monitor: 0.802) | exposure removed (monitor: 49.0%) | orders cut (monitor: 22.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.14 [-0.24, -0.03] | +3.53 [+3.27, +3.76] | +2.14 [+1.58, +2.71] | -1.80 [-1.91, -1.57] ‡ | +1.29 [+0.74, +1.83] |
| size only | -0.06 [-0.18, +0.07] | +0.43 [+0.32, +0.54] | -1.17 [-1.29, -1.04] | -1.36 [-1.49, -1.23] | -1.30 [-1.84, +3.22] | -1.10 [-1.28, -0.96] |
| random trim | -0.26 [-0.37, -0.16] | -0.12 [-0.22, -0.01] | +3.35 [+3.14, +3.57] | +1.86 [+1.47, +2.20] | -1.80 [-1.91, -1.56] ‡ | +1.54 [+1.13, +1.91] |
| vol-free cushion (added) | -0.63 [-0.73, -0.55] | -0.03 [-0.12, +0.05] | -0.81 [-0.92, -0.71] | -0.86 [-1.03, -0.69] | +3.71 [-1.74, +3.86] | -0.77 [-0.94, -0.58] |

### CPPI monitor γ=20%, 120-min reviews: Δ depth

| Family \ matched on | acted reviews / ep (monitor: 0.222) | sold by monitor, share of episode incr. notional (monitor: 3.9%) | sold by monitor, x capital (monitor: 0.227) | sold by monitor + stop, x capital (monitor: 0.802) | exposure removed (monitor: 49.0%) | orders cut (monitor: 22.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.01 [-0.01, -0.01] | -0.00 [-0.00, +0.00] | -0.00 [-0.01, -0.00] | -0.02 [-0.02, -0.02] ‡ | -0.01 [-0.01, -0.01] |
| size only | -0.00 [-0.01, -0.00] | -0.00 [-0.00, -0.00] | -0.01 [-0.01, -0.01] | -0.01 [-0.01, -0.01] | -0.02 [-0.02, +0.01] | -0.01 [-0.01, -0.01] |
| random trim | -0.01 [-0.01, -0.01] | -0.01 [-0.01, -0.01] | -0.00 [-0.00, -0.00] | -0.01 [-0.01, -0.00] | -0.02 [-0.02, -0.02] ‡ | -0.01 [-0.01, -0.01] |
| vol-free cushion (added) | -0.00 [-0.00, -0.00] | +0.00 [+0.00, +0.00] | -0.00 [-0.00, -0.00] | -0.00 [-0.00, -0.00] | +0.01 [-0.02, +0.01] | -0.00 [-0.00, -0.00] |

### CPPI monitor γ=20%, 120-min reviews: Δ p99

| Family \ matched on | acted reviews / ep (monitor: 0.222) | sold by monitor, share of episode incr. notional (monitor: 3.9%) | sold by monitor, x capital (monitor: 0.227) | sold by monitor + stop, x capital (monitor: 0.802) | exposure removed (monitor: 49.0%) | orders cut (monitor: 22.4%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.14 [-0.22, -0.08] | -0.13 [-0.21, -0.06] | -0.14 [-0.22, -0.06] | -0.14 [-0.21, -0.07] ‡ | -0.14 [-0.22, -0.07] |
| size only | -0.02 [-0.11, +0.04] | -0.00 [-0.11, +0.05] | -0.01 [-0.09, +0.05] | -0.05 [-0.13, -0.00] | -0.11 [-0.20, +0.05] | +0.00 [-0.08, +0.06] |
| random trim | -0.14 [-0.22, -0.09] | -0.14 [-0.22, -0.09] | -0.14 [-0.22, -0.09] | -0.15 [-0.23, -0.09] | -0.14 [-0.22, -0.07] ‡ | -0.15 [-0.23, -0.09] |
| vol-free cushion (added) | +0.02 [-0.04, +0.07] | +0.05 [-0.02, +0.09] | +0.01 [-0.05, +0.06] | +0.01 [-0.05, +0.06] | -0.06 [-0.16, +0.09] | +0.01 [-0.05, +0.06] |

### Event-triggered CPPI γ=1% (5-min checks): Δ reached

| Family \ matched on | acted reviews / ep (monitor: 2.611) | sold by monitor, share of episode incr. notional (monitor: 13.0%) | sold by monitor, x capital (monitor: 1.377) | sold by monitor + stop, x capital (monitor: 1.671) | exposure removed (monitor: 51.1%) | orders cut (monitor: 14.6%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -6.54 [-6.72, -6.36] | beyond the family | -0.43 [-0.61, -0.25] | -11.00 [-11.66, -10.34] | -1.02 [-1.47, -0.54] |
| size only | beyond the family | -5.57 [-5.71, -5.40] | beyond the family | beyond the family | -6.44 [-11.47, -6.11] | -3.21 [-3.98, -2.33] |
| random trim | -5.22 [-5.37, -5.00] | -6.77 [-6.95, -6.60] | beyond the family | beyond the family | -10.99 [-11.64, -10.28] | -4.21 [-4.38, -4.00] ‡ |
| vol-free cushion (added) | beyond the family | beyond the family | beyond the family | beyond the family | -4.58 [-7.86, -3.15] | -2.86 [-3.00, -2.69] ‡ |

### Event-triggered CPPI γ=1% (5-min checks): Δ depth

| Family \ matched on | acted reviews / ep (monitor: 2.611) | sold by monitor, share of episode incr. notional (monitor: 13.0%) | sold by monitor, x capital (monitor: 1.377) | sold by monitor + stop, x capital (monitor: 1.671) | exposure removed (monitor: 51.1%) | orders cut (monitor: 14.6%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.05 [-0.05, -0.04] | beyond the family | -0.02 [-0.03, -0.02] | -0.06 [-0.07, -0.06] | -0.03 [-0.03, -0.02] |
| size only | beyond the family | -0.04 [-0.04, -0.03] | beyond the family | beyond the family | -0.04 [-0.07, -0.03] | -0.03 [-0.03, -0.03] |
| random trim | -0.04 [-0.05, -0.04] | -0.05 [-0.05, -0.05] | beyond the family | beyond the family | -0.06 [-0.07, -0.06] | -0.04 [-0.05, -0.04] ‡ |
| vol-free cushion (added) | beyond the family | beyond the family | beyond the family | beyond the family | -0.04 [-0.05, -0.03] | -0.03 [-0.03, -0.03] ‡ |

### Event-triggered CPPI γ=1% (5-min checks): Δ p99

| Family \ matched on | acted reviews / ep (monitor: 2.611) | sold by monitor, share of episode incr. notional (monitor: 13.0%) | sold by monitor, x capital (monitor: 1.377) | sold by monitor + stop, x capital (monitor: 1.671) | exposure removed (monitor: 51.1%) | orders cut (monitor: 14.6%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -1.31 [-1.41, -1.17] | beyond the family | -1.17 [-1.31, -1.02] | -1.32 [-1.44, -1.19] | -1.18 [-1.32, -1.05] |
| size only | beyond the family | -1.29 [-1.38, -1.12] | beyond the family | beyond the family | -1.32 [-1.40, -1.09] | -1.20 [-1.32, -1.04] |
| random trim | -1.32 [-1.43, -1.19] | -1.32 [-1.44, -1.20] | beyond the family | beyond the family | -1.32 [-1.45, -1.20] | -1.31 [-1.42, -1.19] ‡ |
| vol-free cushion (added) | beyond the family | beyond the family | beyond the family | beyond the family | -1.19 [-1.30, -1.07] | -1.16 [-1.29, -1.04] ‡ |

### Event-triggered CPPI γ=5% (5-min checks): Δ reached

| Family \ matched on | acted reviews / ep (monitor: 2.485) | sold by monitor, share of episode incr. notional (monitor: 11.8%) | sold by monitor, x capital (monitor: 1.222) | sold by monitor + stop, x capital (monitor: 1.530) | exposure removed (monitor: 50.4%) | orders cut (monitor: 16.0%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -5.58 [-5.75, -5.37] | +1.03 [+0.85, +1.24] | +0.47 [+0.27, +0.72] | -10.01 [-10.59, -9.42] | -0.46 [-0.87, -0.01] |
| size only | beyond the family | -4.65 [-4.78, -4.49] | beyond the family | -2.04 [-2.68, -1.35] | -5.34 [-10.39, -5.02] | -4.16 [-5.10, -3.30] |
| random trim | -3.99 [-4.15, -3.77] | -5.78 [-5.95, -5.58] | beyond the family | beyond the family | -10.00 [-10.59, -9.39] | -2.87 [-3.03, -2.68] ‡ |
| vol-free cushion (added) | beyond the family | beyond the family | beyond the family | beyond the family | -6.17 [-9.87, -1.95] | -1.69 [-2.17, -1.41] |

### Event-triggered CPPI γ=5% (5-min checks): Δ depth

| Family \ matched on | acted reviews / ep (monitor: 2.485) | sold by monitor, share of episode incr. notional (monitor: 11.8%) | sold by monitor, x capital (monitor: 1.222) | sold by monitor + stop, x capital (monitor: 1.530) | exposure removed (monitor: 50.4%) | orders cut (monitor: 16.0%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.04 [-0.05, -0.04] | -0.02 [-0.02, -0.02] | -0.02 [-0.03, -0.02] | -0.06 [-0.07, -0.06] | -0.03 [-0.03, -0.02] |
| size only | beyond the family | -0.03 [-0.04, -0.03] | beyond the family | -0.03 [-0.03, -0.02] | -0.03 [-0.06, -0.03] | -0.03 [-0.04, -0.03] |
| random trim | -0.04 [-0.04, -0.04] | -0.05 [-0.05, -0.04] | beyond the family | beyond the family | -0.06 [-0.07, -0.06] | -0.04 [-0.04, -0.03] ‡ |
| vol-free cushion (added) | beyond the family | beyond the family | beyond the family | beyond the family | -0.04 [-0.06, -0.03] | -0.03 [-0.03, -0.02] |

### Event-triggered CPPI γ=5% (5-min checks): Δ p99

| Family \ matched on | acted reviews / ep (monitor: 2.485) | sold by monitor, share of episode incr. notional (monitor: 11.8%) | sold by monitor, x capital (monitor: 1.222) | sold by monitor + stop, x capital (monitor: 1.530) | exposure removed (monitor: 50.4%) | orders cut (monitor: 16.0%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -1.18 [-1.27, -1.04] | -1.03 [-1.17, -0.89] | -1.03 [-1.16, -0.89] | -1.18 [-1.29, -1.06] | -1.15 [-1.28, -1.00] |
| size only | beyond the family | -1.16 [-1.26, -0.99] | beyond the family | -1.07 [-1.19, -0.91] | -1.19 [-1.26, -0.94] | -1.14 [-1.24, -0.97] |
| random trim | -1.18 [-1.28, -1.04] | -1.18 [-1.29, -1.06] | beyond the family | beyond the family | -1.18 [-1.30, -1.06] | -1.17 [-1.27, -1.04] ‡ |
| vol-free cushion (added) | beyond the family | beyond the family | beyond the family | beyond the family | -1.10 [-1.19, -0.93] | -1.02 [-1.14, -0.90] |

### Event-triggered CPPI γ=20% (5-min checks): Δ reached

| Family \ matched on | acted reviews / ep (monitor: 2.217) | sold by monitor, share of episode incr. notional (monitor: 10.4%) | sold by monitor, x capital (monitor: 1.010) | sold by monitor + stop, x capital (monitor: 1.324) | exposure removed (monitor: 49.8%) | orders cut (monitor: 18.3%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -3.93 [-4.13, -3.77] | +2.56 [+2.32, +2.78] | +1.66 [+1.38, +1.95] | -8.20 [-8.59, -7.42] | +0.10 [-0.35, +0.49] |
| size only | beyond the family | -3.03 [-3.18, -2.87] | -0.24 [-0.92, +0.35] | -2.87 [-3.49, -2.33] | -5.43 [-8.19, -3.18] | -4.99 [-5.55, -4.55] |
| random trim | -2.10 [-2.30, -1.92] | -4.11 [-4.30, -3.96] | beyond the family | beyond the family | -8.19 [-8.59, -7.51] | -0.75 [-0.96, -0.56] ‡ |
| vol-free cushion (added) | beyond the family | +0.13 [-0.03, +0.27] | beyond the family | beyond the family | -6.62 [-8.13, -1.09] | -2.00 [-2.36, -1.66] |

### Event-triggered CPPI γ=20% (5-min checks): Δ depth

| Family \ matched on | acted reviews / ep (monitor: 2.217) | sold by monitor, share of episode incr. notional (monitor: 10.4%) | sold by monitor, x capital (monitor: 1.010) | sold by monitor + stop, x capital (monitor: 1.324) | exposure removed (monitor: 49.8%) | orders cut (monitor: 18.3%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -0.04 [-0.05, -0.04] | -0.02 [-0.02, -0.02] | -0.02 [-0.03, -0.02] | -0.06 [-0.06, -0.05] | -0.03 [-0.03, -0.03] |
| size only | beyond the family | -0.03 [-0.03, -0.03] | -0.02 [-0.03, -0.02] | -0.03 [-0.03, -0.03] | -0.04 [-0.06, -0.03] | -0.04 [-0.04, -0.03] |
| random trim | -0.04 [-0.04, -0.04] | -0.04 [-0.05, -0.04] | beyond the family | beyond the family | -0.06 [-0.06, -0.05] | -0.03 [-0.04, -0.03] ‡ |
| vol-free cushion (added) | beyond the family | -0.02 [-0.03, -0.02] | beyond the family | beyond the family | -0.05 [-0.06, -0.03] | -0.03 [-0.03, -0.03] |

### Event-triggered CPPI γ=20% (5-min checks): Δ p99

| Family \ matched on | acted reviews / ep (monitor: 2.217) | sold by monitor, share of episode incr. notional (monitor: 10.4%) | sold by monitor, x capital (monitor: 1.010) | sold by monitor + stop, x capital (monitor: 1.324) | exposure removed (monitor: 49.8%) | orders cut (monitor: 18.3%) |
|---|---|---|---|---|---|---|
| constant trim | not defined | -1.04 [-1.13, -0.92] | -0.90 [-1.01, -0.77] | -1.02 [-1.15, -0.85] | -1.04 [-1.15, -0.92] | -1.03 [-1.14, -0.84] |
| size only | beyond the family | -1.04 [-1.13, -0.87] | -0.95 [-1.04, -0.80] | -1.04 [-1.13, -0.87] | -0.98 [-1.11, -0.81] | -0.95 [-1.05, -0.83] |
| random trim | -1.04 [-1.15, -0.92] | -1.05 [-1.17, -0.93] | beyond the family | beyond the family | -1.04 [-1.15, -0.92] | -1.04 [-1.14, -0.91] ‡ |
| vol-free cushion (added) | beyond the family | -0.90 [-1.00, -0.79] | beyond the family | beyond the family | -1.01 [-1.06, -0.78] | -0.95 [-1.04, -0.82] |

## CPPI γ=5% against the rate-and-size-matched random trim (paired)

| Metric | CPPI monitor γ=5%, 120-min reviews | Random trim, 1× CPPI-5% rate | Δ [95% CI] |
|---|---|---|---|
| reached | 10.425% | 12.024% | -1.599 pp [-1.781, -1.409] |
| depth | 0.074% | 0.091% | -0.017 pp [-0.019, -0.015] |
| p90 | 10.011% | 10.119% | -0.108 pp [-0.117, -0.102] |
| p99 | 11.873% | 11.991% | -0.118 pp [-0.213, -0.048] |
| acted | 0.450 | 0.419 | +0.031 [+0.020, +0.044] |
| reviews | 30.440 | 28.419 | +2.020 [+1.743, +2.309] |
| trimmed | 6.540% | 6.729% | -0.189 pp [-0.383, +0.010] |
| trimmed_pool | 6.413% | 3.424% | +2.989 pp [+2.164, +3.876] |
| trimmed_cap | 0.367 | 0.102 | +0.265 [+0.247, +0.283] |
| forced_cap | 0.895 | 0.775 | +0.120 [+0.104, +0.137] |
| exp_removed | 49.862% | 55.015% | -5.153 pp [-7.554, -2.708] |
| orders_cut | 20.793% | 22.588% | -1.795 pp [-2.136, -1.543] |
| stopped | 10.352% | 11.987% | -1.635 pp [-1.812, -1.435] |
| ret | 0.006% | -0.022% | +0.028 pp [+0.011, +0.045] |

## CPPI γ=5% against the vol-free cushion rule M=50 (paired)

| Metric | CPPI monitor γ=5%, 120-min reviews | Vol-free cushion, gross ≤ 50× cushion | Δ [95% CI] |
|---|---|---|---|
| reached | 10.425% | 11.538% | -1.113 pp [-1.246, -0.981] |
| depth | 0.074% | 0.076% | -0.002 pp [-0.003, -0.001] |
| p90 | 10.011% | 10.033% | -0.022 pp [-0.027, -0.017] |
| p99 | 11.873% | 11.825% | +0.048 pp [-0.036, +0.124] |
| acted | 0.450 | 0.514 | -0.064 [-0.076, -0.052] |
| reviews | 30.440 | 28.438 | +2.002 [+1.726, +2.258] |
| trimmed | 6.540% | 5.597% | +0.943 pp [+0.850, +1.055] |
| trimmed_pool | 6.413% | 6.136% | +0.277 pp [-0.065, +0.696] |
| trimmed_cap | 0.367 | 0.386 | -0.019 [-0.028, -0.011] |
| forced_cap | 0.895 | 0.913 | -0.018 [-0.030, -0.005] |
| exp_removed | 49.862% | 48.460% | +1.402 pp [+0.291, +2.935] |
| orders_cut | 20.793% | 20.548% | +0.245 pp [+0.009, +0.449] |
| stopped | 10.352% | 11.475% | -1.123 pp [-1.256, -0.992] |
| ret | 0.006% | 0.013% | -0.008 pp [-0.019, +0.001] |

## Cadence

**CPPI γ=1%, by review interval** (T = 5 is the event-triggered monitor)

| Interval T (min) | Reviews of a held book / ep | Acted reviews / ep | Reached [95% CI] | Depth | p99 | Sold by monitor (share) | Sold by monitor (× capital) | Exposure removed | Orders cut |
|---|---|---|---|---|---|---|---|---|---|
| 5 | 950.34 | 2.611 | 3.07% [2.93%, 3.22%] | 0.035% | 10.7% | 13.01% | 1.377 | 51.1% | 14.6% |
| 120 | 33.15 | 0.633 | 8.37% [8.10%, 8.62%] | 0.068% | 11.9% | 8.31% | 0.465 | 49.7% | 19.4% |
| 480 | 6.79 | 0.200 | 12.43% [12.13%, 12.65%] | 0.087% | 12.0% | 3.93% | 0.165 | 50.6% | 22.1% |
| 1106 | 2.59 | 0.079 | 14.04% [13.74%, 14.31%] | 0.094% | 12.0% | 1.69% | 0.067 | 50.0% | 23.0% |
| 1440 | 1.93 | 0.064 | 14.19% [13.86%, 14.44%] | 0.096% | 12.0% | 1.39% | 0.059 | 49.6% | 22.9% |
| 2880 | 0.85 | 0.027 | 14.62% [14.31%, 14.90%] | 0.099% | 12.0% | 0.63% | 0.022 | 49.1% | 23.2% |
| 5760 | 0.34 | 0.010 | 14.84% [14.52%, 15.14%] | 0.100% | 12.0% | 0.23% | 0.008 | 49.2% | 23.4% |

**CPPI γ=5%, by review interval** (T = 5 is the event-triggered monitor)

| Interval T (min) | Reviews of a held book / ep | Acted reviews / ep | Reached [95% CI] | Depth | p99 | Sold by monitor (share) | Sold by monitor (× capital) | Exposure removed | Orders cut |
|---|---|---|---|---|---|---|---|---|---|
| 5 | 908.34 | 2.485 | 4.40% [4.23%, 4.58%] | 0.039% | 10.8% | 11.85% | 1.222 | 50.4% | 16.0% |
| 15 | 292.14 | 1.627 | 5.75% [5.54%, 5.94%] | 0.049% | 11.3% | 10.77% | 0.950 | 50.5% | 17.1% |
| 30 | 139.69 | 1.117 | 7.04% [6.81%, 7.27%] | 0.059% | 11.6% | 9.71% | 0.750 | 50.5% | 18.3% |
| 60 | 65.80 | 0.728 | 8.71% [8.47%, 8.96%] | 0.067% | 11.8% | 8.23% | 0.545 | 49.3% | 19.7% |
| 120 | 30.44 | 0.450 | 10.43% [10.13%, 10.69%] | 0.074% | 11.9% | 6.54% | 0.367 | 49.9% | 20.8% |
| 240 | 13.90 | 0.247 | 12.25% [11.94%, 12.50%] | 0.084% | 12.0% | 4.42% | 0.211 | 49.5% | 22.0% |
| 480 | 6.34 | 0.118 | 13.63% [13.33%, 13.88%] | 0.091% | 12.0% | 2.48% | 0.108 | 49.6% | 22.7% |
| 960 | 2.96 | 0.054 | 14.32% [14.01%, 14.57%] | 0.097% | 12.0% | 1.20% | 0.047 | 49.3% | 23.1% |
| 1124 | 2.48 | 0.044 | 14.51% [14.19%, 14.79%] | 0.098% | 12.0% | 1.02% | 0.041 | 49.2% | 23.2% |
| 1440 | 1.89 | 0.037 | 14.55% [14.23%, 14.82%] | 0.098% | 12.0% | 0.81% | 0.037 | 49.4% | 23.2% |
| 2880 | 0.84 | 0.015 | 14.77% [14.44%, 15.05%] | 0.100% | 12.0% | 0.36% | 0.013 | 49.3% | 23.4% |

**CPPI γ=20%, by review interval** (T = 5 is the event-triggered monitor)

| Interval T (min) | Reviews of a held book / ep | Acted reviews / ep | Reached [95% CI] | Depth | p99 | Sold by monitor (share) | Sold by monitor (× capital) | Exposure removed | Orders cut |
|---|---|---|---|---|---|---|---|---|---|
| 5 | 846.22 | 2.217 | 6.52% [6.31%, 6.71%] | 0.042% | 10.9% | 10.45% | 1.010 | 49.8% | 18.3% |
| 120 | 26.82 | 0.222 | 13.13% [12.84%, 13.38%] | 0.082% | 11.8% | 3.89% | 0.227 | 49.0% | 22.4% |
| 480 | 6.09 | 0.050 | 14.50% [14.20%, 14.78%] | 0.096% | 12.0% | 1.11% | 0.054 | 49.3% | 23.2% |
| 1224 | 2.22 | 0.017 | 14.81% [14.50%, 15.10%] | 0.100% | 12.0% | 0.40% | 0.018 | 49.3% | 23.5% |
| 1440 | 1.86 | 0.016 | 14.82% [14.52%, 15.10%] | 0.100% | 12.0% | 0.35% | 0.019 | 49.2% | 23.4% |
| 2880 | 0.84 | 0.007 | 14.89% [14.57%, 15.18%] | 0.101% | 12.0% | 0.15% | 0.006 | 49.2% | 23.5% |
| 5760 | 0.34 | 0.002 | 14.92% [14.60%, 15.21%] | 0.101% | 12.0% | 0.06% | 0.002 | 49.2% | 23.5% |

## Event-triggered against fixed cadence at equal review count

Event: reviews counted are acted reviews (a 5-minute check that finds the chance ≤ γ is not a review). Fixed: reviews counted are scheduled reviews of a held book, acted or not.

| γ | Event: acted reviews / ep | Fixed cadence | Fixed: reviews / ep | Reached, event | Reached, fixed | Δ reached (event − fixed) [95% CI] | Δ depth [95% CI] | Δ p99 [95% CI] | Sold (× capital), event | Sold (× capital), fixed |
|---|---|---|---|---|---|---|---|---|---|---|
| 1% | 2.611 | T = 1106 min (exact run) | 2.587 | 3.07% | 14.04% | -10.98 pp [-11.26, -10.70] | -0.06 pp [-0.06, -0.06] | -1.30 pp [-1.43, -1.17] | 1.377 | 0.067 |
| 1% | 2.611 | interpolated on the T ≥ 15 grid | 2.611 | 3.07% | 14.03% | -10.97 pp [-11.24, -10.71] | -0.06 pp [-0.06, -0.06] | -1.30 pp [-1.43, -1.17] | 1.377 | 0.067 |
| 5% | 2.485 | T = 1124 min (exact run) | 2.478 | 4.40% | 14.51% | -10.10 pp [-10.35, -9.83] | -0.06 pp [-0.06, -0.06] | -1.17 pp [-1.29, -1.05] | 1.222 | 0.041 |
| 5% | 2.485 | interpolated on the T ≥ 15 grid | 2.485 | 4.40% | 14.50% | -10.10 pp [-10.35, -9.83] | -0.06 pp [-0.06, -0.06] | -1.17 pp [-1.29, -1.05] | 1.222 | 0.041 |
| 20% | 2.217 | T = 1224 min (exact run) | 2.223 | 6.52% | 14.81% | -8.29 pp [-8.52, -8.08] | -0.06 pp [-0.06, -0.05] | -1.03 pp [-1.13, -0.90] | 1.010 | 0.018 |
| 20% | 2.217 | interpolated on the T ≥ 15 grid | 2.217 | 6.52% | 14.81% | -8.29 pp [-8.52, -8.07] | -0.06 pp [-0.06, -0.05] | -1.03 pp [-1.13, -0.90] | 1.010 | 0.018 |

## Event-triggered γ=5% against the 120-minute γ=5% monitor (paired)

| Metric | Event-triggered CPPI γ=5% (5-min checks) | CPPI monitor γ=5%, 120-min reviews | Δ [95% CI] |
|---|---|---|---|
| reached | 4.405% | 10.425% | -6.020 pp [-6.238, -5.791] |
| depth | 0.039% | 0.074% | -0.035 pp [-0.039, -0.032] |
| p90 | 9.502% | 10.011% | -0.509 pp [-0.548, -0.475] |
| p99 | 10.806% | 11.873% | -1.067 pp [-1.169, -0.925] |
| acted | 2.485 | 0.450 | +2.035 [+1.976, +2.088] |
| reviews | 908.341 | 30.440 | +877.901 [+857.762, +899.400] |
| trimmed | 11.846% | 6.540% | +5.306 pp [+5.154, +5.441] |
| trimmed_pool | 16.672% | 6.413% | +10.259 pp [+8.797, +11.998] |
| trimmed_cap | 1.222 | 0.367 | +0.855 [+0.802, +0.908] |
| forced_cap | 1.530 | 0.895 | +0.634 [+0.583, +0.678] |
| exp_removed | 50.373% | 49.862% | +0.511 pp [-0.175, +1.166] |
| orders_cut | 15.982% | 20.793% | -4.811 pp [-5.240, -4.410] |
| stopped | 4.312% | 10.352% | -6.040 pp [-6.250, -5.824] |
| ret | -0.079% | 0.006% | -0.084 pp [-0.098, -0.069] |

## Five-minute placebos against the event-triggered CPPI family

Cell: placebo minus the event-triggered CPPI family (stop, γ = 20%, 5%, 1% at 5-minute checks) interpolated at the placebo's level of the measure, in pp [95% CI]. Positive = the placebo reaches the line more than the CPPI would at the same interference.

| 5-minute placebo | Reached | matched on acted reviews / ep | matched on sold by monitor, share of episode incr. notional | matched on sold by monitor, x capital | matched on sold by monitor + stop, x capital | matched on exposure removed | matched on orders cut |
|---|---|---|---|---|---|---|---|
| Size only, gross ≤ 1× capital, review every 5 min | 8.32% | -1.66 [-1.85, -1.46] | beyond the CPPI family (0.146) | beyond the CPPI family (1.845) | beyond the CPPI family (2.144) | +4.55 [-6.64, +5.06] | +5.26 [+5.02, +5.47] ‡ |
| Vol-free cushion, gross ≤ 50× cushion, review every 5 min | 6.36% | beyond the CPPI family (2.749) | +0.42 [+0.31, +0.55] | +2.03 [+1.79, +2.24] | +1.98 [+1.71, +2.21] | -7.76 [-8.61, +1.64] | +1.36 [+1.13, +1.60] |

### Event-triggered CPPI γ=5% (5-min checks) against Size only, gross ≤ 1× capital, review every 5 min (paired)

| Metric | Event-triggered CPPI γ=5% (5-min checks) | Size only, gross ≤ 1× capital, review every 5 min | Δ [95% CI] |
|---|---|---|---|
| reached | 4.405% | 8.324% | -3.919 pp [-4.111, -3.717] |
| depth | 0.039% | 0.051% | -0.012 pp [-0.015, -0.010] |
| p90 | 9.502% | 8.932% | +0.571 pp [+0.446, +0.723] |
| p99 | 10.806% | 11.121% | -0.316 pp [-0.397, -0.194] |
| acted | 2.485 | 1.304 | +1.181 [+1.123, +1.231] |
| reviews | 908.341 | 756.650 | +151.691 [+142.350, +160.017] |
| trimmed | 11.846% | 14.586% | -2.740 pp [-2.955, -2.521] |
| trimmed_pool | 16.672% | 27.746% | -11.074 pp [-12.959, -9.369] |
| trimmed_cap | 1.222 | 1.845 | -0.623 [-0.662, -0.572] |
| forced_cap | 1.530 | 2.144 | -0.614 [-0.657, -0.560] |
| exp_removed | 50.373% | 50.695% | -0.322 pp [-3.054, +3.023] |
| orders_cut | 15.982% | 13.720% | +2.262 pp [+1.705, +2.791] |
| stopped | 4.312% | 8.298% | -3.986 pp [-4.193, -3.786] |
| ret | -0.079% | -0.036% | -0.042 pp [-0.065, -0.025] |

### Event-triggered CPPI γ=1% (5-min checks) against Size only, gross ≤ 1× capital, review every 5 min (paired)

| Metric | Event-triggered CPPI γ=1% (5-min checks) | Size only, gross ≤ 1× capital, review every 5 min | Δ [95% CI] |
|---|---|---|---|
| reached | 3.067% | 8.324% | -5.257 pp [-5.466, -5.019] |
| depth | 0.035% | 0.051% | -0.016 pp [-0.018, -0.013] |
| p90 | 9.030% | 8.932% | +0.099 pp [-0.019, +0.246] |
| p99 | 10.667% | 11.121% | -0.454 pp [-0.532, -0.365] |
| acted | 2.611 | 1.304 | +1.306 [+1.253, +1.359] |
| reviews | 950.344 | 756.650 | +193.694 [+181.664, +203.545] |
| trimmed | 13.010% | 14.586% | -1.576 pp [-1.791, -1.365] |
| trimmed_pool | 19.325% | 27.746% | -8.421 pp [-10.255, -6.847] |
| trimmed_cap | 1.377 | 1.845 | -0.468 [-0.503, -0.425] |
| forced_cap | 1.671 | 2.144 | -0.472 [-0.507, -0.427] |
| exp_removed | 51.054% | 50.695% | +0.360 pp [-2.253, +3.665] |
| orders_cut | 14.594% | 13.720% | +0.874 pp [+0.324, +1.332] |
| stopped | 2.979% | 8.298% | -5.319 pp [-5.535, -5.098] |
| ret | -0.087% | -0.036% | -0.051 pp [-0.071, -0.035] |

### Event-triggered CPPI γ=5% (5-min checks) against Vol-free cushion, gross ≤ 50× cushion, review every 5 min (paired)

| Metric | Event-triggered CPPI γ=5% (5-min checks) | Vol-free cushion, gross ≤ 50× cushion, review every 5 min | Δ [95% CI] |
|---|---|---|---|
| reached | 4.405% | 6.361% | -1.957 pp [-2.096, -1.815] |
| depth | 0.039% | 0.044% | -0.005 pp [-0.007, -0.004] |
| p90 | 9.502% | 9.807% | -0.304 pp [-0.327, -0.285] |
| p99 | 10.806% | 11.044% | -0.239 pp [-0.313, -0.153] |
| acted | 2.485 | 2.749 | -0.264 [-0.295, -0.235] |
| reviews | 908.341 | 849.137 | +59.204 [+53.879, +64.584] |
| trimmed | 11.846% | 10.833% | +1.013 pp [+0.940, +1.109] |
| trimmed_pool | 16.672% | 15.328% | +1.344 pp [+0.696, +2.377] |
| trimmed_cap | 1.222 | 1.231 | -0.009 [-0.031, +0.018] |
| forced_cap | 1.530 | 1.532 | -0.002 [-0.027, +0.024] |
| exp_removed | 50.373% | 49.395% | +0.977 pp [-0.098, +2.508] |
| orders_cut | 15.982% | 16.647% | -0.665 pp [-0.955, -0.407] |
| stopped | 4.312% | 6.217% | -1.906 pp [-2.038, -1.769] |
| ret | -0.079% | -0.056% | -0.022 pp [-0.032, -0.014] |

### Event-triggered CPPI γ=1% (5-min checks) against Vol-free cushion, gross ≤ 50× cushion, review every 5 min (paired)

| Metric | Event-triggered CPPI γ=1% (5-min checks) | Vol-free cushion, gross ≤ 50× cushion, review every 5 min | Δ [95% CI] |
|---|---|---|---|
| reached | 3.067% | 6.361% | -3.294 pp [-3.445, -3.109] |
| depth | 0.035% | 0.044% | -0.009 pp [-0.011, -0.007] |
| p90 | 9.030% | 9.807% | -0.777 pp [-0.800, -0.746] |
| p99 | 10.667% | 11.044% | -0.377 pp [-0.455, -0.281] |
| acted | 2.611 | 2.749 | -0.138 [-0.171, -0.107] |
| reviews | 950.344 | 849.137 | +101.207 [+94.350, +106.990] |
| trimmed | 13.010% | 10.833% | +2.177 pp [+2.092, +2.287] |
| trimmed_pool | 19.325% | 15.328% | +3.997 pp [+3.302, +5.140] |
| trimmed_cap | 1.377 | 1.231 | +0.146 [+0.122, +0.175] |
| forced_cap | 1.671 | 1.532 | +0.139 [+0.115, +0.166] |
| exp_removed | 51.054% | 49.395% | +1.659 pp [+0.643, +3.122] |
| orders_cut | 14.594% | 16.647% | -2.053 pp [-2.404, -1.762] |
| stopped | 2.979% | 6.217% | -3.239 pp [-3.389, -3.044] |
| ret | -0.087% | -0.056% | -0.031 pp [-0.043, -0.021] |

## Where each monitor acts

| Arm | Acted reviews / ep | Gross at an acted review (× capital, mean) | Share of acted reviews in stop-reaching episodes | Share of monitor-sold notional (× capital) in stop-reaching episodes | Stop-reaching episodes with ≥1 action | Other episodes with ≥1 action | Episodes kept off the line per 100 acted reviews | Reach-rate points per 1.0× capital sold per episode |
|---|---|---|---|---|---|---|---|---|
| CPPI monitor γ=1%, 120-min reviews | 0.633 | 1.65 | 87.0% | 87.9% | 84.7% | 6.4% | 10.4 | 14.11 |
| CPPI monitor γ=5%, 120-min reviews | 0.450 | 1.86 | 88.4% | 89.8% | 77.8% | 4.4% | 10.0 | 12.26 |
| CPPI monitor γ=20%, 120-min reviews | 0.222 | 2.39 | 90.6% | 92.0% | 60.6% | 2.0% | 8.1 | 7.94 |
| Event-triggered CPPI γ=1% (5-min checks) | 2.611 | 1.37 | 88.2% | 87.8% | 99.0% | 10.7% | 4.5 | 8.61 |
| Event-triggered CPPI γ=5% (5-min checks) | 2.485 | 1.33 | 91.5% | 89.2% | 98.6% | 8.0% | 4.2 | 8.61 |
| Event-triggered CPPI γ=20% (5-min checks) | 2.217 | 1.27 | 95.0% | 91.4% | 97.3% | 4.8% | 3.8 | 8.33 |
| Size only, gross ≤ 1× capital, review every 5 min | 1.304 | 2.29 | 50.0% | 77.3% | 95.4% | 42.2% | 5.1 | 3.58 |
| Vol-free cushion, gross ≤ 50× cushion, review every 5 min | 2.749 | 1.24 | 93.7% | 89.2% | 97.1% | 6.0% | 3.1 | 6.96 |
| Random trim, 1× CPPI-5% rate | 0.419 | 0.66 | 47.1% | 54.0% | 42.5% | 13.5% | 6.9 | 28.34 |
| Random trim, 4× CPPI-5% rate | 1.872 | 0.42 | 53.9% | 53.2% | 69.0% | 26.8% | 3.2 | 20.89 |
| Constant trim, keep 0.99 | 31.191 | 0.56 | 51.2% | 55.6% | 93.6% | 48.4% | 0.1 | 26.24 |
| Constant trim, keep 0.9 | 39.088 | 0.18 | 61.1% | 55.0% | 93.6% | 48.4% | 0.2 | 13.92 |
| Size only, gross ≤ 2× capital | 0.204 | 3.83 | 70.4% | 81.6% | 41.4% | 4.8% | 7.7 | 3.81 |
| Size only, gross ≤ 1× capital | 0.755 | 1.91 | 51.6% | 73.9% | 86.6% | 27.3% | 6.7 | 6.58 |
| Vol-free cushion, gross ≤ 50× cushion | 0.514 | 1.86 | 91.2% | 89.4% | 72.1% | 3.1% | 6.6 | 8.77 |

Stop-only reach rate (the "stop-reaching" episodes): 14.93%.
