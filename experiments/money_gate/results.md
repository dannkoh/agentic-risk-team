# Money-aware gates on the October to December 2024 episodes

Traders' net profit and loss against the as-traded replay, in $M, with no limit on orders refused. Each trader counts as at most ten episodes. Intervals: 95%, 200 draws resampling traders and 200 resampling days. Design and thresholds: DESIGN.md (thresholds fixed on July to September only).

## Best threshold of each family

Chosen on this quarter, so every family is flattered in the same way; families with more thresholds gain more from the choice. The last column is the difference from the best leverage cap (cap_N10) on the same episodes.

| Family | Arm | Net vs as traded | Traders | Days | Orders refused | Liquidations avoided | Collateral saved | Episodes losing half | Minus best cap [traders] [days] |
|---|---|---|---|---|---|---|---|---|---|
| perfect foresight, episode | oracleep_g1_q0.22 | +16.84 | [12.31, 22.76] | [13.47, 21.17] | 19.2% | 100.0% | 39.6% | 2.2% | +14.70 [10.47, 21.46] [10.54, 18.82] |
| perfect foresight, 24 h | oracle_g1_q0.3 | +9.41 | [6.88, 12.63] | [7.19, 11.68] | 15.0% | 82.4% | 22.0% | 6.9% | +7.27 [4.47, 11.43] [4.62, 10.41] |
| leverage cap | cap_N10 | +2.14 | [-0.55, 4.25] | [-0.09, 4.20] | 62.5% | 86.5% | 28.4% | 3.7% | +0.00 [0.00, 0.00] [0.00, 0.00] |
| cap + trim | capmon_N10 | +1.42 | [-1.52, 3.74] | [-1.21, 3.67] | 62.3% | 94.9% | 27.7% | 3.6% | -0.72 [-1.36, -0.11] [-1.42, -0.06] |
| position-only gate (midterm) | g2_q0.3 | +1.32 | [-0.92, 2.70] | [-0.68, 3.04] | 54.2% | 73.3% | 17.3% | 6.4% | -0.82 [-2.22, 0.37] [-2.46, 0.86] |
| barrier gate (midterm) | g3_q0.3 | +1.16 | [-0.72, 2.55] | [-0.96, 2.70] | 47.9% | 69.6% | 17.3% | 7.1% | -0.98 [-2.29, 0.08] [-2.45, 0.77] |
| probability, half-loss | phalf_q0.45 | +0.78 | [-1.59, 3.67] | [-2.05, 3.45] | 65.0% | 87.6% | 33.0% | 2.2% | -1.37 [-3.43, 0.97] [-3.69, 1.48] |
| tree gate (midterm) | g1_q0.3 | +0.43 | [-1.60, 2.04] | [-1.18, 1.85] | 47.2% | 69.9% | 12.9% | 6.8% | -1.71 [-3.70, -0.00] [-3.63, 0.27] |
| probability, episode | pep_q0.3 | +0.26 | [-0.67, 1.04] | [-0.88, 1.33] | 43.8% | 69.2% | 9.7% | 5.5% | -1.88 [-3.52, 0.10] [-3.43, -0.16] |
| barrier gate + trim | g3mon_q0.45 | +0.20 | [-3.69, 3.19] | [-3.46, 3.17] | 68.5% | 97.0% | 36.4% | 2.9% | -1.95 [-4.28, -0.55] [-3.71, -0.25] |
| position-only gate + trim | g2mon_q0.45 | +0.18 | [-3.66, 3.11] | [-3.36, 3.20] | 71.4% | 96.9% | 35.9% | 2.7% | -1.97 [-4.17, -0.61] [-3.62, -0.27] |
| loss share x account share | shareacct_q0.03 | -0.12 | [-0.38, 0.11] | [-0.36, 0.08] | 2.3% | 2.4% | 0.5% | 15.8% | -2.26 [-4.31, 0.19] [-4.16, -0.12] |
| loss share | share_q0.03 | -0.12 | [-0.42, 0.06] | [-0.34, 0.10] | 2.3% | 2.1% | 0.5% | 15.9% | -2.26 [-4.40, 0.14] [-4.21, -0.08] |
| tree gate + trim | g1mon_q0.45 | -0.56 | [-4.16, 2.11] | [-3.98, 2.40] | 65.7% | 96.2% | 29.3% | 2.7% | -2.70 [-4.46, -1.18] [-4.56, -0.93] |
| random refusal | chance_g1_q0.1 | -0.91 | [-2.33, 0.20] | [-2.37, 0.27] | 14.9% | 8.1% | 5.8% | 15.5% | -3.05 [-5.41, -0.66] [-5.30, -0.65] |
| trim | mon_m5_15 | -3.13 | [-6.52, -0.88] | [-5.90, -0.67] | 0.0% | 81.0% | 10.9% | 7.2% | -5.27 [-6.95, -3.62] [-7.11, -3.43] |
| expected loss, 24 h | el24_q0.03 | -4.02 | [-9.91, 0.78] | [-11.23, 0.87] | 6.1% | 2.2% | 20.1% | 16.3% | -6.16 [-12.11, -1.55] [-12.48, -1.77] |
| expected loss, half-loss | elhalf_q0.15 | -7.34 | [-17.40, 2.32] | [-20.71, 2.99] | 26.3% | 10.1% | 78.4% | 14.2% | -9.48 [-18.82, -0.29] [-21.11, 0.30] |
| expected loss, episode | elep_q0.15 | -7.39 | [-17.59, 1.70] | [-19.23, 3.07] | 27.8% | 11.9% | 75.5% | 13.9% | -9.53 [-19.04, -1.16] [-20.90, 0.46] |
| exit threshold | legstop_f50 | -9.72 | [-20.42, 0.32] | [-23.93, -0.41] | 0.0% | 55.5% | 0.1% | 17.0% | -11.87 [-22.75, -2.39] [-25.61, -2.84] |

As traded: 16.7% of episodes lose half their collateral.

## Every threshold of the new gates and the midterm gates

| Arm | Family | Net vs as traded | Traders | Orders refused | Notional refused | Liquidations avoided | Collateral saved |
|---|---|---|---|---|---|---|---|
| g3_q0.03 | barrier gate (midterm) | +0.08 | [-0.02, 0.21] | 4.3% | 1.1% | 3.7% | 0.0% |
| g3_q0.06 | barrier gate (midterm) | +0.07 | [-0.12, 0.26] | 8.8% | 2.7% | 8.5% | 0.2% |
| g3_q0.1 | barrier gate (midterm) | +0.03 | [-0.54, 0.44] | 15.3% | 6.1% | 18.2% | 1.1% |
| g3_q0.15 | barrier gate (midterm) | +0.59 | [-0.67, 1.97] | 23.5% | 11.6% | 32.1% | 3.8% |
| g3_q0.22 | barrier gate (midterm) | +0.88 | [-1.09, 2.22] | 34.7% | 20.5% | 50.9% | 8.6% |
| g3_q0.3 | barrier gate (midterm) | +1.16 | [-0.72, 2.55] | 47.9% | 32.0% | 69.6% | 17.3% |
| g3_q0.45 | barrier gate (midterm) | +0.87 | [-3.29, 3.48] | 68.6% | 53.6% | 89.2% | 36.3% |
| g3_q0.6 | barrier gate (midterm) | -0.41 | [-5.94, 3.71] | 82.4% | 71.4% | 96.8% | 57.6% |
| g3mon_q0.03 | barrier gate + trim | -3.03 | [-6.40, -0.75] | 3.9% | 1.1% | 86.0% | 11.1% |
| g3mon_q0.06 | barrier gate + trim | -2.91 | [-6.31, -0.65] | 7.8% | 2.5% | 89.0% | 11.5% |
| g3mon_q0.1 | barrier gate + trim | -2.73 | [-6.04, -0.50] | 13.4% | 5.6% | 91.1% | 12.0% |
| g3mon_q0.15 | barrier gate + trim | -2.36 | [-5.57, -0.08] | 20.5% | 10.8% | 91.9% | 13.0% |
| g3mon_q0.22 | barrier gate + trim | -1.61 | [-4.89, 0.63] | 31.2% | 19.4% | 92.3% | 14.8% |
| g3mon_q0.3 | barrier gate + trim | -0.38 | [-3.74, 2.13] | 45.9% | 31.3% | 93.6% | 19.9% |
| g3mon_q0.45 | barrier gate + trim | +0.20 | [-3.69, 3.19] | 68.5% | 53.5% | 97.0% | 36.4% |
| g3mon_q0.6 | barrier gate + trim | -0.58 | [-6.05, 3.72] | 82.4% | 71.4% | 98.2% | 57.2% |
| el24_q0.03 | expected loss, 24 h | -4.02 | [-9.91, 0.78] | 6.1% | 32.0% | 2.2% | 20.1% |
| el24_q0.06 | expected loss, 24 h | -6.86 | [-16.19, 1.29] | 11.9% | 45.1% | 5.4% | 31.9% |
| el24_q0.1 | expected loss, 24 h | -8.22 | [-18.87, 1.29] | 19.4% | 56.6% | 11.4% | 43.5% |
| el24_q0.15 | expected loss, 24 h | -8.97 | [-20.14, 1.14] | 28.5% | 67.2% | 19.9% | 54.5% |
| el24_q0.22 | expected loss, 24 h | -8.05 | [-18.70, 1.92] | 41.0% | 78.4% | 33.8% | 70.3% |
| el24_q0.3 | expected loss, 24 h | -7.29 | [-18.38, 2.67] | 54.0% | 87.1% | 49.2% | 82.9% |
| el24_q0.45 | expected loss, 24 h | -7.51 | [-18.64, 2.37] | 74.4% | 96.5% | 75.9% | 95.6% |
| el24_q0.6 | expected loss, 24 h | -7.75 | [-18.86, 2.10] | 90.3% | 99.6% | 91.7% | 99.6% |
| elep_q0.03 | expected loss, episode | -7.94 | [-16.02, -0.31] | 5.4% | 41.5% | 1.1% | 34.4% |
| elep_q0.06 | expected loss, episode | -7.82 | [-16.96, 0.26] | 11.0% | 58.6% | 3.4% | 50.5% |
| elep_q0.1 | expected loss, episode | -8.15 | [-17.86, 0.44] | 18.9% | 71.6% | 6.8% | 64.1% |
| elep_q0.15 | expected loss, episode | -7.39 | [-17.59, 1.70] | 27.8% | 80.6% | 11.9% | 75.5% |
| elep_q0.22 | expected loss, episode | -7.53 | [-18.42, 2.60] | 40.0% | 88.3% | 22.1% | 84.8% |
| elep_q0.3 | expected loss, episode | -7.79 | [-18.55, 2.06] | 53.5% | 93.5% | 35.5% | 91.4% |
| elep_q0.45 | expected loss, episode | -7.65 | [-18.76, 2.20] | 76.0% | 98.3% | 66.6% | 97.9% |
| elep_q0.6 | expected loss, episode | -7.77 | [-18.89, 2.04] | 91.2% | 99.6% | 90.2% | 99.7% |
| elhalf_q0.03 | expected loss, half-loss | -8.41 | [-17.41, -0.42] | 5.3% | 44.5% | 1.1% | 40.0% |
| elhalf_q0.06 | expected loss, half-loss | -8.82 | [-18.68, 0.46] | 10.6% | 60.5% | 2.7% | 54.8% |
| elhalf_q0.1 | expected loss, half-loss | -7.48 | [-17.16, 2.35] | 17.7% | 72.6% | 5.7% | 68.3% |
| elhalf_q0.15 | expected loss, half-loss | -7.34 | [-17.40, 2.32] | 26.3% | 81.7% | 10.1% | 78.4% |
| elhalf_q0.22 | expected loss, half-loss | -7.51 | [-18.30, 2.45] | 38.5% | 88.9% | 19.1% | 86.3% |
| elhalf_q0.3 | expected loss, half-loss | -7.75 | [-18.73, 2.12] | 52.0% | 93.5% | 31.8% | 91.8% |
| elhalf_q0.45 | expected loss, half-loss | -7.64 | [-18.79, 2.16] | 75.0% | 98.1% | 63.0% | 97.5% |
| elhalf_q0.6 | expected loss, half-loss | -7.76 | [-18.88, 2.06] | 91.0% | 99.5% | 89.6% | 99.6% |
| share_q0.03 | loss share | -0.12 | [-0.42, 0.06] | 2.3% | 0.4% | 2.1% | 0.5% |
| share_q0.06 | loss share | -0.37 | [-0.88, 0.07] | 7.6% | 1.7% | 9.1% | 1.3% |
| share_q0.1 | loss share | -0.65 | [-1.66, 0.11] | 15.0% | 4.0% | 21.1% | 2.8% |
| share_q0.15 | loss share | -1.07 | [-2.96, 0.19] | 24.0% | 7.8% | 34.5% | 4.7% |
| share_q0.22 | loss share | -1.16 | [-3.04, 0.28] | 34.8% | 13.6% | 49.2% | 8.8% |
| share_q0.3 | loss share | -1.07 | [-4.02, 1.40] | 47.4% | 24.2% | 66.0% | 16.7% |
| share_q0.45 | loss share | -1.43 | [-5.36, 2.24] | 68.8% | 46.5% | 87.1% | 38.2% |
| share_q0.6 | loss share | -1.51 | [-6.59, 3.09] | 85.1% | 69.9% | 96.1% | 62.9% |
| shareacct_q0.03 | loss share x account share | -0.12 | [-0.38, 0.11] | 2.3% | 0.4% | 2.4% | 0.5% |
| shareacct_q0.06 | loss share x account share | -0.30 | [-0.80, 0.20] | 6.6% | 1.7% | 8.5% | 1.8% |
| shareacct_q0.1 | loss share x account share | -0.84 | [-1.82, 0.05] | 12.2% | 4.1% | 16.3% | 2.5% |
| shareacct_q0.15 | loss share x account share | -1.12 | [-3.03, 0.13] | 18.3% | 7.3% | 23.8% | 4.5% |
| shareacct_q0.22 | loss share x account share | -0.98 | [-2.67, 0.39] | 26.5% | 12.7% | 33.3% | 9.3% |
| shareacct_q0.3 | loss share x account share | -0.60 | [-2.80, 1.59] | 37.1% | 20.3% | 43.6% | 15.8% |
| shareacct_q0.45 | loss share x account share | -1.42 | [-5.30, 1.76] | 59.1% | 40.8% | 64.8% | 35.0% |
| shareacct_q0.6 | loss share x account share | -2.08 | [-7.19, 2.99] | 81.2% | 67.2% | 87.0% | 61.2% |
| g2_q0.03 | position-only gate (midterm) | -0.11 | [-0.33, 0.09] | 7.8% | 0.9% | 5.1% | 0.0% |
| g2_q0.06 | position-only gate (midterm) | -0.35 | [-1.15, 0.18] | 13.0% | 2.1% | 11.4% | -0.2% |
| g2_q0.1 | position-only gate (midterm) | -0.36 | [-1.75, 0.47] | 20.5% | 4.8% | 21.5% | 0.3% |
| g2_q0.15 | position-only gate (midterm) | -0.40 | [-1.91, 0.57] | 29.2% | 10.0% | 35.4% | 2.1% |
| g2_q0.22 | position-only gate (midterm) | +1.12 | [-0.74, 2.44] | 42.2% | 20.6% | 56.7% | 9.5% |
| g2_q0.3 | position-only gate (midterm) | +1.32 | [-0.92, 2.70] | 54.2% | 32.0% | 73.3% | 17.3% |
| g2_q0.45 | position-only gate (midterm) | +1.16 | [-2.97, 3.76] | 71.5% | 52.9% | 90.4% | 35.9% |
| g2_q0.6 | position-only gate (midterm) | -0.80 | [-5.02, 3.21] | 86.7% | 68.9% | 96.8% | 56.3% |
| g2mon_q0.03 | position-only gate + trim | -3.05 | [-6.42, -0.77] | 5.7% | 0.7% | 86.9% | 11.1% |
| g2mon_q0.06 | position-only gate + trim | -2.95 | [-6.31, -0.69] | 9.8% | 1.6% | 89.4% | 11.4% |
| g2mon_q0.1 | position-only gate + trim | -2.81 | [-6.21, -0.57] | 16.0% | 3.8% | 91.1% | 11.7% |
| g2mon_q0.15 | position-only gate + trim | -2.41 | [-5.68, -0.20] | 24.1% | 8.3% | 91.7% | 12.8% |
| g2mon_q0.22 | position-only gate + trim | -1.60 | [-4.80, 0.62] | 39.0% | 18.8% | 92.4% | 15.0% |
| g2mon_q0.3 | position-only gate + trim | -0.70 | [-4.30, 1.78] | 53.2% | 31.3% | 93.8% | 19.5% |
| g2mon_q0.45 | position-only gate + trim | +0.18 | [-3.66, 3.11] | 71.4% | 52.8% | 96.9% | 35.9% |
| g2mon_q0.6 | position-only gate + trim | -1.14 | [-5.75, 2.70] | 86.7% | 68.8% | 97.9% | 55.6% |
| pep_q0.03 | probability, episode | -0.06 | [-0.16, 0.01] | 4.6% | 0.3% | 7.2% | -0.1% |
| pep_q0.06 | probability, episode | +0.04 | [-0.11, 0.24] | 9.5% | 1.1% | 15.3% | 0.3% |
| pep_q0.1 | probability, episode | +0.15 | [-0.12, 0.40] | 15.8% | 2.5% | 27.1% | 1.2% |
| pep_q0.15 | probability, episode | +0.23 | [-0.22, 0.57] | 22.5% | 4.6% | 39.3% | 2.5% |
| pep_q0.22 | probability, episode | +0.18 | [-0.56, 0.67] | 32.5% | 8.7% | 54.7% | 4.9% |
| pep_q0.3 | probability, episode | +0.26 | [-0.67, 1.04] | 43.8% | 15.1% | 69.2% | 9.7% |
| pep_q0.45 | probability, episode | +0.14 | [-2.37, 2.34] | 66.1% | 38.8% | 89.6% | 27.6% |
| pep_q0.6 | probability, episode | -4.18 | [-10.07, 1.37] | 85.9% | 70.3% | 97.4% | 57.3% |
| phalf_q0.03 | probability, half-loss | +0.09 | [-0.02, 0.22] | 3.0% | 0.3% | 4.1% | 0.4% |
| phalf_q0.06 | probability, half-loss | -0.05 | [-0.29, 0.20] | 7.8% | 1.5% | 11.7% | 0.8% |
| phalf_q0.1 | probability, half-loss | -0.24 | [-0.78, 0.20] | 14.3% | 3.3% | 21.3% | 1.5% |
| phalf_q0.15 | probability, half-loss | -0.01 | [-0.82, 0.65] | 21.7% | 6.4% | 33.9% | 3.5% |
| phalf_q0.22 | probability, half-loss | -0.04 | [-1.78, 1.24] | 31.3% | 11.6% | 49.3% | 6.8% |
| phalf_q0.3 | probability, half-loss | +0.21 | [-1.67, 1.73] | 42.4% | 19.6% | 64.5% | 12.7% |
| phalf_q0.45 | probability, half-loss | +0.78 | [-1.59, 3.67] | 65.0% | 42.9% | 87.6% | 33.0% |
| phalf_q0.6 | probability, half-loss | -1.20 | [-6.12, 4.22] | 85.5% | 71.5% | 97.2% | 61.1% |
| g1_q0.03 | tree gate (midterm) | -0.03 | [-0.10, 0.04] | 4.1% | 0.4% | 4.4% | -0.0% |
| g1_q0.06 | tree gate (midterm) | -0.27 | [-0.91, 0.06] | 9.1% | 1.5% | 11.3% | -0.4% |
| g1_q0.1 | tree gate (midterm) | -0.20 | [-0.84, 0.25] | 14.9% | 3.2% | 20.4% | 0.1% |
| g1_q0.15 | tree gate (midterm) | +0.13 | [-0.70, 0.74] | 22.4% | 6.4% | 33.1% | 1.5% |
| g1_q0.22 | tree gate (midterm) | -0.04 | [-1.34, 0.87] | 33.5% | 13.5% | 50.8% | 4.4% |
| g1_q0.3 | tree gate (midterm) | +0.43 | [-1.60, 2.04] | 47.2% | 27.2% | 69.9% | 12.9% |
| g1_q0.45 | tree gate (midterm) | +0.42 | [-2.39, 2.67] | 65.8% | 46.0% | 88.9% | 29.5% |
| g1_q0.6 | tree gate (midterm) | -2.37 | [-8.36, 2.95] | 79.3% | 62.4% | 95.9% | 47.6% |
| g1mon_q0.03 | tree gate + trim | -3.12 | [-6.49, -0.88] | 3.7% | 0.3% | 84.8% | 10.9% |
| g1mon_q0.06 | tree gate + trim | -3.05 | [-6.41, -0.76] | 8.0% | 1.2% | 87.9% | 11.1% |
| g1mon_q0.1 | tree gate + trim | -2.96 | [-6.31, -0.69] | 12.9% | 2.7% | 90.3% | 11.4% |
| g1mon_q0.15 | tree gate + trim | -2.74 | [-6.09, -0.50] | 19.5% | 5.6% | 91.5% | 12.0% |
| g1mon_q0.22 | tree gate + trim | -2.25 | [-5.55, -0.04] | 30.0% | 12.2% | 92.2% | 13.2% |
| g1mon_q0.3 | tree gate + trim | -1.32 | [-4.55, 0.85] | 45.0% | 25.9% | 93.5% | 16.8% |
| g1mon_q0.45 | tree gate + trim | -0.56 | [-4.16, 2.11] | 65.7% | 45.9% | 96.2% | 29.3% |
| g1mon_q0.6 | tree gate + trim | -3.00 | [-8.93, 2.32] | 79.3% | 62.4% | 98.0% | 46.4% |
