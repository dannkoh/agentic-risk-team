# Development half-year (Jul-Dec 2024), retrained gates

53,381 episodes, 29,487 traders; no-intervention replay: 0.404 liquidations per episode, $82.5M collateral lost (weighted). Primary cost measure: exposure removed. Intervals: 200 whole-trader draws.


## Test at equal exposure removed (primary): refused orders vanish

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Exposure removed (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | -0.0 | 10.8 | +5.31 | [-42.27, +10.64] | leverage cap | – |  | 99.5 | -0.53 | [-11.89, +0.73] | leverage cap | – |  | out of range |
| Tree gate | 0.06 | -0.1 | 20.5 | +4.32 | [-36.11, +19.93] | leverage cap | – |  | 98.3 | -1.43 | [-11.51, +2.12] | leverage cap | – |  | out of range |
| Tree gate | 0.1 | -0.4 | 30.7 | +20.35 | [-21.17, +29.28] | leverage cap | – |  | 97.2 | +2.51 | [-8.30, +3.19] | leverage cap | – |  | out of range |
| Tree gate | 0.15 | -0.3 | 41.4 | -6.38 | [-12.34, +40.83] | leverage cap | – |  | 94.9 | -4.26 | [-6.48, +5.71] | leverage cap | – |  | out of range |
| Tree gate | 0.22 | 0.4 | 54.7 | +30.87 | [-6.33, +53.10] | leverage cap | +54.17 | [+52.34, +55.54] | 90.2 | +4.34 | [-5.85, +11.13] | leverage cap | +9.42 | [+6.68, +12.00] | no |
| Tree gate | 0.3 | 2.1 | 68.0 | -0.85 | [-3.32, +21.32] | leverage cap | +64.90 | [+62.82, +66.96] | 84.1 | -1.42 | [-3.90, +4.54] | leverage cap | +13.69 | [+11.02, +16.70] | no |
| Tree gate | 0.45 | 8.4 | 82.2 | +0.67 | [-1.53, +2.94] | leverage cap | +70.05 | [+66.65, +72.75] | 71.7 | -0.59 | [-2.76, +1.84] | leverage cap | +19.63 | [+16.61, +23.38] | no |
| Tree gate | 0.6 | 25.1 | 93.0 | +0.13 | [-0.36, +0.60] | leverage cap | – |  | 53.8 | +0.74 | [-1.07, +2.32] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | -0.0 | 16.8 | +13.72 | [-24.96, +16.87] | leverage cap | – |  | 99.9 | -0.52 | [-8.17, +0.09] | leverage cap | – |  | out of range |
| Position-only gate | 0.06 | -0.1 | 25.0 | +11.66 | [-24.02, +24.78] | leverage cap | – |  | 99.7 | -2.28 | [-10.54, +0.37] | leverage cap | – |  | out of range |
| Position-only gate | 0.1 | -0.1 | 33.2 | +9.78 | [-15.07, +32.87] | leverage cap | – |  | 99.2 | -3.76 | [-9.01, +0.92] | leverage cap | – |  | out of range |
| Position-only gate | 0.15 | -0.5 | 42.8 | +29.74 | [-9.12, +33.57] | leverage cap | – |  | 98.1 | +1.38 | [-9.22, +1.87] | leverage cap | – |  | out of range |
| Position-only gate | 0.22 | -0.6 | 55.3 | +40.62 | [+4.55, +53.00] | leverage cap | – |  | 95.3 | +3.94 | [-5.86, +4.81] | leverage cap | – |  | out of range |
| Position-only gate | 0.3 | 0.3 | 66.9 | +45.40 | [+5.88, +65.23] | leverage cap | +66.41 | [+65.05, +67.92] | 91.3 | +3.79 | [-6.20, +9.62] | leverage cap | +8.36 | [+6.12, +10.55] | yes |
| Position-only gate | 0.45 | 4.9 | 82.1 | +6.55 | [+4.49, +8.51] | leverage cap | +75.04 | [+72.29, +77.20] | 78.3 | -0.76 | [-2.74, +0.81] | leverage cap | +16.66 | [+13.66, +20.09] | yes |
| Position-only gate | 0.6 | 16.9 | 91.7 | +2.65 | [-0.09, +4.83] | leverage cap | +70.15 | [+64.40, +73.01] | 61.9 | +0.54 | [-2.73, +2.80] | leverage cap | +22.51 | [+18.97, +26.71] | no |
| Barrier gate | 0.03 | -0.5 | 15.6 | +1.26 | [-36.38, +3.53] | leverage cap | – |  | 98.6 | +0.69 | [-9.80, +0.96] | leverage cap | – |  | out of range |
| Barrier gate | 0.06 | -0.8 | 23.5 | -4.45 | [-27.53, +8.38] | leverage cap | – |  | 97.0 | +0.52 | [-6.65, +2.38] | leverage cap | – |  | out of range |
| Barrier gate | 0.1 | -1.1 | 31.3 | – |  | – | – |  | 95.1 | – |  | – | – |  | out of range |
| Barrier gate | 0.15 | -1.0 | 39.2 | – |  | – | – |  | 92.6 | – |  | – | – |  | out of range |
| Barrier gate | 0.22 | 0.2 | 49.7 | +37.90 | [-7.40, +49.28] | leverage cap | +49.41 | [+47.53, +51.03] | 88.9 | +8.38 | [-1.95, +12.70] | leverage cap | +10.89 | [+8.24, +12.51] | no |
| Barrier gate | 0.3 | 2.4 | 61.1 | -8.67 | [-11.53, -3.83] | leverage cap | +57.58 | [+55.34, +59.78] | 83.0 | -0.99 | [-3.16, +1.59] | leverage cap | +14.45 | [+11.59, +17.58] | no |
| Barrier gate | 0.45 | 10.5 | 79.3 | -4.10 | [-6.25, -2.26] | leverage cap | +64.79 | [+61.33, +67.00] | 69.9 | -0.89 | [-3.25, +1.45] | leverage cap | +19.74 | [+16.36, +23.32] | no |
| Barrier gate | 0.6 | 27.1 | 91.1 | -2.22 | [-3.04, -1.26] | leverage cap | – |  | 51.1 | +1.80 | [-1.59, +4.98] | leverage cap | – |  | out of range |
| Logistic gate | 0.03 | -0.1 | 16.5 | +2.51 | [-34.87, +16.07] | leverage cap | – |  | 99.9 | -2.61 | [-10.07, +0.11] | leverage cap | – |  | out of range |
| Logistic gate | 0.06 | -0.2 | 25.5 | -14.05 | [-23.67, +24.38] | leverage cap | – |  | 99.7 | -7.37 | [-9.38, +0.31] | leverage cap | – |  | out of range |
| Logistic gate | 0.1 | -0.4 | 35.0 | +23.58 | [-13.08, +30.51] | leverage cap | – |  | 99.0 | +0.59 | [-9.52, +0.89] | leverage cap | – |  | out of range |
| Logistic gate | 0.15 | -0.4 | 44.7 | +34.40 | [-3.03, +41.37] | leverage cap | – |  | 97.6 | +2.05 | [-7.10, +2.49] | leverage cap | – |  | out of range |
| Logistic gate | 0.22 | -0.1 | 57.2 | +38.28 | [+3.39, +56.62] | leverage cap | – |  | 95.0 | +1.31 | [-7.07, +5.81] | leverage cap | – |  | out of range |
| Logistic gate | 0.3 | 0.8 | 68.4 | +13.80 | [-0.98, +65.74] | leverage cap | +67.22 | [+65.59, +68.84] | 90.7 | -3.17 | [-8.54, +9.89] | leverage cap | +8.47 | [+6.24, +11.27] | no |
| Logistic gate | 0.45 | 5.7 | 83.0 | +5.64 | [+2.97, +7.93] | leverage cap | +74.73 | [+71.89, +76.75] | 77.2 | -1.13 | [-3.95, +0.68] | leverage cap | +16.93 | [+13.95, +20.32] | yes |
| Logistic gate | 0.6 | 16.8 | 92.2 | +3.20 | [+0.25, +5.48] | leverage cap | +70.70 | [+64.80, +73.43] | 62.2 | +0.21 | [-2.95, +2.63] | leverage cap | +22.17 | [+18.34, +26.23] | yes |
| Half-loss gate | 0.03 | 0.6 | 4.0 | -37.16 | [-65.56, -13.17] | leverage cap | +3.10 | [+2.03, +4.21] | 99.7 | -9.10 | [-17.73, -3.22] | leverage cap | -0.32 | [-1.96, +0.69] | no |
| Half-loss gate | 0.06 | 0.9 | 12.3 | -47.17 | [-58.99, -14.23] | leverage cap | +11.03 | [+9.06, +12.75] | 98.2 | -11.81 | [-17.64, -3.94] | leverage cap | +0.88 | [-0.99, +2.54] | no |
| Half-loss gate | 0.1 | 1.0 | 21.6 | -38.94 | [-50.53, +5.00] | leverage cap | +20.07 | [+17.67, +22.23] | 96.9 | -10.92 | [-16.88, -0.16] | leverage cap | +2.03 | [+0.18, +4.20] | no |
| Half-loss gate | 0.15 | 2.0 | 31.9 | -36.34 | [-43.53, -24.76] | leverage cap | +28.97 | [+25.96, +31.50] | 94.2 | -11.23 | [-15.56, -6.06] | leverage cap | +3.73 | [+1.49, +6.16] | no |
| Half-loss gate | 0.22 | 3.0 | 46.6 | -24.78 | [-29.30, -17.93] | leverage cap | +42.31 | [+39.44, +44.79] | 90.8 | -9.79 | [-13.44, -5.95] | leverage cap | +6.19 | [+3.80, +8.67] | no |
| Half-loss gate | 0.3 | 5.3 | 59.8 | -16.55 | [-22.15, -11.71] | leverage cap | +52.23 | [+47.94, +55.44] | 84.4 | -7.57 | [-11.54, -4.31] | leverage cap | +10.16 | [+7.15, +13.15] | no |
| Half-loss gate | 0.45 | 12.7 | 79.6 | -5.76 | [-9.84, -2.79] | leverage cap | +62.64 | [+57.10, +65.85] | 70.7 | -4.08 | [-7.91, -1.04] | leverage cap | +17.03 | [+13.38, +20.85] | no |
| Half-loss gate | 0.6 | 28.5 | 92.3 | -1.38 | [-1.96, -0.40] | leverage cap | – |  | 52.8 | -1.21 | [-3.95, +2.08] | leverage cap | – |  | out of range |
| g1 and trim | 0.03 | 5.1 | 84.0 | +2.05 | [-4.93, +4.94] | leverage cap and trim | – |  | 87.1 | +0.15 | [-4.21, +0.27] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 5.1 | 86.4 | +1.22 | [-2.31, +6.40] | leverage cap and trim | – |  | 86.6 | +0.30 | [-3.88, +0.66] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 5.0 | 88.1 | +1.28 | [-0.94, +3.57] | leverage cap and trim | – |  | 86.0 | +0.57 | [-3.22, +1.16] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 4.9 | 88.9 | +0.86 | [-0.05, +2.35] | leverage cap and trim | – |  | 85.0 | +0.73 | [-2.09, +1.78] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | 5.0 | 89.6 | +0.40 | [+0.47, +6.06] | leverage cap and trim | – |  | 83.2 | -0.84 | [-0.68, +4.19] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.3 | 5.6 | 90.6 | +0.71 | [+0.52, +7.66] | leverage cap and trim | – |  | 80.1 | -0.32 | [-1.70, +4.37] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.45 | 9.8 | 92.9 | +1.15 | [+0.71, +1.74] | leverage cap and trim | – |  | 70.7 | +0.25 | [-0.97, +2.33] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 25.2 | 95.7 | +0.31 | [+0.05, +0.60] | leverage cap and trim | – |  | 54.0 | +0.78 | [-1.14, +2.33] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.03 | 5.0 | 87.7 | +0.21 | [-1.12, +1.64] | leverage cap and trim | – |  | 86.2 | -0.79 | [-3.50, +0.59] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | 4.9 | 88.6 | +0.73 | [-0.55, +1.86] | leverage cap and trim | – |  | 85.4 | +0.54 | [-2.99, +1.18] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 4.9 | 89.0 | +0.92 | [-0.15, +1.76] | leverage cap and trim | – |  | 84.7 | +1.03 | [-2.08, +1.84] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 4.9 | 89.3 | +1.09 | [+0.27, +2.34] | leverage cap and trim | – |  | 83.7 | +1.82 | [-0.81, +2.95] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.22 | 5.1 | 89.7 | +4.47 | [+0.67, +11.05] | leverage cap and trim | – |  | 82.1 | +4.87 | [+0.76, +5.88] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.3 | 5.5 | 90.3 | +2.20 | [+0.25, +11.13] | leverage cap and trim | – |  | 79.3 | +1.89 | [-0.38, +8.37] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 12.0 | 92.9 | +0.48 | [+0.08, +0.88] | leverage cap and trim | – |  | 68.7 | -0.25 | [-1.91, +1.99] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 26.9 | 95.6 | -0.02 | [-0.41, +0.45] | leverage cap and trim | – |  | 51.5 | +1.75 | [-1.71, +5.10] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | 5.2 | 79.8 | +0.44 | [-9.13, +1.45] | leverage cap and trim | – |  | 87.3 | -0.39 | [-6.24, +0.34] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 5.3 | 82.1 | +0.93 | [-8.00, +3.81] | leverage cap and trim | – |  | 86.7 | -1.00 | [-7.61, +1.08] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 5.5 | 84.4 | -4.05 | [-6.03, +4.23] | leverage cap and trim | – |  | 85.9 | -4.87 | [-7.52, +0.60] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 5.7 | 86.8 | -3.17 | [-3.61, +2.34] | leverage cap and trim | – |  | 84.9 | -5.42 | [-7.89, -1.52] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 6.3 | 89.3 | -0.86 | [-1.40, -0.49] | leverage cap and trim | – |  | 82.9 | -4.87 | [-7.15, -2.70] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 7.9 | 90.7 | -0.38 | [-0.99, +0.13] | leverage cap and trim | – |  | 79.5 | -5.18 | [-7.67, -2.52] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 14.4 | 93.0 | -0.21 | [-1.38, +0.47] | leverage cap and trim | – |  | 69.1 | -3.24 | [-5.98, -0.87] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 28.6 | 95.4 | -0.31 | [-0.66, +0.13] | leverage cap and trim | – |  | 52.8 | -1.21 | [-3.85, +2.10] | leverage cap and trim | – |  | no |

## Test at equal orders refused: refused orders vanish

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Orders refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 7.8 | 10.8 | -7.71 | [-9.86, -6.02] | account stop | +6.09 | [+5.30, +6.88] | 99.5 | -8.52 | [-10.48, -6.99] | account stop | -2.79 | [-3.31, -2.36] | no |
| Tree gate | 0.06 | 14.1 | 20.5 | -12.91 | [-16.15, -10.29] | account stop | +12.10 | [+10.73, +13.39] | 98.3 | -14.66 | [-17.92, -11.87] | account stop | -4.28 | [-5.12, -3.37] | no |
| Tree gate | 0.1 | 20.8 | 30.7 | -18.88 | [-23.36, -15.31] | account stop | +18.17 | [+16.48, +19.60] | 97.2 | -21.48 | [-26.14, -17.49] | account stop | -6.10 | [-7.39, -4.90] | no |
| Tree gate | 0.15 | 27.3 | 41.4 | -21.37 | [-24.64, -18.46] | account stop | +23.56 | [+21.86, +25.17] | 94.9 | -27.46 | [-33.03, -22.13] | account stop | -7.86 | [-9.60, -6.12] | no |
| Tree gate | 0.22 | 34.9 | 54.7 | -20.58 | [-23.31, -17.91] | account stop | +30.52 | [+28.83, +32.13] | 90.2 | -33.14 | [-38.64, -28.03] | account stop | -7.82 | [-10.20, -5.29] | no |
| Tree gate | 0.3 | 43.4 | 68.0 | +4.04 | [+1.98, +6.80] | leverage cap | +36.20 | [+35.00, +38.03] | 84.1 | +0.53 | [-0.87, +2.15] | leverage cap | -8.66 | [-11.38, -5.60] | yes |
| Tree gate | 0.45 | 57.2 | 82.2 | +0.30 | [-0.52, +1.05] | leverage cap | – |  | 71.7 | -1.02 | [-2.19, +0.47] | leverage cap | – |  | out of range |
| Tree gate | 0.6 | 71.2 | 93.0 | -0.47 | [-0.80, -0.18] | leverage cap | – |  | 53.8 | -1.58 | [-3.06, -0.15] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | 11.6 | 16.8 | -10.93 | [-13.74, -8.02] | account stop | +9.78 | [+8.91, +10.65] | 99.9 | -13.50 | [-16.14, -11.35] | account stop | -4.90 | [-5.42, -4.36] | no |
| Position-only gate | 0.06 | 16.9 | 25.0 | -15.22 | [-19.19, -11.34] | account stop | +14.88 | [+13.83, +15.93] | 99.7 | -19.40 | [-23.03, -16.16] | account stop | -6.91 | [-7.66, -6.25] | no |
| Position-only gate | 0.1 | 21.8 | 33.2 | -18.75 | [-23.17, -14.77] | account stop | +19.84 | [+18.38, +21.26] | 99.2 | -24.65 | [-29.30, -20.53] | account stop | -8.72 | [-9.68, -7.79] | no |
| Position-only gate | 0.15 | 27.3 | 42.8 | -19.92 | [-23.04, -16.83] | account stop | +24.97 | [+23.31, +26.56] | 98.1 | -30.50 | [-35.74, -25.88] | account stop | -10.94 | [-12.23, -9.88] | no |
| Position-only gate | 0.22 | 34.6 | 55.3 | -19.45 | [-22.38, -16.71] | account stop | +31.41 | [+29.70, +33.14] | 95.3 | -37.84 | [-43.57, -32.94] | account stop | -12.73 | [-14.29, -11.23] | no |
| Position-only gate | 0.3 | 42.1 | 66.9 | +6.14 | [+3.95, +8.07] | leverage cap | +36.26 | [+34.72, +38.04] | 91.3 | -5.40 | [-7.20, -3.83] | leverage cap | -14.79 | [-16.96, -12.37] | yes |
| Position-only gate | 0.45 | 56.9 | 82.1 | +0.43 | [-0.54, +1.48] | leverage cap | – |  | 78.3 | -7.33 | [-8.98, -5.53] | leverage cap | – |  | out of range |
| Position-only gate | 0.6 | 70.0 | 91.7 | -1.18 | [-1.67, -0.72] | leverage cap | – |  | 61.9 | -7.19 | [-9.06, -5.03] | leverage cap | – |  | out of range |
| Barrier gate | 0.03 | 12.6 | 15.6 | -14.49 | [-17.38, -12.00] | account stop | +7.98 | [+7.06, +8.85] | 98.6 | -13.35 | [-16.22, -10.83] | account stop | -4.02 | [-4.68, -3.43] | no |
| Barrier gate | 0.06 | 17.4 | 23.5 | -17.83 | [-21.43, -14.92] | account stop | +13.05 | [+12.08, +14.19] | 97.0 | -17.23 | [-21.09, -13.79] | account stop | -4.41 | [-5.37, -3.51] | no |
| Barrier gate | 0.1 | 22.2 | 31.3 | -21.45 | [-25.53, -17.79] | account stop | +17.68 | [+16.41, +19.06] | 95.1 | -20.94 | [-25.96, -16.40] | account stop | -4.82 | [-6.19, -3.55] | no |
| Barrier gate | 0.15 | 27.2 | 39.2 | -23.47 | [-26.39, -20.94] | account stop | +21.37 | [+19.86, +22.82] | 92.6 | -24.96 | [-30.75, -20.18] | account stop | -5.45 | [-7.38, -3.91] | no |
| Barrier gate | 0.22 | 34.0 | 49.7 | -24.01 | [-26.65, -21.90] | account stop | +26.31 | [+24.64, +27.80] | 88.9 | -30.52 | [-35.95, -25.46] | account stop | -5.92 | [-8.10, -3.93] | no |
| Barrier gate | 0.3 | 41.6 | 61.1 | +1.48 | [+0.22, +2.42] | leverage cap | +30.90 | [+29.34, +32.48] | 83.0 | +3.30 | [+1.61, +4.98] | leverage cap | -6.15 | [-9.11, -3.68] | yes |
| Barrier gate | 0.45 | 56.4 | 79.3 | -1.86 | [-2.70, -1.07] | leverage cap | – |  | 69.9 | +1.76 | [+0.12, +3.62] | leverage cap | – |  | out of range |
| Barrier gate | 0.6 | 70.6 | 91.1 | -2.08 | [-2.52, -1.66] | leverage cap | – |  | 51.1 | +2.34 | [+0.27, +4.41] | leverage cap | – |  | out of range |
| Logistic gate | 0.03 | 10.3 | 16.5 | -8.05 | [-10.83, -5.68] | account stop | +10.30 | [+9.48, +11.16] | 99.9 | -11.92 | [-14.14, -9.95] | account stop | -4.30 | [-4.81, -3.81] | no |
| Logistic gate | 0.06 | 15.6 | 25.5 | -11.53 | [-15.40, -8.10] | account stop | +16.17 | [+15.11, +17.38] | 99.7 | -17.82 | [-21.33, -14.77] | account stop | -6.33 | [-7.04, -5.60] | no |
| Logistic gate | 0.1 | 21.1 | 35.0 | -15.24 | [-20.14, -11.06] | account stop | +22.28 | [+20.79, +23.67] | 99.0 | -23.64 | [-28.39, -19.63] | account stop | -8.09 | [-9.15, -7.20] | no |
| Logistic gate | 0.15 | 26.7 | 44.7 | -17.04 | [-20.31, -13.73] | account stop | +27.38 | [+25.81, +29.06] | 97.6 | -29.29 | [-34.50, -24.37] | account stop | -10.18 | [-11.44, -9.06] | no |
| Logistic gate | 0.22 | 34.2 | 57.2 | -16.86 | [-19.83, -14.08] | account stop | +33.63 | [+32.01, +35.38] | 95.0 | -36.90 | [-43.13, -32.25] | account stop | -12.14 | [-13.70, -10.62] | no |
| Logistic gate | 0.3 | 41.8 | 68.4 | +8.36 | [+6.09, +10.03] | leverage cap | +38.04 | [+36.39, +39.90] | 90.7 | -4.51 | [-6.35, -2.88] | leverage cap | -13.94 | [-16.27, -11.37] | yes |
| Logistic gate | 0.45 | 56.7 | 83.0 | +1.52 | [+0.34, +2.65] | leverage cap | – |  | 77.2 | -5.98 | [-7.52, -4.07] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | 70.2 | 92.2 | -0.76 | [-1.24, -0.22] | leverage cap | – |  | 62.2 | -7.96 | [-10.13, -5.52] | leverage cap | – |  | out of range |
| Half-loss gate | 0.03 | 3.9 | 4.0 | -5.39 | [-6.55, -4.44] | account stop | +1.62 | [+0.80, +2.46] | 99.7 | -4.29 | [-5.72, -2.91] | account stop | -1.38 | [-2.62, -0.47] | no |
| Half-loss gate | 0.06 | 9.2 | 12.3 | -9.47 | [-11.64, -7.63] | account stop | +6.81 | [+5.35, +8.17] | 98.2 | -8.88 | [-11.19, -6.45] | account stop | -2.12 | [-3.57, -0.77] | no |
| Half-loss gate | 0.1 | 14.5 | 21.6 | -12.96 | [-16.22, -10.55] | account stop | +12.84 | [+11.12, +14.54] | 96.9 | -13.84 | [-17.28, -10.00] | account stop | -3.13 | [-4.72, -1.38] | no |
| Half-loss gate | 0.15 | 21.1 | 31.9 | -18.22 | [-22.22, -15.10] | account stop | +19.20 | [+17.17, +21.00] | 94.2 | -18.75 | [-23.37, -14.75] | account stop | -3.23 | [-5.39, -1.12] | no |
| Half-loss gate | 0.22 | 30.6 | 46.6 | -21.63 | [-24.02, -19.23] | account stop | +25.97 | [+23.53, +27.98] | 90.8 | -27.79 | [-32.33, -23.29] | account stop | -5.71 | [-7.91, -2.99] | no |
| Half-loss gate | 0.3 | 39.9 | 59.8 | -23.63 | [-25.43, -21.41] | account stop | +31.17 | [+28.65, +33.24] | 84.4 | -34.22 | [-38.81, -29.01] | account stop | -6.14 | [-9.38, -2.53] | no |
| Half-loss gate | 0.45 | 55.0 | 79.6 | -0.07 | [-1.14, +0.97] | leverage cap | – |  | 70.7 | +2.70 | [-0.42, +6.37] | leverage cap | – |  | out of range |
| Half-loss gate | 0.6 | 69.7 | 92.3 | -0.42 | [-0.92, +0.05] | leverage cap | – |  | 52.8 | +2.49 | [-0.58, +5.74] | leverage cap | – |  | out of range |
| g1 and trim | 0.03 | 6.1 | 84.0 | +1.62 | [+1.33, +1.93] | leverage cap and trim | – |  | 87.1 | -6.74 | [-8.92, -4.97] | account stop and trim | – |  | yes |
| g1 and trim | 0.06 | 11.4 | 86.4 | +0.56 | [+0.24, +0.93] | leverage cap and trim | – |  | 86.6 | -12.43 | [-16.39, -9.09] | account stop and trim | – |  | yes |
| g1 and trim | 0.1 | 17.5 | 88.1 | +0.15 | [+0.02, +0.30] | leverage cap and trim | – |  | 86.0 | -18.41 | [-22.68, -13.97] | account stop and trim | – |  | yes |
| g1 and trim | 0.15 | 23.7 | 88.9 | -0.80 | [-1.83, +0.27] | account stop and trim | – |  | 85.0 | -23.60 | [-27.55, -19.21] | account stop and trim | – |  | no |
| g1 and trim | 0.22 | 32.0 | 89.6 | -3.05 | [-4.11, -2.02] | account stop and trim | – |  | 83.2 | -30.03 | [-34.88, -25.15] | account stop and trim | – |  | no |
| g1 and trim | 0.3 | 42.1 | 90.6 | +1.11 | [+0.88, +1.38] | leverage cap and trim | – |  | 80.1 | +1.13 | [+0.48, +1.90] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.45 | 56.9 | 92.9 | +1.16 | [+0.81, +1.48] | leverage cap and trim | – |  | 70.7 | +0.29 | [-0.61, +1.29] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 71.2 | 95.7 | +0.06 | [-0.17, +0.33] | leverage cap and trim | – |  | 54.0 | -1.67 | [-3.11, -0.27] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 11.2 | 87.7 | +1.96 | [+1.73, +2.21] | leverage cap and trim | – |  | 86.2 | -11.71 | [-15.19, -8.39] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 15.2 | 88.6 | +0.83 | [+0.66, +1.00] | leverage cap and trim | – |  | 85.4 | -15.60 | [-19.75, -11.26] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 19.4 | 89.0 | +0.74 | [-0.28, +1.77] | account stop and trim | – |  | 84.7 | -19.05 | [-22.95, -14.70] | account stop and trim | – |  | no |
| g3 and trim | 0.15 | 24.0 | 89.3 | -0.56 | [-1.48, +0.45] | account stop and trim | – |  | 83.7 | -22.68 | [-26.58, -18.14] | account stop and trim | – |  | no |
| g3 and trim | 0.22 | 30.8 | 89.7 | -2.57 | [-3.54, -1.67] | account stop and trim | – |  | 82.1 | -27.79 | [-32.22, -22.71] | account stop and trim | – |  | no |
| g3 and trim | 0.3 | 39.4 | 90.3 | +1.15 | [+1.00, +1.33] | leverage cap and trim | – |  | 79.3 | +3.06 | [+2.27, +4.07] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 56.0 | 92.9 | +1.34 | [+1.00, +1.65] | leverage cap and trim | – |  | 68.7 | +3.07 | [+1.59, +4.77] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 70.6 | 95.6 | +0.01 | [-0.26, +0.28] | leverage cap and trim | – |  | 51.5 | +2.05 | [+0.20, +3.98] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.03 | 2.3 | 79.8 | -0.03 | [-0.23, +0.15] | leverage cap and trim | – |  | 87.3 | -2.43 | [-3.18, -1.65] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 6.8 | 82.1 | -0.74 | [-1.14, -0.42] | leverage cap and trim | – |  | 86.7 | -7.11 | [-9.32, -5.11] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 11.9 | 84.4 | -1.85 | [-2.34, -1.31] | leverage cap and trim | – |  | 85.9 | -12.25 | [-16.29, -8.56] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 18.3 | 86.8 | -1.23 | [-1.62, -0.82] | leverage cap and trim | – |  | 84.9 | -18.21 | [-22.39, -13.55] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 27.9 | 89.3 | -1.87 | [-2.88, -0.86] | account stop and trim | – |  | 82.9 | -25.77 | [-29.93, -21.20] | account stop and trim | – |  | no |
| g5 and trim | 0.3 | 37.7 | 90.7 | +1.54 | [+1.25, +1.84] | leverage cap and trim | – |  | 79.5 | +3.07 | [+1.80, +5.17] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.45 | 54.7 | 93.0 | +1.66 | [+1.24, +2.09] | leverage cap and trim | – |  | 69.1 | +4.02 | [+1.47, +7.37] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.6 | 69.7 | 95.4 | +0.07 | [-0.24, +0.37] | leverage cap and trim | – |  | 52.8 | +2.48 | [-0.36, +5.56] | leverage cap and trim | – |  | no |

## Test at equal notional refused: refused orders vanish

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Notional refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 1.8 | 10.8 | +4.73 | [+2.50, +6.28] | leverage cap | +8.68 | [+7.73, +9.67] | 99.5 | -1.29 | [-2.22, -0.55] | account stop | -0.94 | [-1.59, -0.38] | yes |
| Tree gate | 0.06 | 4.6 | 20.5 | +6.46 | [+3.76, +8.66] | leverage cap | +15.13 | [+13.25, +16.90] | 98.3 | -3.04 | [-5.03, -1.64] | account stop | -2.12 | [-3.14, -1.32] | yes |
| Tree gate | 0.1 | 8.7 | 30.7 | +7.52 | [+4.91, +10.27] | leverage cap | +20.57 | [+17.98, +22.96] | 97.2 | -6.10 | [-9.05, -4.10] | account stop | -4.39 | [-5.71, -3.25] | yes |
| Tree gate | 0.15 | 14.4 | 41.4 | +7.28 | [+4.91, +9.43] | leverage cap | +24.68 | [+21.44, +28.06] | 94.9 | -9.76 | [-13.63, -7.02] | account stop | -7.03 | [-8.80, -5.14] | yes |
| Tree gate | 0.22 | 22.6 | 54.7 | +6.62 | [+3.39, +9.65] | leverage cap | +28.60 | [+24.58, +32.95] | 90.2 | -13.43 | [-19.52, -9.44] | account stop | -9.58 | [-11.85, -7.01] | yes |
| Tree gate | 0.3 | 31.5 | 68.0 | +5.02 | [-2.68, +14.35] | account stop | – |  | 84.1 | -16.74 | [-23.07, -11.36] | account stop | – |  | out of range |
| Tree gate | 0.45 | 46.4 | 82.2 | +0.27 | [-2.18, +7.81] | account stop | – |  | 71.7 | -20.23 | [-24.56, -13.36] | account stop | – |  | out of range |
| Tree gate | 0.6 | 64.8 | 93.0 | -0.05 | [-0.40, +0.24] | leverage cap | – |  | 53.8 | +0.04 | [-1.25, +1.30] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | 0.6 | 16.8 | +14.76 | [+13.78, +15.77] | leverage cap | +16.08 | [+15.16, +17.12] | 99.9 | -0.54 | [-0.78, -0.39] | account stop | -0.42 | [-0.55, -0.31] | yes |
| Position-only gate | 0.06 | 1.7 | 25.0 | +19.26 | [+17.25, +20.74] | leverage cap | +23.05 | [+21.75, +24.14] | 99.7 | -1.43 | [-2.07, -0.96] | account stop | -1.09 | [-1.39, -0.79] | yes |
| Position-only gate | 0.1 | 3.7 | 33.2 | +21.21 | [+19.06, +23.19] | leverage cap | +28.79 | [+27.20, +30.18] | 99.2 | -3.06 | [-4.29, -2.25] | account stop | -2.32 | [-2.87, -1.84] | yes |
| Position-only gate | 0.15 | 7.8 | 42.8 | +21.52 | [+19.65, +23.20] | leverage cap | +33.71 | [+31.64, +35.65] | 98.1 | -6.08 | [-8.56, -4.50] | account stop | -4.54 | [-5.59, -3.47] | yes |
| Position-only gate | 0.22 | 14.2 | 55.3 | +21.46 | [+19.73, +23.08] | leverage cap | +38.77 | [+35.83, +41.53] | 95.3 | -9.95 | [-14.12, -7.31] | account stop | -7.25 | [-8.67, -5.59] | yes |
| Position-only gate | 0.3 | 21.8 | 66.9 | +20.05 | [+17.39, +22.92] | leverage cap | +41.56 | [+37.99, +45.27] | 91.3 | -13.79 | [-19.74, -9.88] | account stop | -9.96 | [-12.07, -7.23] | yes |
| Position-only gate | 0.45 | 39.4 | 82.1 | +9.03 | [+1.17, +16.88] | account stop | – |  | 78.3 | -19.39 | [-25.83, -12.85] | account stop | – |  | out of range |
| Position-only gate | 0.6 | 57.7 | 91.7 | +2.37 | [+1.49, +3.23] | leverage cap | – |  | 61.9 | +0.21 | [-1.23, +1.78] | leverage cap | – |  | out of range |
| Barrier gate | 0.03 | 5.7 | 15.6 | -1.01 | [-2.63, +0.27] | leverage cap | +8.94 | [+7.34, +10.31] | 98.6 | -4.46 | [-6.71, -3.26] | account stop | -3.34 | [-4.38, -2.46] | no |
| Barrier gate | 0.06 | 9.2 | 23.5 | -0.80 | [-2.81, +1.18] | leverage cap | +12.72 | [+10.57, +14.64] | 97.0 | -6.46 | [-9.56, -4.53] | account stop | -4.64 | [-5.84, -3.55] | no |
| Barrier gate | 0.1 | 13.0 | 31.3 | -0.34 | [-2.66, +1.65] | leverage cap | +16.11 | [+13.60, +18.41] | 95.1 | -8.49 | [-12.57, -5.96] | account stop | -5.99 | [-7.53, -4.17] | no |
| Barrier gate | 0.15 | 17.6 | 39.2 | -0.39 | [-2.45, +1.52] | leverage cap | +18.70 | [+15.83, +21.98] | 92.6 | -10.71 | [-15.89, -7.49] | account stop | -7.44 | [-9.44, -5.30] | no |
| Barrier gate | 0.22 | 24.1 | 49.7 | -1.20 | [-3.41, +0.94] | leverage cap | +21.83 | [+18.79, +26.14] | 88.9 | -13.78 | [-19.85, -9.52] | account stop | -9.88 | [-12.08, -7.21] | no |
| Barrier gate | 0.3 | 32.4 | 61.1 | -2.98 | [-10.00, +4.18] | account stop | – |  | 83.0 | -16.61 | [-22.26, -11.43] | account stop | – |  | out of range |
| Barrier gate | 0.45 | 48.9 | 79.3 | -2.62 | [-3.55, -1.57] | leverage cap | – |  | 69.9 | +0.84 | [-0.77, +2.67] | leverage cap | – |  | out of range |
| Barrier gate | 0.6 | 66.4 | 91.1 | -2.51 | [-2.95, -2.08] | leverage cap | – |  | 51.1 | +0.70 | [-1.08, +2.45] | leverage cap | – |  | out of range |
| Logistic gate | 0.03 | 0.8 | 16.5 | +13.88 | [+12.66, +15.05] | leverage cap | +15.59 | [+14.53, +16.64] | 99.9 | -0.69 | [-1.05, -0.47] | account stop | -0.54 | [-0.73, -0.36] | yes |
| Logistic gate | 0.06 | 2.0 | 25.5 | +18.66 | [+16.77, +20.34] | leverage cap | +23.16 | [+21.93, +24.51] | 99.7 | -1.75 | [-2.52, -1.28] | account stop | -1.35 | [-1.73, -1.02] | yes |
| Logistic gate | 0.1 | 4.6 | 35.0 | +20.92 | [+18.94, +22.54] | leverage cap | +29.61 | [+27.85, +31.15] | 99.0 | -3.78 | [-5.65, -2.67] | account stop | -2.87 | [-3.75, -2.13] | yes |
| Logistic gate | 0.15 | 8.1 | 44.7 | +22.79 | [+20.37, +24.96] | leverage cap | +35.28 | [+32.77, +37.48] | 97.6 | -5.98 | [-8.99, -4.18] | account stop | -4.39 | [-5.59, -3.35] | yes |
| Logistic gate | 0.22 | 14.5 | 57.2 | +22.86 | [+20.33, +25.21] | leverage cap | +40.30 | [+37.21, +43.37] | 95.0 | -9.91 | [-14.47, -7.09] | account stop | -7.16 | [-8.98, -5.50] | yes |
| Logistic gate | 0.3 | 22.1 | 68.4 | +21.11 | [+17.56, +24.59] | leverage cap | +42.80 | [+38.93, +46.58] | 90.7 | -13.45 | [-19.57, -9.55] | account stop | -9.61 | [-11.90, -7.07] | yes |
| Logistic gate | 0.45 | 38.8 | 83.0 | +10.69 | [+2.16, +18.83] | account stop | – |  | 77.2 | -17.64 | [-23.77, -11.75] | account stop | – |  | out of range |
| Logistic gate | 0.6 | 56.4 | 92.2 | +4.04 | [+2.86, +5.15] | leverage cap | – |  | 62.2 | +1.19 | [-0.18, +2.83] | leverage cap | – |  | out of range |
| Half-loss gate | 0.03 | 0.7 | 4.0 | +1.47 | [-0.40, +2.79] | leverage cap | +3.12 | [+2.37, +4.14] | 99.7 | -0.46 | [-1.78, +0.43] | account stop | -0.32 | [-1.55, +0.51] | no |
| Half-loss gate | 0.06 | 3.4 | 12.3 | +1.29 | [-2.32, +4.44] | leverage cap | +8.40 | [+6.47, +10.47] | 98.2 | -1.66 | [-3.38, -0.12] | account stop | -1.00 | [-2.42, +0.21] | no |
| Half-loss gate | 0.1 | 5.8 | 21.6 | +4.74 | [-0.47, +8.68] | leverage cap | +14.80 | [+12.15, +17.48] | 96.9 | -2.87 | [-5.48, -0.54] | account stop | -1.73 | [-3.28, -0.25] | no |
| Half-loss gate | 0.15 | 9.1 | 31.9 | +7.87 | [+2.80, +12.03] | leverage cap | +21.29 | [+18.24, +24.43] | 94.2 | -3.53 | [-6.35, -0.86] | account stop | -1.74 | [-3.24, -0.07] | yes |
| Half-loss gate | 0.22 | 15.8 | 46.6 | +10.04 | [+5.84, +13.26] | leverage cap | +28.18 | [+24.55, +32.34] | 90.8 | -7.03 | [-10.78, -3.92] | account stop | -4.06 | [-5.78, -2.33] | yes |
| Half-loss gate | 0.3 | 25.1 | 59.8 | +7.10 | [-1.68, +15.13] | account stop | +30.93 | [+28.24, +35.70] | 84.4 | -10.27 | [-14.86, -6.32] | account stop | -6.35 | [-8.42, -3.46] | no |
| Half-loss gate | 0.45 | 42.8 | 79.6 | +2.29 | [-4.20, +8.79] | account stop | – |  | 70.7 | -15.39 | [-20.48, -9.76] | account stop | – |  | out of range |
| Half-loss gate | 0.6 | 61.0 | 92.3 | +0.46 | [-0.46, +1.56] | leverage cap | – |  | 52.8 | +5.88 | [+3.42, +8.28] | leverage cap | – |  | out of range |
| g1 and trim | 0.03 | 1.5 | 84.0 | +2.02 | [+0.55, +3.12] | leverage cap and trim | – |  | 87.1 | -1.22 | [-2.36, -0.58] | account stop and trim | – |  | yes |
| g1 and trim | 0.06 | 4.0 | 86.4 | +0.71 | [-0.06, +1.37] | leverage cap and trim | – |  | 86.6 | -3.45 | [-6.23, -1.86] | account stop and trim | – |  | no |
| g1 and trim | 0.1 | 7.5 | 88.1 | +0.51 | [+0.21, +1.01] | leverage cap and trim | – |  | 86.0 | -6.60 | [-11.40, -4.09] | account stop and trim | – |  | yes |
| g1 and trim | 0.15 | 12.9 | 88.9 | +0.49 | [+0.37, +0.71] | leverage cap and trim | – |  | 85.0 | -11.42 | [-17.61, -7.27] | account stop and trim | – |  | yes |
| g1 and trim | 0.22 | 21.0 | 89.6 | +0.71 | [+0.59, +0.85] | leverage cap and trim | – |  | 83.2 | -17.00 | [-22.23, -11.72] | account stop and trim | – |  | yes |
| g1 and trim | 0.3 | 30.7 | 90.6 | -0.12 | [-2.33, +1.64] | account stop and trim | – |  | 80.1 | -21.62 | [-26.76, -15.82] | account stop and trim | – |  | no |
| g1 and trim | 0.45 | 46.1 | 92.9 | +1.64 | [+1.21, +2.09] | leverage cap and trim | – |  | 70.7 | +2.49 | [+1.32, +3.77] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 64.7 | 95.7 | +0.23 | [-0.02, +0.49] | leverage cap and trim | – |  | 54.0 | -0.03 | [-1.26, +1.13] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 5.2 | 87.7 | +1.08 | [+0.68, +1.56] | leverage cap and trim | – |  | 86.2 | -4.28 | [-7.38, -2.59] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 8.4 | 88.6 | +0.78 | [+0.54, +1.01] | leverage cap and trim | – |  | 85.4 | -7.02 | [-11.56, -4.32] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 12.0 | 89.0 | +0.67 | [+0.48, +0.87] | leverage cap and trim | – |  | 84.7 | -10.17 | [-16.07, -6.43] | account stop and trim | – |  | yes |
| g3 and trim | 0.15 | 16.3 | 89.3 | +0.66 | [+0.53, +0.82] | leverage cap and trim | – |  | 83.7 | -13.84 | [-18.67, -8.93] | account stop and trim | – |  | yes |
| g3 and trim | 0.22 | 22.7 | 89.7 | +0.74 | [+0.60, +0.87] | leverage cap and trim | – |  | 82.1 | -17.29 | [-22.13, -12.08] | account stop and trim | – |  | yes |
| g3 and trim | 0.3 | 31.2 | 90.3 | -0.58 | [-2.56, +1.33] | account stop and trim | – |  | 79.3 | -21.27 | [-26.31, -15.79] | account stop and trim | – |  | no |
| g3 and trim | 0.45 | 48.6 | 92.9 | +1.17 | [+0.79, +1.50] | leverage cap and trim | – |  | 68.7 | +2.26 | [+0.77, +3.72] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 66.3 | 95.6 | -0.14 | [-0.43, +0.11] | leverage cap and trim | – |  | 51.5 | +0.54 | [-1.10, +2.23] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | 0.4 | 79.8 | +0.52 | [-0.29, +0.99] | leverage cap and trim | – |  | 87.3 | -0.15 | [-0.72, +0.21] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 2.5 | 82.1 | -2.38 | [-3.63, +0.23] | leverage cap and trim | – |  | 86.7 | -1.90 | [-4.30, -0.51] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 4.8 | 84.4 | -1.93 | [-3.10, -0.66] | leverage cap and trim | – |  | 85.9 | -3.48 | [-7.37, -1.16] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 7.9 | 86.8 | -0.93 | [-1.49, +0.07] | leverage cap and trim | – |  | 84.9 | -5.94 | [-11.51, -2.61] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 14.4 | 89.3 | +0.81 | [+0.52, +1.11] | leverage cap and trim | – |  | 82.9 | -11.03 | [-16.79, -6.12] | account stop and trim | – |  | yes |
| g5 and trim | 0.3 | 23.7 | 90.7 | +1.73 | [+1.44, +2.04] | leverage cap and trim | – |  | 79.5 | -15.47 | [-20.53, -10.00] | account stop and trim | – |  | yes |
| g5 and trim | 0.45 | 42.3 | 93.0 | -1.02 | [-1.42, +1.00] | account stop and trim | – |  | 69.1 | -19.90 | [-23.54, -14.20] | account stop and trim | – |  | no |
| g5 and trim | 0.6 | 60.9 | 95.4 | +0.43 | [-0.05, +0.89] | leverage cap and trim | – |  | 52.8 | +5.99 | [+3.70, +8.15] | leverage cap and trim | – |  | yes |

## Test at equal exposure removed (primary): refused orders return as GMX traders did

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Exposure removed (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | -0.1 | 7.7 | -3.46 | [-44.43, +7.57] | leverage cap | – |  | 99.5 | -1.67 | [-10.68, +0.60] | leverage cap | – |  | out of range |
| Tree gate | 0.06 | -0.2 | 16.1 | -22.60 | [-33.11, +15.21] | leverage cap | – |  | 98.5 | -5.92 | [-9.12, +1.91] | leverage cap | – |  | out of range |
| Tree gate | 0.1 | -0.5 | 25.1 | +9.31 | [-24.69, +22.51] | leverage cap | – |  | 97.5 | +1.72 | [-7.54, +2.67] | leverage cap | – |  | out of range |
| Tree gate | 0.15 | -0.4 | 35.1 | +22.90 | [-18.12, +33.24] | leverage cap | – |  | 95.3 | +4.22 | [-6.61, +5.15] | leverage cap | – |  | out of range |
| Tree gate | 0.22 | 0.0 | 52.7 | +48.63 | [-6.93, +50.19] | leverage cap | +52.76 | [+51.90, +54.90] | 90.7 | +8.43 | [-5.41, +10.66] | leverage cap | +9.30 | [+6.49, +10.90] | no |
| Tree gate | 0.3 | 1.9 | 66.6 | -0.82 | [-4.38, +29.46] | leverage cap | +69.35 | [+66.84, +72.28] | 84.7 | -1.27 | [-4.02, +6.48] | leverage cap | +13.39 | [+10.66, +16.53] | no |
| Tree gate | 0.45 | 7.9 | 81.3 | +0.48 | [-1.84, +2.88] | leverage cap | +87.39 | [+85.99, +88.82] | 72.3 | -0.44 | [-2.54, +1.96] | leverage cap | +19.58 | [+16.35, +23.16] | no |
| Tree gate | 0.6 | 24.1 | 92.6 | +0.09 | [-0.49, +0.62] | leverage cap | – |  | 54.6 | +0.93 | [-0.89, +2.56] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | -0.0 | 16.5 | +12.36 | [-31.13, +16.62] | leverage cap | – |  | 99.9 | -0.74 | [-8.88, +0.08] | leverage cap | – |  | out of range |
| Position-only gate | 0.06 | -0.2 | 24.7 | -6.75 | [-25.22, +22.21] | leverage cap | – |  | 99.7 | -5.77 | [-11.00, +0.30] | leverage cap | – |  | out of range |
| Position-only gate | 0.1 | -0.1 | 32.8 | +11.51 | [-18.11, +32.58] | leverage cap | – |  | 99.3 | -3.37 | [-10.65, +0.86] | leverage cap | – |  | out of range |
| Position-only gate | 0.15 | -0.5 | 42.5 | +27.34 | [-8.30, +32.63] | leverage cap | – |  | 98.1 | +1.20 | [-8.52, +1.86] | leverage cap | – |  | out of range |
| Position-only gate | 0.22 | -0.6 | 55.1 | +36.18 | [+5.80, +50.04] | leverage cap | – |  | 95.4 | +3.59 | [-4.45, +4.38] | leverage cap | – |  | out of range |
| Position-only gate | 0.3 | 0.1 | 66.7 | +56.04 | [+7.89, +65.91] | leverage cap | +66.90 | [+65.74, +69.13] | 91.3 | +6.24 | [-5.17, +9.95] | leverage cap | +8.53 | [+6.26, +10.21] | yes |
| Position-only gate | 0.45 | 4.7 | 81.8 | +6.44 | [+4.20, +8.51] | leverage cap | +87.49 | [+85.18, +88.87] | 78.5 | -0.83 | [-2.78, +0.84] | leverage cap | +16.71 | [+13.85, +20.22] | yes |
| Position-only gate | 0.6 | 16.5 | 91.5 | +2.62 | [+0.03, +4.74] | leverage cap | – |  | 62.2 | +0.62 | [-2.49, +2.83] | leverage cap | – |  | out of range |
| Barrier gate | 0.03 | -0.5 | 14.3 | -0.44 | [-36.58, +4.20] | leverage cap | – |  | 98.8 | +0.52 | [-8.98, +1.00] | leverage cap | – |  | out of range |
| Barrier gate | 0.06 | -0.8 | 21.9 | -10.46 | [-26.93, +7.25] | leverage cap | – |  | 97.1 | -0.50 | [-7.55, +2.17] | leverage cap | – |  | out of range |
| Barrier gate | 0.1 | -1.2 | 29.7 | – |  | – | – |  | 95.3 | – |  | – | – |  | out of range |
| Barrier gate | 0.15 | -1.1 | 37.8 | – |  | – | – |  | 92.9 | – |  | – | – |  | out of range |
| Barrier gate | 0.22 | 0.1 | 48.3 | +41.71 | [-7.54, +47.46] | leverage cap | +48.38 | [+47.62, +50.58] | 89.6 | +8.90 | [-1.82, +11.62] | leverage cap | +10.31 | [+7.82, +11.89] | no |
| Barrier gate | 0.3 | 2.1 | 59.9 | -8.51 | [-12.28, +1.14] | leverage cap | +62.89 | [+60.17, +65.41] | 83.6 | -0.71 | [-3.27, +3.33] | leverage cap | +14.28 | [+11.55, +17.42] | no |
| Barrier gate | 0.45 | 10.0 | 78.4 | -4.56 | [-6.64, -2.73] | leverage cap | +84.28 | [+82.50, +85.81] | 70.7 | -1.29 | [-3.43, +1.02] | leverage cap | +19.17 | [+15.57, +23.25] | no |
| Barrier gate | 0.6 | 26.3 | 90.7 | -2.45 | [-3.37, -1.45] | leverage cap | – |  | 51.9 | +1.54 | [-1.91, +4.68] | leverage cap | – |  | out of range |
| Logistic gate | 0.03 | -0.1 | 13.1 | -0.55 | [-37.23, +12.71] | leverage cap | – |  | 99.9 | -2.53 | [-9.90, +0.10] | leverage cap | – |  | out of range |
| Logistic gate | 0.06 | -0.3 | 20.7 | -26.23 | [-26.69, +18.25] | leverage cap | – |  | 99.7 | -8.73 | [-9.38, +0.28] | leverage cap | – |  | out of range |
| Logistic gate | 0.1 | -0.5 | 28.9 | +15.94 | [-21.40, +23.73] | leverage cap | – |  | 99.1 | +0.37 | [-9.54, +0.77] | leverage cap | – |  | out of range |
| Logistic gate | 0.15 | -0.5 | 37.8 | +24.94 | [-11.89, +33.80] | leverage cap | – |  | 97.8 | +1.72 | [-7.85, +2.32] | leverage cap | – |  | out of range |
| Logistic gate | 0.22 | -0.2 | 50.6 | +12.47 | [-3.31, +48.79] | leverage cap | – |  | 95.1 | -2.49 | [-6.98, +5.42] | leverage cap | – |  | out of range |
| Logistic gate | 0.3 | 0.6 | 65.1 | +13.38 | [+1.38, +61.65] | leverage cap | +65.97 | [+64.37, +68.56] | 90.9 | -2.65 | [-7.31, +10.25] | leverage cap | +8.45 | [+6.24, +11.01] | yes |
| Logistic gate | 0.45 | 5.4 | 82.7 | +5.67 | [+3.19, +8.04] | leverage cap | +88.41 | [+87.12, +89.76] | 77.6 | -1.16 | [-3.92, +0.71] | leverage cap | +16.86 | [+14.00, +20.11] | yes |
| Logistic gate | 0.6 | 16.4 | 91.9 | +3.07 | [+0.24, +5.37] | leverage cap | – |  | 62.9 | -0.03 | [-3.07, +2.10] | leverage cap | – |  | out of range |
| Half-loss gate | 0.03 | 0.5 | 2.2 | -38.69 | [-66.61, -11.08] | leverage cap | +2.87 | [+2.18, +3.64] | 99.8 | -9.03 | [-17.34, -2.23] | leverage cap | -0.26 | [-1.91, +0.75] | no |
| Half-loss gate | 0.06 | 0.7 | 9.5 | -45.04 | [-61.19, -5.99] | leverage cap | +10.42 | [+8.81, +11.88] | 98.4 | -10.78 | [-17.47, -0.08] | leverage cap | +0.93 | [-0.97, +2.34] | no |
| Half-loss gate | 0.1 | 0.8 | 16.9 | -42.92 | [-54.90, +12.76] | leverage cap | +18.10 | [+16.18, +20.13] | 97.3 | -10.99 | [-17.34, +2.36] | leverage cap | +1.88 | [-0.06, +4.01] | no |
| Half-loss gate | 0.15 | 1.3 | 25.0 | -38.20 | [-48.29, -16.91] | leverage cap | +26.91 | [+24.44, +29.10] | 95.1 | -10.05 | [-15.40, -3.98] | leverage cap | +3.62 | [+1.47, +6.04] | no |
| Half-loss gate | 0.22 | 2.4 | 38.0 | -31.81 | [-37.41, -22.82] | leverage cap | +41.52 | [+39.05, +44.15] | 91.5 | -9.58 | [-13.54, -5.39] | leverage cap | +6.03 | [+3.44, +8.53] | no |
| Half-loss gate | 0.3 | 4.3 | 49.4 | -25.16 | [-29.93, -20.45] | leverage cap | +54.99 | [+52.25, +56.92] | 86.0 | -7.63 | [-10.87, -4.40] | leverage cap | +9.63 | [+6.62, +12.63] | no |
| Half-loss gate | 0.45 | 11.9 | 66.5 | -18.13 | [-22.63, -14.67] | leverage cap | +71.94 | [+70.41, +73.99] | 71.6 | -4.07 | [-7.56, -0.97] | leverage cap | +16.78 | [+13.38, +20.77] | no |
| Half-loss gate | 0.6 | 26.9 | 75.7 | -17.55 | [-19.52, -15.04] | leverage cap | – |  | 53.9 | -0.93 | [-3.88, +2.66] | leverage cap | – |  | out of range |
| g1 and trim | 0.03 | 5.1 | 82.8 | +0.51 | [-5.68, +3.41] | leverage cap and trim | – |  | 87.2 | +0.09 | [-6.21, +0.23] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 5.0 | 84.5 | -0.94 | [-4.63, +1.20] | leverage cap and trim | – |  | 86.7 | +0.19 | [-4.35, +0.43] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 4.9 | 85.0 | -2.57 | [-4.00, -0.91] | leverage cap and trim | – |  | 86.1 | +0.12 | [-3.29, +0.66] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 4.8 | 84.9 | -3.81 | [-4.83, -2.15] | leverage cap and trim | – |  | 85.1 | -0.92 | [-2.37, +1.38] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | 4.8 | 89.2 | +0.41 | [+0.06, +0.79] | leverage cap and trim | – |  | 83.5 | +0.66 | [-1.10, +1.89] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.3 | 5.4 | 90.5 | +0.66 | [+0.50, +10.96] | leverage cap and trim | – |  | 80.5 | -0.47 | [-1.33, +6.91] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.45 | 9.4 | 92.7 | +1.12 | [+0.67, +1.64] | leverage cap and trim | – |  | 71.2 | +0.28 | [-1.04, +2.26] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 24.1 | 95.6 | +0.27 | [-0.01, +0.57] | leverage cap and trim | – |  | 54.7 | +0.94 | [-0.91, +2.53] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 4.9 | 87.5 | +0.59 | [-1.41, +1.73] | leverage cap and trim | – |  | 86.4 | +0.17 | [-3.46, +0.52] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | 4.9 | 88.5 | +0.77 | [-0.39, +2.09] | leverage cap and trim | – |  | 85.6 | +0.59 | [-2.35, +1.22] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 4.9 | 88.9 | +0.85 | [-0.13, +2.03] | leverage cap and trim | – |  | 84.8 | +0.92 | [-1.80, +1.87] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 4.8 | 89.3 | +0.48 | [+0.10, +1.66] | leverage cap and trim | – |  | 83.9 | -0.06 | [-1.41, +2.28] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.22 | 5.0 | 89.6 | +3.51 | [+0.98, +9.16] | leverage cap and trim | – |  | 82.3 | +4.47 | [+1.45, +5.51] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.3 | 5.3 | 90.3 | +0.46 | [+0.24, +11.51] | leverage cap and trim | – |  | 79.7 | +0.63 | [-0.26, +8.41] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 11.5 | 92.8 | +0.47 | [+0.09, +0.83] | leverage cap and trim | – |  | 69.5 | -0.41 | [-1.96, +1.61] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 26.2 | 95.4 | -0.07 | [-0.47, +0.32] | leverage cap and trim | – |  | 52.2 | +1.48 | [-1.90, +4.67] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | 5.2 | 79.4 | -0.61 | [-10.50, +1.16] | leverage cap and trim | – |  | 87.3 | -0.82 | [-7.41, +0.43] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 5.2 | 81.3 | +1.54 | [-8.58, +2.92] | leverage cap and trim | – |  | 86.8 | +0.70 | [-6.94, +0.99] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 5.3 | 82.5 | -7.31 | [-7.77, +4.10] | leverage cap and trim | – |  | 86.0 | -5.76 | [-7.45, +1.91] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 5.5 | 83.6 | -6.27 | [-6.77, +4.22] | leverage cap and trim | – |  | 85.2 | -5.40 | [-7.49, +1.20] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 6.1 | 84.4 | -5.71 | [-6.42, -4.98] | leverage cap and trim | – |  | 83.2 | -4.88 | [-6.98, -2.74] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 7.6 | 83.1 | -7.81 | [-9.21, -6.51] | leverage cap and trim | – |  | 80.0 | -5.12 | [-7.23, -2.61] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 13.8 | 81.5 | -11.54 | [-13.55, -9.66] | leverage cap and trim | – |  | 69.7 | -3.24 | [-5.82, -0.65] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 27.2 | 79.6 | -15.96 | [-17.98, -13.96] | leverage cap and trim | – |  | 53.8 | -1.04 | [-4.03, +2.39] | leverage cap and trim | – |  | no |

## Test at equal orders refused: refused orders return as GMX traders did

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Orders refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 6.9 | 7.7 | -8.67 | [-10.66, -7.10] | account stop | +11.13 | [+10.20, +12.03] | 99.5 | -7.54 | [-9.27, -6.16] | account stop | -1.95 | [-2.48, -1.42] | no |
| Tree gate | 0.06 | 13.0 | 16.1 | -14.85 | [-18.08, -12.42] | account stop | +21.77 | [+20.49, +22.97] | 98.5 | -13.62 | [-16.54, -11.03] | account stop | -3.31 | [-4.29, -2.19] | no |
| Tree gate | 0.1 | 19.7 | 25.1 | -21.78 | [-25.99, -18.54] | account stop | +31.18 | [+29.61, +32.51] | 97.5 | -20.49 | [-24.90, -16.66] | account stop | -5.73 | [-7.09, -4.42] | no |
| Tree gate | 0.15 | 26.4 | 35.1 | -26.19 | [-29.35, -23.07] | account stop | +40.49 | [+38.91, +42.21] | 95.3 | -26.55 | [-32.20, -21.30] | account stop | -6.99 | [-8.67, -5.44] | no |
| Tree gate | 0.22 | 34.5 | 52.7 | -21.93 | [-24.65, -19.35] | account stop | – |  | 90.7 | -33.04 | [-38.65, -27.90] | account stop | – |  | out of range |
| Tree gate | 0.3 | 43.1 | 66.6 | +4.22 | [+2.18, +6.92] | leverage cap | – |  | 84.7 | +0.64 | [-0.93, +2.27] | leverage cap | – |  | out of range |
| Tree gate | 0.45 | 56.9 | 81.3 | +0.19 | [-0.67, +0.93] | leverage cap | – |  | 72.3 | -0.81 | [-2.07, +0.68] | leverage cap | – |  | out of range |
| Tree gate | 0.6 | 71.1 | 92.6 | -0.58 | [-0.91, -0.26] | leverage cap | – |  | 54.6 | -1.59 | [-3.11, -0.10] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | 11.4 | 16.5 | -10.68 | [-13.48, -7.98] | account stop | +22.10 | [+20.85, +23.19] | 99.9 | -13.26 | [-15.87, -11.13] | account stop | -4.01 | [-4.71, -3.25] | no |
| Position-only gate | 0.06 | 16.7 | 24.7 | -14.99 | [-18.97, -11.13] | account stop | +30.57 | [+29.12, +32.01] | 99.7 | -19.14 | [-22.75, -15.93] | account stop | -6.40 | [-7.32, -5.53] | no |
| Position-only gate | 0.1 | 21.6 | 32.8 | -18.58 | [-22.97, -14.57] | account stop | +38.92 | [+37.22, +40.41] | 99.3 | -24.43 | [-28.99, -20.33] | account stop | -8.43 | [-9.68, -7.33] | no |
| Position-only gate | 0.15 | 27.1 | 42.5 | -19.83 | [-22.91, -16.79] | account stop | +47.79 | [+45.87, +49.57] | 98.1 | -30.20 | [-35.48, -25.44] | account stop | -10.10 | [-11.56, -9.08] | no |
| Position-only gate | 0.22 | 34.4 | 55.1 | -19.32 | [-22.14, -16.51] | account stop | – |  | 95.4 | -37.59 | [-43.35, -32.64] | account stop | – |  | out of range |
| Position-only gate | 0.3 | 41.9 | 66.7 | +7.19 | [+5.15, +8.73] | leverage cap | – |  | 91.3 | -4.94 | [-6.74, -3.38] | leverage cap | – |  | out of range |
| Position-only gate | 0.45 | 56.8 | 81.8 | +0.86 | [-0.18, +1.82] | leverage cap | – |  | 78.5 | -6.78 | [-8.41, -5.02] | leverage cap | – |  | out of range |
| Position-only gate | 0.6 | 69.9 | 91.5 | -1.04 | [-1.55, -0.59] | leverage cap | – |  | 62.2 | -6.67 | [-8.41, -4.71] | leverage cap | – |  | out of range |
| Barrier gate | 0.03 | 12.1 | 14.3 | -14.45 | [-17.33, -11.98] | account stop | +19.87 | [+18.78, +20.91] | 98.8 | -12.87 | [-15.71, -10.41] | account stop | -3.19 | [-3.95, -2.38] | no |
| Barrier gate | 0.06 | 16.8 | 21.9 | -18.19 | [-21.74, -15.55] | account stop | +27.77 | [+26.28, +29.14] | 97.1 | -16.78 | [-20.46, -13.40] | account stop | -3.93 | [-5.00, -2.90] | no |
| Barrier gate | 0.1 | 21.7 | 29.7 | -22.01 | [-26.25, -18.64] | account stop | +35.80 | [+34.01, +37.37] | 95.3 | -20.58 | [-25.41, -16.20] | account stop | -4.49 | [-5.89, -3.06] | no |
| Barrier gate | 0.15 | 26.8 | 37.8 | -24.13 | [-26.98, -21.52] | account stop | +43.11 | [+41.13, +45.02] | 92.9 | -24.67 | [-30.49, -19.98] | account stop | -4.79 | [-6.74, -3.15] | no |
| Barrier gate | 0.22 | 33.6 | 48.3 | -24.87 | [-27.64, -22.67] | account stop | – |  | 89.6 | -30.76 | [-36.34, -25.45] | account stop | – |  | out of range |
| Barrier gate | 0.3 | 41.4 | 59.9 | +1.17 | [+0.24, +2.02] | leverage cap | – |  | 83.6 | +3.12 | [+1.55, +4.78] | leverage cap | – |  | out of range |
| Barrier gate | 0.45 | 56.3 | 78.4 | -2.07 | [-2.91, -1.29] | leverage cap | – |  | 70.7 | +1.61 | [-0.05, +3.36] | leverage cap | – |  | out of range |
| Barrier gate | 0.6 | 70.6 | 90.7 | -2.27 | [-2.69, -1.86] | leverage cap | – |  | 51.9 | +2.23 | [+0.17, +4.43] | leverage cap | – |  | out of range |
| Logistic gate | 0.03 | 9.8 | 13.1 | -10.13 | [-12.63, -7.62] | account stop | +18.00 | [+16.76, +19.25] | 99.9 | -11.29 | [-13.37, -9.44] | account stop | -3.34 | [-4.00, -2.68] | no |
| Logistic gate | 0.06 | 14.8 | 20.7 | -14.60 | [-18.18, -11.09] | account stop | +26.50 | [+25.15, +27.83] | 99.7 | -16.98 | [-20.29, -14.10] | account stop | -5.45 | [-6.38, -4.59] | no |
| Logistic gate | 0.1 | 20.2 | 28.9 | -19.23 | [-23.93, -14.91] | account stop | +35.03 | [+33.66, +36.48] | 99.1 | -22.70 | [-27.41, -18.93] | account stop | -7.58 | [-8.94, -6.54] | no |
| Logistic gate | 0.15 | 25.8 | 37.8 | -22.43 | [-25.84, -18.48] | account stop | +43.28 | [+41.94, +44.94] | 97.8 | -28.10 | [-32.99, -23.12] | account stop | -9.10 | [-10.60, -7.87] | no |
| Logistic gate | 0.22 | 33.3 | 50.6 | -21.97 | [-25.12, -19.04] | account stop | – |  | 95.1 | -35.78 | [-41.95, -30.94] | account stop | – |  | out of range |
| Logistic gate | 0.3 | 41.3 | 65.1 | +6.43 | [+4.51, +7.94] | leverage cap | – |  | 90.9 | -4.16 | [-5.95, -2.33] | leverage cap | – |  | out of range |
| Logistic gate | 0.45 | 56.6 | 82.7 | +1.84 | [+0.71, +2.98] | leverage cap | – |  | 77.6 | -5.69 | [-7.26, -3.79] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | 70.1 | 91.9 | -0.77 | [-1.25, -0.22] | leverage cap | – |  | 62.9 | -7.80 | [-9.71, -5.56] | leverage cap | – |  | out of range |
| Half-loss gate | 0.03 | 3.3 | 2.2 | -5.65 | [-6.73, -4.85] | account stop | +3.80 | [+3.11, +4.56] | 99.8 | -3.60 | [-4.97, -2.35] | account stop | -0.92 | [-2.19, +0.06] | no |
| Half-loss gate | 0.06 | 8.3 | 9.5 | -10.17 | [-12.12, -8.34] | account stop | +13.60 | [+11.98, +15.06] | 98.4 | -8.04 | [-10.18, -5.66] | account stop | -1.32 | [-2.85, +0.00] | no |
| Half-loss gate | 0.1 | 13.2 | 16.9 | -14.41 | [-17.28, -12.07] | account stop | +22.59 | [+20.75, +24.51] | 97.3 | -12.62 | [-15.83, -8.96] | account stop | -2.22 | [-3.82, -0.43] | no |
| Half-loss gate | 0.15 | 19.4 | 25.0 | -21.07 | [-24.74, -18.03] | account stop | +31.06 | [+28.76, +32.98] | 95.1 | -17.64 | [-22.02, -13.56] | account stop | -3.10 | [-4.95, -1.15] | no |
| Half-loss gate | 0.22 | 28.8 | 38.0 | -27.21 | [-29.43, -24.81] | account stop | +43.02 | [+41.18, +44.70] | 91.5 | -26.03 | [-30.83, -21.51] | account stop | -4.44 | [-6.26, -1.82] | no |
| Half-loss gate | 0.3 | 38.0 | 49.4 | -30.99 | [-33.59, -28.67] | account stop | – |  | 86.0 | -33.19 | [-38.04, -28.41] | account stop | – |  | out of range |
| Half-loss gate | 0.45 | 52.9 | 66.5 | -10.50 | [-12.37, -8.55] | leverage cap | – |  | 71.6 | +4.79 | [+1.61, +8.82] | leverage cap | – |  | out of range |
| Half-loss gate | 0.6 | 67.1 | 75.7 | -15.11 | [-17.05, -13.18] | leverage cap | – |  | 53.9 | +6.79 | [+3.73, +10.38] | leverage cap | – |  | out of range |
| g1 and trim | 0.03 | 5.2 | 82.8 | +0.66 | [+0.36, +0.98] | leverage cap and trim | – |  | 87.2 | -5.70 | [-7.54, -4.17] | account stop and trim | – |  | yes |
| g1 and trim | 0.06 | 10.1 | 84.5 | -1.23 | [-1.59, -0.81] | leverage cap and trim | – |  | 86.7 | -10.99 | [-14.49, -8.05] | account stop and trim | – |  | no |
| g1 and trim | 0.1 | 15.9 | 85.0 | -2.78 | [-3.20, -2.39] | leverage cap and trim | – |  | 86.1 | -16.98 | [-21.23, -12.70] | account stop and trim | – |  | no |
| g1 and trim | 0.15 | 22.2 | 84.9 | -4.35 | [-5.67, -3.14] | account stop and trim | – |  | 85.1 | -22.26 | [-26.30, -17.99] | account stop and trim | – |  | no |
| g1 and trim | 0.22 | 31.1 | 89.2 | -3.10 | [-4.15, -2.11] | account stop and trim | – |  | 83.5 | -29.42 | [-34.14, -24.61] | account stop and trim | – |  | no |
| g1 and trim | 0.3 | 41.6 | 90.5 | +1.07 | [+0.85, +1.32] | leverage cap and trim | – |  | 80.5 | +1.06 | [+0.48, +1.80] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.45 | 56.6 | 92.7 | +1.12 | [+0.78, +1.46] | leverage cap and trim | – |  | 71.2 | +0.31 | [-0.59, +1.29] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 71.1 | 95.6 | +0.01 | [-0.20, +0.27] | leverage cap and trim | – |  | 54.7 | -1.68 | [-2.97, -0.13] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 9.9 | 87.5 | +1.97 | [+1.75, +2.26] | leverage cap and trim | – |  | 86.4 | -10.36 | [-13.45, -7.39] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 13.9 | 88.5 | +0.89 | [+0.71, +1.08] | leverage cap and trim | – |  | 85.6 | -14.23 | [-18.54, -10.23] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 18.1 | 88.9 | +0.90 | [+0.75, +1.06] | leverage cap and trim | – |  | 84.8 | -17.92 | [-21.88, -13.44] | account stop and trim | – |  | yes |
| g3 and trim | 0.15 | 22.8 | 89.3 | -0.17 | [-1.11, +0.87] | account stop and trim | – |  | 83.9 | -21.61 | [-25.24, -17.14] | account stop and trim | – |  | no |
| g3 and trim | 0.22 | 29.8 | 89.6 | -2.24 | [-3.22, -1.32] | account stop and trim | – |  | 82.3 | -26.97 | [-31.29, -21.94] | account stop and trim | – |  | no |
| g3 and trim | 0.3 | 38.7 | 90.3 | +1.11 | [+0.95, +1.28] | leverage cap and trim | – |  | 79.7 | +2.81 | [+2.03, +3.67] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 55.8 | 92.8 | +1.32 | [+0.99, +1.62] | leverage cap and trim | – |  | 69.5 | +2.86 | [+1.39, +4.50] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 70.6 | 95.4 | -0.02 | [-0.29, +0.23] | leverage cap and trim | – |  | 52.2 | +2.01 | [+0.17, +3.93] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.03 | 1.8 | 79.4 | -0.19 | [-0.39, +0.02] | leverage cap and trim | – |  | 87.3 | -1.86 | [-2.51, -1.24] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 5.9 | 81.3 | -1.41 | [-1.84, -1.02] | leverage cap and trim | – |  | 86.8 | -6.13 | [-8.08, -4.36] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 10.5 | 82.5 | -3.45 | [-3.95, -2.83] | leverage cap and trim | – |  | 86.0 | -10.74 | [-14.37, -7.37] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 16.4 | 83.6 | -4.26 | [-4.71, -3.78] | leverage cap and trim | – |  | 85.2 | -16.51 | [-20.82, -11.87] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 25.6 | 84.4 | -5.99 | [-7.12, -4.87] | account stop and trim | – |  | 83.2 | -23.74 | [-27.84, -19.09] | account stop and trim | – |  | no |
| g5 and trim | 0.3 | 35.3 | 83.1 | -10.68 | [-12.40, -9.22] | account stop and trim | – |  | 80.0 | -30.22 | [-35.23, -24.86] | account stop and trim | – |  | no |
| g5 and trim | 0.45 | 52.5 | 81.5 | -9.29 | [-11.07, -7.54] | leverage cap and trim | – |  | 69.7 | +5.72 | [+3.01, +8.91] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.6 | 67.1 | 79.6 | -15.10 | [-16.99, -13.28] | leverage cap and trim | – |  | 53.8 | +6.77 | [+3.78, +10.24] | leverage cap and trim | – |  | yes |

## Test at equal notional refused: refused orders return as GMX traders did

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Notional refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 1.5 | 7.7 | +2.44 | [+0.43, +3.87] | leverage cap | +9.35 | [+8.32, +10.52] | 99.5 | -1.10 | [-1.99, -0.36] | account stop | -0.69 | [-1.27, -0.15] | yes |
| Tree gate | 0.06 | 4.2 | 16.1 | +3.07 | [+0.52, +5.06] | leverage cap | +20.60 | [+18.69, +22.50] | 98.5 | -2.75 | [-4.62, -1.46] | account stop | -1.64 | [-2.39, -0.70] | yes |
| Tree gate | 0.1 | 8.0 | 25.1 | +3.36 | [+0.51, +5.72] | leverage cap | +30.96 | [+29.43, +32.50] | 97.5 | -5.74 | [-8.47, -3.95] | account stop | -3.83 | [-5.09, -2.61] | yes |
| Tree gate | 0.15 | 13.7 | 35.1 | +2.10 | [-0.32, +4.49] | leverage cap | +40.70 | [+39.13, +42.36] | 95.3 | -9.40 | [-13.05, -6.75] | account stop | -6.32 | [-7.88, -4.90] | no |
| Tree gate | 0.22 | 21.9 | 52.7 | +5.77 | [+2.55, +8.74] | leverage cap | – |  | 90.7 | -13.16 | [-19.40, -9.35] | account stop | – |  | out of range |
| Tree gate | 0.3 | 30.9 | 66.6 | +4.47 | [-3.13, +14.06] | account stop | – |  | 84.7 | -16.62 | [-22.90, -11.35] | account stop | – |  | out of range |
| Tree gate | 0.45 | 45.7 | 81.3 | +0.22 | [-3.14, +7.76] | account stop | – |  | 72.3 | -20.14 | [-24.93, -13.33] | account stop | – |  | out of range |
| Tree gate | 0.6 | 64.2 | 92.6 | -0.15 | [-0.52, +0.21] | leverage cap | – |  | 54.6 | +0.03 | [-1.37, +1.35] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | 0.6 | 16.5 | +14.54 | [+13.54, +15.50] | leverage cap | +17.13 | [+16.13, +18.19] | 99.9 | -0.53 | [-0.78, -0.38] | account stop | -0.38 | [-0.52, -0.25] | yes |
| Position-only gate | 0.06 | 1.7 | 24.7 | +19.03 | [+17.06, +20.51] | leverage cap | +26.47 | [+25.27, +27.74] | 99.7 | -1.40 | [-2.02, -0.96] | account stop | -0.96 | [-1.27, -0.63] | yes |
| Position-only gate | 0.1 | 3.6 | 32.8 | +21.05 | [+18.85, +22.98] | leverage cap | +36.71 | [+35.19, +38.31] | 99.3 | -3.02 | [-4.27, -2.25] | account stop | -2.04 | [-2.58, -1.46] | yes |
| Position-only gate | 0.15 | 7.7 | 42.5 | +21.46 | [+19.71, +23.12] | leverage cap | +48.33 | [+46.84, +49.92] | 98.1 | -5.98 | [-8.47, -4.40] | account stop | -4.12 | [-5.07, -3.11] | yes |
| Position-only gate | 0.22 | 14.0 | 55.1 | +21.50 | [+19.88, +23.09] | leverage cap | +60.60 | [+58.76, +62.35] | 95.4 | -9.82 | [-13.92, -7.17] | account stop | -6.66 | [-7.82, -5.26] | yes |
| Position-only gate | 0.3 | 21.7 | 66.7 | +20.11 | [+17.37, +23.02] | leverage cap | – |  | 91.3 | -13.67 | [-19.54, -9.72] | account stop | – |  | out of range |
| Position-only gate | 0.45 | 39.3 | 81.8 | +8.96 | [+1.17, +16.74] | account stop | – |  | 78.5 | -19.45 | [-25.85, -12.95] | account stop | – |  | out of range |
| Position-only gate | 0.6 | 57.5 | 91.5 | +2.26 | [+1.36, +3.21] | leverage cap | – |  | 62.2 | +0.21 | [-1.21, +1.75] | leverage cap | – |  | out of range |
| Barrier gate | 0.03 | 5.2 | 14.3 | -1.33 | [-2.89, -0.06] | leverage cap | +19.83 | [+18.30, +20.91] | 98.8 | -4.18 | [-6.16, -3.01] | account stop | -2.79 | [-3.73, -1.97] | no |
| Barrier gate | 0.06 | 8.6 | 21.9 | -1.26 | [-3.34, +0.73] | leverage cap | +27.78 | [+26.32, +29.32] | 97.1 | -6.05 | [-9.11, -4.16] | account stop | -4.01 | [-5.10, -2.97] | no |
| Barrier gate | 0.1 | 12.4 | 29.7 | -0.89 | [-3.19, +1.04] | leverage cap | +35.57 | [+33.59, +37.16] | 95.3 | -8.06 | [-12.07, -5.50] | account stop | -5.27 | [-6.82, -3.65] | no |
| Barrier gate | 0.15 | 16.9 | 37.8 | -0.67 | [-2.73, +1.31] | leverage cap | – |  | 92.9 | -10.34 | [-15.34, -7.27] | account stop | – |  | out of range |
| Barrier gate | 0.22 | 23.5 | 48.3 | -1.53 | [-3.78, +0.60] | leverage cap | – |  | 89.6 | -13.78 | [-19.86, -9.75] | account stop | – |  | out of range |
| Barrier gate | 0.3 | 31.7 | 59.9 | -3.29 | [-10.03, +3.85] | account stop | – |  | 83.6 | -16.42 | [-22.01, -11.45] | account stop | – |  | out of range |
| Barrier gate | 0.45 | 48.3 | 78.4 | -5.95 | [-6.78, +2.04] | account stop | – |  | 70.7 | -21.29 | [-24.80, -14.41] | account stop | – |  | out of range |
| Barrier gate | 0.6 | 65.9 | 90.7 | -2.71 | [-3.14, -2.25] | leverage cap | – |  | 51.9 | +0.55 | [-1.28, +2.31] | leverage cap | – |  | out of range |
| Logistic gate | 0.03 | 0.7 | 13.1 | +10.71 | [+9.48, +12.06] | leverage cap | +13.88 | [+12.62, +15.12] | 99.9 | -0.62 | [-0.95, -0.42] | account stop | -0.43 | [-0.64, -0.28] | yes |
| Logistic gate | 0.06 | 1.9 | 20.7 | +14.36 | [+12.48, +16.38] | leverage cap | +22.72 | [+20.95, +24.45] | 99.7 | -1.58 | [-2.29, -1.16] | account stop | -1.08 | [-1.39, -0.78] | yes |
| Logistic gate | 0.1 | 4.3 | 28.9 | +15.51 | [+13.38, +17.77] | leverage cap | +33.64 | [+31.69, +35.84] | 99.1 | -3.56 | [-5.28, -2.57] | account stop | -2.40 | [-3.14, -1.68] | yes |
| Logistic gate | 0.15 | 7.7 | 37.8 | +16.70 | [+14.16, +19.06] | leverage cap | +43.62 | [+42.13, +45.39] | 97.8 | -5.67 | [-8.53, -3.93] | account stop | -3.81 | [-4.90, -2.65] | yes |
| Logistic gate | 0.22 | 13.9 | 50.6 | +17.20 | [+14.44, +20.04] | leverage cap | +56.10 | [+54.32, +57.77] | 95.1 | -9.44 | [-13.80, -6.75] | account stop | -6.32 | [-7.76, -4.91] | yes |
| Logistic gate | 0.3 | 21.5 | 65.1 | +18.82 | [+15.22, +21.92] | leverage cap | – |  | 90.9 | -13.05 | [-19.26, -9.17] | account stop | – |  | out of range |
| Logistic gate | 0.45 | 38.5 | 82.7 | +10.86 | [+2.43, +18.99] | account stop | – |  | 77.6 | -17.64 | [-23.75, -11.85] | account stop | – |  | out of range |
| Logistic gate | 0.6 | 55.9 | 91.9 | +4.05 | [+2.81, +5.20] | leverage cap | – |  | 62.9 | +1.08 | [-0.33, +2.52] | leverage cap | – |  | out of range |
| Half-loss gate | 0.03 | 0.6 | 2.2 | +0.28 | [-1.24, +1.43] | leverage cap | +2.76 | [+2.06, +3.54] | 99.8 | -0.34 | [-1.64, +0.54] | account stop | -0.19 | [-1.49, +0.71] | no |
| Half-loss gate | 0.06 | 2.9 | 9.5 | -0.46 | [-3.94, +2.82] | leverage cap | +12.63 | [+10.66, +14.95] | 98.4 | -1.41 | [-3.06, +0.04] | account stop | -0.63 | [-2.09, +0.60] | no |
| Half-loss gate | 0.1 | 5.2 | 16.9 | +1.42 | [-3.62, +5.30] | leverage cap | +22.48 | [+19.63, +23.86] | 97.3 | -2.62 | [-5.22, -0.40] | account stop | -1.23 | [-2.94, +0.21] | no |
| Half-loss gate | 0.15 | 8.3 | 25.0 | +2.56 | [-2.46, +6.72] | leverage cap | +30.90 | [+28.71, +32.88] | 95.1 | -3.63 | [-6.70, -1.14] | account stop | -1.65 | [-3.23, -0.41] | no |
| Half-loss gate | 0.22 | 14.7 | 38.0 | +3.38 | [-0.58, +6.98] | leverage cap | +43.37 | [+41.64, +45.24] | 91.5 | -6.59 | [-10.66, -3.66] | account stop | -3.30 | [-4.75, -1.84] | no |
| Half-loss gate | 0.3 | 23.7 | 49.4 | -0.81 | [-4.49, +2.83] | leverage cap | – |  | 86.0 | -10.40 | [-15.72, -6.38] | account stop | – |  | out of range |
| Half-loss gate | 0.45 | 41.3 | 66.5 | -8.85 | [-15.74, -2.47] | account stop | – |  | 71.6 | -14.65 | [-19.89, -9.20] | account stop | – |  | out of range |
| Half-loss gate | 0.6 | 59.0 | 75.7 | -14.88 | [-17.30, -12.40] | leverage cap | – |  | 53.9 | +7.04 | [+4.51, +9.56] | leverage cap | – |  | out of range |
| g1 and trim | 0.03 | 1.3 | 82.8 | +0.95 | [-0.51, +2.07] | leverage cap and trim | – |  | 87.2 | -0.99 | [-1.97, -0.43] | account stop and trim | – |  | no |
| g1 and trim | 0.06 | 3.4 | 84.5 | -1.12 | [-1.89, -0.42] | leverage cap and trim | – |  | 86.7 | -2.89 | [-5.19, -1.56] | account stop and trim | – |  | no |
| g1 and trim | 0.1 | 6.5 | 85.0 | -2.41 | [-2.90, -1.76] | leverage cap and trim | – |  | 86.1 | -5.69 | [-9.82, -3.44] | account stop and trim | – |  | no |
| g1 and trim | 0.15 | 11.7 | 84.9 | -3.50 | [-4.66, -2.55] | leverage cap and trim | – |  | 85.1 | -10.31 | [-16.78, -6.49] | account stop and trim | – |  | no |
| g1 and trim | 0.22 | 19.8 | 89.2 | +0.37 | [+0.22, +0.53] | leverage cap and trim | – |  | 83.5 | -16.39 | [-21.55, -11.09] | account stop and trim | – |  | yes |
| g1 and trim | 0.3 | 29.8 | 90.5 | -0.05 | [-2.22, +1.76] | account stop and trim | – |  | 80.5 | -21.39 | [-26.56, -15.67] | account stop and trim | – |  | no |
| g1 and trim | 0.45 | 45.5 | 92.7 | +1.58 | [+1.16, +2.05] | leverage cap and trim | – |  | 71.2 | +2.52 | [+1.22, +3.77] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 64.2 | 95.6 | +0.17 | [-0.07, +0.44] | leverage cap and trim | – |  | 54.7 | -0.03 | [-1.27, +1.15] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 4.4 | 87.5 | +1.11 | [+0.67, +1.60] | leverage cap and trim | – |  | 86.4 | -3.56 | [-6.25, -2.18] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 7.3 | 88.5 | +0.79 | [+0.53, +1.05] | leverage cap and trim | – |  | 85.6 | -5.96 | [-10.04, -3.62] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 10.8 | 88.9 | +0.69 | [+0.48, +0.88] | leverage cap and trim | – |  | 84.8 | -9.00 | [-14.84, -5.62] | account stop and trim | – |  | yes |
| g3 and trim | 0.15 | 15.0 | 89.3 | +0.67 | [+0.53, +0.83] | leverage cap and trim | – |  | 83.9 | -12.66 | [-17.79, -8.07] | account stop and trim | – |  | yes |
| g3 and trim | 0.22 | 21.5 | 89.6 | +0.74 | [+0.59, +0.87] | leverage cap and trim | – |  | 82.3 | -16.55 | [-21.38, -11.36] | account stop and trim | – |  | yes |
| g3 and trim | 0.3 | 30.2 | 90.3 | -0.39 | [-2.37, +1.57] | account stop and trim | – |  | 79.7 | -20.86 | [-25.85, -15.35] | account stop and trim | – |  | no |
| g3 and trim | 0.45 | 47.9 | 92.8 | +1.16 | [+0.75, +1.48] | leverage cap and trim | – |  | 69.5 | +2.05 | [+0.69, +3.44] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 65.8 | 95.4 | -0.17 | [-0.45, +0.07] | leverage cap and trim | – |  | 52.2 | +0.47 | [-1.09, +2.07] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | 0.3 | 79.4 | +0.40 | [-0.24, +0.77] | leverage cap and trim | – |  | 87.3 | -0.01 | [-0.42, +0.30] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 2.1 | 81.3 | -3.05 | [-4.34, -0.52] | leverage cap and trim | – |  | 86.8 | -1.51 | [-3.53, -0.33] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 4.2 | 82.5 | -3.70 | [-4.90, -2.35] | leverage cap and trim | – |  | 86.0 | -2.99 | [-6.44, -1.00] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 7.1 | 83.6 | -4.05 | [-4.63, -3.05] | leverage cap and trim | – |  | 85.2 | -5.28 | [-10.33, -2.24] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 13.0 | 84.4 | -4.04 | [-4.74, -3.38] | leverage cap and trim | – |  | 83.2 | -9.78 | [-15.94, -5.37] | account stop and trim | – |  | no |
| g5 and trim | 0.3 | 21.9 | 83.1 | -5.78 | [-7.32, -4.64] | leverage cap and trim | – |  | 80.0 | -14.61 | [-19.63, -9.18] | account stop and trim | – |  | no |
| g5 and trim | 0.45 | 40.7 | 81.5 | -12.06 | [-14.10, -9.47] | account stop and trim | – |  | 69.7 | -19.28 | [-23.34, -13.67] | account stop and trim | – |  | no |
| g5 and trim | 0.6 | 58.9 | 79.6 | -14.99 | [-17.06, -13.02] | leverage cap and trim | – |  | 53.8 | +7.16 | [+4.69, +9.48] | leverage cap and trim | – |  | yes |

## Test at equal exposure removed (primary): refused orders return at once

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Exposure removed (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | -0.0 | -0.7 | +3.30 | [-0.61, +13.77] | leverage cap | – |  | 99.9 | -0.01 | [-0.62, +0.14] | leverage cap | – |  | out of range |
| Tree gate | 0.06 | -0.1 | -2.0 | +8.77 | [-0.59, +12.93] | leverage cap | – |  | 99.9 | -0.37 | [-0.65, +0.13] | leverage cap | – |  | out of range |
| Tree gate | 0.1 | -0.1 | -4.1 | +5.56 | [-2.01, +10.40] | leverage cap | – |  | 99.9 | -0.42 | [-0.83, +0.08] | leverage cap | – |  | out of range |
| Tree gate | 0.15 | -0.2 | -6.7 | +6.02 | [-5.09, +9.09] | leverage cap | – |  | 99.8 | -0.46 | [-0.51, +0.23] | leverage cap | – |  | out of range |
| Tree gate | 0.22 | -0.1 | -9.5 | -0.82 | [-8.32, +5.74] | leverage cap | – |  | 99.6 | +0.05 | [-0.28, +0.50] | leverage cap | – |  | out of range |
| Tree gate | 0.3 | 1.1 | -11.7 | -28.60 | [-63.01, -11.59] | trim | – |  | 100.1 | -2.77 | [-10.54, +0.52] | trim | – |  | out of range |
| Tree gate | 0.45 | 1.1 | -14.2 | -31.14 | [-66.61, -14.06] | trim | – |  | 99.9 | -2.63 | [-10.35, +0.64] | trim | – |  | out of range |
| Tree gate | 0.6 | 1.0 | -18.9 | -33.41 | [-68.88, -19.19] | trim | – |  | 100.4 | -2.71 | [-10.73, +0.31] | trim | – |  | out of range |
| Position-only gate | 0.03 | 0.0 | -3.5 | -3.57 | [-6.02, -2.12] | trim | -3.44 | [-5.74, +12.54] | 100.0 | +0.01 | [-0.54, +0.04] | leverage cap | +0.02 | [-0.01, +0.23] | no |
| Position-only gate | 0.06 | 0.0 | -5.0 | -5.04 | [-7.59, -3.57] | trim | -4.81 | [-6.54, +12.94] | 100.0 | +0.03 | [-0.04, +0.06] | trim | +0.04 | [+0.01, +0.28] | no |
| Position-only gate | 0.1 | 0.0 | -6.3 | -6.62 | [-9.80, -4.76] | trim | -4.91 | [-8.08, +13.44] | 99.9 | +0.04 | [-0.11, +0.13] | trim | +0.12 | [+0.06, +0.46] | no |
| Position-only gate | 0.15 | -0.1 | -7.6 | +2.10 | [-5.98, +5.40] | leverage cap | – |  | 99.7 | -0.19 | [-0.36, +0.11] | leverage cap | – |  | out of range |
| Position-only gate | 0.22 | -0.1 | -10.5 | -5.55 | [-10.28, +3.83] | leverage cap | – |  | 99.7 | +0.06 | [-0.47, +0.37] | leverage cap | – |  | out of range |
| Position-only gate | 0.3 | -0.1 | -11.9 | -3.28 | [-10.68, +2.73] | leverage cap | – |  | 99.5 | +0.06 | [-0.28, +0.47] | leverage cap | – |  | out of range |
| Position-only gate | 0.45 | 1.1 | -15.1 | -31.05 | [-66.66, -15.36] | trim | – |  | 100.0 | -2.58 | [-10.41, +0.60] | trim | – |  | out of range |
| Position-only gate | 0.6 | -0.2 | -19.8 | – |  | – | – |  | 99.6 | – |  | – | – |  | out of range |
| Barrier gate | 0.03 | -0.0 | -3.0 | +1.01 | [-3.07, +9.96] | leverage cap | – |  | 99.9 | -0.01 | [-0.58, +0.18] | leverage cap | – |  | out of range |
| Barrier gate | 0.06 | -0.1 | -4.4 | +4.11 | [-1.24, +7.99] | leverage cap | – |  | 99.7 | -0.23 | [-0.42, +0.19] | leverage cap | – |  | out of range |
| Barrier gate | 0.1 | -0.2 | -5.9 | +6.28 | [-2.68, +8.46] | leverage cap | – |  | 99.7 | -0.37 | [-0.44, +0.20] | leverage cap | – |  | out of range |
| Barrier gate | 0.15 | -0.0 | -7.9 | -2.06 | [-7.23, +5.59] | leverage cap | – |  | 99.8 | +0.03 | [-0.51, +0.38] | leverage cap | – |  | out of range |
| Barrier gate | 0.22 | 1.2 | -9.9 | -28.10 | [-62.80, -9.61] | trim | – |  | 100.3 | -3.22 | [-10.57, +0.44] | trim | – |  | out of range |
| Barrier gate | 0.3 | -0.1 | -11.2 | -3.74 | [-11.32, +2.64] | leverage cap | – |  | 99.5 | +0.24 | [-0.21, +0.63] | leverage cap | – |  | out of range |
| Barrier gate | 0.45 | -0.2 | -14.0 | – |  | – | – |  | 99.4 | – |  | – | – |  | out of range |
| Barrier gate | 0.6 | -0.4 | -17.7 | – |  | – | – |  | 99.9 | – |  | – | – |  | out of range |
| Logistic gate | 0.03 | 0.0 | -2.7 | -2.78 | [-4.20, -1.87] | trim | -2.16 | [-3.59, +17.31] | 100.0 | -0.02 | [-0.08, +0.02] | trim | +0.01 | [-0.02, +0.22] | no |
| Logistic gate | 0.06 | 0.0 | -4.5 | -4.50 | [-6.99, -3.10] | trim | -4.30 | [-5.97, +10.48] | 100.0 | +0.04 | [-0.04, +0.09] | trim | +0.05 | [+0.00, +0.20] | no |
| Logistic gate | 0.1 | -0.1 | -5.9 | +2.34 | [-5.97, +7.87] | leverage cap | – |  | 99.8 | -0.17 | [-0.62, +0.19] | leverage cap | – |  | out of range |
| Logistic gate | 0.15 | -0.1 | -7.2 | +1.49 | [-7.00, +6.59] | leverage cap | – |  | 99.8 | -0.21 | [-0.57, +0.20] | leverage cap | – |  | out of range |
| Logistic gate | 0.22 | -0.1 | -9.5 | -0.00 | [-8.53, +4.28] | leverage cap | – |  | 99.7 | -0.15 | [-0.46, +0.34] | leverage cap | – |  | out of range |
| Logistic gate | 0.3 | -0.0 | -11.9 | -6.80 | [-12.01, +0.94] | leverage cap | – |  | 99.6 | +0.27 | [-0.24, +0.57] | leverage cap | – |  | out of range |
| Logistic gate | 0.45 | -0.1 | -15.5 | -11.00 | [-13.78, -0.30] | leverage cap | – |  | 99.4 | +0.42 | [-0.16, +0.71] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | -0.3 | -19.6 | – |  | – | – |  | 99.6 | – |  | – | – |  | out of range |
| Half-loss gate | 0.03 | 0.1 | -0.4 | -1.52 | [-3.28, -0.64] | trim | +3.60 | [+0.23, +20.73] | 100.1 | -0.30 | [-0.69, -0.01] | trim | -0.06 | [-0.24, +0.23] | no |
| Half-loss gate | 0.06 | -0.1 | -0.6 | +5.32 | [-0.17, +13.88] | leverage cap | – |  | 100.1 | -0.39 | [-0.91, -0.03] | leverage cap | – |  | out of range |
| Half-loss gate | 0.1 | -0.1 | -1.6 | +3.29 | [-0.99, +12.97] | leverage cap | – |  | 100.0 | -0.26 | [-0.89, +0.04] | leverage cap | – |  | out of range |
| Half-loss gate | 0.15 | 1.1 | -3.2 | -19.91 | [-56.28, -3.55] | trim | – |  | 100.7 | -3.40 | [-11.07, -0.09] | trim | – |  | out of range |
| Half-loss gate | 0.22 | 1.2 | -5.2 | -22.88 | [-59.86, -6.04] | trim | – |  | 100.5 | -3.27 | [-10.71, +0.23] | trim | – |  | out of range |
| Half-loss gate | 0.3 | 1.2 | -8.0 | -25.53 | [-61.86, -7.96] | trim | – |  | 100.2 | -3.01 | [-10.72, +0.49] | trim | – |  | out of range |
| Half-loss gate | 0.45 | 1.1 | -12.8 | -29.37 | [-63.96, -12.31] | trim | – |  | 100.0 | -2.68 | [-10.39, +0.53] | trim | – |  | out of range |
| Half-loss gate | 0.6 | 0.9 | -18.0 | -32.00 | [-67.47, -18.51] | trim | – |  | 100.3 | -2.54 | [-10.35, +0.41] | trim | – |  | out of range |
| g1 and trim | 0.03 | 5.2 | 78.1 | +4.45 | [+0.09, +11.99] | leverage cap and trim | – |  | 87.4 | -0.09 | [-0.92, +0.15] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.06 | 5.2 | 77.1 | +8.25 | [+1.85, +12.22] | leverage cap and trim | – |  | 87.2 | -0.51 | [-1.05, +0.11] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.1 | 5.1 | 75.2 | +7.92 | [+2.18, +11.06] | leverage cap and trim | – |  | 87.2 | -0.66 | [-1.07, -0.00] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.15 | 5.1 | 72.8 | +7.95 | [+1.78, +9.95] | leverage cap and trim | – |  | 86.9 | -0.70 | [-0.89, +0.03] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.22 | 5.1 | 69.6 | +4.17 | [+0.23, +6.35] | leverage cap and trim | – |  | 86.7 | -0.40 | [-0.62, +0.15] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.3 | 5.1 | 67.6 | +1.20 | [-0.97, +4.39] | leverage cap and trim | – |  | 86.3 | -0.00 | [-0.29, +0.42] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 5.0 | 65.5 | -0.18 | [-2.10, +3.47] | leverage cap and trim | – |  | 85.9 | +0.19 | [-0.03, +0.64] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | 4.9 | 62.7 | – |  | – | – |  | 86.1 | – |  | – | – |  | out of range |
| g3 and trim | 0.03 | 5.2 | 76.3 | +8.15 | [+1.52, +11.49] | leverage cap and trim | – |  | 87.3 | -0.65 | [-1.12, +0.01] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.06 | 5.2 | 75.1 | +5.19 | [-0.74, +8.40] | leverage cap and trim | – |  | 87.2 | -0.19 | [-0.80, +0.16] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 5.2 | 73.4 | +3.63 | [-2.94, +7.76] | leverage cap and trim | – |  | 87.1 | -0.11 | [-0.78, +0.35] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 5.1 | 71.4 | +5.43 | [+1.77, +7.44] | leverage cap and trim | – |  | 86.9 | -0.61 | [-0.92, -0.17] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.22 | 5.1 | 69.5 | +2.81 | [+0.28, +5.26] | leverage cap and trim | – |  | 86.6 | -0.23 | [-0.65, +0.11] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.3 | 5.1 | 68.1 | +1.97 | [+1.02, +6.38] | leverage cap and trim | – |  | 86.3 | -0.09 | [-0.38, +0.25] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 5.0 | 66.1 | +1.21 | [+0.01, +4.57] | leverage cap and trim | – |  | 86.0 | +0.01 | [-0.15, +0.32] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 4.8 | 63.7 | – |  | – | – |  | 86.2 | – |  | – | – |  | out of range |
| g5 and trim | 0.03 | 5.2 | 78.2 | +0.08 | [+0.13, +10.24] | leverage cap and trim | – |  | 87.4 | +0.15 | [-0.93, +0.32] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.06 | 5.2 | 78.2 | +9.67 | [+0.97, +13.79] | leverage cap and trim | – |  | 87.3 | -0.52 | [-1.15, +0.31] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.1 | 5.2 | 77.5 | +0.09 | [-0.36, +12.51] | leverage cap and trim | – |  | 87.2 | +0.30 | [-0.93, +0.48] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 5.2 | 76.0 | +5.86 | [-1.90, +11.23] | leverage cap and trim | – |  | 87.2 | -0.22 | [-1.03, +0.55] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 5.1 | 74.1 | +7.69 | [+0.22, +10.92] | leverage cap and trim | – |  | 86.8 | -0.44 | [-0.78, +0.45] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.3 | 5.1 | 71.2 | +4.73 | [+2.20, +9.31] | leverage cap and trim | – |  | 86.5 | -0.21 | [-0.59, +0.24] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.45 | 5.0 | 66.8 | +1.24 | [+0.68, +4.65] | leverage cap and trim | – |  | 86.1 | -0.06 | [-0.24, +0.29] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.6 | 4.9 | 62.8 | – |  | – | – |  | 86.0 | – |  | – | – |  | out of range |

## Test at equal orders refused: refused orders return at once

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Orders refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 0.0 | -0.7 | -79.00 | [-79.90, -77.97] | trim | -0.74 | [-0.98, +24.14] | 99.9 | -12.36 | [-15.29, -10.21] | trim | +0.08 | [-0.00, +1.68] | no |
| Tree gate | 0.06 | 0.0 | -2.0 | -80.31 | [-81.29, -79.36] | trim | -2.05 | [-2.46, +22.88] | 99.9 | -12.29 | [-15.23, -10.09] | trim | +0.15 | [-0.04, +1.67] | no |
| Tree gate | 0.1 | 0.0 | -4.1 | -82.37 | [-83.55, -81.17] | trim | -4.11 | [-4.90, +20.46] | 99.9 | -12.37 | [-15.18, -10.26] | trim | +0.07 | [-0.19, +1.56] | no |
| Tree gate | 0.15 | 0.0 | -6.7 | -84.91 | [-87.42, -82.93] | trim | -6.65 | [-8.84, +17.39] | 99.8 | -12.20 | [-14.96, -10.11] | trim | +0.24 | [-0.06, +1.88] | no |
| Tree gate | 0.22 | 0.0 | -9.5 | -87.78 | [-90.96, -84.84] | trim | -9.52 | [-12.49, +14.90] | 99.6 | -12.01 | [-14.80, -10.02] | trim | +0.43 | [+0.06, +2.02] | no |
| Tree gate | 0.3 | 0.0 | -11.7 | -89.95 | [-93.44, -86.84] | trim | -11.69 | [-14.90, +12.83] | 100.1 | -12.52 | [-15.74, -9.95] | trim | -0.09 | [-1.39, +1.11] | no |
| Tree gate | 0.45 | 0.0 | -14.2 | -92.47 | [-96.36, -89.18] | trim | -14.21 | [-17.18, +10.32] | 99.9 | -12.37 | [-15.65, -9.67] | trim | +0.06 | [-1.20, +1.24] | no |
| Tree gate | 0.6 | 0.0 | -18.9 | -97.21 | [-100.29, -94.01] | trim | -18.95 | [-21.11, +5.80] | 100.4 | -12.85 | [-16.05, -10.25] | trim | -0.41 | [-1.66, +0.83] | no |
| Position-only gate | 0.03 | 0.0 | -3.5 | -81.80 | [-84.29, -79.90] | trim | -3.54 | [-5.53, +20.57] | 100.0 | -12.42 | [-15.35, -10.28] | trim | +0.02 | [-0.01, +1.65] | no |
| Position-only gate | 0.06 | 0.0 | -5.0 | -83.25 | [-85.86, -81.23] | trim | -4.99 | [-7.16, +19.22] | 100.0 | -12.39 | [-15.31, -10.25] | trim | +0.04 | [+0.00, +1.66] | no |
| Position-only gate | 0.1 | 0.0 | -6.3 | -84.52 | [-87.22, -82.39] | trim | -6.25 | [-8.65, +17.84] | 99.9 | -12.34 | [-15.27, -10.19] | trim | +0.10 | [+0.04, +1.76] | no |
| Position-only gate | 0.15 | 0.0 | -7.6 | -85.81 | [-88.69, -83.45] | trim | -7.55 | [-10.14, +16.65] | 99.7 | -12.14 | [-15.17, -9.88] | trim | +0.29 | [+0.13, +1.90] | no |
| Position-only gate | 0.22 | 0.0 | -10.5 | -88.75 | [-92.11, -85.64] | trim | -10.49 | [-13.66, +14.10] | 99.7 | -12.13 | [-14.86, -10.04] | trim | +0.30 | [+0.01, +1.98] | no |
| Position-only gate | 0.3 | 0.0 | -11.9 | -90.18 | [-93.82, -86.99] | trim | -11.92 | [-15.14, +12.68] | 99.5 | -11.98 | [-14.70, -9.96] | trim | +0.46 | [+0.07, +2.11] | no |
| Position-only gate | 0.45 | 0.0 | -15.1 | -93.39 | [-97.07, -90.15] | trim | -15.12 | [-18.07, +9.29] | 100.0 | -12.48 | [-15.75, -9.78] | trim | -0.05 | [-1.31, +1.20] | no |
| Position-only gate | 0.6 | 0.0 | -19.8 | -98.05 | [-101.23, -94.87] | trim | -19.79 | [-21.89, +4.85] | 99.6 | -12.04 | [-14.80, -9.92] | trim | +0.40 | [-0.14, +1.82] | no |
| Barrier gate | 0.03 | 0.0 | -3.0 | -81.23 | [-82.28, -80.14] | trim | -2.97 | [-3.53, +21.73] | 99.9 | -12.36 | [-15.36, -10.28] | trim | +0.08 | [-0.14, +1.70] | no |
| Barrier gate | 0.06 | 0.0 | -4.4 | -82.64 | [-84.02, -81.29] | trim | -4.38 | [-5.30, +19.80] | 99.7 | -12.16 | [-15.18, -10.04] | trim | +0.27 | [-0.03, +1.86] | no |
| Barrier gate | 0.1 | 0.0 | -5.9 | -84.17 | [-86.08, -82.50] | trim | -5.91 | [-7.42, +18.06] | 99.7 | -12.15 | [-15.06, -9.97] | trim | +0.29 | [-0.04, +1.89] | no |
| Barrier gate | 0.15 | 0.0 | -7.9 | -86.15 | [-89.08, -83.65] | trim | -7.89 | [-10.40, +16.44] | 99.8 | -12.20 | [-14.95, -10.23] | trim | +0.23 | [-0.20, +1.90] | no |
| Barrier gate | 0.22 | 0.0 | -9.9 | -88.14 | [-91.40, -85.21] | trim | -9.88 | [-12.87, +14.74] | 100.3 | -12.76 | [-15.97, -10.12] | trim | -0.32 | [-1.59, +0.89] | no |
| Barrier gate | 0.3 | 0.0 | -11.2 | -89.49 | [-93.00, -86.38] | trim | -11.23 | [-14.48, +13.56] | 99.5 | -11.89 | [-14.69, -9.82] | trim | +0.54 | [+0.14, +2.13] | no |
| Barrier gate | 0.45 | 0.0 | -14.0 | -92.24 | [-96.04, -88.90] | trim | -13.97 | [-16.96, +10.53] | 99.4 | -11.84 | [-14.58, -9.74] | trim | +0.59 | [+0.11, +2.07] | no |
| Barrier gate | 0.6 | 0.0 | -17.7 | -95.99 | [-99.35, -92.80] | trim | -17.73 | [-20.05, +6.67] | 99.9 | -12.38 | [-15.02, -10.37] | trim | +0.06 | [-0.65, +1.72] | no |
| Logistic gate | 0.03 | 0.0 | -2.7 | -80.91 | [-82.39, -79.43] | trim | -2.65 | [-3.83, +21.68] | 100.0 | -12.43 | [-15.36, -10.28] | trim | +0.00 | [-0.03, +1.63] | no |
| Logistic gate | 0.06 | 0.0 | -4.5 | -82.72 | [-85.19, -80.76] | trim | -4.46 | [-6.65, +19.55] | 100.0 | -12.39 | [-15.32, -10.20] | trim | +0.05 | [-0.00, +1.67] | no |
| Logistic gate | 0.1 | 0.0 | -5.9 | -84.18 | [-86.79, -82.22] | trim | -5.92 | [-8.11, +18.27] | 99.8 | -12.26 | [-15.23, -10.01] | trim | +0.18 | [+0.04, +1.73] | no |
| Logistic gate | 0.15 | 0.0 | -7.2 | -85.43 | [-88.27, -83.29] | trim | -7.17 | [-9.60, +16.86] | 99.8 | -12.25 | [-15.17, -10.02] | trim | +0.19 | [-0.01, +1.76] | no |
| Logistic gate | 0.22 | 0.0 | -9.5 | -87.74 | [-91.17, -85.03] | trim | -9.48 | [-12.30, +14.74] | 99.7 | -12.16 | [-14.92, -10.08] | trim | +0.27 | [-0.06, +1.90] | no |
| Logistic gate | 0.3 | 0.0 | -11.9 | -90.20 | [-93.62, -86.99] | trim | -11.94 | [-15.20, +12.53] | 99.6 | -12.01 | [-14.68, -10.02] | trim | +0.42 | [+0.02, +2.11] | no |
| Logistic gate | 0.45 | 0.0 | -15.5 | -93.80 | [-97.42, -90.50] | trim | -15.54 | [-18.40, +8.86] | 99.4 | -11.79 | [-14.51, -9.77] | trim | +0.64 | [+0.25, +2.14] | no |
| Logistic gate | 0.6 | 0.0 | -19.6 | -97.89 | [-101.11, -94.74] | trim | -19.62 | [-21.74, +5.07] | 99.6 | -12.03 | [-14.84, -9.97] | trim | +0.40 | [-0.19, +1.88] | no |
| Half-loss gate | 0.03 | 0.0 | -0.4 | -78.69 | [-79.59, -77.64] | trim | -0.43 | [-0.57, +24.33] | 100.1 | -12.56 | [-15.37, -10.54] | trim | -0.12 | [-0.36, +1.46] | no |
| Half-loss gate | 0.06 | 0.0 | -0.6 | -78.81 | [-79.76, -77.82] | trim | -0.55 | [-0.81, +24.25] | 100.1 | -12.55 | [-15.36, -10.46] | trim | -0.11 | [-0.38, +1.43] | no |
| Half-loss gate | 0.1 | 0.0 | -1.6 | -79.83 | [-80.74, -78.80] | trim | -1.57 | [-1.88, +23.38] | 100.0 | -12.46 | [-15.29, -10.43] | trim | -0.02 | [-0.31, +1.48] | no |
| Half-loss gate | 0.15 | 0.0 | -3.2 | -81.43 | [-82.50, -80.42] | trim | -3.17 | [-3.62, +21.78] | 100.7 | -13.17 | [-16.54, -10.67] | trim | -0.74 | [-2.01, +0.34] | no |
| Half-loss gate | 0.22 | 0.0 | -5.2 | -83.47 | [-84.83, -82.16] | trim | -5.21 | [-6.05, +19.20] | 100.5 | -12.90 | [-16.28, -10.43] | trim | -0.46 | [-1.74, +0.72] | no |
| Half-loss gate | 0.3 | 0.0 | -8.0 | -86.29 | [-89.17, -84.15] | trim | -8.03 | [-10.39, +16.01] | 100.2 | -12.66 | [-15.95, -10.21] | trim | -0.23 | [-1.57, +0.94] | no |
| Half-loss gate | 0.45 | 0.0 | -12.8 | -91.04 | [-94.56, -87.87] | trim | -12.78 | [-16.16, +11.90] | 100.0 | -12.48 | [-15.74, -9.87] | trim | -0.04 | [-1.31, +1.10] | no |
| Half-loss gate | 0.6 | 0.0 | -18.0 | -96.29 | [-100.16, -92.91] | trim | -18.03 | [-21.10, +6.42] | 100.3 | -12.75 | [-15.97, -10.20] | trim | -0.32 | [-1.62, +0.90] | no |
| g1 and trim | 0.03 | 0.0 | 78.1 | -0.17 | [-0.50, +0.13] | account stop and trim | – |  | 87.4 | -1.28 | [-1.93, -0.68] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 0.0 | 77.1 | -1.15 | [-1.59, -0.75] | account stop and trim | – |  | 87.2 | -1.13 | [-1.73, -0.54] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 0.0 | 75.2 | -3.07 | [-3.76, -2.42] | account stop and trim | – |  | 87.2 | -1.04 | [-1.65, -0.46] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 0.0 | 72.8 | -5.50 | [-8.06, -3.99] | account stop and trim | – |  | 86.9 | -0.78 | [-1.26, -0.28] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | 0.0 | 69.6 | -8.63 | [-11.71, -5.78] | account stop and trim | – |  | 86.7 | -0.54 | [-0.99, -0.09] | leverage cap and trim | – |  | no |
| g1 and trim | 0.3 | 0.0 | 67.6 | -10.67 | [-14.05, -7.56] | account stop and trim | – |  | 86.3 | -0.20 | [-0.54, +0.16] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 0.0 | 65.5 | -12.78 | [-16.30, -9.57] | account stop and trim | – |  | 85.9 | +0.19 | [-0.02, +0.48] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | 0.0 | 62.7 | -15.57 | [-18.05, -13.13] | account stop and trim | – |  | 86.1 | +0.06 | [-0.07, +0.19] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 0.0 | 76.3 | -1.93 | [-2.45, -1.42] | account stop and trim | – |  | 87.3 | -1.17 | [-1.75, -0.63] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | 0.0 | 75.1 | -3.17 | [-4.13, -2.36] | account stop and trim | – |  | 87.2 | -1.06 | [-1.61, -0.54] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 0.0 | 73.4 | -4.81 | [-6.47, -3.57] | account stop and trim | – |  | 87.1 | -0.96 | [-1.46, -0.45] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 0.0 | 71.4 | -6.83 | [-9.39, -4.63] | account stop and trim | – |  | 86.9 | -0.80 | [-1.33, -0.27] | leverage cap and trim | – |  | no |
| g3 and trim | 0.22 | 0.0 | 69.5 | -8.78 | [-11.77, -5.99] | account stop and trim | – |  | 86.6 | -0.49 | [-0.91, -0.05] | leverage cap and trim | – |  | no |
| g3 and trim | 0.3 | 0.0 | 68.1 | -10.14 | [-13.53, -7.08] | account stop and trim | – |  | 86.3 | -0.24 | [-0.58, +0.15] | leverage cap and trim | – |  | no |
| g3 and trim | 0.45 | 0.0 | 66.1 | -12.13 | [-15.62, -9.04] | account stop and trim | – |  | 86.0 | +0.08 | [-0.17, +0.37] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 0.0 | 63.7 | -14.53 | [-17.26, -11.90] | account stop and trim | – |  | 86.2 | -0.09 | [-0.34, +0.12] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | 0.0 | 78.2 | -0.01 | [-0.17, +0.11] | account stop and trim | – |  | 87.4 | -1.30 | [-1.91, -0.67] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 0.0 | 78.2 | -0.03 | [-0.35, +0.20] | account stop and trim | – |  | 87.3 | -1.19 | [-1.76, -0.57] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 0.0 | 77.5 | -0.77 | [-1.15, -0.43] | account stop and trim | – |  | 87.2 | -1.13 | [-1.67, -0.49] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 0.0 | 76.0 | -2.22 | [-2.70, -1.73] | account stop and trim | – |  | 87.2 | -1.05 | [-1.57, -0.45] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 0.0 | 74.1 | -4.15 | [-5.00, -3.40] | account stop and trim | – |  | 86.8 | -0.70 | [-1.12, -0.19] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 0.0 | 71.2 | -7.02 | [-9.81, -5.27] | account stop and trim | – |  | 86.5 | -0.43 | [-0.81, +0.01] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 0.0 | 66.8 | -11.43 | [-14.75, -8.25] | account stop and trim | – |  | 86.1 | -0.02 | [-0.28, +0.31] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 0.0 | 62.8 | -15.45 | [-19.02, -12.27] | account stop and trim | – |  | 86.0 | +0.11 | [-0.08, +0.30] | leverage cap and trim | – |  | no |

## Test at equal notional refused: refused orders return at once

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Notional refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | -0.0 | -0.7 | -0.74 | [-79.68, -0.46] | trim | -0.74 | [-0.99, +19.02] | 99.9 | -0.25 | [-0.65, +0.51] | leverage cap | +0.08 | [-0.00, +1.24] | no |
| Tree gate | 0.06 | -0.0 | -2.0 | -2.05 | [-80.91, -1.58] | trim | -2.05 | [-2.46, +17.79] | 99.9 | +0.05 | [-0.64, +1.02] | leverage cap | +0.15 | [-0.04, +1.41] | no |
| Tree gate | 0.1 | 0.0 | -4.1 | -82.37 | [-83.51, -3.59] | trim | -4.11 | [-4.90, +19.81] | 99.9 | -12.37 | [-15.01, +0.19] | trim | +0.07 | [-0.20, +1.29] | no |
| Tree gate | 0.15 | 0.0 | -6.7 | -84.91 | [-87.42, -80.06] | trim | -6.65 | [-8.84, +16.91] | 99.8 | -12.20 | [-14.96, -9.12] | trim | +0.24 | [-0.07, +1.10] | no |
| Tree gate | 0.22 | -0.0 | -9.5 | -9.52 | [-89.42, -7.07] | trim | -9.52 | [-12.49, +10.95] | 99.6 | -0.14 | [-0.38, +1.55] | leverage cap | +0.43 | [+0.06, +1.90] | no |
| Tree gate | 0.3 | 0.0 | -11.7 | -89.95 | [-93.44, -10.55] | trim | -11.69 | [-15.16, +12.51] | 100.1 | -12.52 | [-15.74, +0.02] | trim | -0.09 | [-1.46, +1.00] | no |
| Tree gate | 0.45 | -0.0 | -14.2 | -14.21 | [-96.18, -11.67] | trim | -14.21 | [-17.71, +8.87] | 99.9 | +0.02 | [-1.62, +0.79] | leverage cap | +0.06 | [-1.50, +1.21] | no |
| Tree gate | 0.6 | 0.0 | -18.9 | -97.21 | [-100.29, -19.66] | trim | -18.95 | [-21.37, +5.17] | 100.4 | -12.85 | [-16.05, -0.36] | trim | -0.41 | [-1.92, +0.79] | no |
| Position-only gate | 0.03 | 0.0 | -3.5 | -81.80 | [-83.71, -2.23] | trim | -3.54 | [-5.53, +7.94] | 100.0 | -12.42 | [-15.30, +0.03] | trim | +0.02 | [-0.01, +0.62] | no |
| Position-only gate | 0.06 | 0.0 | -5.0 | -83.25 | [-85.39, -3.69] | trim | -4.99 | [-7.24, +13.24] | 100.0 | -12.39 | [-15.31, +0.05] | trim | +0.04 | [+0.00, +0.71] | no |
| Position-only gate | 0.1 | 0.0 | -6.3 | -84.52 | [-87.19, -4.70] | trim | -6.25 | [-8.65, +14.04] | 99.9 | -12.34 | [-14.52, +0.16] | trim | +0.10 | [+0.04, +1.04] | no |
| Position-only gate | 0.15 | -0.0 | -7.6 | -7.55 | [-87.07, -5.65] | trim | -7.55 | [-10.14, +12.51] | 99.7 | +0.26 | [-0.42, +0.84] | leverage cap | +0.29 | [+0.13, +1.46] | no |
| Position-only gate | 0.22 | -0.0 | -10.5 | -10.49 | [-91.73, -8.03] | trim | -10.49 | [-13.76, +11.34] | 99.7 | +0.01 | [-0.44, +1.04] | leverage cap | +0.30 | [+0.01, +1.46] | no |
| Position-only gate | 0.3 | 0.0 | -11.9 | -90.18 | [-93.43, -9.34] | trim | -11.92 | [-15.24, +11.60] | 99.5 | -11.98 | [-14.46, +0.71] | trim | +0.46 | [+0.10, +1.74] | no |
| Position-only gate | 0.45 | 0.0 | -15.1 | -93.39 | [-96.97, -13.89] | trim | -15.12 | [-18.30, +9.01] | 100.0 | -12.48 | [-15.75, +0.51] | trim | -0.05 | [-1.44, +1.06] | no |
| Position-only gate | 0.6 | 0.0 | -19.8 | -98.05 | [-100.46, -16.90] | trim | -19.79 | [-22.16, +4.03] | 99.6 | -12.04 | [-14.55, +0.76] | trim | +0.40 | [-0.16, +1.77] | no |
| Barrier gate | 0.03 | 0.0 | -3.0 | -81.23 | [-82.24, -2.89] | trim | -2.97 | [-3.54, +19.53] | 99.9 | -12.36 | [-15.36, +0.16] | trim | +0.08 | [-0.14, +1.00] | no |
| Barrier gate | 0.06 | -0.0 | -4.4 | -4.38 | [-83.90, -3.53] | trim | -4.38 | [-5.30, +15.79] | 99.7 | +0.22 | [-0.47, +0.91] | leverage cap | +0.27 | [-0.04, +1.39] | no |
| Barrier gate | 0.1 | -0.0 | -5.9 | -5.91 | [-85.29, -4.66] | trim | -5.91 | [-7.42, +13.42] | 99.7 | -0.12 | [-0.47, +0.83] | leverage cap | +0.29 | [-0.04, +1.73] | no |
| Barrier gate | 0.15 | -0.0 | -7.9 | -7.89 | [-88.04, -5.87] | trim | -7.89 | [-10.40, +12.51] | 99.8 | +0.05 | [-0.60, +1.01] | leverage cap | +0.23 | [-0.20, +1.74] | no |
| Barrier gate | 0.22 | 0.0 | -9.9 | -88.14 | [-91.40, -9.77] | trim | -9.88 | [-12.88, +14.17] | 100.3 | -12.76 | [-15.97, +0.25] | trim | -0.32 | [-1.67, +0.79] | no |
| Barrier gate | 0.3 | -0.0 | -11.2 | -11.23 | [-92.53, -8.48] | trim | -11.23 | [-14.60, +10.45] | 99.5 | +0.47 | [-0.32, +1.28] | leverage cap | +0.54 | [+0.12, +1.90] | no |
| Barrier gate | 0.45 | -0.0 | -14.0 | -13.97 | [-95.93, -11.04] | trim | -13.97 | [-17.31, +7.42] | 99.4 | +0.51 | [-0.23, +1.29] | leverage cap | +0.59 | [+0.09, +1.80] | no |
| Barrier gate | 0.6 | 0.0 | -17.7 | -95.99 | [-99.35, -16.10] | trim | -17.73 | [-20.40, +6.42] | 99.9 | -12.38 | [-14.95, +0.50] | trim | +0.06 | [-0.66, +1.12] | no |
| Logistic gate | 0.03 | -0.0 | -2.7 | -2.65 | [-81.42, -1.77] | trim | -2.65 | [-3.83, +16.17] | 100.0 | -0.12 | [-0.59, +0.33] | leverage cap | +0.00 | [-0.03, +0.97] | no |
| Logistic gate | 0.06 | 0.0 | -4.5 | -82.72 | [-84.79, -3.19] | trim | -4.46 | [-6.65, +15.52] | 100.0 | -12.39 | [-15.27, +0.09] | trim | +0.05 | [-0.00, +0.84] | no |
| Logistic gate | 0.1 | -0.0 | -5.9 | -5.92 | [-8.32, -4.32] | trim | -5.92 | [-8.11, +14.18] | 99.8 | +0.18 | [+0.04, +0.36] | trim | +0.18 | [+0.04, +1.54] | yes |
| Logistic gate | 0.15 | 0.0 | -7.2 | -85.43 | [-87.14, -5.64] | trim | -7.17 | [-9.60, +16.42] | 99.8 | -12.25 | [-15.00, +0.38] | trim | +0.19 | [-0.03, +1.20] | no |
| Logistic gate | 0.22 | 0.0 | -9.5 | -87.74 | [-90.45, -7.95] | trim | -9.48 | [-12.55, +14.29] | 99.7 | -12.16 | [-14.81, +0.43] | trim | +0.27 | [-0.06, +1.34] | no |
| Logistic gate | 0.3 | 0.0 | -11.9 | -90.20 | [-93.27, -9.49] | trim | -11.94 | [-15.20, +11.65] | 99.6 | -12.01 | [-14.46, +0.73] | trim | +0.42 | [+0.01, +1.48] | no |
| Logistic gate | 0.45 | -0.0 | -15.5 | -15.54 | [-96.35, -12.46] | trim | -15.54 | [-18.40, +7.54] | 99.4 | +0.49 | [-0.14, +1.41] | leverage cap | +0.64 | [+0.24, +1.99] | no |
| Logistic gate | 0.6 | 0.0 | -19.6 | -97.89 | [-101.11, -94.74] | trim | -19.62 | [-22.04, +4.36] | 99.6 | -12.03 | [-14.84, -9.97] | trim | +0.40 | [-0.25, +1.35] | no |
| Half-loss gate | 0.03 | 0.0 | -0.4 | -78.69 | [-79.59, -75.46] | trim | -0.43 | [-0.60, +17.09] | 100.1 | -12.56 | [-15.37, -9.44] | trim | -0.12 | [-0.38, +0.60] | no |
| Half-loss gate | 0.06 | -0.0 | -0.6 | -0.55 | [-79.54, -0.24] | trim | -0.55 | [-0.81, +19.46] | 100.1 | -0.17 | [-0.89, +0.61] | leverage cap | -0.11 | [-0.38, +1.06] | no |
| Half-loss gate | 0.1 | 0.0 | -1.6 | -79.83 | [-80.74, -1.47] | trim | -1.57 | [-1.92, +22.54] | 100.0 | -12.46 | [-15.29, +0.01] | trim | -0.02 | [-0.31, +0.75] | no |
| Half-loss gate | 0.15 | 0.0 | -3.2 | -81.43 | [-82.43, -2.84] | trim | -3.17 | [-3.63, +19.62] | 100.7 | -13.17 | [-16.54, -0.18] | trim | -0.74 | [-2.16, +0.23] | no |
| Half-loss gate | 0.22 | -0.0 | -5.2 | -5.21 | [-84.57, -4.31] | trim | -5.21 | [-6.05, +15.07] | 100.5 | -0.58 | [-2.05, +0.19] | leverage cap | -0.46 | [-1.83, +0.72] | no |
| Half-loss gate | 0.3 | -0.0 | -8.0 | -8.03 | [-87.43, -6.24] | trim | -8.03 | [-10.39, +12.09] | 100.2 | -0.53 | [-1.71, +0.28] | leverage cap | -0.23 | [-1.61, +0.94] | no |
| Half-loss gate | 0.45 | 0.0 | -12.8 | -91.04 | [-94.52, -11.65] | trim | -12.78 | [-16.16, +11.36] | 100.0 | -12.48 | [-15.74, +0.65] | trim | -0.04 | [-1.45, +1.05] | no |
| Half-loss gate | 0.6 | 0.0 | -18.0 | -96.29 | [-99.61, -15.18] | trim | -18.03 | [-21.33, +5.49] | 100.3 | -12.75 | [-15.71, +0.66] | trim | -0.32 | [-1.82, +0.89] | no |
| g1 and trim | 0.03 | -0.0 | 78.1 | -0.17 | [-0.50, +0.13] | account stop and trim | – |  | 87.4 | -0.28 | [-1.08, +0.23] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | -0.0 | 77.1 | -1.15 | [-1.59, -0.75] | account stop and trim | – |  | 87.2 | -1.07 | [-1.29, +0.30] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 0.0 | 75.2 | -3.07 | [-3.76, -2.42] | account stop and trim | – |  | 87.2 | -0.28 | [-1.05, +0.38] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 0.0 | 72.8 | -5.50 | [-8.06, -3.99] | account stop and trim | – |  | 86.9 | -0.27 | [-1.02, +0.58] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | -0.0 | 69.6 | -8.63 | [-11.71, -5.78] | account stop and trim | – |  | 86.7 | +0.50 | [-0.63, +1.00] | leverage cap and trim | – |  | no |
| g1 and trim | 0.3 | 0.0 | 67.6 | -10.67 | [-14.05, -7.56] | account stop and trim | – |  | 86.3 | +0.08 | [-0.39, +1.16] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 0.0 | 65.5 | -12.78 | [-16.30, -9.57] | account stop and trim | – |  | 85.9 | +1.19 | [+0.07, +1.81] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 0.0 | 62.7 | -15.57 | [-18.05, -13.13] | account stop and trim | – |  | 86.1 | -0.02 | [-0.11, +0.92] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 0.0 | 76.3 | -1.93 | [-2.45, -1.42] | account stop and trim | – |  | 87.3 | -0.64 | [-1.21, +0.17] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | -0.0 | 75.1 | -3.17 | [-4.13, -2.36] | account stop and trim | – |  | 87.2 | -0.05 | [-1.06, +0.39] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | -0.0 | 73.4 | -4.81 | [-6.47, -3.57] | account stop and trim | – |  | 87.1 | -0.16 | [-0.97, +0.57] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 0.0 | 71.4 | -6.83 | [-9.39, -4.63] | account stop and trim | – |  | 86.9 | -0.17 | [-0.86, +0.73] | leverage cap and trim | – |  | no |
| g3 and trim | 0.22 | 0.0 | 69.5 | -8.78 | [-11.77, -5.99] | account stop and trim | – |  | 86.6 | -0.09 | [-0.79, +0.79] | leverage cap and trim | – |  | no |
| g3 and trim | 0.3 | 0.0 | 68.1 | -10.14 | [-13.53, -7.08] | account stop and trim | – |  | 86.3 | +0.34 | [-0.29, +1.17] | leverage cap and trim | – |  | no |
| g3 and trim | 0.45 | -0.0 | 66.1 | -12.13 | [-15.62, -9.04] | account stop and trim | – |  | 86.0 | +0.14 | [-0.07, +1.44] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 0.0 | 63.7 | -14.53 | [-17.26, -11.90] | account stop and trim | – |  | 86.2 | +0.03 | [-0.33, +1.32] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | 0.0 | 78.2 | -0.01 | [-0.17, +0.11] | account stop and trim | – |  | 87.4 | +0.02 | [-1.05, +0.33] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | -0.0 | 78.2 | -0.03 | [-0.35, +0.20] | account stop and trim | – |  | 87.3 | -1.06 | [-1.44, +0.34] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 0.0 | 77.5 | -0.77 | [-1.15, -0.43] | account stop and trim | – |  | 87.2 | -0.54 | [-1.17, +0.44] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 0.0 | 76.0 | -2.22 | [-2.70, -1.73] | account stop and trim | – |  | 87.2 | -0.51 | [-1.18, +0.56] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | -0.0 | 74.1 | -4.15 | [-5.00, -3.40] | account stop and trim | – |  | 86.8 | -0.65 | [-0.97, +0.78] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | -0.0 | 71.2 | -7.02 | [-9.81, -5.27] | account stop and trim | – |  | 86.5 | -0.37 | [-0.61, +1.04] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 0.0 | 66.8 | -11.43 | [-14.75, -8.25] | account stop and trim | – |  | 86.1 | -0.04 | [-0.15, +1.04] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 0.0 | 62.8 | -15.45 | [-19.02, -12.27] | account stop and trim | – |  | 86.0 | +0.72 | [+0.00, +1.57] | leverage cap and trim | – |  | yes |

## Brackets: each policy under refused orders that vanish / return as GMX traders did / return at once

| Policy | Liq. avoided (vanish / emp / now) | Coll. lost | Exposure removed | Orders refused | Notional refused | Refusals resubmitted (emp) | Resubmissions admitted (emp) |
|---|---|---|---|---|---|---|---|
| R0 | 0.0 / 0.0 / 0.0 | 100.0 / 100.0 / 100.0 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | – | – |
| mon_m5_15 | 78.3 / 78.3 / 78.3 | 87.6 / 87.6 / 87.6 | 5.2 / 5.2 / 5.2 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | – | – |
| cap_N100 | 0.0 / 0.0 / -0.1 | 100.0 / 100.0 / 100.0 | 0.0 / 0.0 / 0.0 | 0.1 / 0.1 / 0.0 | 0.0 / 0.0 / 0.0 | 47.2 | 34.4 |
| cap_N75 | 10.1 / 9.8 / -3.4 | 99.7 / 99.7 / 100.0 | -0.3 / -0.4 / -0.0 | 10.8 / 10.7 / 0.0 | 3.0 / 2.9 / 0.0 | 47.9 | 39.5 |
| cap_N60 | 17.8 / 17.6 / -3.8 | 99.0 / 99.1 / 99.8 | -0.7 / -0.6 / -0.1 | 14.8 / 14.8 / 0.0 | 6.2 / 6.1 / -0.0 | 53.6 | 17.4 |
| cap_N50 | 23.6 / 23.2 / -4.1 | 98.4 / 98.5 / 99.7 | -0.8 / -0.8 / -0.1 | 17.1 / 17.1 / 0.0 | 8.8 / 8.7 / 0.0 | 52.4 | 21.7 |
| cap_N40 | 33.4 / 33.0 / -9.2 | 96.4 / 96.5 / 99.6 | -0.7 / -0.8 / -0.1 | 26.6 / 26.5 / 0.0 | 13.9 / 13.7 / 0.0 | 53.2 | 18.6 |
| cap_N30 | 44.4 / 44.0 / -9.7 | 92.7 / 92.9 / 99.6 | -0.9 / -1.0 / -0.1 | 31.0 / 30.9 / 0.0 | 20.5 / 20.2 / 0.0 | 52.7 | 20.6 |
| cap_N25 | 52.4 / 52.0 / -10.1 | 89.8 / 90.0 / 99.4 | -0.3 / -0.3 / -0.1 | 34.0 / 34.0 / 0.0 | 25.0 / 24.7 / -0.0 | 52.5 | 21.4 |
| cap_N20 | 59.4 / 58.9 / -11.8 | 86.4 / 86.6 / 99.4 | 0.9 / 0.7 / -0.2 | 41.6 / 41.6 / 0.0 | 30.5 / 30.2 / -0.0 | 52.8 | 20.8 |
| cap_N17 | 68.7 / 67.9 / -12.4 | 82.8 / 83.2 / 99.3 | 2.1 / 2.0 / -0.2 | 45.3 / 45.4 / 0.0 | 36.0 / 35.4 / 0.0 | 50.5 | 29.4 |
| cap_N15 | 71.5 / 71.0 / -12.7 | 80.9 / 81.1 / 99.3 | 3.0 / 2.7 / -0.2 | 47.4 / 47.4 / 0.0 | 38.2 / 37.9 / 0.0 | 52.6 | 21.6 |
| cap_N12 | 78.1 / 77.6 / -13.7 | 75.5 / 76.0 / 100.0 | 6.1 / 5.7 / 1.1 | 53.3 / 53.4 / 0.0 | 44.5 / 44.2 / -0.0 | 52.3 | 22.2 |
| cap_N10 | 81.6 / 81.2 / -14.9 | 71.0 / 71.4 / 100.0 | 8.5 / 8.1 / 1.1 | 56.9 / 57.0 / 0.0 | 48.6 / 48.2 / -0.0 | 52.8 | 20.3 |
| cap_N7 | 91.6 / 91.4 / -15.6 | 59.4 / 60.0 / 100.3 | 19.8 / 19.1 / 1.0 | 67.6 / 67.7 / 0.0 | 60.5 / 59.9 / 0.0 | 52.0 | 23.5 |
| cap_N5 | 94.2 / 94.1 / -20.6 | 49.5 / 49.8 / 100.4 | 30.8 / 30.3 / 0.9 | 72.6 / 72.6 / 0.0 | 68.2 / 67.9 / 0.0 | 55.2 | 12.0 |
| capmon_N100 | 78.3 / 78.3 / 78.1 | 87.6 / 87.6 / 87.6 | 5.2 / 5.2 / 5.2 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / -0.0 | 43.7 | 44.3 |
| capmon_N75 | 84.7 / 84.5 / 75.5 | 87.1 / 87.1 / 87.5 | 5.1 / 5.1 / 5.2 | 9.5 / 8.4 / 0.0 | 2.6 / 2.2 / 0.0 | 49.3 | 52.5 |
| capmon_N60 | 86.8 / 86.7 / 75.2 | 86.5 / 86.6 / 87.3 | 5.0 / 5.0 / 5.2 | 12.9 / 11.6 / 0.0 | 5.5 / 4.8 / -0.0 | 54.1 | 32.3 |
| capmon_N50 | 87.7 / 87.6 / 75.2 | 86.1 / 86.2 / 87.2 | 4.9 / 4.9 / 5.2 | 14.9 / 14.0 / 0.0 | 7.9 / 7.0 / 0.0 | 50.8 | 36.9 |
| capmon_N40 | 88.4 / 88.4 / 70.2 | 85.3 / 85.4 / 87.1 | 4.9 / 4.9 / 5.2 | 23.4 / 22.0 / 0.0 | 12.8 / 11.7 / 0.0 | 51.5 | 33.9 |
| capmon_N30 | 88.8 / 88.8 / 69.6 | 84.1 / 84.2 / 86.9 | 4.8 / 4.8 / 5.2 | 27.9 / 27.2 / 0.0 | 19.2 / 18.2 / 0.0 | 49.7 | 36.3 |
| capmon_N25 | 89.0 / 88.9 / 68.9 | 83.3 / 83.4 / 86.7 | 4.8 / 4.7 / 5.2 | 31.4 / 30.9 / 0.0 | 23.8 / 23.0 / 0.0 | 50.2 | 32.9 |
| capmon_N20 | 89.2 / 89.2 / 67.2 | 82.3 / 82.4 / 86.6 | 5.0 / 4.8 / 5.2 | 39.8 / 39.6 / 0.0 | 29.8 / 29.3 / 0.0 | 51.8 | 25.4 |
| capmon_N17 | 89.9 / 89.8 / 66.9 | 80.0 / 80.3 / 86.4 | 5.5 / 5.3 / 5.1 | 44.6 / 44.6 / 0.0 | 35.7 / 35.1 / 0.0 | 50.4 | 29.9 |
| capmon_N15 | 90.0 / 90.0 / 66.7 | 78.8 / 79.0 / 86.4 | 6.1 / 5.8 / 5.1 | 47.0 / 47.0 / 0.0 | 38.0 / 37.7 / 0.0 | 52.5 | 22.0 |
| capmon_N12 | 91.0 / 90.9 / 65.7 | 74.5 / 75.0 / 86.2 | 7.8 / 7.5 / 5.1 | 53.2 / 53.2 / 0.0 | 44.5 / 44.1 / -0.0 | 52.3 | 22.2 |
| capmon_N10 | 91.8 / 91.7 / 64.5 | 71.1 / 71.3 / 86.2 | 9.7 / 9.5 / 5.1 | 56.8 / 56.9 / 0.0 | 48.5 / 48.2 / -0.0 | 52.8 | 20.2 |
| capmon_N7 | 95.0 / 94.9 / 65.5 | 59.4 / 60.0 / 86.0 | 20.2 / 19.4 / 5.0 | 67.6 / 67.7 / 0.0 | 60.5 / 59.9 / 0.0 | 52.0 | 23.5 |
| capmon_N5 | 96.0 / 95.9 / 60.8 | 49.6 / 50.0 / 86.1 | 30.7 / 30.2 / 4.9 | 72.6 / 72.6 / 0.0 | 68.1 / 67.9 / 0.0 | 55.2 | 12.0 |
| acct_phi25 | 84.7 / 84.7 / 84.7 | 49.2 / 49.2 / 49.2 | 62.0 / 62.0 / 62.0 | 40.7 / 40.7 / 40.7 | 48.5 / 48.5 / 48.5 | – | – |
| acct_phi50 | 57.8 / 57.8 / 57.8 | 71.7 / 71.7 / 71.7 | 34.6 / 34.6 / 34.6 | 24.3 / 24.3 / 24.3 | 27.5 / 27.5 / 27.5 | – | – |
| acctmon_phi25 | 94.3 / 94.3 / 94.3 | 48.4 / 48.4 / 48.4 | 62.5 / 62.5 / 62.5 | 36.7 / 36.7 / 36.7 | 43.3 / 43.3 / 43.3 | – | – |
| acctmon_phi50 | 86.7 / 86.7 / 86.7 | 70.0 / 70.0 / 70.0 | 33.7 / 33.7 / 33.7 | 15.1 / 15.1 / 15.1 | 16.2 / 16.2 / 16.2 | – | – |
| g1_q0.03 | 10.8 / 7.7 / -0.7 | 99.5 / 99.5 / 99.9 | -0.0 / -0.1 / -0.0 | 7.8 / 6.9 / 0.0 | 1.8 / 1.5 / -0.0 | 49.5 | 51.9 |
| g1_q0.06 | 20.5 / 16.1 / -2.0 | 98.3 / 98.5 / 99.9 | -0.1 / -0.2 / -0.1 | 14.1 / 13.0 / 0.0 | 4.6 / 4.2 / -0.0 | 49.2 | 47.0 |
| g1_q0.1 | 30.7 / 25.1 / -4.1 | 97.2 / 97.5 / 99.9 | -0.4 / -0.5 / -0.1 | 20.8 / 19.7 / 0.0 | 8.7 / 8.0 / 0.0 | 49.4 | 42.9 |
| g1_q0.15 | 41.4 / 35.1 / -6.7 | 94.9 / 95.3 / 99.8 | -0.3 / -0.4 / -0.2 | 27.3 / 26.4 / 0.0 | 14.4 / 13.7 / 0.0 | 49.2 | 40.0 |
| g1_q0.22 | 54.7 / 52.7 / -9.5 | 90.2 / 90.7 / 99.6 | 0.4 / 0.0 / -0.1 | 34.9 / 34.5 / 0.0 | 22.6 / 21.9 / -0.0 | 49.6 | 35.4 |
| g1_q0.3 | 68.0 / 66.6 / -11.7 | 84.1 / 84.7 / 100.1 | 2.1 / 1.9 / 1.1 | 43.4 / 43.1 / 0.0 | 31.5 / 30.9 / 0.0 | 50.6 | 30.8 |
| g1_q0.45 | 82.2 / 81.3 / -14.2 | 71.7 / 72.3 / 99.9 | 8.4 / 7.9 / 1.1 | 57.2 / 56.9 / 0.0 | 46.4 / 45.7 / -0.0 | 51.6 | 26.3 |
| g1_q0.6 | 93.0 / 92.6 / -18.9 | 53.8 / 54.6 / 100.4 | 25.1 / 24.1 / 1.0 | 71.2 / 71.1 / 0.0 | 64.8 / 64.2 / 0.0 | 52.9 | 20.6 |
| g2_q0.03 | 16.8 / 16.5 / -3.5 | 99.9 / 99.9 / 100.0 | -0.0 / -0.0 / 0.0 | 11.6 / 11.4 / 0.0 | 0.6 / 0.6 / 0.0 | 56.5 | 9.7 |
| g2_q0.06 | 25.0 / 24.7 / -5.0 | 99.7 / 99.7 / 100.0 | -0.1 / -0.2 / 0.0 | 16.9 / 16.7 / 0.0 | 1.7 / 1.7 / 0.0 | 57.1 | 7.8 |
| g2_q0.1 | 33.2 / 32.8 / -6.3 | 99.2 / 99.3 / 99.9 | -0.1 / -0.1 / 0.0 | 21.8 / 21.6 / 0.0 | 3.7 / 3.6 / 0.0 | 57.2 | 6.6 |
| g2_q0.15 | 42.8 / 42.5 / -7.6 | 98.1 / 98.1 / 99.7 | -0.5 / -0.5 / -0.1 | 27.3 / 27.1 / 0.0 | 7.8 / 7.7 / -0.0 | 57.8 | 5.5 |
| g2_q0.22 | 55.3 / 55.1 / -10.5 | 95.3 / 95.4 / 99.7 | -0.6 / -0.6 / -0.1 | 34.6 / 34.4 / 0.0 | 14.2 / 14.0 / -0.0 | 58.0 | 4.6 |
| g2_q0.3 | 66.9 / 66.7 / -11.9 | 91.3 / 91.3 / 99.5 | 0.3 / 0.1 / -0.1 | 42.1 / 41.9 / 0.0 | 21.8 / 21.7 / 0.0 | 58.1 | 3.9 |
| g2_q0.45 | 82.1 / 81.8 / -15.1 | 78.3 / 78.5 / 100.0 | 4.9 / 4.7 / 1.1 | 56.9 / 56.8 / 0.0 | 39.4 / 39.3 / 0.0 | 57.8 | 4.7 |
| g2_q0.6 | 91.7 / 91.5 / -19.8 | 61.9 / 62.2 / 99.6 | 16.9 / 16.5 / -0.2 | 70.0 / 69.9 / 0.0 | 57.7 / 57.5 / 0.0 | 57.2 | 6.0 |
| g3_q0.03 | 15.6 / 14.3 / -3.0 | 98.6 / 98.8 / 99.9 | -0.5 / -0.5 / -0.0 | 12.6 / 12.1 / 0.0 | 5.7 / 5.2 / 0.0 | 46.6 | 53.0 |
| g3_q0.06 | 23.5 / 21.9 / -4.4 | 97.0 / 97.1 / 99.7 | -0.8 / -0.8 / -0.1 | 17.4 / 16.8 / 0.0 | 9.2 / 8.6 / -0.0 | 46.7 | 50.6 |
| g3_q0.1 | 31.3 / 29.7 / -5.9 | 95.1 / 95.3 / 99.7 | -1.1 / -1.2 / -0.2 | 22.2 / 21.7 / 0.0 | 13.0 / 12.4 / -0.0 | 47.1 | 47.5 |
| g3_q0.15 | 39.2 / 37.8 / -7.9 | 92.6 / 92.9 / 99.8 | -1.0 / -1.1 / -0.0 | 27.2 / 26.8 / 0.0 | 17.6 / 16.9 / -0.0 | 47.5 | 44.5 |
| g3_q0.22 | 49.7 / 48.3 / -9.9 | 88.9 / 89.6 / 100.3 | 0.2 / 0.1 / 1.2 | 34.0 / 33.6 / 0.0 | 24.1 / 23.5 / 0.0 | 48.4 | 39.9 |
| g3_q0.3 | 61.1 / 59.9 / -11.2 | 83.0 / 83.6 / 99.5 | 2.4 / 2.1 / -0.1 | 41.6 / 41.4 / 0.0 | 32.4 / 31.7 / -0.0 | 49.4 | 35.0 |
| g3_q0.45 | 79.3 / 78.4 / -14.0 | 69.9 / 70.7 / 99.4 | 10.5 / 10.0 / -0.2 | 56.4 / 56.3 / 0.0 | 48.9 / 48.3 / -0.0 | 51.1 | 27.6 |
| g3_q0.6 | 91.1 / 90.7 / -17.7 | 51.1 / 51.9 / 99.9 | 27.1 / 26.3 / -0.4 | 70.6 / 70.6 / 0.0 | 66.4 / 65.9 / 0.0 | 53.0 | 20.0 |
| g4_q0.03 | 16.5 / 13.1 / -2.7 | 99.9 / 99.9 / 100.0 | -0.1 / -0.1 / 0.0 | 10.3 / 9.8 / 0.0 | 0.8 / 0.7 / -0.0 | 52.9 | 28.2 |
| g4_q0.06 | 25.5 / 20.7 / -4.5 | 99.7 / 99.7 / 100.0 | -0.2 / -0.3 / 0.0 | 15.6 / 14.8 / 0.0 | 2.0 / 1.9 / 0.0 | 53.3 | 25.8 |
| g4_q0.1 | 35.0 / 28.9 / -5.9 | 99.0 / 99.1 / 99.8 | -0.4 / -0.5 / -0.1 | 21.1 / 20.2 / 0.0 | 4.6 / 4.3 / -0.0 | 53.7 | 23.7 |
| g4_q0.15 | 44.7 / 37.8 / -7.2 | 97.6 / 97.8 / 99.8 | -0.4 / -0.5 / -0.1 | 26.7 / 25.8 / 0.0 | 8.1 / 7.7 / 0.0 | 54.3 | 21.4 |
| g4_q0.22 | 57.2 / 50.6 / -9.5 | 95.0 / 95.1 / 99.7 | -0.1 / -0.2 / -0.1 | 34.2 / 33.3 / 0.0 | 14.5 / 13.9 / 0.0 | 54.8 | 18.3 |
| g4_q0.3 | 68.4 / 65.1 / -11.9 | 90.7 / 90.9 / 99.6 | 0.8 / 0.6 / -0.0 | 41.8 / 41.3 / 0.0 | 22.1 / 21.5 / 0.0 | 55.0 | 15.1 |
| g4_q0.45 | 83.0 / 82.7 / -15.5 | 77.2 / 77.6 / 99.4 | 5.7 / 5.4 / -0.1 | 56.7 / 56.6 / 0.0 | 38.8 / 38.5 / -0.0 | 55.0 | 13.4 |
| g4_q0.6 | 92.2 / 91.9 / -19.6 | 62.2 / 62.9 / 99.6 | 16.8 / 16.4 / -0.3 | 70.2 / 70.1 / 0.0 | 56.4 / 55.9 / 0.0 | 55.6 | 11.1 |
| g5_q0.03 | 4.0 / 2.2 / -0.4 | 99.7 / 99.8 / 100.1 | 0.6 / 0.5 / 0.1 | 3.9 / 3.3 / 0.0 | 0.7 / 0.6 / 0.0 | 52.2 | 50.8 |
| g5_q0.06 | 12.3 / 9.5 / -0.6 | 98.2 / 98.4 / 100.1 | 0.9 / 0.7 / -0.1 | 9.2 / 8.3 / 0.0 | 3.4 / 2.9 / -0.0 | 50.9 | 45.2 |
| g5_q0.1 | 21.6 / 16.9 / -1.6 | 96.9 / 97.3 / 100.0 | 1.0 / 0.8 / -0.1 | 14.5 / 13.2 / 0.0 | 5.8 / 5.2 / 0.0 | 50.5 | 45.5 |
| g5_q0.15 | 31.9 / 25.0 / -3.2 | 94.2 / 95.1 / 100.7 | 2.0 / 1.3 / 1.1 | 21.1 / 19.4 / 0.0 | 9.1 / 8.3 / 0.0 | 50.2 | 44.7 |
| g5_q0.22 | 46.6 / 38.0 / -5.2 | 90.8 / 91.5 / 100.5 | 3.0 / 2.4 / 1.2 | 30.6 / 28.8 / 0.0 | 15.8 / 14.7 / -0.0 | 50.2 | 40.8 |
| g5_q0.3 | 59.8 / 49.4 / -8.0 | 84.4 / 86.0 / 100.2 | 5.3 / 4.3 / 1.2 | 39.9 / 38.0 / 0.0 | 25.1 / 23.7 / -0.0 | 50.7 | 37.0 |
| g5_q0.45 | 79.6 / 66.5 / -12.8 | 70.7 / 71.6 / 100.0 | 12.7 / 11.9 / 1.1 | 55.0 / 52.9 / 0.0 | 42.8 / 41.3 / 0.0 | 51.4 | 32.7 |
| g5_q0.6 | 92.3 / 75.7 / -18.0 | 52.8 / 53.9 / 100.3 | 28.5 / 26.9 / 0.9 | 69.7 / 67.1 / 0.0 | 61.0 / 59.0 / 0.0 | 52.2 | 29.3 |
| g1mon_q0.03 | 84.0 / 82.8 / 78.1 | 87.1 / 87.2 / 87.4 | 5.1 / 5.1 / 5.2 | 6.1 / 5.2 / 0.0 | 1.5 / 1.3 / -0.0 | 47.8 | 64.2 |
| g1mon_q0.06 | 86.4 / 84.5 / 77.1 | 86.6 / 86.7 / 87.2 | 5.1 / 5.0 / 5.2 | 11.4 / 10.1 / 0.0 | 4.0 / 3.4 / -0.0 | 47.6 | 59.9 |
| g1mon_q0.1 | 88.1 / 85.0 / 75.2 | 86.0 / 86.1 / 87.2 | 5.0 / 4.9 / 5.1 | 17.5 / 15.9 / 0.0 | 7.5 / 6.5 / 0.0 | 47.6 | 55.9 |
| g1mon_q0.15 | 88.9 / 84.9 / 72.8 | 85.0 / 85.1 / 86.9 | 4.9 / 4.8 / 5.1 | 23.7 / 22.2 / 0.0 | 12.9 / 11.7 / 0.0 | 47.4 | 52.2 |
| g1mon_q0.22 | 89.6 / 89.2 / 69.6 | 83.2 / 83.5 / 86.7 | 5.0 / 4.8 / 5.1 | 32.0 / 31.1 / 0.0 | 21.0 / 19.8 / -0.0 | 48.1 | 44.1 |
| g1mon_q0.3 | 90.6 / 90.5 / 67.6 | 80.1 / 80.5 / 86.3 | 5.6 / 5.4 / 5.1 | 42.1 / 41.6 / 0.0 | 30.7 / 29.8 / 0.0 | 50.0 | 33.8 |
| g1mon_q0.45 | 92.9 / 92.7 / 65.5 | 70.7 / 71.2 / 85.9 | 9.8 / 9.4 / 5.0 | 56.9 / 56.6 / 0.0 | 46.1 / 45.5 / 0.0 | 51.5 | 26.6 |
| g1mon_q0.6 | 95.7 / 95.6 / 62.7 | 54.0 / 54.7 / 86.1 | 25.2 / 24.1 / 4.9 | 71.2 / 71.1 / 0.0 | 64.7 / 64.2 / 0.0 | 52.9 | 20.6 |
| g3mon_q0.03 | 87.7 / 87.5 / 76.3 | 86.2 / 86.4 / 87.3 | 5.0 / 4.9 / 5.2 | 11.2 / 9.9 / 0.0 | 5.2 / 4.4 / 0.0 | 46.9 | 62.5 |
| g3mon_q0.06 | 88.6 / 88.5 / 75.1 | 85.4 / 85.6 / 87.2 | 4.9 / 4.9 / 5.2 | 15.2 / 13.9 / 0.0 | 8.4 / 7.3 / -0.0 | 46.4 | 60.3 |
| g3mon_q0.1 | 89.0 / 88.9 / 73.4 | 84.7 / 84.8 / 87.1 | 4.9 / 4.9 / 5.2 | 19.4 / 18.1 / 0.0 | 12.0 / 10.8 / -0.0 | 46.4 | 57.3 |
| g3mon_q0.15 | 89.3 / 89.3 / 71.4 | 83.7 / 83.9 / 86.9 | 4.9 / 4.8 / 5.1 | 24.0 / 22.8 / 0.0 | 16.3 / 15.0 / 0.0 | 46.5 | 54.1 |
| g3mon_q0.22 | 89.7 / 89.6 / 69.5 | 82.1 / 82.3 / 86.6 | 5.1 / 5.0 / 5.1 | 30.8 / 29.8 / 0.0 | 22.7 / 21.5 / 0.0 | 47.4 | 47.7 |
| g3mon_q0.3 | 90.3 / 90.3 / 68.1 | 79.3 / 79.7 / 86.3 | 5.5 / 5.3 / 5.1 | 39.4 / 38.7 / 0.0 | 31.2 / 30.2 / 0.0 | 48.5 | 40.1 |
| g3mon_q0.45 | 92.9 / 92.8 / 66.1 | 68.7 / 69.5 / 86.0 | 12.0 / 11.5 / 5.0 | 56.0 / 55.8 / 0.0 | 48.6 / 47.9 / -0.0 | 50.9 | 28.4 |
| g3mon_q0.6 | 95.6 / 95.4 / 63.7 | 51.5 / 52.2 / 86.2 | 26.9 / 26.2 / 4.8 | 70.6 / 70.6 / 0.0 | 66.3 / 65.8 / 0.0 | 53.0 | 20.0 |
| g5mon_q0.03 | 79.8 / 79.4 / 78.2 | 87.3 / 87.3 / 87.4 | 5.2 / 5.2 / 5.2 | 2.3 / 1.8 / 0.0 | 0.4 / 0.3 / 0.0 | 48.7 | 71.8 |
| g5mon_q0.06 | 82.1 / 81.3 / 78.2 | 86.7 / 86.8 / 87.3 | 5.3 / 5.2 / 5.2 | 6.8 / 5.9 / 0.0 | 2.5 / 2.1 / -0.0 | 47.6 | 61.7 |
| g5mon_q0.1 | 84.4 / 82.5 / 77.5 | 85.9 / 86.0 / 87.2 | 5.5 / 5.3 / 5.2 | 11.9 / 10.5 / 0.0 | 4.8 / 4.2 / 0.0 | 48.0 | 59.1 |
| g5mon_q0.15 | 86.8 / 83.6 / 76.0 | 84.9 / 85.2 / 87.2 | 5.7 / 5.5 / 5.2 | 18.3 / 16.4 / 0.0 | 7.9 / 7.1 / 0.0 | 48.2 | 56.0 |
| g5mon_q0.22 | 89.3 / 84.4 / 74.1 | 82.9 / 83.2 / 86.8 | 6.3 / 6.1 / 5.1 | 27.9 / 25.6 / 0.0 | 14.4 / 13.0 / -0.0 | 48.8 | 49.8 |
| g5mon_q0.3 | 90.7 / 83.1 / 71.2 | 79.5 / 80.0 / 86.5 | 7.9 / 7.6 / 5.1 | 37.7 / 35.3 / 0.0 | 23.7 / 21.9 / -0.0 | 49.7 | 43.4 |
| g5mon_q0.45 | 93.0 / 81.5 / 66.8 | 69.1 / 69.7 / 86.1 | 14.4 / 13.8 / 5.0 | 54.7 / 52.5 / 0.0 | 42.3 / 40.7 / 0.0 | 51.2 | 33.9 |
| g5mon_q0.6 | 95.4 / 79.6 / 62.8 | 52.8 / 53.8 / 86.0 | 28.6 / 27.2 / 4.9 | 69.7 / 67.1 / 0.0 | 60.9 / 58.9 / 0.0 | 52.2 | 29.3 |
| chance_g1_q0.1 | 12.5 / -5.6 / -10.9 | 91.1 / 96.1 / 100.7 | 8.7 / 3.9 / 0.7 | 20.8 / 11.2 / 0.0 | 10.7 / 5.2 / 0.0 | 53.1 | 97.6 |
| chance_g1_q0.22 | 24.1 / -6.2 / -18.6 | 82.5 / 90.9 / 100.7 | 19.2 / 8.9 / 0.7 | 34.8 / 21.5 / 0.0 | 20.7 / 11.3 / 0.0 | 49.4 | 97.2 |
| chance_g1_q0.3 | 31.8 / -5.0 / -23.3 | 75.4 / 87.0 / 100.4 | 23.8 / 13.6 / 0.4 | 43.4 / 29.0 / 0.0 | 27.7 / 16.2 / 0.0 | 47.6 | 96.7 |
| oracle_g1_q0.1 | 79.0 / 79.0 / 79.0 | 77.2 / 77.2 / 77.2 | 1.6 / 1.6 / 1.6 | 13.4 / 13.4 / 13.4 | 14.1 / 14.1 / 14.1 | – | – |
