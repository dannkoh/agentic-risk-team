Single-decision sample: 33,748 episodes (24,659 traders); with a previous development episode: 11,328 episodes (5,045 traders).

| Analysis | Exposure | Outcome | Exposed / all | Cells with both | Exposed / controls in them | Naive RD pp [CI] | MH rate exposed | MH rate control | MH RD pp [CI] | MH RR [CI] |
|---|---|---|---|---|---|---|---|---|---|---|
| primary: asset x side x day x lev5 x coll5 | bad | reached | 3,095 / 11,328 | 1,058 | 1,327 / 1,695 | +1.46 [+0.14, +2.65] | 10.2% | 7.9% | +2.24 [-0.18, +4.45] | 1.28 [0.98, 1.65] |
| primary: asset x side x day x lev5 x coll5 | bad | liq | 3,095 / 11,328 | 1,058 | 1,327 / 1,695 | +25.51 [+23.20, +27.59] | 30.1% | 17.4% | +12.75 [+8.94, +14.93] | 1.73 [1.45, 1.96] |
| primary: asset x side x day x lev5 x coll5 | bad | big_loss | 3,095 / 11,328 | 1,058 | 1,327 / 1,695 | -0.22 [-0.84, +0.39] | 2.1% | 3.1% | -0.96 [-2.54, +0.23] | 0.69 [0.37, 1.10] |
| primary: asset x side x day x lev5 x coll5 | reach_prev | reached | 1,411 / 11,328 | 683 | 770 / 1,220 | +5.98 [+3.98, +7.79] | 13.9% | 9.2% | +4.69 [+1.30, +8.07] | 1.51 [1.12, 2.06] |
| primary: asset x side x day x lev5 x coll5 | reach_prev | liq | 1,411 / 11,328 | 683 | 770 / 1,220 | +4.73 [+2.67, +7.08] | 23.1% | 17.1% | +6.02 [+2.40, +9.28] | 1.35 [1.12, 1.63] |
| primary: asset x side x day x lev5 x coll5 | reach_prev | big_loss | 1,411 / 11,328 | 683 | 770 / 1,220 | +0.93 [-0.13, +1.84] | 2.8% | 3.4% | -0.62 [-2.73, +1.02] | 0.82 [0.40, 1.41] |
| primary: asset x side x day x lev5 x coll5 | liq_prev | reached | 2,269 / 11,328 | 800 | 974 / 1,311 | -2.22 [-3.25, -1.07] | 6.7% | 7.4% | -0.66 [-2.71, +1.70] | 0.91 [0.65, 1.28] |
| primary: asset x side x day x lev5 x coll5 | liq_prev | liq | 2,269 / 11,328 | 800 | 974 / 1,311 | +34.43 [+31.62, +36.97] | 39.1% | 22.0% | +17.11 [+12.33, +20.41] | 1.78 [1.50, 2.04] |
| primary: asset x side x day x lev5 x coll5 | liq_prev | big_loss | 2,269 / 11,328 | 800 | 974 / 1,311 | -1.19 [-1.79, -0.60] | 1.5% | 2.9% | -1.37 [-3.05, -0.40] | 0.53 [0.20, 0.84] |
| primary: asset x side x day x lev5 x coll5 | ret_prev | reached | 529 / 11,328 | 287 | 295 / 537 | +0.70 [-1.42, +3.10] | 8.8% | 8.7% | +0.12 [-4.46, +4.27] | 1.01 [0.56, 1.69] |
| primary: asset x side x day x lev5 x coll5 | ret_prev | liq | 529 / 11,328 | 287 | 295 / 537 | +6.78 [+3.31, +10.74] | 25.8% | 20.5% | +5.35 [-0.78, +11.54] | 1.26 [0.97, 1.71] |
| primary: asset x side x day x lev5 x coll5 | ret_prev | big_loss | 529 / 11,328 | 287 | 295 / 537 | -0.53 [-1.86, +0.61] | 2.1% | 3.0% | -0.85 [-4.50, +1.63] | 0.72 [0.10, 1.91] |
| + size-vs-capital tercile | bad | reached | 3,095 / 11,328 | 537 | 592 / 669 | +1.46 [+0.14, +2.65] | 11.2% | 8.7% | +2.56 [-0.60, +6.29] | 1.30 [0.94, 1.86] |
| 4-hour start block instead of day | bad | reached | 3,095 / 11,328 | 393 | 431 / 479 | +1.46 [+0.14, +2.65] | 12.7% | 8.6% | +4.13 [-1.24, +8.60] | 1.48 [0.87, 2.30] |
| + size-vs-capital tercile | reach_prev | reached | 1,411 / 11,328 | 358 | 383 / 458 | +5.98 [+3.98, +7.79] | 15.7% | 10.9% | +4.80 [+0.55, +10.08] | 1.44 [1.05, 2.04] |
| + size-vs-capital tercile | bad | liq | 3,095 / 11,328 | 537 | 592 / 669 | +25.51 [+23.20, +27.59] | 28.6% | 17.5% | +11.04 [+5.99, +15.90] | 1.63 [1.30, 2.07] |
| 4-hour start block instead of day | bad | liq | 3,095 / 11,328 | 393 | 431 / 479 | +25.51 [+23.20, +27.59] | 29.9% | 16.8% | +13.17 [+7.41, +18.35] | 1.79 [1.44, 2.34] |
| + size-vs-capital tercile | reach_prev | liq | 1,411 / 11,328 | 358 | 383 / 458 | +4.73 [+2.67, +7.08] | 20.5% | 18.3% | +2.25 [-2.67, +8.74] | 1.12 [0.87, 1.57] |
| + size-vs-capital tercile | bad | big_loss | 3,095 / 11,328 | 537 | 592 / 669 | -0.22 [-0.84, +0.39] | 1.9% | 3.2% | -1.21 [-3.12, +1.21] | 0.62 [0.20, 1.47] |
| 4-hour start block instead of day | bad | big_loss | 3,095 / 11,328 | 393 | 431 / 479 | -0.22 [-0.84, +0.39] | 1.9% | 3.9% | -2.01 [-4.49, +0.33] | 0.49 [0.15, 1.14] |
| + size-vs-capital tercile | reach_prev | big_loss | 1,411 / 11,328 | 358 | 383 / 458 | +0.93 [-0.13, +1.84] | 3.2% | 4.4% | -1.19 [-4.27, +1.95] | 0.73 [0.29, 1.56] |
| leverage deciles + collateral kind + order kind | bad | reached | 3,095 / 11,328 | 423 | 473 / 533 | +1.46 [+0.14, +2.65] | 10.3% | 8.8% | +1.47 [-2.85, +5.87] | 1.17 [0.72, 1.80] |
| leverage deciles + collateral kind + order kind | bad | liq | 3,095 / 11,328 | 423 | 473 / 533 | +25.51 [+23.20, +27.59] | 30.6% | 19.7% | +10.91 [+5.71, +16.74] | 1.55 [1.24, 1.98] |
| leverage deciles + collateral kind + order kind | bad | big_loss | 3,095 / 11,328 | 423 | 473 / 533 | -0.22 [-0.84, +0.39] | 2.2% | 3.0% | -0.78 [-3.16, +1.68] | 0.74 [0.22, 1.94] |
| leverage deciles + collateral kind + order kind | reach_prev | reached | 1,411 / 11,328 | 263 | 278 / 353 | +5.98 [+3.98, +7.79] | 15.4% | 10.6% | +4.85 [-0.73, +11.84] | 1.46 [0.94, 2.57] |
| leverage deciles + collateral kind + order kind | reach_prev | liq | 1,411 / 11,328 | 263 | 278 / 353 | +4.73 [+2.67, +7.08] | 23.0% | 17.2% | +5.74 [-1.13, +12.03] | 1.33 [0.93, 1.87] |
| leverage deciles + collateral kind + order kind | reach_prev | big_loss | 1,411 / 11,328 | 263 | 278 / 353 | +0.93 [-0.13, +1.84] | 3.0% | 2.5% | +0.49 [-2.20, +3.51] | 1.19 [0.30, 3.47] |
| leverage deciles + collateral kind + order kind | liq_prev | reached | 2,269 / 11,328 | 330 | 363 / 411 | -2.22 [-3.25, -1.07] | 6.6% | 8.2% | -1.58 [-6.07, +3.00] | 0.81 [0.43, 1.52] |
| leverage deciles + collateral kind + order kind | liq_prev | liq | 2,269 / 11,328 | 330 | 363 / 411 | +34.43 [+31.62, +36.97] | 40.1% | 25.1% | +15.02 [+7.98, +21.45] | 1.60 [1.30, 1.96] |
| leverage deciles + collateral kind + order kind | liq_prev | big_loss | 2,269 / 11,328 | 330 | 363 / 411 | -1.19 [-1.79, -0.60] | 1.7% | 2.8% | -1.06 [-3.52, +1.65] | 0.62 [0.00, 1.96] |
| controls include episodes with no previous dev episode | bad | reached | 3,095 / 33,748 | 1,648 | 2,335 / 5,169 | +0.84 [-0.06, +1.81] | 8.9% | 8.0% | +0.91 [-0.44, +2.62] | 1.11 [0.95, 1.35] |
| controls include episodes with no previous dev episode | bad | liq | 3,095 / 33,748 | 1,648 | 2,335 / 5,169 | +26.81 [+24.78, +28.87] | 32.8% | 20.5% | +12.31 [+9.35, +14.27] | 1.60 [1.43, 1.72] |
| controls include episodes with no previous dev episode | bad | big_loss | 3,095 / 33,748 | 1,648 | 2,335 / 5,169 | +0.43 [-0.04, +1.12] | 2.3% | 2.2% | +0.01 [-1.00, +0.68] | 1.01 [0.62, 1.34] |

Within-trader (time-varying part): outcome minus the matched-peer cell mean, exposed minus unexposed episodes of the same trader, mean over traders with both (equal weight per trader), percentage points.

| Exposure | Outcome | Traders with both | Mean excess exposed | Mean excess unexposed | Within-trader diff pp [CI] |
|---|---|---|---|---|---|
| bad | reached | 788 | -3.81 | +4.58 | -8.39 [-11.07, -5.81] |
| bad | liq | 788 | -2.29 | +5.63 | -7.92 [-11.11, -4.04] |
| bad | big_loss | 788 | -1.00 | +1.84 | -2.84 [-4.41, -1.07] |
| reach_prev | reached | 512 | -3.55 | +7.96 | -11.51 [-15.69, -7.21] |
| reach_prev | liq | 512 | -0.84 | +1.41 | -2.26 [-5.81, +1.98] |
| reach_prev | big_loss | 512 | -1.01 | +1.84 | -2.85 [-4.81, -0.86] |
| liq_prev | reached | 573 | -2.33 | +2.88 | -5.21 [-7.98, -2.52] |
| liq_prev | liq | 573 | -0.28 | +10.26 | -10.54 [-14.82, -6.61] |
| liq_prev | big_loss | 573 | -0.95 | +2.20 | -3.15 [-4.64, -1.91] |

Balance of start-state covariates (standardized differences, exposed minus control; raw = whole sample, cell = MH-weighted inside cells holding both groups).

| Cells | Exposure | Covariate | Raw exposed | Raw control | Raw std diff | Cell exposed | Cell control | Cell std diff |
|---|---|---|---|---|---|---|---|---|
| primary cells | bad | log_leverage | 2.991 | 1.983 | +0.71 | 2.713 | 2.699 | +0.01 |
| primary cells | bad | log_collateral | 5.044 | 5.110 | -0.03 | 5.555 | 5.575 | -0.01 |
| primary cells | bad | log_capital | 8.776 | 7.388 | +0.44 | 8.894 | 8.552 | +0.11 |
| primary cells | bad | log_size_vs_capital | -0.741 | -0.311 | -0.29 | -0.626 | -0.287 | -0.23 |
| primary cells | bad | vol_24h | 0.033 | 0.031 | +0.16 | 0.034 | 0.034 | -0.00 |
| primary cells | bad | signed_ret_24h | -0.004 | -0.003 | -0.03 | -0.005 | -0.006 | +0.03 |
| primary cells | bad | volatile_collateral | 0.200 | 0.170 | +0.08 | 0.211 | 0.189 | +0.06 |
| primary cells | bad | limit_order | 0.100 | 0.094 | +0.02 | 0.094 | 0.106 | -0.04 |
| primary cells | bad | v1 | 0.037 | 0.041 | -0.02 | 0.046 | 0.042 | +0.02 |
| primary cells | bad | prior_episodes_log1p | 2.062 | 1.984 | +0.07 | 2.042 | 2.123 | -0.07 |
| leverage deciles + collateral kind + order kind | bad | log_leverage | 2.991 | 1.983 | +0.71 | 2.691 | 2.673 | +0.01 |
| leverage deciles + collateral kind + order kind | bad | log_collateral | 5.044 | 5.110 | -0.03 | 5.425 | 5.502 | -0.03 |
| leverage deciles + collateral kind + order kind | bad | log_capital | 8.776 | 7.388 | +0.44 | 8.690 | 8.546 | +0.05 |
| leverage deciles + collateral kind + order kind | bad | log_size_vs_capital | -0.741 | -0.311 | -0.29 | -0.575 | -0.395 | -0.12 |
| leverage deciles + collateral kind + order kind | bad | vol_24h | 0.033 | 0.031 | +0.16 | 0.034 | 0.034 | +0.01 |
| leverage deciles + collateral kind + order kind | bad | signed_ret_24h | -0.004 | -0.003 | -0.03 | -0.004 | -0.006 | +0.06 |
| leverage deciles + collateral kind + order kind | bad | volatile_collateral | 0.200 | 0.170 | +0.08 | 0.069 | 0.069 | +0.00 |
| leverage deciles + collateral kind + order kind | bad | limit_order | 0.100 | 0.094 | +0.02 | 0.021 | 0.021 | +0.00 |
| leverage deciles + collateral kind + order kind | bad | v1 | 0.037 | 0.041 | -0.02 | 0.009 | 0.009 | +0.00 |
| leverage deciles + collateral kind + order kind | bad | prior_episodes_log1p | 2.062 | 1.984 | +0.07 | 2.026 | 2.072 | -0.04 |
| primary cells | reach_prev | log_leverage | 2.375 | 2.258 | +0.08 | 2.400 | 2.421 | -0.02 |
| primary cells | reach_prev | log_collateral | 5.758 | 4.990 | +0.29 | 5.889 | 5.879 | +0.00 |
| primary cells | reach_prev | log_capital | 8.792 | 7.635 | +0.37 | 8.887 | 8.639 | +0.08 |
| primary cells | reach_prev | log_size_vs_capital | -0.658 | -0.401 | -0.18 | -0.598 | -0.339 | -0.18 |
| primary cells | reach_prev | vol_24h | 0.034 | 0.031 | +0.18 | 0.035 | 0.035 | -0.00 |
| primary cells | reach_prev | signed_ret_24h | -0.004 | -0.003 | -0.03 | -0.007 | -0.008 | +0.03 |
| primary cells | reach_prev | volatile_collateral | 0.248 | 0.168 | +0.21 | 0.247 | 0.191 | +0.15 |
| primary cells | reach_prev | limit_order | 0.114 | 0.093 | +0.07 | 0.110 | 0.117 | -0.02 |
| primary cells | reach_prev | v1 | 0.058 | 0.037 | +0.11 | 0.065 | 0.032 | +0.17 |
| primary cells | reach_prev | prior_episodes_log1p | 1.832 | 2.033 | -0.18 | 1.823 | 2.103 | -0.25 |
| leverage deciles + collateral kind + order kind | reach_prev | log_leverage | 2.375 | 2.258 | +0.08 | 2.360 | 2.358 | +0.00 |
| leverage deciles + collateral kind + order kind | reach_prev | log_collateral | 5.758 | 4.990 | +0.29 | 5.753 | 5.809 | -0.02 |
| leverage deciles + collateral kind + order kind | reach_prev | log_capital | 8.792 | 7.635 | +0.37 | 8.671 | 8.600 | +0.02 |
| leverage deciles + collateral kind + order kind | reach_prev | log_size_vs_capital | -0.658 | -0.401 | -0.18 | -0.558 | -0.435 | -0.08 |
| leverage deciles + collateral kind + order kind | reach_prev | vol_24h | 0.034 | 0.031 | +0.18 | 0.036 | 0.036 | +0.03 |
| leverage deciles + collateral kind + order kind | reach_prev | signed_ret_24h | -0.004 | -0.003 | -0.03 | -0.008 | -0.012 | +0.09 |
| leverage deciles + collateral kind + order kind | reach_prev | volatile_collateral | 0.248 | 0.168 | +0.21 | 0.072 | 0.072 | +0.00 |
| leverage deciles + collateral kind + order kind | reach_prev | limit_order | 0.114 | 0.093 | +0.07 | 0.017 | 0.017 | +0.00 |
| leverage deciles + collateral kind + order kind | reach_prev | v1 | 0.058 | 0.037 | +0.11 | 0.010 | 0.010 | +0.00 |
| leverage deciles + collateral kind + order kind | reach_prev | prior_episodes_log1p | 1.832 | 2.033 | -0.18 | 1.744 | 2.113 | -0.34 |
| primary cells | liq_prev | log_leverage | 3.345 | 1.987 | +0.96 | 3.067 | 3.037 | +0.02 |
| primary cells | liq_prev | log_collateral | 4.547 | 5.237 | -0.26 | 5.027 | 5.084 | -0.02 |
| primary cells | liq_prev | log_capital | 8.756 | 7.529 | +0.39 | 8.866 | 8.411 | +0.14 |
| primary cells | liq_prev | log_size_vs_capital | -0.864 | -0.321 | -0.37 | -0.771 | -0.302 | -0.32 |
| primary cells | liq_prev | vol_24h | 0.033 | 0.031 | +0.15 | 0.034 | 0.033 | +0.02 |
| primary cells | liq_prev | signed_ret_24h | -0.005 | -0.003 | -0.05 | -0.006 | -0.006 | +0.00 |
| primary cells | liq_prev | volatile_collateral | 0.170 | 0.181 | -0.03 | 0.172 | 0.185 | -0.03 |
| primary cells | liq_prev | limit_order | 0.095 | 0.096 | -0.00 | 0.085 | 0.098 | -0.05 |
| primary cells | liq_prev | v1 | 0.027 | 0.043 | -0.09 | 0.030 | 0.050 | -0.11 |
| primary cells | liq_prev | prior_episodes_log1p | 2.168 | 1.963 | +0.19 | 2.151 | 2.098 | +0.05 |
| leverage deciles + collateral kind + order kind | liq_prev | log_leverage | 3.345 | 1.987 | +0.96 | 3.055 | 3.035 | +0.01 |
| leverage deciles + collateral kind + order kind | liq_prev | log_collateral | 4.547 | 5.237 | -0.26 | 5.044 | 5.138 | -0.04 |
| leverage deciles + collateral kind + order kind | liq_prev | log_capital | 8.756 | 7.529 | +0.39 | 8.794 | 8.574 | +0.07 |
| leverage deciles + collateral kind + order kind | liq_prev | log_size_vs_capital | -0.864 | -0.321 | -0.37 | -0.694 | -0.431 | -0.18 |
| leverage deciles + collateral kind + order kind | liq_prev | vol_24h | 0.033 | 0.031 | +0.15 | 0.034 | 0.034 | -0.00 |
| leverage deciles + collateral kind + order kind | liq_prev | signed_ret_24h | -0.005 | -0.003 | -0.05 | -0.005 | -0.006 | +0.03 |
| leverage deciles + collateral kind + order kind | liq_prev | volatile_collateral | 0.170 | 0.181 | -0.03 | 0.037 | 0.037 | +0.00 |
| leverage deciles + collateral kind + order kind | liq_prev | limit_order | 0.095 | 0.096 | -0.00 | 0.022 | 0.022 | +0.00 |
| leverage deciles + collateral kind + order kind | liq_prev | v1 | 0.027 | 0.043 | -0.09 | 0.003 | 0.003 | +0.00 |
| leverage deciles + collateral kind + order kind | liq_prev | prior_episodes_log1p | 2.168 | 1.963 | +0.19 | 2.196 | 2.055 | +0.13 |
