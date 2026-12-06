# Scoring quarter (Oct-Dec 2024), midterm-style gates, refusals bracketed

19,162 episodes, 9,020 traders; no-intervention replay: 0.535 liquidations per episode, $42.5M collateral lost (weighted). Primary cost measure: exposure removed. Intervals: 200 whole-trader draws.


## Test at equal exposure removed (primary): refused orders vanish

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Exposure removed (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 0.1 | 5.0 | +0.41 | [-43.91, +3.38] | leverage cap | +4.89 | [+4.30, +5.66] | 100.1 | -0.82 | [-7.41, -0.22] | leverage cap | -0.15 | [-0.36, -0.02] | no |
| Tree gate | 0.06 | 0.1 | 12.2 | +3.38 | [-43.27, +12.16] | leverage cap | +11.98 | [+10.65, +13.33] | 100.2 | -1.61 | [-9.49, +0.57] | leverage cap | -0.32 | [-1.82, +0.53] | no |
| Tree gate | 0.1 | 0.1 | 23.7 | +16.88 | [-32.99, +23.87] | leverage cap | +23.50 | [+21.85, +24.95] | 99.5 | -0.61 | [-9.47, +1.35] | leverage cap | +0.38 | [-1.19, +1.43] | no |
| Tree gate | 0.15 | 0.5 | 37.8 | +2.18 | [-20.57, +33.18] | leverage cap | +36.87 | [+34.81, +38.99] | 97.8 | -3.64 | [-9.31, +2.50] | leverage cap | +1.58 | [+0.00, +3.32] | no |
| Tree gate | 0.22 | 1.5 | 54.9 | -5.65 | [-17.21, +1.26] | leverage cap | +52.30 | [+49.88, +54.88] | 94.4 | -5.66 | [-11.48, -1.02] | leverage cap | +3.75 | [+0.10, +7.21] | no |
| Tree gate | 0.3 | 3.7 | 71.8 | -4.27 | [-7.53, +0.81] | leverage cap | +65.41 | [+62.30, +68.69] | 85.2 | -2.89 | [-6.02, -0.15] | leverage cap | +10.42 | [+6.87, +15.40] | no |
| Tree gate | 0.45 | 16.4 | 90.2 | -0.29 | [-2.06, +1.00] | leverage cap | +69.66 | [+65.17, +72.73] | 67.4 | -0.94 | [-3.25, +0.50] | leverage cap | +18.00 | [+13.74, +23.10] | no |
| Tree gate | 0.6 | 35.5 | 96.8 | +40.36 | [+31.45, +53.69] | account stop | – |  | 51.2 | +23.17 | [+14.38, +33.43] | account stop | – |  | out of range |
| Position-only gate | 0.03 | 0.1 | 6.4 | -3.11 | [-49.49, +4.03] | leverage cap | +6.14 | [+5.12, +7.22] | 99.9 | -1.50 | [-9.61, -0.09] | leverage cap | -0.11 | [-0.48, +0.28] | no |
| Position-only gate | 0.06 | 0.4 | 13.0 | -12.17 | [-45.28, +2.01] | leverage cap | +12.31 | [+10.90, +13.86] | 100.1 | -4.28 | [-11.73, -1.29] | leverage cap | -0.59 | [-2.38, +0.58] | no |
| Position-only gate | 0.1 | 0.6 | 22.8 | -14.81 | [-38.51, +8.56] | leverage cap | +21.85 | [+19.80, +24.16] | 99.8 | -5.99 | [-13.86, -0.90] | leverage cap | -0.47 | [-3.86, +1.51] | no |
| Position-only gate | 0.15 | 0.6 | 36.9 | +0.31 | [-22.42, +33.95] | leverage cap | +35.91 | [+33.35, +38.49] | 97.5 | -3.56 | [-10.15, +3.56] | leverage cap | +1.80 | [-1.04, +4.28] | no |
| Position-only gate | 0.22 | 1.6 | 57.8 | -3.21 | [-16.37, +9.97] | leverage cap | +55.09 | [+52.16, +58.30] | 90.8 | -2.26 | [-7.50, +2.56] | leverage cap | +7.27 | [+3.88, +11.35] | no |
| Position-only gate | 0.3 | 4.7 | 74.1 | -3.96 | [-6.63, -1.31] | leverage cap | +66.11 | [+62.93, +70.47] | 82.8 | -2.11 | [-4.87, +0.51] | leverage cap | +11.69 | [+7.07, +16.72] | no |
| Position-only gate | 0.45 | 18.0 | 90.9 | -0.85 | [-4.62, +1.52] | leverage cap | +68.63 | [+60.61, +72.80] | 63.9 | +0.93 | [-4.62, +4.16] | leverage cap | +20.23 | [+13.58, +26.27] | no |
| Position-only gate | 0.6 | 37.7 | 96.9 | +38.17 | [+25.69, +55.09] | account stop | – |  | 44.3 | +28.06 | [+17.11, +39.69] | account stop | – |  | out of range |
| Barrier gate | 0.03 | -0.1 | 3.7 | -31.95 | [-39.75, +1.65] | leverage cap | – |  | 100.0 | -4.57 | [-6.13, +0.21] | leverage cap | – |  | out of range |
| Barrier gate | 0.06 | -0.1 | 8.6 | -10.78 | [-31.60, +5.63] | leverage cap | – |  | 99.8 | -1.45 | [-5.16, +0.48] | leverage cap | – |  | out of range |
| Barrier gate | 0.1 | -0.3 | 18.4 | -8.29 | [-26.89, +15.78] | leverage cap | – |  | 98.9 | -0.47 | [-4.90, +1.42] | leverage cap | – |  | out of range |
| Barrier gate | 0.15 | -0.3 | 32.3 | +3.16 | [-14.30, +29.23] | leverage cap | – |  | 96.2 | +1.74 | [-2.45, +4.37] | leverage cap | – |  | out of range |
| Barrier gate | 0.22 | 0.5 | 51.2 | +20.38 | [-6.65, +47.14] | leverage cap | +50.36 | [+47.93, +52.20] | 90.9 | +4.05 | [-2.06, +11.76] | leverage cap | +8.56 | [+5.92, +12.22] | no |
| Barrier gate | 0.3 | 4.0 | 69.9 | -6.93 | [-8.97, -3.64] | leverage cap | +62.98 | [+59.73, +66.36] | 82.7 | -0.99 | [-3.19, +1.34] | leverage cap | +12.51 | [+8.37, +17.91] | no |
| Barrier gate | 0.45 | 18.2 | 89.3 | -2.54 | [-6.43, -0.18] | leverage cap | +66.88 | [+59.05, +71.13] | 63.6 | +1.05 | [-4.39, +4.67] | leverage cap | +20.39 | [+14.20, +26.75] | no |
| Barrier gate | 0.6 | 40.7 | 96.8 | +35.08 | [+24.10, +49.80] | account stop | – |  | 42.4 | +27.27 | [+15.78, +40.17] | account stop | – |  | out of range |
| Logistic gate | 0.03 | 0.0 | 7.6 | +5.19 | [-39.74, +7.86] | leverage cap | +7.57 | [+6.51, +8.57] | 100.0 | -0.38 | [-7.35, +0.18] | leverage cap | -0.03 | [-0.37, +0.18] | no |
| Logistic gate | 0.06 | -0.0 | 16.0 | +6.18 | [-31.62, +16.21] | leverage cap | – |  | 99.5 | -0.91 | [-6.56, +0.77] | leverage cap | – |  | out of range |
| Logistic gate | 0.1 | 0.2 | 26.9 | +15.42 | [-29.46, +26.70] | leverage cap | +26.58 | [+24.61, +28.80] | 99.1 | -1.01 | [-8.69, +1.79] | leverage cap | +0.67 | [-0.88, +1.98] | no |
| Logistic gate | 0.15 | 0.6 | 41.8 | +5.10 | [-17.95, +38.39] | leverage cap | +40.80 | [+38.29, +43.37] | 97.5 | -3.52 | [-10.54, +3.76] | leverage cap | +1.85 | [-1.61, +4.53] | no |
| Logistic gate | 0.22 | 2.1 | 60.5 | -4.69 | [-14.71, +1.52] | leverage cap | +56.88 | [+54.24, +59.85] | 91.1 | -4.19 | [-9.16, -0.80] | leverage cap | +6.40 | [+3.04, +10.63] | no |
| Logistic gate | 0.3 | 5.1 | 76.4 | -2.50 | [-4.99, -0.36] | leverage cap | +67.67 | [+64.77, +71.35] | 81.8 | -1.88 | [-4.52, +0.61] | leverage cap | +12.10 | [+8.06, +17.41] | no |
| Logistic gate | 0.45 | 18.6 | 91.3 | -0.81 | [-4.20, +1.60] | leverage cap | +68.50 | [+61.21, +72.23] | 63.5 | +0.79 | [-4.07, +3.64] | leverage cap | +20.21 | [+13.92, +26.06] | no |
| Logistic gate | 0.6 | 42.2 | 96.7 | +33.49 | [+24.58, +46.03] | account stop | – |  | 45.4 | +22.96 | [+14.32, +35.10] | account stop | – |  | out of range |
| Half-loss gate | 0.03 | 0.2 | 4.1 | -7.58 | [-52.18, -0.06] | leverage cap | +3.78 | [+3.00, +4.56] | 99.6 | -1.53 | [-8.82, -0.23] | leverage cap | +0.17 | [-0.10, +0.48] | no |
| Half-loss gate | 0.06 | 0.5 | 10.5 | -24.64 | [-50.96, -11.19] | leverage cap | +9.55 | [+8.04, +11.06] | 99.1 | -4.84 | [-10.65, -2.49] | leverage cap | +0.31 | [-0.17, +0.77] | no |
| Half-loss gate | 0.1 | 1.4 | 21.2 | -38.62 | [-51.63, -30.83] | leverage cap | +18.81 | [+16.64, +21.06] | 97.6 | -8.54 | [-13.31, -5.62] | leverage cap | +0.69 | [-0.36, +2.04] | no |
| Half-loss gate | 0.15 | 3.4 | 34.3 | -40.80 | [-46.69, -31.73] | leverage cap | +28.51 | [+25.70, +31.35] | 94.9 | -12.00 | [-16.73, -8.51] | leverage cap | +1.06 | [-0.51, +3.60] | no |
| Half-loss gate | 0.22 | 6.1 | 51.8 | -29.08 | [-34.22, -24.75] | leverage cap | +41.74 | [+38.59, +44.68] | 91.4 | -13.07 | [-18.35, -9.92] | leverage cap | +1.62 | [-0.51, +5.35] | no |
| Half-loss gate | 0.3 | 9.7 | 68.9 | -16.51 | [-20.37, -13.17] | leverage cap | +55.16 | [+50.77, +58.43] | 82.4 | -9.11 | [-13.24, -5.44] | leverage cap | +7.95 | [+4.13, +12.34] | no |
| Half-loss gate | 0.45 | 24.2 | 90.2 | -5.35 | [-6.72, -2.16] | leverage cap | +60.66 | [+54.56, +67.62] | 61.4 | -2.36 | [-8.71, +2.58] | leverage cap | +16.50 | [+9.45, +24.14] | no |
| Half-loss gate | 0.6 | 53.0 | 97.7 | +23.59 | [+14.57, +32.57] | account stop | – |  | 36.0 | +22.56 | [+11.54, +33.65] | account stop | – |  | out of range |
| g1 and trim | 0.03 | 6.4 | 84.7 | +0.25 | [-7.19, +2.39] | leverage cap and trim | – |  | 89.0 | -0.12 | [-3.45, +0.01] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 6.3 | 87.8 | -0.62 | [-4.12, +1.81] | leverage cap and trim | – |  | 88.8 | -0.19 | [-3.20, +0.02] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 6.3 | 90.4 | +0.30 | [-1.75, +4.68] | leverage cap and trim | – |  | 88.4 | -0.07 | [-2.99, +0.44] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 6.2 | 91.8 | +0.16 | [-0.32, +2.38] | leverage cap and trim | – |  | 87.7 | -0.40 | [-2.44, +0.86] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | 6.3 | 92.3 | +4.06 | [-0.05, +10.66] | leverage cap and trim | – |  | 86.1 | +2.56 | [-1.33, +3.48] | leverage cap and trim | – |  | no |
| g1 and trim | 0.3 | 7.5 | 93.6 | +0.38 | [-0.00, +0.61] | leverage cap and trim | – |  | 82.4 | -0.96 | [-2.29, +0.10] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 17.3 | 96.7 | +0.07 | [-0.43, +0.55] | leverage cap and trim | – |  | 67.9 | -1.74 | [-3.73, -0.08] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | 34.8 | 98.4 | +11.83 | [+9.30, +13.78] | account stop and trim | – |  | 52.3 | +20.90 | [+12.20, +31.34] | account stop and trim | – |  | yes |
| g3 and trim | 0.03 | 6.3 | 86.1 | -1.93 | [-5.80, +2.18] | leverage cap and trim | – |  | 88.9 | -0.15 | [-3.48, +0.12] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | 6.3 | 89.1 | -2.48 | [-3.08, +0.18] | leverage cap and trim | – |  | 88.5 | -1.69 | [-3.35, +0.04] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 6.2 | 91.2 | -0.71 | [-1.08, +0.89] | leverage cap and trim | – |  | 87.9 | -1.09 | [-3.00, +0.46] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 6.1 | 92.0 | – |  | – | – |  | 87.0 | – |  | – | – |  | out of range |
| g3 and trim | 0.22 | 6.3 | 92.4 | +0.58 | [+0.35, +10.01] | leverage cap and trim | – |  | 85.2 | +0.93 | [+0.56, +4.31] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.3 | 7.7 | 93.7 | +0.38 | [+0.01, +0.68] | leverage cap and trim | – |  | 80.0 | +0.91 | [-0.80, +2.50] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 19.0 | 97.0 | -0.07 | [-1.37, +0.75] | leverage cap and trim | – |  | 63.6 | +0.86 | [-4.19, +3.62] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 40.3 | 98.2 | +10.25 | [+7.22, +13.23] | account stop and trim | – |  | 42.8 | +25.86 | [+15.00, +37.70] | account stop and trim | – |  | yes |
| g5 and trim | 0.03 | 6.4 | 82.8 | -7.71 | [-10.03, +1.40] | leverage cap and trim | – |  | 88.9 | -3.43 | [-4.58, -0.03] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 6.6 | 85.0 | -7.53 | [-8.51, +2.13] | leverage cap and trim | – |  | 88.4 | -4.26 | [-6.22, -0.66] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 7.0 | 88.4 | -4.74 | [-5.45, -2.61] | leverage cap and trim | – |  | 87.7 | -4.82 | [-6.74, -3.09] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 8.1 | 90.8 | -2.70 | [-3.49, -2.06] | leverage cap and trim | – |  | 86.3 | -6.20 | [-8.63, -4.49] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 10.1 | 93.1 | -1.49 | [-2.22, -0.87] | leverage cap and trim | – |  | 82.9 | -7.85 | [-10.57, -5.51] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 13.5 | 94.7 | -0.92 | [-1.64, -0.23] | leverage cap and trim | – |  | 77.3 | -7.20 | [-10.13, -4.61] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 24.9 | 97.1 | -1.16 | [-1.52, -0.13] | leverage cap and trim | – |  | 61.7 | -3.20 | [-9.98, +2.07] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 52.8 | 98.5 | +7.22 | [+4.78, +9.57] | account stop and trim | – |  | 36.2 | +22.06 | [+12.17, +32.58] | account stop and trim | – |  | yes |

## Test at equal orders refused: refused orders vanish

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Orders refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 4.2 | 5.0 | -5.19 | [-6.75, -3.90] | account stop | +2.58 | [+2.11, +3.04] | 100.1 | -4.70 | [-5.90, -3.26] | account stop | -1.75 | [-2.39, -1.35] | no |
| Tree gate | 0.06 | 9.6 | 12.2 | -10.89 | [-13.16, -8.55] | account stop | +6.71 | [+5.79, +7.68] | 100.2 | -10.64 | [-13.44, -7.19] | account stop | -3.96 | [-5.24, -2.98] | no |
| Tree gate | 0.1 | 16.5 | 23.7 | -16.09 | [-19.57, -12.99] | account stop | +14.21 | [+12.93, +15.44] | 99.5 | -17.55 | [-22.04, -11.75] | account stop | -6.05 | [-7.68, -4.62] | no |
| Tree gate | 0.15 | 25.0 | 37.8 | -20.96 | [-24.24, -17.98] | account stop | +21.74 | [+19.92, +23.41] | 97.8 | -25.44 | [-31.90, -17.89] | account stop | -9.13 | [-10.87, -7.16] | no |
| Tree gate | 0.22 | 36.5 | 54.9 | -20.49 | [-23.65, -17.79] | account stop | +29.86 | [+27.39, +31.77] | 94.4 | -36.98 | [-44.31, -28.71] | account stop | -12.34 | [-15.72, -9.03] | no |
| Tree gate | 0.3 | 49.6 | 71.8 | -2.22 | [-3.71, -0.69] | leverage cap | +35.64 | [+33.96, +37.67] | 85.2 | -1.48 | [-3.44, -0.01] | leverage cap | -13.44 | [-18.07, -8.73] | no |
| Tree gate | 0.45 | 67.8 | 90.2 | -0.20 | [-0.80, +0.46] | leverage cap | – |  | 67.4 | -0.82 | [-2.56, +0.94] | leverage cap | – |  | out of range |
| Tree gate | 0.6 | 80.5 | 96.8 | – |  | – | – |  | 51.2 | – |  | – | – |  | out of range |
| Position-only gate | 0.03 | 8.2 | 6.4 | -13.46 | [-16.07, -11.40] | account stop | +1.66 | [+0.74, +2.56] | 99.9 | -8.95 | [-11.06, -6.18] | account stop | -3.21 | [-4.10, -2.49] | no |
| Position-only gate | 0.06 | 13.6 | 13.0 | -19.89 | [-23.13, -17.08] | account stop | +5.14 | [+3.96, +6.36] | 100.1 | -15.05 | [-19.43, -10.18] | account stop | -5.56 | [-7.05, -4.14] | no |
| Position-only gate | 0.1 | 21.1 | 22.8 | -28.18 | [-32.66, -24.65] | account stop | +9.75 | [+7.54, +11.64] | 99.8 | -22.95 | [-29.57, -15.59] | account stop | -8.98 | [-11.52, -6.89] | no |
| Position-only gate | 0.15 | 29.5 | 36.9 | -28.43 | [-31.75, -25.57] | account stop | +17.28 | [+14.75, +19.34] | 97.5 | -31.04 | [-37.85, -23.38] | account stop | -11.46 | [-13.63, -9.14] | no |
| Position-only gate | 0.22 | 42.4 | 57.8 | -25.98 | [-28.86, -22.88] | account stop | +27.79 | [+25.19, +30.38] | 90.8 | -40.90 | [-47.59, -33.34] | account stop | -13.40 | [-16.58, -9.97] | no |
| Position-only gate | 0.3 | 54.5 | 74.1 | -5.21 | [-6.34, -4.12] | leverage cap | – |  | 82.8 | -3.15 | [-5.22, -1.31] | leverage cap | – |  | out of range |
| Position-only gate | 0.45 | 71.7 | 90.9 | -2.37 | [-3.09, -1.69] | leverage cap | – |  | 63.9 | -1.06 | [-3.27, +0.72] | leverage cap | – |  | out of range |
| Position-only gate | 0.6 | 86.6 | 96.9 | – |  | – | – |  | 44.3 | – |  | – | – |  | out of range |
| Barrier gate | 0.03 | 4.5 | 3.7 | -7.07 | [-8.46, -5.87] | account stop | +1.17 | [+0.83, +1.60] | 100.0 | -4.87 | [-6.18, -3.47] | account stop | -1.75 | [-2.24, -1.38] | no |
| Barrier gate | 0.06 | 9.0 | 8.6 | -13.01 | [-15.28, -10.83] | account stop | +3.46 | [+2.80, +4.20] | 99.8 | -9.57 | [-11.94, -6.74] | account stop | -3.32 | [-4.08, -2.64] | no |
| Barrier gate | 0.1 | 15.6 | 18.4 | -19.25 | [-22.80, -16.39] | account stop | +9.45 | [+8.43, +10.56] | 98.9 | -15.96 | [-20.03, -10.84] | account stop | -5.07 | [-6.28, -3.96] | no |
| Barrier gate | 0.15 | 23.9 | 32.3 | -24.98 | [-28.46, -21.15] | account stop | +17.03 | [+15.26, +18.68] | 96.2 | -22.53 | [-29.03, -14.90] | account stop | -6.98 | [-8.71, -5.44] | no |
| Barrier gate | 0.22 | 35.2 | 51.2 | -22.31 | [-25.64, -19.64] | account stop | +27.16 | [+25.24, +29.24] | 90.9 | -31.71 | [-37.94, -23.87] | account stop | -8.02 | [-11.00, -5.20] | no |
| Barrier gate | 0.3 | 48.5 | 69.9 | -1.95 | [-4.03, +0.14] | leverage cap | +34.68 | [+32.81, +36.66] | 82.7 | +1.88 | [-0.45, +4.06] | leverage cap | -10.10 | [-14.71, -4.87] | no |
| Barrier gate | 0.45 | 68.9 | 89.3 | -1.90 | [-2.66, -1.18] | leverage cap | – |  | 63.6 | +1.90 | [-0.17, +3.56] | leverage cap | – |  | out of range |
| Barrier gate | 0.6 | 82.4 | 96.8 | – |  | – | – |  | 42.4 | – |  | – | – |  | out of range |
| Logistic gate | 0.03 | 6.8 | 7.6 | -8.76 | [-10.69, -6.89] | account stop | +3.74 | [+2.99, +4.52] | 100.0 | -7.42 | [-9.23, -5.22] | account stop | -2.68 | [-3.43, -1.98] | no |
| Logistic gate | 0.06 | 12.3 | 16.0 | -13.83 | [-16.65, -11.46] | account stop | +8.87 | [+7.73, +10.20] | 99.5 | -13.05 | [-16.10, -8.97] | account stop | -4.44 | [-5.57, -3.28] | no |
| Logistic gate | 0.1 | 19.2 | 26.9 | -19.45 | [-23.65, -15.82] | account stop | +15.31 | [+13.60, +17.09] | 99.1 | -20.15 | [-25.44, -13.66] | account stop | -7.21 | [-8.80, -5.50] | no |
| Logistic gate | 0.15 | 27.9 | 41.8 | -21.23 | [-25.00, -18.16] | account stop | +23.41 | [+21.16, +25.63] | 97.5 | -28.94 | [-35.52, -21.43] | account stop | -10.50 | [-13.00, -7.83] | no |
| Logistic gate | 0.22 | 40.2 | 60.5 | -20.17 | [-23.65, -17.12] | account stop | +32.32 | [+29.74, +34.37] | 91.1 | -38.35 | [-45.74, -28.83] | account stop | -11.93 | [-15.11, -8.18] | no |
| Logistic gate | 0.3 | 52.4 | 76.4 | -0.82 | [-1.89, +0.35] | leverage cap | – |  | 81.8 | -0.48 | [-2.57, +1.71] | leverage cap | – |  | out of range |
| Logistic gate | 0.45 | 71.0 | 91.3 | -1.39 | [-2.03, -0.71] | leverage cap | – |  | 63.5 | +0.02 | [-2.07, +1.97] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | 84.0 | 96.7 | – |  | – | – |  | 45.4 | – |  | – | – |  | out of range |
| Half-loss gate | 0.03 | 2.9 | 4.1 | -2.97 | [-3.97, -2.00] | account stop | +2.40 | [+1.90, +3.00] | 99.6 | -2.82 | [-3.72, -1.77] | account stop | -0.78 | [-1.22, -0.37] | no |
| Half-loss gate | 0.06 | 7.8 | 10.5 | -8.40 | [-10.52, -6.69] | account stop | +5.97 | [+4.99, +7.04] | 99.1 | -7.62 | [-9.78, -4.98] | account stop | -2.17 | [-2.95, -1.39] | no |
| Half-loss gate | 0.1 | 15.1 | 21.2 | -15.16 | [-18.75, -11.66] | account stop | +12.58 | [+11.05, +14.13] | 97.6 | -14.15 | [-18.54, -9.25] | account stop | -3.63 | [-5.05, -2.22] | no |
| Half-loss gate | 0.15 | 23.7 | 34.3 | -22.63 | [-25.97, -18.23] | account stop | +19.22 | [+17.16, +21.24] | 94.9 | -20.95 | [-26.74, -13.63] | account stop | -5.57 | [-7.68, -3.09] | no |
| Half-loss gate | 0.22 | 35.2 | 51.8 | -21.71 | [-24.84, -18.58] | account stop | +27.79 | [+25.55, +29.57] | 91.4 | -32.26 | [-39.02, -24.05] | account stop | -8.54 | [-11.58, -4.70] | no |
| Half-loss gate | 0.3 | 48.3 | 68.9 | -2.44 | [-5.78, +0.77] | leverage cap | +33.89 | [+31.75, +35.85] | 82.4 | +2.38 | [-1.01, +5.74] | leverage cap | -9.61 | [-14.41, -3.49] | no |
| Half-loss gate | 0.45 | 70.8 | 90.2 | -2.40 | [-3.43, -1.30] | leverage cap | – |  | 61.4 | +2.29 | [-2.48, +6.88] | leverage cap | – |  | out of range |
| Half-loss gate | 0.6 | 87.5 | 97.7 | – |  | – | – |  | 36.0 | – |  | – | – |  | out of range |
| g1 and trim | 0.03 | 3.9 | 84.7 | +1.04 | [+0.72, +1.40] | leverage cap and trim | – |  | 89.0 | -4.70 | [-6.72, -2.61] | account stop and trim | – |  | yes |
| g1 and trim | 0.06 | 8.5 | 87.8 | +1.12 | [+0.70, +1.59] | leverage cap and trim | – |  | 88.8 | -10.04 | [-14.03, -5.45] | account stop and trim | – |  | yes |
| g1 and trim | 0.1 | 14.3 | 90.4 | +0.14 | [-0.22, +0.53] | leverage cap and trim | – |  | 88.4 | -16.20 | [-22.32, -9.52] | account stop and trim | – |  | no |
| g1 and trim | 0.15 | 21.7 | 91.8 | +0.31 | [+0.12, +0.52] | leverage cap and trim | – |  | 87.7 | -22.84 | [-29.07, -16.55] | account stop and trim | – |  | yes |
| g1 and trim | 0.22 | 33.2 | 92.3 | -0.40 | [-1.62, +0.64] | account stop and trim | – |  | 86.1 | -32.46 | [-39.67, -23.43] | account stop and trim | – |  | no |
| g1 and trim | 0.3 | 47.8 | 93.6 | +0.60 | [+0.35, +0.81] | leverage cap and trim | – |  | 82.4 | +0.64 | [-0.05, +1.18] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.45 | 67.7 | 96.7 | +0.27 | [-0.03, +0.60] | leverage cap and trim | – |  | 67.9 | -0.95 | [-2.99, +1.05] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | 80.5 | 98.4 | – |  | – | – |  | 52.3 | – |  | – | – |  | out of range |
| g3 and trim | 0.03 | 4.0 | 86.1 | +2.39 | [+1.99, +2.74] | leverage cap and trim | – |  | 88.9 | -4.63 | [-6.88, -2.35] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 8.0 | 89.1 | +2.74 | [+2.28, +3.16] | leverage cap and trim | – |  | 88.5 | -9.14 | [-13.33, -4.73] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 13.7 | 91.2 | +1.18 | [+0.90, +1.46] | leverage cap and trim | – |  | 87.9 | -15.16 | [-21.59, -8.51] | account stop and trim | – |  | yes |
| g3 and trim | 0.15 | 20.8 | 92.0 | +0.51 | [+0.35, +0.74] | leverage cap and trim | – |  | 87.0 | -21.21 | [-27.49, -14.61] | account stop and trim | – |  | yes |
| g3 and trim | 0.22 | 31.7 | 92.4 | +0.12 | [-1.04, +1.12] | account stop and trim | – |  | 85.2 | -30.12 | [-36.93, -20.72] | account stop and trim | – |  | no |
| g3 and trim | 0.3 | 46.5 | 93.7 | +0.89 | [+0.61, +1.13] | leverage cap and trim | – |  | 80.0 | +3.50 | [+2.38, +4.64] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 68.8 | 97.0 | +0.30 | [-0.02, +0.58] | leverage cap and trim | – |  | 63.6 | +2.30 | [+0.67, +3.98] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 82.4 | 98.2 | – |  | – | – |  | 42.8 | – |  | – | – |  | out of range |
| g5 and trim | 0.03 | 2.5 | 82.8 | +0.10 | [-0.16, +0.36] | leverage cap and trim | – |  | 88.9 | -2.80 | [-4.16, -1.45] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 6.7 | 85.0 | -0.47 | [-0.87, -0.04] | leverage cap and trim | – |  | 88.4 | -7.46 | [-10.69, -3.68] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 13.3 | 88.4 | -1.39 | [-1.87, -0.86] | leverage cap and trim | – |  | 87.7 | -14.51 | [-20.25, -7.45] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 21.5 | 90.8 | -0.69 | [-1.14, -0.24] | leverage cap and trim | – |  | 86.3 | -21.21 | [-26.91, -14.62] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 33.1 | 93.1 | +0.37 | [-0.49, +1.29] | account stop and trim | – |  | 82.9 | -29.21 | [-35.98, -19.77] | account stop and trim | – |  | no |
| g5 and trim | 0.3 | 46.6 | 94.7 | +1.81 | [+1.38, +2.32] | leverage cap and trim | – |  | 77.3 | +6.17 | [+3.89, +8.83] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.45 | 70.4 | 97.1 | -0.01 | [-0.48, +0.59] | leverage cap and trim | – |  | 61.7 | +2.47 | [-1.37, +7.31] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 87.5 | 98.5 | – |  | – | – |  | 36.2 | – |  | – | – |  | out of range |

## Test at equal notional refused: refused orders vanish

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Notional refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 0.4 | 5.0 | +3.31 | [+2.57, +3.99] | leverage cap | +4.52 | [+3.85, +5.34] | 100.1 | -0.52 | [-0.84, -0.32] | account stop | -0.41 | [-0.68, -0.24] | yes |
| Tree gate | 0.06 | 1.7 | 12.2 | +5.10 | [+3.37, +6.87] | leverage cap | +10.14 | [+8.81, +11.80] | 100.2 | -2.03 | [-3.31, -1.15] | account stop | -1.59 | [-2.71, -0.79] | yes |
| Tree gate | 0.1 | 4.0 | 23.7 | +9.30 | [+7.39, +11.29] | leverage cap | +18.96 | [+16.72, +21.23] | 99.5 | -3.76 | [-5.12, -2.37] | account stop | -2.76 | [-4.07, -1.67] | yes |
| Tree gate | 0.15 | 8.2 | 37.8 | +11.90 | [+9.03, +15.22] | leverage cap | +28.08 | [+24.39, +31.44] | 97.8 | -6.59 | [-8.72, -4.05] | account stop | -4.51 | [-6.53, -2.74] | yes |
| Tree gate | 0.22 | 16.9 | 54.9 | +9.14 | [+5.82, +12.34] | leverage cap | +35.40 | [+29.55, +40.89] | 94.4 | -12.59 | [-17.02, -7.92] | account stop | -8.30 | [-12.04, -5.07] | yes |
| Tree gate | 0.3 | 29.4 | 71.8 | +2.03 | [+0.06, +4.07] | leverage cap | +38.81 | [+35.64, +45.56] | 85.2 | -16.16 | [-22.34, -9.60] | account stop | -10.48 | [-13.45, -5.51] | yes |
| Tree gate | 0.45 | 48.6 | 90.2 | +0.93 | [-0.63, +2.32] | leverage cap | – |  | 67.4 | -16.96 | [-22.45, -6.67] | account stop | – |  | out of range |
| Tree gate | 0.6 | 63.6 | 96.8 | +0.11 | [-0.30, +0.52] | leverage cap | – |  | 51.2 | +0.70 | [-1.59, +2.58] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | 1.0 | 6.4 | +2.40 | [+0.73, +4.03] | leverage cap | +5.22 | [+4.21, +6.23] | 99.9 | -0.99 | [-1.54, -0.50] | account stop | -0.74 | [-1.21, -0.32] | yes |
| Position-only gate | 0.06 | 2.2 | 13.0 | +3.96 | [+1.59, +6.65] | leverage cap | +10.34 | [+8.81, +11.79] | 100.1 | -2.52 | [-4.36, -1.30] | account stop | -1.96 | [-3.60, -0.90] | yes |
| Position-only gate | 0.1 | 4.9 | 22.8 | +5.71 | [+3.47, +8.02] | leverage cap | +16.98 | [+14.81, +19.31] | 99.8 | -5.08 | [-7.89, -2.98] | account stop | -3.84 | [-6.14, -2.14] | yes |
| Position-only gate | 0.15 | 10.0 | 36.9 | +6.41 | [+3.82, +9.06] | leverage cap | +25.10 | [+21.67, +28.46] | 97.5 | -8.30 | [-11.29, -5.55] | account stop | -5.76 | [-7.82, -3.65] | yes |
| Position-only gate | 0.22 | 20.6 | 57.8 | +4.02 | [+1.15, +6.91] | leverage cap | +34.15 | [+28.71, +39.86] | 90.8 | -12.96 | [-17.76, -7.60] | account stop | -7.73 | [-10.98, -5.08] | yes |
| Position-only gate | 0.3 | 32.1 | 74.1 | -0.62 | [-2.66, +1.96] | leverage cap | +38.30 | [+37.60, +46.22] | 82.8 | -16.40 | [-22.87, -9.97] | account stop | -10.75 | [-13.34, -5.98] | no |
| Position-only gate | 0.45 | 53.1 | 90.9 | -1.74 | [-2.84, -0.58] | leverage cap | – |  | 63.9 | -0.23 | [-2.48, +1.74] | leverage cap | – |  | out of range |
| Position-only gate | 0.6 | 68.9 | 96.9 | – |  | – | – |  | 44.3 | – |  | – | – |  | out of range |
| Barrier gate | 0.03 | 1.1 | 3.7 | -0.83 | [-2.21, +0.33] | leverage cap | +2.41 | [+1.71, +3.00] | 100.0 | -1.17 | [-1.79, -0.71] | account stop | -0.89 | [-1.44, -0.53] | no |
| Barrier gate | 0.06 | 2.7 | 8.6 | -2.15 | [-3.78, -0.26] | leverage cap | +5.38 | [+3.82, +6.57] | 99.8 | -2.68 | [-3.82, -1.81] | account stop | -1.99 | [-3.02, -1.30] | no |
| Barrier gate | 0.1 | 6.2 | 18.4 | -2.17 | [-4.09, -0.31] | leverage cap | +11.08 | [+8.78, +13.33] | 98.9 | -5.50 | [-7.54, -3.79] | account stop | -3.94 | [-5.49, -2.60] | no |
| Barrier gate | 0.15 | 11.7 | 32.3 | -2.32 | [-4.66, +0.42] | leverage cap | +18.65 | [+15.18, +22.07] | 96.2 | -8.75 | [-12.02, -5.68] | account stop | -5.80 | [-8.07, -3.74] | no |
| Barrier gate | 0.22 | 20.7 | 51.2 | -2.84 | [-5.68, -0.17] | leverage cap | +27.39 | [+22.07, +32.96] | 90.9 | -13.11 | [-18.44, -7.80] | account stop | -7.85 | [-11.34, -5.29] | no |
| Barrier gate | 0.3 | 32.2 | 69.9 | -4.97 | [-6.81, -2.17] | leverage cap | +33.96 | [+32.67, +41.21] | 82.7 | -16.42 | [-23.15, -9.88] | account stop | -10.77 | [-13.46, -5.87] | no |
| Barrier gate | 0.45 | 53.8 | 89.3 | -3.81 | [-4.97, -2.67] | leverage cap | – |  | 63.6 | -0.62 | [-2.87, +1.39] | leverage cap | – |  | out of range |
| Barrier gate | 0.6 | 71.5 | 96.8 | – |  | – | – |  | 42.4 | – |  | – | – |  | out of range |
| Logistic gate | 0.03 | 1.0 | 7.6 | +3.43 | [+2.06, +4.57] | leverage cap | +6.41 | [+5.39, +7.52] | 100.0 | -1.09 | [-1.49, -0.69] | account stop | -0.83 | [-1.23, -0.51] | yes |
| Logistic gate | 0.06 | 2.8 | 16.0 | +4.94 | [+2.72, +7.22] | leverage cap | +12.63 | [+10.88, +14.53] | 99.5 | -2.55 | [-3.53, -1.54] | account stop | -1.84 | [-2.72, -1.10] | yes |
| Logistic gate | 0.1 | 5.9 | 26.9 | +7.09 | [+3.41, +10.50] | leverage cap | +19.89 | [+17.29, +22.71] | 99.1 | -5.45 | [-7.17, -3.54] | account stop | -3.96 | [-5.61, -2.60] | yes |
| Logistic gate | 0.15 | 11.2 | 41.8 | +8.35 | [+5.05, +12.20] | leverage cap | +28.67 | [+24.56, +32.76] | 97.5 | -9.52 | [-12.91, -6.03] | account stop | -6.68 | [-9.30, -4.29] | yes |
| Logistic gate | 0.22 | 21.1 | 60.5 | +5.49 | [+3.05, +8.79] | leverage cap | +36.20 | [+30.09, +42.12] | 91.1 | -13.82 | [-18.97, -8.08] | account stop | -8.45 | [-12.42, -5.43] | yes |
| Logistic gate | 0.3 | 32.1 | 76.4 | +1.63 | [+0.10, +3.47] | leverage cap | +40.56 | [+39.41, +48.47] | 81.8 | -15.51 | [-21.69, -8.71] | account stop | -9.86 | [-12.90, -4.78] | yes |
| Logistic gate | 0.45 | 52.7 | 91.3 | -0.94 | [-2.16, +0.17] | leverage cap | – |  | 63.5 | +0.61 | [-1.27, +2.06] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | 68.4 | 96.7 | – |  | – | – |  | 45.4 | – |  | – | – |  | out of range |
| Half-loss gate | 0.03 | 0.7 | 4.1 | +1.39 | [+0.10, +2.86] | leverage cap | +3.30 | [+2.44, +4.14] | 99.6 | -0.33 | [-0.80, +0.09] | account stop | -0.16 | [-0.59, +0.17] | yes |
| Half-loss gate | 0.06 | 1.9 | 10.5 | +2.78 | [+0.26, +5.52] | leverage cap | +8.22 | [+6.32, +9.73] | 99.1 | -1.09 | [-2.07, -0.24] | account stop | -0.61 | [-1.69, +0.10] | yes |
| Half-loss gate | 0.1 | 4.9 | 21.2 | +4.25 | [+0.75, +7.88] | leverage cap | +15.45 | [+12.00, +18.18] | 97.6 | -2.87 | [-4.82, -1.07] | account stop | -1.64 | [-3.64, -0.36] | yes |
| Half-loss gate | 0.15 | 9.3 | 34.3 | +5.63 | [-0.03, +11.28] | leverage cap | +23.33 | [+18.52, +27.39] | 94.9 | -4.93 | [-7.68, -2.35] | account stop | -2.58 | [-5.33, -0.30] | no |
| Half-loss gate | 0.22 | 15.9 | 51.8 | +8.14 | [+2.59, +13.72] | leverage cap | +33.42 | [+26.76, +38.79] | 91.4 | -8.48 | [-12.38, -4.51] | account stop | -4.44 | [-8.19, -1.53] | yes |
| Half-loss gate | 0.3 | 25.3 | 68.9 | +7.08 | [+0.72, +12.56] | leverage cap | +40.18 | [+33.49, +47.11] | 82.4 | -9.45 | [-14.08, -2.92] | account stop | -3.73 | [-8.44, +0.38] | yes |
| Half-loss gate | 0.45 | 49.0 | 90.2 | +0.62 | [-2.79, +3.77] | leverage cap | – |  | 61.4 | -11.37 | [-17.97, -1.36] | account stop | – |  | out of range |
| Half-loss gate | 0.6 | 74.9 | 97.7 | – |  | – | – |  | 36.0 | – |  | – | – |  | out of range |
| g1 and trim | 0.03 | 0.4 | 84.7 | +2.49 | [+1.91, +3.07] | leverage cap and trim | – |  | 89.0 | -0.50 | [-0.91, -0.22] | account stop and trim | – |  | yes |
| g1 and trim | 0.06 | 1.5 | 87.8 | +2.28 | [+1.10, +3.46] | leverage cap and trim | – |  | 88.8 | -1.91 | [-3.17, -0.84] | account stop and trim | – |  | yes |
| g1 and trim | 0.1 | 3.5 | 90.4 | +1.37 | [+0.84, +2.00] | leverage cap and trim | – |  | 88.4 | -4.55 | [-7.53, -2.02] | account stop and trim | – |  | yes |
| g1 and trim | 0.15 | 7.3 | 91.8 | +0.67 | [+0.39, +1.02] | leverage cap and trim | – |  | 87.7 | -9.54 | [-14.81, -4.41] | account stop and trim | – |  | yes |
| g1 and trim | 0.22 | 15.4 | 92.3 | +0.33 | [+0.07, +0.53] | leverage cap and trim | – |  | 86.1 | -16.00 | [-21.98, -8.93] | account stop and trim | – |  | yes |
| g1 and trim | 0.3 | 28.4 | 93.6 | +0.89 | [+0.60, +1.14] | leverage cap and trim | – |  | 82.4 | -22.21 | [-29.10, -14.72] | account stop and trim | – |  | yes |
| g1 and trim | 0.45 | 48.5 | 96.7 | +0.69 | [+0.08, +1.25] | leverage cap and trim | – |  | 67.9 | +0.65 | [-0.28, +1.58] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 63.6 | 98.4 | -0.09 | [-0.27, +0.09] | leverage cap and trim | – |  | 52.3 | -0.29 | [-1.85, +0.71] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 1.1 | 86.1 | +1.77 | [+0.66, +2.72] | leverage cap and trim | – |  | 88.9 | -1.36 | [-2.30, -0.62] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 2.6 | 89.1 | +0.90 | [+0.33, +1.82] | leverage cap and trim | – |  | 88.5 | -3.22 | [-5.43, -1.45] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 5.8 | 91.2 | +0.54 | [+0.21, +0.84] | leverage cap and trim | – |  | 87.9 | -7.43 | [-12.25, -3.52] | account stop and trim | – |  | yes |
| g3 and trim | 0.15 | 10.8 | 92.0 | +0.25 | [+0.07, +0.47] | leverage cap and trim | – |  | 87.0 | -13.36 | [-18.43, -6.56] | account stop and trim | – |  | yes |
| g3 and trim | 0.22 | 19.5 | 92.4 | +0.27 | [+0.11, +0.43] | leverage cap and trim | – |  | 85.2 | -18.20 | [-24.54, -11.30] | account stop and trim | – |  | yes |
| g3 and trim | 0.3 | 31.5 | 93.7 | +0.61 | [+0.33, +0.87] | leverage cap and trim | – |  | 80.0 | -22.16 | [-29.43, -14.26] | account stop and trim | – |  | yes |
| g3 and trim | 0.45 | 53.7 | 97.0 | -0.39 | [-0.95, +0.06] | leverage cap and trim | – |  | 63.6 | -0.36 | [-2.02, +1.29] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 71.4 | 98.2 | – |  | – | – |  | 42.8 | – |  | – | – |  | out of range |
| g5 and trim | 0.03 | 0.6 | 82.8 | -0.09 | [-0.99, +0.85] | leverage cap and trim | – |  | 88.9 | -0.68 | [-1.44, -0.15] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 1.7 | 85.0 | -1.33 | [-3.01, +0.36] | leverage cap and trim | – |  | 88.4 | -1.92 | [-3.87, -0.59] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 4.4 | 88.4 | -1.51 | [-2.42, -0.47] | leverage cap and trim | – |  | 87.7 | -5.14 | [-9.50, -1.92] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 8.5 | 90.8 | -0.53 | [-1.05, +0.07] | leverage cap and trim | – |  | 86.3 | -9.84 | [-15.90, -3.59] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 15.0 | 93.1 | +1.10 | [+0.69, +1.47] | leverage cap and trim | – |  | 82.9 | -12.46 | [-18.26, -5.20] | account stop and trim | – |  | yes |
| g5 and trim | 0.3 | 24.6 | 94.7 | +2.37 | [+1.73, +3.00] | leverage cap and trim | – |  | 77.3 | -14.22 | [-20.77, -6.87] | account stop and trim | – |  | yes |
| g5 and trim | 0.45 | 48.7 | 97.1 | +1.06 | [-0.29, +2.26] | leverage cap and trim | – |  | 61.7 | +6.59 | [+3.81, +9.98] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.6 | 74.9 | 98.5 | – |  | – | – |  | 36.2 | – |  | – | – |  | out of range |

## Test at equal exposure removed (primary): refused orders return as GMX traders did

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Exposure removed (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 0.1 | 3.4 | -0.40 | [-44.49, +3.25] | leverage cap | +3.46 | [+2.85, +4.17] | 100.0 | -0.67 | [-7.52, -0.02] | leverage cap | -0.10 | [-0.26, +0.03] | no |
| Tree gate | 0.06 | 0.1 | 9.5 | +1.10 | [-45.07, +9.73] | leverage cap | +9.59 | [+8.54, +11.14] | 100.3 | -1.64 | [-10.05, +0.42] | leverage cap | -0.38 | [-1.81, +0.36] | no |
| Tree gate | 0.1 | 0.1 | 20.0 | +15.16 | [-36.65, +18.84] | leverage cap | +19.99 | [+18.49, +21.77] | 99.7 | -0.50 | [-9.38, +1.17] | leverage cap | +0.21 | [-1.31, +1.05] | no |
| Tree gate | 0.15 | 0.4 | 33.8 | +0.36 | [-23.35, +30.21] | leverage cap | +33.97 | [+32.00, +36.09] | 98.0 | -3.50 | [-9.35, +2.19] | leverage cap | +1.50 | [-0.01, +3.16] | no |
| Tree gate | 0.22 | 1.3 | 52.3 | -7.04 | [-19.16, +0.43] | leverage cap | +52.82 | [+50.70, +54.77] | 94.7 | -5.47 | [-11.10, -1.09] | leverage cap | +3.87 | [+0.27, +7.29] | no |
| Tree gate | 0.3 | 3.5 | 70.5 | -5.21 | [-8.72, +0.17] | leverage cap | +70.91 | [+68.89, +72.85] | 85.8 | -3.39 | [-6.44, -0.39] | leverage cap | +10.47 | [+6.94, +15.41] | no |
| Tree gate | 0.45 | 15.9 | 89.7 | -0.74 | [-2.48, +0.57] | leverage cap | +83.20 | [+81.21, +86.03] | 68.2 | -1.54 | [-3.44, -0.04] | leverage cap | +17.54 | [+12.69, +23.87] | no |
| Tree gate | 0.6 | 34.9 | 96.5 | +40.97 | [+31.77, +54.02] | account stop | – |  | 52.3 | +22.53 | [+13.07, +32.34] | account stop | – |  | out of range |
| Position-only gate | 0.03 | 0.1 | 5.9 | -2.84 | [-49.81, +5.62] | leverage cap | +5.91 | [+5.00, +6.86] | 100.0 | -1.45 | [-9.19, +0.12] | leverage cap | -0.15 | [-0.51, +0.21] | no |
| Position-only gate | 0.06 | 0.3 | 12.5 | -8.90 | [-44.89, +10.65] | leverage cap | +12.58 | [+11.20, +13.80] | 100.2 | -3.69 | [-12.14, +0.44] | leverage cap | -0.50 | [-2.19, +0.61] | no |
| Position-only gate | 0.1 | 0.4 | 22.1 | -10.52 | [-37.85, +19.32] | leverage cap | +22.31 | [+20.61, +24.23] | 99.9 | -5.23 | [-13.68, +1.19] | leverage cap | -0.35 | [-3.42, +1.59] | no |
| Position-only gate | 0.15 | 0.5 | 36.2 | +0.91 | [-22.54, +33.88] | leverage cap | +36.41 | [+34.31, +38.60] | 97.7 | -3.46 | [-10.05, +3.54] | leverage cap | +1.82 | [-1.00, +4.16] | no |
| Position-only gate | 0.22 | 1.4 | 57.5 | -2.92 | [-16.46, +14.94] | leverage cap | +58.05 | [+55.76, +60.23] | 91.2 | -2.34 | [-8.01, +2.17] | leverage cap | +7.28 | [+4.24, +11.29] | no |
| Position-only gate | 0.3 | 4.4 | 74.0 | -3.58 | [-6.36, -0.56] | leverage cap | +73.99 | [+71.80, +76.14] | 82.7 | -1.82 | [-4.54, +1.11] | leverage cap | +12.58 | [+7.62, +17.10] | no |
| Position-only gate | 0.45 | 17.7 | 90.7 | -1.19 | [-4.85, +1.31] | leverage cap | +83.08 | [+81.88, +86.26] | 64.2 | +0.66 | [-4.63, +3.73] | leverage cap | +20.36 | [+16.08, +28.34] | no |
| Position-only gate | 0.6 | 37.5 | 96.9 | +38.36 | [+26.00, +55.31] | account stop | – |  | 44.4 | +28.12 | [+17.23, +39.62] | account stop | – |  | out of range |
| Barrier gate | 0.03 | -0.1 | 3.0 | -42.48 | [-41.11, +1.10] | leverage cap | – |  | 100.0 | -6.37 | [-6.32, +0.13] | leverage cap | – |  | out of range |
| Barrier gate | 0.06 | -0.1 | 7.6 | -22.20 | [-31.12, +4.52] | leverage cap | – |  | 99.9 | -3.43 | [-5.27, +0.36] | leverage cap | – |  | out of range |
| Barrier gate | 0.1 | -0.4 | 16.9 | -13.88 | [-26.47, +13.86] | leverage cap | – |  | 99.0 | -1.32 | [-4.80, +1.23] | leverage cap | – |  | out of range |
| Barrier gate | 0.15 | -0.4 | 30.7 | – |  | – | – |  | 96.3 | – |  | – | – |  | out of range |
| Barrier gate | 0.22 | 0.4 | 49.7 | +19.13 | [-7.56, +47.55] | leverage cap | +49.87 | [+48.16, +51.63] | 91.8 | +3.15 | [-2.35, +10.75] | leverage cap | +7.73 | [+5.29, +10.89] | no |
| Barrier gate | 0.3 | 3.8 | 68.8 | -7.62 | [-9.68, -4.40] | leverage cap | +69.08 | [+67.11, +71.02] | 83.4 | -1.60 | [-3.98, +0.84] | leverage cap | +12.49 | [+8.57, +17.26] | no |
| Barrier gate | 0.45 | 17.7 | 88.8 | -3.02 | [-6.75, -0.59] | leverage cap | +81.23 | [+80.03, +84.55] | 64.2 | +0.67 | [-4.45, +4.03] | leverage cap | +20.35 | [+16.31, +27.82] | no |
| Barrier gate | 0.6 | 39.5 | 96.6 | +36.10 | [+25.00, +52.01] | account stop | – |  | 43.0 | +27.74 | [+16.17, +40.28] | account stop | – |  | out of range |
| Logistic gate | 0.03 | 0.0 | 6.1 | +4.95 | [-34.74, +6.13] | leverage cap | +6.08 | [+5.10, +7.22] | 100.0 | -0.20 | [-5.18, +0.14] | leverage cap | -0.03 | [-0.40, +0.13] | no |
| Logistic gate | 0.06 | -0.0 | 13.8 | -10.67 | [-31.52, +13.74] | leverage cap | – |  | 99.6 | -3.03 | [-5.98, +0.72] | leverage cap | – |  | out of range |
| Logistic gate | 0.1 | 0.1 | 23.9 | +13.91 | [-31.05, +23.78] | leverage cap | +23.98 | [+22.04, +26.73] | 99.2 | -0.84 | [-8.89, +1.62] | leverage cap | +0.66 | [-0.84, +1.67] | no |
| Logistic gate | 0.15 | 0.5 | 38.4 | +2.67 | [-20.60, +37.58] | leverage cap | +38.58 | [+36.15, +41.24] | 97.7 | -3.50 | [-10.96, +4.21] | leverage cap | +1.84 | [-1.50, +4.61] | no |
| Logistic gate | 0.22 | 2.0 | 58.6 | -6.14 | [-16.33, -0.16] | leverage cap | +59.44 | [+57.25, +61.60] | 91.2 | -4.13 | [-9.21, -0.68] | leverage cap | +6.64 | [+3.69, +10.76] | no |
| Logistic gate | 0.3 | 5.0 | 76.0 | -2.84 | [-5.61, -0.51] | leverage cap | +75.69 | [+73.71, +77.84] | 81.9 | -1.97 | [-4.50, +0.36] | leverage cap | +12.75 | [+8.42, +18.01] | no |
| Logistic gate | 0.45 | 18.4 | 91.2 | -1.18 | [-4.24, +1.18] | leverage cap | – |  | 63.6 | +0.54 | [-4.10, +3.31] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | 42.0 | 96.7 | +33.71 | [+24.76, +46.26] | account stop | – |  | 45.5 | +23.07 | [+14.49, +35.22] | account stop | – |  | out of range |
| Half-loss gate | 0.03 | 0.2 | 2.5 | -8.97 | [-53.28, +0.80] | leverage cap | +2.54 | [+1.95, +3.12] | 99.7 | -1.56 | [-8.79, +0.04] | leverage cap | +0.15 | [-0.10, +0.44] | no |
| Half-loss gate | 0.06 | 0.4 | 7.1 | -23.95 | [-52.39, -9.71] | leverage cap | +7.28 | [+6.22, +8.65] | 99.2 | -4.31 | [-10.50, -2.10] | leverage cap | +0.33 | [-0.14, +0.84] | no |
| Half-loss gate | 0.1 | 1.2 | 16.2 | -42.65 | [-54.82, -33.03] | leverage cap | +16.65 | [+15.03, +18.43] | 97.9 | -8.39 | [-13.01, -5.24] | leverage cap | +0.81 | [-0.21, +2.18] | no |
| Half-loss gate | 0.15 | 2.8 | 27.8 | -45.69 | [-51.71, -35.03] | leverage cap | +28.62 | [+26.56, +30.74] | 95.6 | -11.63 | [-15.89, -7.77] | leverage cap | +1.40 | [-0.19, +3.61] | no |
| Half-loss gate | 0.22 | 5.4 | 44.3 | -35.26 | [-41.07, -31.28] | leverage cap | +43.77 | [+40.97, +46.09] | 92.0 | -12.64 | [-16.80, -9.84] | leverage cap | +2.26 | [-0.07, +5.58] | no |
| Half-loss gate | 0.3 | 8.6 | 61.5 | -22.88 | [-26.72, -18.88] | leverage cap | +59.34 | [+56.63, +61.62] | 83.9 | -9.23 | [-12.99, -5.74] | leverage cap | +7.01 | [+3.52, +11.80] | no |
| Half-loss gate | 0.45 | 23.3 | 83.3 | -12.06 | [-13.67, -8.94] | leverage cap | – |  | 62.6 | -3.17 | [-8.63, +1.28] | leverage cap | – |  | out of range |
| Half-loss gate | 0.6 | 51.6 | 95.0 | +22.37 | [+12.12, +31.62] | account stop | – |  | 36.9 | +23.01 | [+11.43, +34.18] | account stop | – |  | out of range |
| g1 and trim | 0.03 | 6.4 | 84.1 | -0.10 | [-7.61, +1.65] | leverage cap and trim | – |  | 89.0 | -0.09 | [-3.96, +0.00] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 6.3 | 87.0 | -4.74 | [-5.06, +1.31] | leverage cap and trim | – |  | 88.9 | -3.08 | [-3.77, +0.05] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 6.3 | 89.3 | -1.17 | [-2.92, +4.14] | leverage cap and trim | – |  | 88.5 | -0.20 | [-3.19, +0.41] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 6.2 | 90.5 | -1.27 | [-1.87, +0.52] | leverage cap and trim | – |  | 87.9 | -0.71 | [-2.33, +0.56] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | 6.3 | 91.7 | +1.26 | [-0.45, +10.17] | leverage cap and trim | – |  | 86.3 | +1.55 | [-1.02, +3.07] | leverage cap and trim | – |  | no |
| g1 and trim | 0.3 | 7.4 | 93.4 | +0.20 | [-0.14, +0.45] | leverage cap and trim | – |  | 82.9 | -1.44 | [-2.68, -0.43] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 16.9 | 96.6 | +0.01 | [-0.49, +0.52] | leverage cap and trim | – |  | 68.6 | -2.24 | [-4.14, -0.20] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | 34.1 | 98.3 | +11.92 | [+9.37, +13.74] | account stop and trim | – |  | 53.1 | +20.74 | [+12.14, +30.70] | account stop and trim | – |  | yes |
| g3 and trim | 0.03 | 6.3 | 85.8 | -1.14 | [-5.82, +2.51] | leverage cap and trim | – |  | 88.9 | -0.06 | [-3.14, +0.13] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | 6.3 | 88.9 | -1.62 | [-3.27, +0.52] | leverage cap and trim | – |  | 88.6 | -0.32 | [-3.13, +0.12] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 6.2 | 91.0 | -0.99 | [-1.25, +0.59] | leverage cap and trim | – |  | 88.0 | -1.70 | [-2.61, +0.31] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 6.1 | 91.9 | – |  | – | – |  | 87.1 | – |  | – | – |  | out of range |
| g3 and trim | 0.22 | 6.2 | 92.3 | +0.87 | [+0.20, +9.10] | leverage cap and trim | – |  | 85.3 | +2.32 | [-0.03, +3.83] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.3 | 7.6 | 93.6 | +0.28 | [-0.09, +0.62] | leverage cap and trim | – |  | 80.6 | +0.43 | [-1.11, +1.85] | leverage cap and trim | – |  | no |
| g3 and trim | 0.45 | 18.3 | 96.9 | -0.09 | [-1.25, +0.79] | leverage cap and trim | – |  | 64.2 | +0.61 | [-4.10, +3.48] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 39.1 | 98.2 | +10.51 | [+7.40, +13.47] | account stop and trim | – |  | 43.4 | +26.25 | [+15.16, +38.44] | account stop and trim | – |  | yes |
| g5 and trim | 0.03 | 6.4 | 82.1 | -0.36 | [-10.77, +0.97] | leverage cap and trim | – |  | 88.9 | -0.48 | [-4.76, +0.10] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 6.5 | 83.8 | -0.91 | [-9.60, +2.09] | leverage cap and trim | – |  | 88.5 | -1.27 | [-6.19, +0.25] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 6.8 | 86.4 | -6.59 | [-7.40, -3.26] | leverage cap and trim | – |  | 87.9 | -4.92 | [-6.72, -3.26] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 7.7 | 88.0 | -5.34 | [-6.23, -4.56] | leverage cap and trim | – |  | 86.7 | -5.98 | [-8.03, -4.37] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 9.6 | 89.6 | -4.78 | [-5.61, -3.96] | leverage cap and trim | – |  | 83.6 | -7.53 | [-10.45, -5.59] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 12.7 | 90.1 | -5.35 | [-6.29, -4.40] | leverage cap and trim | – |  | 78.1 | -7.19 | [-10.09, -4.38] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 23.9 | 90.8 | -7.34 | [-8.21, -6.06] | leverage cap and trim | – |  | 63.0 | -3.96 | [-10.32, +1.00] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 51.5 | 95.9 | +4.96 | [+2.29, +7.48] | account stop and trim | – |  | 37.0 | +22.34 | [+11.62, +32.96] | account stop and trim | – |  | yes |

## Test at equal orders refused: refused orders return as GMX traders did

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Orders refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 3.7 | 3.4 | -5.50 | [-7.00, -4.32] | account stop | +3.88 | [+3.23, +4.61] | 100.0 | -4.10 | [-5.24, -2.79] | account stop | -1.22 | [-1.64, -0.89] | no |
| Tree gate | 0.06 | 8.8 | 9.5 | -11.62 | [-13.76, -9.47] | account stop | +10.43 | [+9.36, +11.52] | 100.3 | -9.87 | [-12.50, -6.69] | account stop | -3.14 | [-4.36, -2.25] | no |
| Tree gate | 0.1 | 15.4 | 20.0 | -17.19 | [-20.62, -14.35] | account stop | +19.21 | [+17.74, +20.72] | 99.7 | -16.59 | [-20.71, -11.07] | account stop | -5.98 | [-7.26, -4.72] | no |
| Tree gate | 0.15 | 23.9 | 33.8 | -23.46 | [-26.53, -19.95] | account stop | +30.68 | [+28.91, +32.48] | 98.0 | -24.35 | [-30.83, -17.01] | account stop | -8.62 | [-10.32, -6.72] | no |
| Tree gate | 0.22 | 35.8 | 52.3 | -22.04 | [-25.14, -19.07] | account stop | – |  | 94.7 | -36.33 | [-43.66, -27.97] | account stop | – |  | out of range |
| Tree gate | 0.3 | 49.1 | 70.5 | -1.76 | [-3.49, -0.14] | leverage cap | – |  | 85.8 | -1.14 | [-3.12, +0.41] | leverage cap | – |  | out of range |
| Tree gate | 0.45 | 67.4 | 89.7 | -0.13 | [-0.72, +0.58] | leverage cap | – |  | 68.2 | -0.76 | [-2.46, +1.09] | leverage cap | – |  | out of range |
| Tree gate | 0.6 | 80.3 | 96.5 | – |  | – | – |  | 52.3 | – |  | – | – |  | out of range |
| Position-only gate | 0.03 | 7.9 | 5.9 | -13.13 | [-15.82, -11.07] | account stop | +6.80 | [+5.82, +7.70] | 100.0 | -8.65 | [-10.69, -6.00] | account stop | -2.54 | [-3.40, -1.84] | no |
| Position-only gate | 0.06 | 13.2 | 12.5 | -19.49 | [-22.76, -16.65] | account stop | +12.24 | [+11.00, +13.63] | 100.2 | -14.70 | [-19.00, -9.97] | account stop | -5.36 | [-6.87, -4.08] | no |
| Position-only gate | 0.1 | 20.7 | 22.1 | -27.89 | [-32.28, -24.33] | account stop | +20.05 | [+18.10, +21.94] | 99.9 | -22.59 | [-29.16, -15.30] | account stop | -8.87 | [-11.28, -6.85] | no |
| Position-only gate | 0.15 | 29.2 | 36.2 | -28.58 | [-32.01, -25.67] | account stop | +30.78 | [+28.28, +32.75] | 97.7 | -30.75 | [-37.56, -22.88] | account stop | -10.80 | [-13.04, -8.34] | no |
| Position-only gate | 0.22 | 42.1 | 57.5 | -25.93 | [-28.88, -22.79] | account stop | – |  | 91.2 | -40.85 | [-47.45, -32.70] | account stop | – |  | out of range |
| Position-only gate | 0.3 | 54.3 | 74.0 | -4.70 | [-5.86, -3.63] | leverage cap | – |  | 82.7 | -2.70 | [-4.74, -0.91] | leverage cap | – |  | out of range |
| Position-only gate | 0.45 | 71.5 | 90.7 | -2.17 | [-2.92, -1.46] | leverage cap | – |  | 64.2 | -0.60 | [-2.76, +1.30] | leverage cap | – |  | out of range |
| Position-only gate | 0.6 | 86.5 | 96.9 | – |  | – | – |  | 44.4 | – |  | – | – |  | out of range |
| Barrier gate | 0.03 | 3.9 | 3.0 | -6.49 | [-7.70, -5.33] | account stop | +3.51 | [+3.04, +4.09] | 100.0 | -4.32 | [-5.55, -3.11] | account stop | -1.26 | [-1.65, -0.90] | no |
| Barrier gate | 0.06 | 8.3 | 7.6 | -12.49 | [-14.64, -10.41] | account stop | +8.56 | [+7.53, +9.42] | 99.9 | -8.97 | [-11.11, -6.36] | account stop | -2.52 | [-3.33, -1.81] | no |
| Barrier gate | 0.1 | 15.0 | 16.9 | -19.36 | [-22.70, -16.47] | account stop | +16.27 | [+15.18, +17.57] | 99.0 | -15.48 | [-19.46, -10.55] | account stop | -5.08 | [-6.29, -3.96] | no |
| Barrier gate | 0.15 | 23.4 | 30.7 | -25.75 | [-29.25, -21.54] | account stop | +27.82 | [+26.05, +29.62] | 96.3 | -21.96 | [-28.50, -14.62] | account stop | -6.67 | [-8.61, -4.85] | no |
| Barrier gate | 0.22 | 34.8 | 49.7 | -23.17 | [-26.56, -20.40] | account stop | – |  | 91.8 | -32.14 | [-39.18, -24.44] | account stop | – |  | out of range |
| Barrier gate | 0.3 | 48.2 | 68.8 | -1.54 | [-3.74, +0.41] | leverage cap | – |  | 83.4 | +1.83 | [-0.47, +4.01] | leverage cap | – |  | out of range |
| Barrier gate | 0.45 | 68.8 | 88.8 | -2.03 | [-2.79, -1.25] | leverage cap | – |  | 64.2 | +1.94 | [-0.10, +3.50] | leverage cap | – |  | out of range |
| Barrier gate | 0.6 | 82.4 | 96.6 | – |  | – | – |  | 43.0 | – |  | – | – |  | out of range |
| Logistic gate | 0.03 | 6.5 | 6.1 | -9.50 | [-11.33, -7.71] | account stop | +6.85 | [+5.94, +7.98] | 100.0 | -7.09 | [-8.80, -4.98] | account stop | -2.08 | [-2.75, -1.49] | no |
| Logistic gate | 0.06 | 11.9 | 13.8 | -14.90 | [-17.73, -12.65] | account stop | +13.90 | [+12.65, +15.32] | 99.6 | -12.61 | [-15.58, -8.67] | account stop | -4.06 | [-5.15, -2.99] | no |
| Logistic gate | 0.1 | 18.6 | 23.9 | -20.94 | [-25.22, -17.19] | account stop | +22.37 | [+20.63, +24.44] | 99.2 | -19.57 | [-24.70, -13.24] | account stop | -7.10 | [-8.64, -5.45] | no |
| Logistic gate | 0.15 | 27.2 | 38.4 | -23.63 | [-27.33, -20.38] | account stop | +33.81 | [+31.62, +36.14] | 97.7 | -28.23 | [-34.96, -20.65] | account stop | -9.84 | [-12.38, -7.07] | no |
| Logistic gate | 0.22 | 39.7 | 58.6 | -21.32 | [-24.85, -18.25] | account stop | – |  | 91.2 | -37.86 | [-45.90, -28.40] | account stop | – |  | out of range |
| Logistic gate | 0.3 | 52.1 | 76.0 | -0.48 | [-1.70, +0.70] | leverage cap | – |  | 81.9 | -0.12 | [-2.28, +2.01] | leverage cap | – |  | out of range |
| Logistic gate | 0.45 | 70.8 | 91.2 | -1.07 | [-1.75, -0.47] | leverage cap | – |  | 63.6 | +0.69 | [-1.34, +2.63] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | 83.9 | 96.7 | – |  | – | – |  | 45.5 | – |  | – | – |  | out of range |
| Half-loss gate | 0.03 | 2.4 | 2.5 | -3.35 | [-4.30, -2.43] | account stop | +2.77 | [+2.20, +3.39] | 99.7 | -2.34 | [-3.15, -1.45] | account stop | -0.46 | [-0.84, -0.08] | no |
| Half-loss gate | 0.06 | 6.8 | 7.1 | -9.37 | [-11.14, -7.83] | account stop | +7.93 | [+6.81, +9.30] | 99.2 | -6.71 | [-8.68, -4.43] | account stop | -1.41 | [-2.10, -0.73] | no |
| Half-loss gate | 0.1 | 13.6 | 16.2 | -16.66 | [-20.37, -13.46] | account stop | +15.84 | [+14.29, +17.50] | 97.9 | -12.78 | [-16.78, -8.21] | account stop | -3.23 | [-4.36, -2.01] | no |
| Half-loss gate | 0.15 | 21.8 | 27.8 | -24.76 | [-28.84, -20.69] | account stop | +25.46 | [+23.52, +27.47] | 95.6 | -19.42 | [-24.84, -12.76] | account stop | -5.08 | [-6.92, -2.68] | no |
| Half-loss gate | 0.22 | 33.0 | 44.3 | -26.05 | [-28.88, -23.12] | account stop | +37.13 | [+34.51, +39.38] | 92.0 | -30.01 | [-35.90, -21.97] | account stop | -6.98 | [-9.55, -3.13] | no |
| Half-loss gate | 0.3 | 46.1 | 61.5 | -4.17 | [-7.35, -1.07] | leverage cap | – |  | 83.9 | +2.94 | [-0.92, +6.52] | leverage cap | – |  | out of range |
| Half-loss gate | 0.45 | 69.3 | 83.3 | -7.84 | [-9.04, -6.26] | leverage cap | – |  | 62.6 | +3.08 | [-1.22, +7.30] | leverage cap | – |  | out of range |
| Half-loss gate | 0.6 | 87.1 | 95.0 | – |  | – | – |  | 36.9 | – |  | – | – |  | out of range |
| g1 and trim | 0.03 | 3.2 | 84.1 | +0.68 | [+0.34, +1.06] | leverage cap and trim | – |  | 89.0 | -3.86 | [-5.54, -2.13] | account stop and trim | – |  | yes |
| g1 and trim | 0.06 | 7.3 | 87.0 | +0.52 | [+0.01, +0.96] | leverage cap and trim | – |  | 88.9 | -8.65 | [-12.04, -4.70] | account stop and trim | – |  | yes |
| g1 and trim | 0.1 | 12.7 | 89.3 | -0.84 | [-1.24, -0.42] | leverage cap and trim | – |  | 88.5 | -14.77 | [-21.07, -8.12] | account stop and trim | – |  | no |
| g1 and trim | 0.15 | 20.1 | 90.5 | -0.97 | [-1.40, -0.58] | leverage cap and trim | – |  | 87.9 | -21.37 | [-27.58, -15.14] | account stop and trim | – |  | no |
| g1 and trim | 0.22 | 31.9 | 91.7 | -0.63 | [-1.77, +0.44] | account stop and trim | – |  | 86.3 | -31.40 | [-38.51, -22.89] | account stop and trim | – |  | no |
| g1 and trim | 0.3 | 47.0 | 93.4 | +0.57 | [+0.34, +0.75] | leverage cap and trim | – |  | 82.9 | +0.64 | [+0.10, +1.16] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.45 | 67.3 | 96.6 | +0.39 | [+0.08, +0.71] | leverage cap and trim | – |  | 68.6 | -0.81 | [-2.81, +1.20] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 80.3 | 98.3 | – |  | – | – |  | 53.1 | – |  | – | – |  | out of range |
| g3 and trim | 0.03 | 3.3 | 85.8 | +2.31 | [+1.91, +2.69] | leverage cap and trim | – |  | 88.9 | -3.77 | [-5.56, -1.92] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 6.9 | 88.9 | +2.76 | [+2.32, +3.20] | leverage cap and trim | – |  | 88.6 | -7.83 | [-11.39, -3.99] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 12.3 | 91.0 | +1.11 | [+0.83, +1.42] | leverage cap and trim | – |  | 88.0 | -13.87 | [-20.50, -7.22] | account stop and trim | – |  | yes |
| g3 and trim | 0.15 | 19.4 | 91.9 | +0.55 | [+0.37, +0.76] | leverage cap and trim | – |  | 87.1 | -20.00 | [-26.14, -13.56] | account stop and trim | – |  | yes |
| g3 and trim | 0.22 | 30.6 | 92.3 | +0.26 | [+0.10, +0.43] | leverage cap and trim | – |  | 85.3 | -29.10 | [-35.76, -20.05] | account stop and trim | – |  | yes |
| g3 and trim | 0.3 | 45.9 | 93.6 | +0.86 | [+0.58, +1.09] | leverage cap and trim | – |  | 80.6 | +3.21 | [+2.34, +4.17] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.45 | 68.6 | 96.9 | +0.36 | [+0.02, +0.66] | leverage cap and trim | – |  | 64.2 | +2.33 | [+0.70, +4.10] | leverage cap and trim | – |  | yes |
| g3 and trim | 0.6 | 82.4 | 98.2 | – |  | – | – |  | 43.4 | – |  | – | – |  | out of range |
| g5 and trim | 0.03 | 1.9 | 82.1 | -0.39 | [-0.72, -0.11] | leverage cap and trim | – |  | 88.9 | -2.12 | [-3.21, -1.09] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 5.5 | 83.8 | -1.39 | [-1.87, -0.91] | leverage cap and trim | – |  | 88.5 | -6.19 | [-8.93, -3.13] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 11.5 | 86.4 | -2.98 | [-3.61, -2.40] | leverage cap and trim | – |  | 87.9 | -12.85 | [-18.00, -6.40] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 19.3 | 88.0 | -3.34 | [-4.01, -2.77] | leverage cap and trim | – |  | 86.7 | -19.41 | [-25.20, -12.94] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 30.6 | 89.6 | -2.48 | [-3.13, -1.83] | leverage cap and trim | – |  | 83.6 | -27.40 | [-33.79, -19.00] | account stop and trim | – |  | no |
| g5 and trim | 0.3 | 44.2 | 90.1 | -2.47 | [-3.42, -1.60] | leverage cap and trim | – |  | 78.1 | +6.20 | [+3.87, +8.92] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.45 | 68.8 | 90.8 | -5.75 | [-6.61, -4.78] | leverage cap and trim | – |  | 63.0 | +3.38 | [-0.41, +7.94] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 87.1 | 95.9 | – |  | – | – |  | 37.0 | – |  | – | – |  | out of range |

## Test at equal notional refused: refused orders return as GMX traders did

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Notional refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 0.3 | 3.4 | +2.06 | [+1.42, +2.75] | leverage cap | +3.52 | [+2.93, +4.22] | 100.0 | -0.40 | [-0.63, -0.24] | account stop | -0.28 | [-0.50, -0.15] | yes |
| Tree gate | 0.06 | 1.5 | 9.5 | +3.24 | [+1.59, +4.93] | leverage cap | +9.95 | [+8.84, +11.44] | 100.3 | -1.91 | [-3.11, -1.05] | account stop | -1.36 | [-2.44, -0.66] | yes |
| Tree gate | 0.1 | 3.6 | 20.0 | +6.59 | [+4.59, +8.74] | leverage cap | +20.93 | [+19.26, +22.51] | 99.7 | -3.60 | [-4.83, -2.30] | account stop | -2.29 | [-3.63, -1.20] | yes |
| Tree gate | 0.15 | 7.7 | 33.8 | +9.23 | [+6.30, +12.35] | leverage cap | +33.17 | [+31.01, +35.32] | 98.0 | -6.27 | [-8.27, -3.94] | account stop | -4.02 | [-6.27, -2.10] | yes |
| Tree gate | 0.22 | 16.3 | 52.3 | +7.63 | [+4.57, +10.51] | leverage cap | +46.87 | [+43.83, +50.49] | 94.7 | -12.30 | [-16.59, -7.74] | account stop | -7.83 | [-10.90, -4.26] | yes |
| Tree gate | 0.3 | 28.7 | 70.5 | +2.01 | [+0.07, +4.00] | leverage cap | – |  | 85.8 | -16.09 | [-22.06, -9.40] | account stop | – |  | out of range |
| Tree gate | 0.45 | 47.9 | 89.7 | +0.84 | [-0.75, +2.25] | leverage cap | – |  | 68.2 | -17.17 | [-23.20, -6.94] | account stop | – |  | out of range |
| Tree gate | 0.6 | 63.0 | 96.5 | -0.08 | [-0.55, +0.36] | leverage cap | – |  | 52.3 | +0.34 | [-2.54, +2.44] | leverage cap | – |  | out of range |
| Position-only gate | 0.03 | 0.9 | 5.9 | +2.27 | [+0.71, +3.69] | leverage cap | +6.09 | [+5.15, +7.05] | 100.0 | -0.97 | [-1.54, -0.50] | account stop | -0.65 | [-1.16, -0.27] | yes |
| Position-only gate | 0.06 | 2.1 | 12.5 | +3.99 | [+1.68, +6.44] | leverage cap | +13.02 | [+11.64, +14.29] | 100.2 | -2.41 | [-4.27, -1.20] | account stop | -1.67 | [-3.16, -0.63] | yes |
| Position-only gate | 0.1 | 4.7 | 22.1 | +5.59 | [+3.33, +7.67] | leverage cap | +22.74 | [+20.93, +24.70] | 99.9 | -4.91 | [-7.75, -2.84] | account stop | -3.34 | [-5.58, -1.70] | yes |
| Position-only gate | 0.15 | 9.9 | 36.2 | +6.07 | [+3.41, +8.56] | leverage cap | +34.69 | [+32.10, +37.07] | 97.7 | -8.28 | [-11.18, -5.50] | account stop | -5.52 | [-8.02, -2.99] | yes |
| Position-only gate | 0.22 | 20.4 | 57.5 | +3.98 | [+1.11, +6.93] | leverage cap | – |  | 91.2 | -13.07 | [-17.91, -7.73] | account stop | – |  | out of range |
| Position-only gate | 0.3 | 32.0 | 74.0 | -0.43 | [-2.40, +2.11] | leverage cap | – |  | 82.7 | -16.23 | [-22.56, -9.79] | account stop | – |  | out of range |
| Position-only gate | 0.45 | 52.9 | 90.7 | -1.93 | [-3.08, -0.85] | leverage cap | – |  | 64.2 | -0.30 | [-2.62, +1.66] | leverage cap | – |  | out of range |
| Position-only gate | 0.6 | 68.8 | 96.9 | – |  | – | – |  | 44.4 | – |  | – | – |  | out of range |
| Barrier gate | 0.03 | 1.0 | 3.0 | -1.03 | [-2.36, +0.07] | leverage cap | +3.30 | [+2.86, +3.78] | 100.0 | -1.07 | [-1.69, -0.64] | account stop | -0.71 | [-1.31, -0.39] | no |
| Barrier gate | 0.06 | 2.5 | 7.6 | -2.38 | [-3.95, -0.46] | leverage cap | +8.22 | [+7.33, +9.27] | 99.9 | -2.50 | [-3.66, -1.66] | account stop | -1.61 | [-2.74, -1.02] | no |
| Barrier gate | 0.1 | 5.7 | 16.9 | -2.56 | [-4.32, -0.74] | leverage cap | +17.11 | [+15.69, +18.44] | 99.0 | -5.17 | [-7.13, -3.56] | account stop | -3.36 | [-5.02, -1.93] | no |
| Barrier gate | 0.15 | 11.1 | 30.7 | -2.68 | [-5.28, -0.13] | leverage cap | +28.64 | [+26.21, +30.58] | 96.3 | -8.30 | [-11.38, -5.35] | account stop | -5.26 | [-7.79, -2.59] | no |
| Barrier gate | 0.22 | 20.0 | 49.7 | -3.01 | [-5.90, -0.58] | leverage cap | – |  | 91.8 | -13.38 | [-18.69, -7.94] | account stop | – |  | out of range |
| Barrier gate | 0.3 | 31.6 | 68.8 | -5.13 | [-7.15, -2.18] | leverage cap | – |  | 83.4 | -16.56 | [-22.89, -9.98] | account stop | – |  | out of range |
| Barrier gate | 0.45 | 53.2 | 88.8 | -4.00 | [-5.26, -2.80] | leverage cap | – |  | 64.2 | -0.57 | [-2.79, +1.34] | leverage cap | – |  | out of range |
| Barrier gate | 0.6 | 71.0 | 96.6 | – |  | – | – |  | 43.0 | – |  | – | – |  | out of range |
| Logistic gate | 0.03 | 1.0 | 6.1 | +2.17 | [+0.89, +3.32] | leverage cap | +6.33 | [+5.48, +7.37] | 100.0 | -1.04 | [-1.46, -0.69] | account stop | -0.70 | [-1.11, -0.35] | yes |
| Logistic gate | 0.06 | 2.7 | 13.8 | +3.19 | [+0.98, +5.49] | leverage cap | +14.50 | [+13.12, +16.29] | 99.6 | -2.46 | [-3.45, -1.55] | account stop | -1.49 | [-2.56, -0.77] | yes |
| Logistic gate | 0.1 | 5.6 | 23.9 | +4.67 | [+0.99, +8.04] | leverage cap | +24.13 | [+22.35, +26.77] | 99.2 | -5.27 | [-6.97, -3.38] | account stop | -3.48 | [-5.03, -2.06] | yes |
| Logistic gate | 0.15 | 10.8 | 38.4 | +5.78 | [+1.98, +10.07] | leverage cap | +36.46 | [+33.91, +39.50] | 97.7 | -9.29 | [-12.49, -5.88] | account stop | -6.31 | [-9.21, -3.50] | yes |
| Logistic gate | 0.22 | 20.9 | 58.6 | +4.05 | [+1.68, +7.44] | leverage cap | – |  | 91.2 | -13.69 | [-18.80, -8.01] | account stop | – |  | out of range |
| Logistic gate | 0.3 | 32.0 | 76.0 | +1.59 | [+0.05, +3.32] | leverage cap | – |  | 81.9 | -15.38 | [-21.52, -8.48] | account stop | – |  | out of range |
| Logistic gate | 0.45 | 52.5 | 91.2 | -1.08 | [-2.40, +0.10] | leverage cap | – |  | 63.6 | +0.68 | [-1.27, +2.07] | leverage cap | – |  | out of range |
| Logistic gate | 0.6 | 68.3 | 96.7 | – |  | – | – |  | 45.5 | – |  | – | – |  | out of range |
| Half-loss gate | 0.03 | 0.5 | 2.5 | +0.23 | [-0.99, +1.54] | leverage cap | +2.62 | [+2.05, +3.28] | 99.7 | -0.28 | [-0.72, +0.10] | account stop | -0.08 | [-0.47, +0.24] | no |
| Half-loss gate | 0.06 | 1.6 | 7.1 | +0.58 | [-1.89, +3.43] | leverage cap | +7.54 | [+6.37, +8.95] | 99.2 | -0.94 | [-1.88, -0.13] | account stop | -0.36 | [-1.25, +0.22] | no |
| Half-loss gate | 0.1 | 4.4 | 16.2 | +0.46 | [-3.28, +4.18] | leverage cap | +16.88 | [+14.97, +18.74] | 97.9 | -2.60 | [-4.40, -0.91] | account stop | -1.10 | [-2.90, +0.24] | no |
| Half-loss gate | 0.15 | 8.5 | 27.8 | +1.17 | [-4.67, +7.20] | leverage cap | +26.85 | [+24.79, +29.44] | 95.6 | -4.68 | [-7.25, -1.98] | account stop | -2.23 | [-5.16, +0.31] | no |
| Half-loss gate | 0.22 | 14.8 | 44.3 | +2.93 | [-2.90, +8.73] | leverage cap | +39.99 | [+36.58, +43.43] | 92.0 | -7.88 | [-11.51, -4.17] | account stop | -3.87 | [-6.53, -0.55] | no |
| Half-loss gate | 0.3 | 24.1 | 61.5 | +1.55 | [-4.83, +7.93] | leverage cap | – |  | 83.9 | -9.79 | [-14.27, -3.70] | account stop | – |  | out of range |
| Half-loss gate | 0.45 | 47.6 | 83.3 | -5.29 | [-9.26, -1.87] | leverage cap | – |  | 62.6 | -11.33 | [-17.94, -1.80] | account stop | – |  | out of range |
| Half-loss gate | 0.6 | 74.3 | 95.0 | – |  | – | – |  | 36.9 | – |  | – | – |  | out of range |
| g1 and trim | 0.03 | 0.3 | 84.1 | +2.03 | [+1.53, +2.63] | leverage cap and trim | – |  | 89.0 | -0.38 | [-0.68, -0.17] | account stop and trim | – |  | yes |
| g1 and trim | 0.06 | 1.2 | 87.0 | +1.59 | [+0.42, +2.55] | leverage cap and trim | – |  | 88.9 | -1.60 | [-2.66, -0.70] | account stop and trim | – |  | yes |
| g1 and trim | 0.1 | 3.1 | 89.3 | +0.30 | [-0.30, +0.88] | leverage cap and trim | – |  | 88.5 | -3.93 | [-6.36, -1.70] | account stop and trim | – |  | no |
| g1 and trim | 0.15 | 6.6 | 90.5 | -0.64 | [-1.10, -0.14] | leverage cap and trim | – |  | 87.9 | -8.53 | [-13.74, -3.94] | account stop and trim | – |  | no |
| g1 and trim | 0.22 | 14.5 | 91.7 | -0.30 | [-0.61, +0.06] | leverage cap and trim | – |  | 86.3 | -15.53 | [-21.59, -8.45] | account stop and trim | – |  | no |
| g1 and trim | 0.3 | 27.5 | 93.4 | +0.79 | [+0.51, +1.03] | leverage cap and trim | – |  | 82.9 | -22.03 | [-29.24, -14.72] | account stop and trim | – |  | yes |
| g1 and trim | 0.45 | 47.9 | 96.6 | +0.74 | [+0.12, +1.29] | leverage cap and trim | – |  | 68.6 | +0.52 | [-0.38, +1.44] | leverage cap and trim | – |  | yes |
| g1 and trim | 0.6 | 63.0 | 98.3 | -0.11 | [-0.33, +0.08] | leverage cap and trim | – |  | 53.1 | -0.27 | [-1.96, +0.83] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 0.9 | 85.8 | +1.70 | [+0.53, +2.60] | leverage cap and trim | – |  | 88.9 | -1.07 | [-1.86, -0.48] | account stop and trim | – |  | yes |
| g3 and trim | 0.06 | 2.1 | 88.9 | +0.85 | [+0.27, +1.88] | leverage cap and trim | – |  | 88.6 | -2.65 | [-4.46, -1.13] | account stop and trim | – |  | yes |
| g3 and trim | 0.1 | 5.0 | 91.0 | +0.48 | [+0.13, +0.78] | leverage cap and trim | – |  | 88.0 | -6.40 | [-10.38, -2.97] | account stop and trim | – |  | yes |
| g3 and trim | 0.15 | 9.8 | 91.9 | +0.31 | [+0.09, +0.55] | leverage cap and trim | – |  | 87.1 | -12.67 | [-17.72, -5.96] | account stop and trim | – |  | yes |
| g3 and trim | 0.22 | 18.6 | 92.3 | +0.24 | [+0.07, +0.40] | leverage cap and trim | – |  | 85.3 | -17.58 | [-23.52, -10.67] | account stop and trim | – |  | yes |
| g3 and trim | 0.3 | 30.7 | 93.6 | +0.57 | [+0.31, +0.84] | leverage cap and trim | – |  | 80.6 | -22.20 | [-29.16, -14.67] | account stop and trim | – |  | yes |
| g3 and trim | 0.45 | 53.1 | 96.9 | -0.34 | [-0.89, +0.09] | leverage cap and trim | – |  | 64.2 | -0.33 | [-2.10, +1.29] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 71.0 | 98.2 | – |  | – | – |  | 43.4 | – |  | – | – |  | out of range |
| g5 and trim | 0.03 | 0.5 | 82.1 | -0.69 | [-1.67, +0.30] | leverage cap and trim | – |  | 88.9 | -0.51 | [-1.20, -0.07] | account stop and trim | – |  | no |
| g5 and trim | 0.06 | 1.4 | 83.8 | -2.13 | [-3.75, -0.39] | leverage cap and trim | – |  | 88.5 | -1.49 | [-3.02, -0.46] | account stop and trim | – |  | no |
| g5 and trim | 0.1 | 3.8 | 86.4 | -3.36 | [-4.34, -2.18] | leverage cap and trim | – |  | 87.9 | -4.50 | [-8.38, -1.72] | account stop and trim | – |  | no |
| g5 and trim | 0.15 | 7.6 | 88.0 | -3.24 | [-3.98, -2.44] | leverage cap and trim | – |  | 86.7 | -8.95 | [-15.21, -3.44] | account stop and trim | – |  | no |
| g5 and trim | 0.22 | 13.8 | 89.6 | -2.32 | [-2.98, -1.68] | leverage cap and trim | – |  | 83.6 | -12.21 | [-18.06, -4.84] | account stop and trim | – |  | no |
| g5 and trim | 0.3 | 23.1 | 90.1 | -2.19 | [-3.13, -1.21] | leverage cap and trim | – |  | 78.1 | -13.85 | [-20.23, -6.53] | account stop and trim | – |  | no |
| g5 and trim | 0.45 | 47.2 | 90.8 | -4.86 | [-6.53, -3.36] | leverage cap and trim | – |  | 63.0 | +6.78 | [+3.97, +10.36] | leverage cap and trim | – |  | yes |
| g5 and trim | 0.6 | 74.3 | 95.9 | – |  | – | – |  | 37.0 | – |  | – | – |  | out of range |

## Test at equal exposure removed (primary): refused orders return at once

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Exposure removed (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | -0.0 | -0.6 | -0.33 | [-0.65, +5.83] | leverage cap | -0.12 | [-0.76, +3.18] | 100.0 | -0.00 | [-0.72, +0.02] | leverage cap | +0.02 | [+0.00, +0.35] | no |
| Tree gate | 0.06 | 0.0 | -0.9 | -0.97 | [-1.69, -0.60] | trim | – |  | 100.0 | +0.01 | [-0.06, +0.06] | trim | – |  | out of range |
| Tree gate | 0.1 | 0.0 | -2.0 | -2.10 | [-3.01, -1.60] | trim | – |  | 99.9 | +0.06 | [-0.06, +0.14] | trim | – |  | out of range |
| Tree gate | 0.15 | -0.0 | -3.1 | +0.15 | [-3.08, +3.26] | leverage cap | +1.65 | [-3.49, +4.58] | 99.8 | -0.07 | [-0.53, +0.22] | leverage cap | +0.25 | [+0.01, +0.64] | no |
| Tree gate | 0.22 | -0.0 | -4.6 | -1.88 | [-3.72, +2.70] | leverage cap | -1.87 | [-4.74, +3.73] | 99.7 | +0.11 | [-0.40, +0.42] | leverage cap | +0.60 | [+0.08, +0.91] | no |
| Tree gate | 0.3 | -0.1 | -5.7 | -0.75 | [-4.17, +1.97] | leverage cap | -2.27 | [-5.59, +2.21] | 99.8 | -0.24 | [-0.52, +0.32] | leverage cap | +0.56 | [-0.10, +1.00] | no |
| Tree gate | 0.45 | -0.1 | -7.2 | -1.38 | [-5.14, -0.00] | leverage cap | -3.58 | [-7.18, +0.80] | 99.5 | -0.03 | [-0.30, +0.61] | leverage cap | +0.80 | [+0.15, +1.25] | no |
| Tree gate | 0.6 | -0.2 | -7.9 | -0.85 | [-5.04, +0.37] | leverage cap | -2.79 | [-7.77, -0.00] | 100.1 | -0.46 | [-1.28, +0.19] | leverage cap | +0.22 | [-0.84, +1.04] | no |
| Position-only gate | 0.03 | 0.0 | -0.8 | -0.96 | [-1.59, -0.46] | trim | – |  | 100.0 | -0.00 | [-0.08, +0.07] | trim | – |  | out of range |
| Position-only gate | 0.06 | 0.0 | -1.2 | -1.50 | [-3.03, -1.01] | trim | – |  | 100.1 | -0.13 | [-0.84, +0.24] | trim | – |  | out of range |
| Position-only gate | 0.1 | 0.0 | -2.1 | -2.16 | [-3.52, -1.61] | trim | – |  | 100.0 | +0.01 | [-0.70, +0.19] | trim | – |  | out of range |
| Position-only gate | 0.15 | 0.0 | -3.5 | -3.56 | [-5.97, -3.15] | trim | – |  | 100.1 | -0.10 | [-0.75, +0.28] | trim | – |  | out of range |
| Position-only gate | 0.22 | -0.1 | -4.6 | -0.27 | [-2.85, +2.89] | leverage cap | -1.32 | [-4.69, +3.24] | 99.9 | -0.32 | [-0.70, +0.17] | leverage cap | +0.41 | [-0.15, +0.89] | no |
| Position-only gate | 0.3 | -0.0 | -5.8 | -2.65 | [-4.07, +1.14] | leverage cap | +2.01 | [-5.93, +2.18] | 99.6 | +0.22 | [-0.25, +0.67] | leverage cap | +0.59 | [+0.12, +1.25] | no |
| Position-only gate | 0.45 | -0.1 | -7.2 | -1.49 | [-4.33, +0.75] | leverage cap | -2.69 | [-7.06, +0.80] | 99.6 | -0.17 | [-0.57, +0.48] | leverage cap | +0.68 | [-0.00, +1.14] | no |
| Position-only gate | 0.6 | -0.5 | -7.9 | – |  | – | – |  | 100.3 | – |  | – | – |  | out of range |
| Barrier gate | 0.03 | 0.0 | -0.7 | -0.72 | [-1.17, -0.45] | trim | – |  | 100.0 | +0.03 | [-0.03, +0.07] | trim | – |  | out of range |
| Barrier gate | 0.06 | -0.0 | -1.0 | +1.30 | [-0.78, +4.76] | leverage cap | +1.76 | [-1.14, +6.46] | 99.9 | -0.02 | [-0.47, +0.10] | leverage cap | +0.43 | [+0.04, +0.65] | no |
| Barrier gate | 0.1 | -0.0 | -2.0 | -0.03 | [-1.46, +4.16] | leverage cap | +1.56 | [-2.16, +5.68] | 99.8 | +0.11 | [-0.28, +0.24] | leverage cap | +0.29 | [+0.12, +0.75] | no |
| Barrier gate | 0.15 | -0.1 | -3.2 | +1.32 | [-1.30, +3.70] | leverage cap | +0.21 | [-3.50, +4.95] | 99.7 | -0.17 | [-0.47, +0.41] | leverage cap | +0.61 | [+0.09, +0.94] | no |
| Barrier gate | 0.22 | 0.0 | -4.3 | -4.36 | [-6.63, -4.12] | trim | – |  | 99.9 | +0.13 | [-0.55, +0.55] | trim | – |  | out of range |
| Barrier gate | 0.3 | -0.1 | -5.5 | -1.20 | [-3.80, +1.67] | leverage cap | -2.23 | [-5.46, +2.49] | 99.6 | -0.05 | [-0.38, +0.41] | leverage cap | +0.69 | [-0.02, +1.19] | no |
| Barrier gate | 0.45 | -0.2 | -7.2 | – |  | – | -1.47 | [-7.19, +0.75] | 100.0 | – |  | – | +0.30 | [-0.47, +1.05] | out of range |
| Barrier gate | 0.6 | -0.4 | -7.7 | – |  | – | – |  | 100.6 | – |  | – | – |  | out of range |
| Logistic gate | 0.03 | 0.0 | -0.5 | -0.51 | [-1.19, -0.24] | trim | – |  | 100.0 | +0.04 | [-0.04, +0.06] | trim | – |  | out of range |
| Logistic gate | 0.06 | -0.0 | -1.2 | -0.06 | [-1.08, +4.74] | leverage cap | +0.82 | [-1.47, +5.26] | 99.9 | +0.05 | [-0.55, +0.15] | leverage cap | +0.16 | [+0.04, +0.55] | no |
| Logistic gate | 0.1 | 0.0 | -2.0 | -2.07 | [-2.92, -1.66] | trim | – |  | 99.9 | +0.10 | [-0.02, +0.23] | trim | – |  | out of range |
| Logistic gate | 0.15 | 0.0 | -3.4 | -3.41 | [-6.08, -3.18] | trim | – |  | 100.0 | +0.02 | [-0.63, +0.33] | trim | – |  | out of range |
| Logistic gate | 0.22 | -0.1 | -4.5 | -0.12 | [-3.70, +2.80] | leverage cap | -1.18 | [-4.70, +3.57] | 99.8 | -0.20 | [-0.61, +0.34] | leverage cap | +0.54 | [-0.13, +1.03] | no |
| Logistic gate | 0.3 | 0.0 | -5.6 | -5.67 | [-9.27, -5.14] | trim | – |  | 99.7 | +0.33 | [-0.36, +0.68] | trim | – |  | out of range |
| Logistic gate | 0.45 | -0.1 | -7.1 | -1.43 | [-4.37, +0.97] | leverage cap | -2.59 | [-7.38, +0.99] | 99.7 | -0.21 | [-0.64, +0.39] | leverage cap | +0.62 | [-0.03, +1.07] | no |
| Logistic gate | 0.6 | -0.4 | -7.7 | – |  | – | – |  | 100.6 | – |  | – | – |  | out of range |
| Half-loss gate | 0.03 | 0.0 | -0.3 | -0.46 | [-1.00, -0.06] | trim | – |  | 99.9 | +0.05 | [-0.09, +0.26] | trim | – |  | out of range |
| Half-loss gate | 0.06 | 0.0 | -0.8 | -1.04 | [-1.74, -0.57] | trim | – |  | 99.9 | +0.03 | [-0.10, +0.18] | trim | – |  | out of range |
| Half-loss gate | 0.1 | 0.0 | -1.4 | -1.68 | [-2.51, -1.03] | trim | – |  | 99.9 | +0.02 | [-0.16, +0.21] | trim | – |  | out of range |
| Half-loss gate | 0.15 | 0.1 | -2.6 | -3.22 | [-4.66, -2.22] | trim | – |  | 99.8 | +0.10 | [-0.17, +0.35] | trim | – |  | out of range |
| Half-loss gate | 0.22 | 0.1 | -3.4 | -4.16 | [-6.88, -3.14] | trim | – |  | 100.2 | -0.28 | [-0.98, +0.16] | trim | – |  | out of range |
| Half-loss gate | 0.3 | -0.0 | -4.7 | -2.06 | [-3.85, +2.82] | leverage cap | -1.85 | [-4.85, +3.57] | 100.2 | -0.33 | [-1.12, +0.12] | leverage cap | +0.15 | [-0.64, +0.55] | no |
| Half-loss gate | 0.45 | -0.2 | -6.9 | -0.97 | [-4.49, +1.25] | leverage cap | -2.26 | [-6.76, +1.05] | 100.2 | -0.81 | [-1.47, +0.07] | leverage cap | +0.11 | [-1.08, +0.73] | no |
| Half-loss gate | 0.6 | -0.3 | -8.1 | – |  | – | – |  | 100.4 | – |  | – | – |  | out of range |
| g1 and trim | 0.03 | 6.4 | 81.0 | -0.05 | [-0.48, +0.30] | account stop and trim | – |  | 89.1 | -0.05 | [-0.71, +0.03] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 6.4 | 80.8 | -0.21 | [-0.78, +0.22] | account stop and trim | – |  | 89.1 | +0.01 | [-1.02, +0.05] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 6.4 | 80.3 | -0.76 | [-1.49, -0.33] | account stop and trim | – |  | 88.9 | +0.06 | [-0.92, +0.31] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 6.4 | 79.5 | -1.60 | [-2.44, -1.01] | account stop and trim | – |  | 88.9 | +0.18 | [-0.92, +0.36] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | 6.4 | 78.1 | -3.00 | [-3.98, -2.26] | account stop and trim | – |  | 88.6 | +0.45 | [-0.69, +0.59] | leverage cap and trim | – |  | no |
| g1 and trim | 0.3 | 6.3 | 76.6 | +0.45 | [-4.43, +1.25] | leverage cap and trim | – |  | 88.3 | -0.19 | [-0.55, +0.89] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 6.3 | 75.9 | +0.64 | [-3.41, +0.90] | leverage cap and trim | – |  | 87.7 | +0.13 | [-0.22, +0.79] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | 6.1 | 76.1 | – |  | – | – |  | 87.7 | – |  | – | – |  | out of range |
| g3 and trim | 0.03 | 6.4 | 80.9 | +2.60 | [-0.18, +4.90] | leverage cap and trim | – |  | 89.0 | -0.43 | [-1.10, +0.07] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | 6.4 | 80.7 | +4.34 | [-0.28, +5.54] | leverage cap and trim | – |  | 88.9 | -0.75 | [-1.22, +0.16] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 6.4 | 80.2 | -0.84 | [-1.48, -0.22] | account stop and trim | – |  | 88.8 | +0.28 | [-0.61, +0.40] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 6.4 | 79.2 | -1.88 | [-2.70, -1.08] | account stop and trim | – |  | 88.7 | +0.21 | [-0.35, +0.56] | leverage cap and trim | – |  | no |
| g3 and trim | 0.22 | 6.4 | 78.1 | +1.75 | [-2.89, +2.34] | leverage cap and trim | – |  | 88.5 | -0.31 | [-0.58, +0.79] | leverage cap and trim | – |  | no |
| g3 and trim | 0.3 | 6.4 | 76.9 | +0.58 | [-4.29, +1.63] | leverage cap and trim | – |  | 88.0 | +0.20 | [-0.19, +1.37] | leverage cap and trim | – |  | no |
| g3 and trim | 0.45 | 6.1 | 76.1 | – |  | – | – |  | 87.9 | – |  | – | – |  | out of range |
| g3 and trim | 0.6 | 6.0 | 76.5 | – |  | – | – |  | 88.0 | – |  | – | – |  | out of range |
| g5 and trim | 0.03 | 6.4 | 80.9 | -0.14 | [-0.45, +0.12] | account stop and trim | – |  | 89.1 | -0.11 | [-0.89, +0.01] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 6.4 | 80.8 | -0.25 | [-0.75, +0.11] | account stop and trim | – |  | 89.1 | -0.07 | [-0.92, +0.02] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 6.4 | 80.8 | +0.71 | [-0.23, +5.15] | leverage cap and trim | – |  | 88.9 | +0.00 | [-1.07, +0.25] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 6.4 | 79.9 | -1.17 | [-1.98, -0.45] | account stop and trim | – |  | 88.9 | -0.32 | [-0.88, +0.34] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 6.4 | 79.3 | -1.23 | [-1.97, +3.78] | leverage cap and trim | – |  | 88.6 | +0.37 | [-0.75, +0.65] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 6.3 | 78.2 | +2.04 | [-2.20, +3.46] | leverage cap and trim | – |  | 88.5 | -0.42 | [-1.07, +0.73] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 6.2 | 76.4 | +0.92 | [-1.03, +1.51] | leverage cap and trim | – |  | 87.9 | -0.17 | [-0.62, +0.62] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 6.0 | 76.3 | – |  | – | – |  | 87.9 | – |  | – | – |  | out of range |

## Test at equal orders refused: refused orders return at once

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Orders refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 0.0 | -0.6 | -81.65 | [-82.87, -80.50] | trim | +7.28 | [+6.45, +8.31] | 100.0 | -10.89 | [-15.17, -7.45] | trim | +0.17 | [-0.29, +0.67] | no |
| Tree gate | 0.06 | 0.0 | -0.9 | -81.97 | [-83.21, -80.71] | trim | +6.96 | [+6.07, +7.90] | 100.0 | -10.89 | [-15.18, -7.43] | trim | +0.17 | [-0.25, +0.63] | no |
| Tree gate | 0.1 | 0.0 | -2.0 | -83.03 | [-84.35, -81.81] | trim | +5.90 | [+4.99, +6.85] | 99.9 | -10.83 | [-15.00, -7.41] | trim | +0.23 | [-0.20, +0.68] | no |
| Tree gate | 0.15 | 0.0 | -3.1 | -84.20 | [-85.71, -82.80] | trim | +4.73 | [+3.78, +5.69] | 99.8 | -10.75 | [-14.81, -7.36] | trim | +0.31 | [-0.08, +0.76] | no |
| Tree gate | 0.22 | 0.0 | -4.6 | -85.67 | [-87.27, -84.39] | trim | +3.26 | [+2.19, +4.28] | 99.7 | -10.62 | [-14.48, -7.23] | trim | +0.44 | [+0.05, +0.87] | no |
| Tree gate | 0.3 | 0.0 | -5.7 | -86.80 | [-88.53, -85.35] | trim | +2.13 | [+1.20, +3.08] | 99.8 | -10.66 | [-14.49, -7.28] | trim | +0.41 | [-0.18, +0.98] | no |
| Tree gate | 0.45 | 0.0 | -7.2 | -88.23 | [-90.29, -86.80] | trim | +0.70 | [-0.27, +1.61] | 99.5 | -10.41 | [-14.35, -6.84] | trim | +0.65 | [+0.11, +1.17] | no |
| Tree gate | 0.6 | 0.0 | -7.9 | -88.93 | [-90.93, -87.33] | trim | +0.01 | [-0.86, +0.90] | 100.1 | -10.98 | [-14.89, -7.57] | trim | +0.08 | [-0.93, +0.85] | no |
| Position-only gate | 0.03 | 0.0 | -0.8 | -81.82 | [-83.06, -80.61] | trim | +7.12 | [+6.27, +8.04] | 100.0 | -10.88 | [-15.16, -7.43] | trim | +0.18 | [-0.24, +0.66] | no |
| Position-only gate | 0.06 | 0.0 | -1.2 | -82.22 | [-83.58, -81.00] | trim | +6.72 | [+5.73, +7.67] | 100.1 | -10.99 | [-15.09, -7.65] | trim | +0.07 | [-0.50, +0.64] | no |
| Position-only gate | 0.1 | 0.0 | -2.1 | -83.12 | [-84.65, -81.89] | trim | +5.81 | [+4.89, +6.67] | 100.0 | -10.89 | [-14.92, -7.55] | trim | +0.18 | [-0.39, +0.71] | no |
| Position-only gate | 0.15 | 0.0 | -3.5 | -84.54 | [-86.15, -83.32] | trim | +4.39 | [+3.44, +5.37] | 100.1 | -10.99 | [-14.97, -7.58] | trim | +0.07 | [-0.48, +0.65] | no |
| Position-only gate | 0.22 | 0.0 | -4.6 | -85.66 | [-87.41, -84.35] | trim | +3.27 | [+2.31, +4.33] | 99.9 | -10.80 | [-14.74, -7.36] | trim | +0.26 | [-0.32, +0.86] | no |
| Position-only gate | 0.3 | 0.0 | -5.8 | -86.88 | [-88.76, -85.46] | trim | +2.05 | [+1.09, +3.01] | 99.6 | -10.47 | [-14.33, -7.14] | trim | +0.60 | [+0.07, +1.21] | no |
| Position-only gate | 0.45 | 0.0 | -7.2 | -88.28 | [-90.32, -86.71] | trim | +0.65 | [-0.32, +1.63] | 99.6 | -10.52 | [-14.42, -7.02] | trim | +0.54 | [-0.04, +1.05] | no |
| Position-only gate | 0.6 | 0.0 | -7.9 | -88.97 | [-91.00, -87.29] | trim | -0.03 | [-0.85, +0.83] | 100.3 | -11.21 | [-15.41, -7.69] | trim | -0.15 | [-1.20, +0.73] | no |
| Barrier gate | 0.03 | 0.0 | -0.7 | -81.72 | [-82.91, -80.65] | trim | +7.21 | [+6.39, +8.21] | 100.0 | -10.87 | [-15.18, -7.41] | trim | +0.19 | [-0.25, +0.65] | no |
| Barrier gate | 0.06 | 0.0 | -1.0 | -82.10 | [-83.27, -81.00] | trim | +6.84 | [+6.01, +7.78] | 99.9 | -10.79 | [-15.05, -7.32] | trim | +0.27 | [-0.16, +0.72] | no |
| Barrier gate | 0.1 | 0.0 | -2.0 | -83.10 | [-84.53, -81.88] | trim | +5.83 | [+4.90, +6.74] | 99.8 | -10.68 | [-14.77, -7.26] | trim | +0.38 | [-0.01, +0.83] | no |
| Barrier gate | 0.15 | 0.0 | -3.2 | -84.24 | [-85.83, -82.94] | trim | +4.69 | [+3.77, +5.70] | 99.7 | -10.61 | [-14.68, -7.19] | trim | +0.45 | [+0.02, +0.94] | no |
| Barrier gate | 0.22 | 0.0 | -4.3 | -85.40 | [-87.14, -84.21] | trim | +3.53 | [+2.56, +4.62] | 99.9 | -10.77 | [-14.71, -7.39] | trim | +0.29 | [-0.34, +0.89] | no |
| Barrier gate | 0.3 | 0.0 | -5.5 | -86.59 | [-88.44, -85.20] | trim | +2.34 | [+1.31, +3.25] | 99.6 | -10.52 | [-14.32, -7.09] | trim | +0.54 | [+0.00, +1.12] | no |
| Barrier gate | 0.45 | 0.0 | -7.2 | -88.29 | [-90.33, -86.73] | trim | +0.64 | [-0.32, +1.54] | 100.0 | -10.89 | [-15.03, -7.34] | trim | +0.17 | [-0.64, +0.86] | no |
| Barrier gate | 0.6 | 0.0 | -7.7 | -88.80 | [-90.90, -87.20] | trim | +0.13 | [-0.87, +1.08] | 100.6 | -11.49 | [-15.66, -7.87] | trim | -0.43 | [-1.51, +0.52] | no |
| Logistic gate | 0.03 | 0.0 | -0.5 | -81.56 | [-82.79, -80.39] | trim | +7.37 | [+6.55, +8.37] | 100.0 | -10.87 | [-15.15, -7.43] | trim | +0.19 | [-0.25, +0.68] | no |
| Logistic gate | 0.06 | 0.0 | -1.2 | -82.23 | [-83.52, -80.95] | trim | +6.71 | [+5.81, +7.62] | 99.9 | -10.79 | [-14.93, -7.38] | trim | +0.27 | [-0.19, +0.74] | no |
| Logistic gate | 0.1 | 0.0 | -2.0 | -83.03 | [-84.44, -81.79] | trim | +5.91 | [+5.02, +6.85] | 99.9 | -10.79 | [-14.92, -7.38] | trim | +0.27 | [-0.14, +0.74] | no |
| Logistic gate | 0.15 | 0.0 | -3.4 | -84.46 | [-86.06, -83.26] | trim | +4.47 | [+3.49, +5.45] | 100.0 | -10.88 | [-14.83, -7.56] | trim | +0.18 | [-0.39, +0.77] | no |
| Logistic gate | 0.22 | 0.0 | -4.5 | -85.51 | [-87.24, -84.22] | trim | +3.43 | [+2.37, +4.39] | 99.8 | -10.68 | [-14.52, -7.17] | trim | +0.38 | [-0.19, +0.96] | no |
| Logistic gate | 0.3 | 0.0 | -5.6 | -86.63 | [-88.44, -85.24] | trim | +2.31 | [+1.34, +3.29] | 99.7 | -10.56 | [-14.43, -7.11] | trim | +0.50 | [-0.04, +1.11] | no |
| Logistic gate | 0.45 | 0.0 | -7.1 | -88.13 | [-90.12, -86.66] | trim | +0.80 | [-0.14, +1.83] | 99.7 | -10.58 | [-14.49, -7.05] | trim | +0.48 | [-0.10, +0.99] | no |
| Logistic gate | 0.6 | 0.0 | -7.7 | -88.74 | [-90.61, -86.98] | trim | +0.20 | [-0.61, +0.96] | 100.6 | -11.52 | [-15.65, -7.85] | trim | -0.46 | [-1.68, +0.44] | no |
| Half-loss gate | 0.03 | 0.0 | -0.3 | -81.39 | [-82.67, -80.28] | trim | +7.55 | [+6.63, +8.45] | 99.9 | -10.84 | [-15.09, -7.48] | trim | +0.22 | [-0.24, +0.67] | no |
| Half-loss gate | 0.06 | 0.0 | -0.8 | -81.87 | [-83.11, -80.64] | trim | +7.07 | [+6.21, +8.00] | 99.9 | -10.84 | [-15.08, -7.45] | trim | +0.22 | [-0.23, +0.67] | no |
| Half-loss gate | 0.1 | 0.0 | -1.4 | -82.45 | [-83.79, -81.19] | trim | +6.48 | [+5.62, +7.35] | 99.9 | -10.84 | [-15.05, -7.51] | trim | +0.22 | [-0.24, +0.67] | no |
| Half-loss gate | 0.15 | 0.0 | -2.6 | -83.64 | [-85.03, -82.33] | trim | +5.29 | [+4.45, +6.31] | 99.8 | -10.72 | [-14.82, -7.29] | trim | +0.34 | [-0.05, +0.79] | no |
| Half-loss gate | 0.22 | 0.0 | -3.4 | -84.49 | [-85.94, -83.25] | trim | +4.44 | [+3.53, +5.44] | 100.2 | -11.09 | [-15.21, -7.65] | trim | -0.03 | [-0.61, +0.60] | no |
| Half-loss gate | 0.3 | 0.0 | -4.7 | -85.73 | [-87.31, -84.44] | trim | +3.20 | [+2.37, +4.15] | 100.2 | -11.07 | [-14.97, -7.61] | trim | -0.01 | [-0.70, +0.58] | no |
| Half-loss gate | 0.45 | 0.0 | -6.9 | -87.98 | [-89.93, -86.42] | trim | +0.96 | [+0.07, +1.97] | 100.2 | -11.09 | [-15.04, -7.59] | trim | -0.03 | [-1.00, +0.71] | no |
| Half-loss gate | 0.6 | 0.0 | -8.1 | -89.16 | [-91.17, -87.64] | trim | -0.22 | [-1.05, +0.61] | 100.4 | -11.31 | [-15.29, -7.78] | trim | -0.25 | [-1.37, +0.48] | no |
| g1 and trim | 0.03 | 0.0 | 81.0 | -0.05 | [-0.48, +0.30] | account stop and trim | – |  | 89.1 | -1.39 | [-2.33, -0.65] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 0.0 | 80.8 | -0.21 | [-0.76, +0.24] | account stop and trim | – |  | 89.1 | -1.37 | [-2.29, -0.65] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | 0.0 | 80.3 | -0.76 | [-1.46, -0.25] | account stop and trim | – |  | 88.9 | -1.25 | [-2.09, -0.53] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | 0.0 | 79.5 | -1.60 | [-2.42, -1.00] | account stop and trim | – |  | 88.9 | -1.18 | [-1.95, -0.49] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | 0.0 | 78.1 | -3.00 | [-4.03, -2.27] | account stop and trim | – |  | 88.6 | -0.94 | [-1.62, -0.32] | leverage cap and trim | – |  | no |
| g1 and trim | 0.3 | 0.0 | 76.6 | -4.42 | [-5.68, -3.53] | account stop and trim | – |  | 88.3 | -0.60 | [-1.28, +0.02] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 0.0 | 75.9 | -5.15 | [-6.43, -4.17] | account stop and trim | – |  | 87.7 | +0.04 | [-0.36, +0.43] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | 0.0 | 76.1 | -4.91 | [-6.17, -3.86] | account stop and trim | – |  | 87.7 | -0.03 | [-0.17, +0.11] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 0.0 | 80.9 | -0.14 | [-0.50, +0.14] | account stop and trim | – |  | 89.0 | -1.31 | [-2.28, -0.56] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | 0.0 | 80.7 | -0.40 | [-0.88, -0.00] | account stop and trim | – |  | 88.9 | -1.22 | [-2.04, -0.55] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | 0.0 | 80.2 | -0.84 | [-1.52, -0.24] | account stop and trim | – |  | 88.8 | -1.10 | [-1.86, -0.42] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 0.0 | 79.2 | -1.87 | [-2.71, -1.08] | account stop and trim | – |  | 88.7 | -0.99 | [-1.71, -0.36] | leverage cap and trim | – |  | no |
| g3 and trim | 0.22 | 0.0 | 78.1 | -2.97 | [-4.02, -2.14] | account stop and trim | – |  | 88.5 | -0.80 | [-1.52, -0.17] | leverage cap and trim | – |  | no |
| g3 and trim | 0.3 | 0.0 | 76.9 | -4.18 | [-5.44, -3.26] | account stop and trim | – |  | 88.0 | -0.27 | [-0.72, +0.15] | leverage cap and trim | – |  | no |
| g3 and trim | 0.45 | 0.0 | 76.1 | -5.00 | [-6.30, -4.06] | account stop and trim | – |  | 87.9 | -0.17 | [-0.57, +0.12] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 0.0 | 76.5 | -4.57 | [-5.95, -3.54] | account stop and trim | – |  | 88.0 | -0.35 | [-0.82, -0.02] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | 0.0 | 80.9 | -0.13 | [-0.45, +0.13] | account stop and trim | – |  | 89.1 | -1.42 | [-2.38, -0.70] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 0.0 | 80.8 | -0.25 | [-0.72, +0.16] | account stop and trim | – |  | 89.1 | -1.40 | [-2.40, -0.69] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 0.0 | 80.8 | -0.27 | [-0.87, +0.24] | account stop and trim | – |  | 88.9 | -1.21 | [-2.05, -0.49] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | 0.0 | 79.9 | -1.16 | [-1.92, -0.47] | account stop and trim | – |  | 88.9 | -1.21 | [-1.96, -0.52] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 0.0 | 79.3 | -1.74 | [-2.59, -1.03] | account stop and trim | – |  | 88.6 | -0.94 | [-1.65, -0.25] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 0.0 | 78.2 | -2.90 | [-3.75, -2.05] | account stop and trim | – |  | 88.5 | -0.80 | [-1.57, -0.19] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | 0.0 | 76.4 | -4.69 | [-5.98, -3.62] | account stop and trim | – |  | 87.9 | -0.21 | [-0.66, +0.14] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | 0.0 | 76.3 | -4.77 | [-6.16, -3.68] | account stop and trim | – |  | 87.9 | -0.26 | [-0.67, +0.04] | leverage cap and trim | – |  | no |

## Test at equal notional refused: refused orders return at once

Differences in points, positive = the gate is better (more liquidations avoided, less collateral lost). "Rule" is the best rule family at the gate's cost.

| Gate | Level | Notional refused (%) | Liq. avoided | vs best rule | interval | rule | vs random | interval | Coll. lost | vs best rule | interval | rule | vs random | interval | Passes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Tree gate | 0.03 | 0.0 | -0.6 | -81.65 | [-82.87, -0.62] | trim | +5.38 | [-0.66, +6.62] | 100.0 | -10.89 | [-15.17, +0.02] | trim | +0.23 | [-0.02, +0.47] | no |
| Tree gate | 0.06 | 0.0 | -0.9 | -81.97 | [-83.12, -0.67] | trim | +4.86 | [-1.15, +6.35] | 100.0 | -10.89 | [-14.72, +0.05] | trim | +0.24 | [-0.03, +0.55] | no |
| Tree gate | 0.1 | 0.0 | -2.0 | -83.03 | [-84.30, -1.78] | trim | +1.27 | [-2.26, +6.20] | 99.9 | -10.83 | [-14.83, +0.12] | trim | +0.37 | [-0.02, +0.68] | no |
| Tree gate | 0.15 | 0.0 | -3.1 | -84.20 | [-85.69, -2.49] | trim | -0.42 | [-3.06, +5.22] | 99.8 | -10.75 | [-14.80, +0.35] | trim | +0.47 | [+0.05, +0.77] | no |
| Tree gate | 0.22 | -0.0 | -4.6 | -4.61 | [-86.85, -3.77] | trim | +1.33 | [-4.97, +3.84] | 99.7 | +0.13 | [-0.52, +0.64] | leverage cap | +0.57 | [+0.09, +1.01] | no |
| Tree gate | 0.3 | 0.0 | -5.7 | -86.80 | [-88.53, -5.34] | trim | -3.02 | [-6.02, +2.98] | 99.8 | -10.66 | [-14.49, +0.45] | trim | +0.56 | [-0.15, +1.02] | no |
| Tree gate | 0.45 | 0.0 | -7.2 | -88.23 | [-90.29, -7.98] | trim | -4.46 | [-5.65, +1.27] | 99.5 | -10.41 | [-14.35, +0.23] | trim | +0.81 | [+0.14, +1.29] | no |
| Tree gate | 0.6 | -0.0 | -7.9 | -7.87 | [-90.12, -6.75] | trim | -1.93 | [-7.82, +0.53] | 100.1 | -0.26 | [-1.13, +0.47] | leverage cap | +0.21 | [-0.90, +1.08] | no |
| Position-only gate | 0.03 | 0.0 | -0.8 | -81.82 | [-82.98, -0.42] | trim | +6.68 | [-0.92, +6.69] | 100.0 | -10.88 | [-13.73, +0.07] | trim | +0.17 | [-0.03, +0.56] | no |
| Position-only gate | 0.06 | 0.0 | -1.2 | -82.22 | [-83.58, -0.97] | trim | +1.56 | [-1.24, +7.07] | 100.1 | -10.99 | [-14.92, +0.05] | trim | +0.23 | [-0.45, +0.67] | no |
| Position-only gate | 0.1 | -0.0 | -2.1 | -2.07 | [-84.36, -1.53] | trim | +3.87 | [-2.17, +6.22] | 100.0 | -0.13 | [-0.77, +0.35] | leverage cap | +0.30 | [-0.40, +0.79] | no |
| Position-only gate | 0.15 | 0.0 | -3.5 | -84.54 | [-86.15, -83.06] | trim | -0.77 | [-2.49, +4.95] | 100.1 | -10.99 | [-14.97, -6.81] | trim | +0.23 | [-0.40, +0.72] | no |
| Position-only gate | 0.22 | 0.0 | -4.6 | -85.66 | [-87.41, -4.18] | trim | -1.88 | [-4.56, +3.84] | 99.9 | -10.80 | [-14.74, +0.30] | trim | +0.42 | [-0.31, +0.91] | no |
| Position-only gate | 0.3 | 0.0 | -5.8 | -86.88 | [-88.76, -5.17] | trim | -3.10 | [-5.55, +2.92] | 99.6 | -10.47 | [-14.33, +0.70] | trim | +0.75 | [+0.09, +1.23] | no |
| Position-only gate | 0.45 | -0.0 | -7.2 | -7.22 | [-90.25, -6.22] | trim | -1.28 | [-7.66, +1.28] | 99.6 | +0.24 | [-0.50, +0.78] | leverage cap | +0.67 | [-0.00, +1.19] | no |
| Position-only gate | 0.6 | 0.0 | -7.9 | -88.97 | [-90.83, -7.07] | trim | -5.19 | [-7.90, +0.68] | 100.3 | -11.21 | [-15.41, +0.41] | trim | +0.01 | [-1.15, +1.01] | no |
| Barrier gate | 0.03 | 0.0 | -0.7 | -81.72 | [-82.91, -0.59] | trim | +5.57 | [-0.77, +6.62] | 100.0 | -10.87 | [-15.18, +0.04] | trim | +0.24 | [-0.01, +0.48] | no |
| Barrier gate | 0.06 | -0.0 | -1.0 | -1.04 | [-83.14, -0.75] | trim | +4.90 | [-1.07, +7.41] | 99.9 | -0.01 | [-0.46, +0.15] | leverage cap | +0.40 | [+0.02, +0.74] | no |
| Barrier gate | 0.1 | -0.0 | -2.0 | -2.04 | [-83.83, -1.45] | trim | +3.90 | [-2.22, +6.43] | 99.8 | +0.08 | [-0.52, +0.31] | leverage cap | +0.51 | [+0.09, +0.84] | no |
| Barrier gate | 0.15 | 0.0 | -3.2 | -84.24 | [-85.83, -82.82] | trim | -0.46 | [-1.47, +5.22] | 99.7 | -10.61 | [-14.68, -7.00] | trim | +0.61 | [+0.07, +0.98] | no |
| Barrier gate | 0.22 | 0.0 | -4.3 | -85.40 | [-87.12, -3.78] | trim | -1.63 | [-4.25, +3.93] | 99.9 | -10.77 | [-14.44, +0.40] | trim | +0.45 | [-0.28, +0.97] | no |
| Barrier gate | 0.3 | 0.0 | -5.5 | -86.59 | [-88.44, -4.92] | trim | -2.82 | [-5.16, +3.23] | 99.6 | -10.52 | [-14.32, +0.55] | trim | +0.70 | [+0.01, +1.20] | no |
| Barrier gate | 0.45 | 0.0 | -7.2 | -88.29 | [-90.33, -7.67] | trim | -4.52 | [-6.47, +1.20] | 100.0 | -10.89 | [-15.03, +0.15] | trim | +0.33 | [-0.59, +1.08] | no |
| Barrier gate | 0.6 | 0.0 | -7.7 | -88.80 | [-90.90, -8.30] | trim | -5.03 | [-6.27, +0.79] | 100.6 | -11.49 | [-15.66, -0.51] | trim | -0.27 | [-1.50, +0.65] | no |
| Logistic gate | 0.03 | -0.0 | -0.5 | -0.50 | [-82.14, -0.18] | trim | +5.44 | [-0.66, +6.36] | 100.0 | -0.05 | [-0.50, +0.07] | leverage cap | +0.32 | [+0.01, +0.54] | no |
| Logistic gate | 0.06 | -0.0 | -1.2 | -1.17 | [-83.30, -0.71] | trim | +4.77 | [-1.31, +6.54] | 99.9 | +0.07 | [-0.40, +0.19] | leverage cap | +0.40 | [+0.05, +0.72] | no |
| Logistic gate | 0.1 | 0.0 | -2.0 | -83.03 | [-84.41, -2.00] | trim | +0.75 | [-1.77, +6.61] | 99.9 | -10.79 | [-14.80, +0.13] | trim | +0.43 | [+0.00, +0.75] | no |
| Logistic gate | 0.15 | 0.0 | -3.4 | -84.46 | [-86.06, -83.09] | trim | -0.68 | [-1.85, +5.01] | 100.0 | -10.88 | [-14.83, -6.98] | trim | +0.33 | [-0.31, +0.77] | no |
| Logistic gate | 0.22 | 0.0 | -4.5 | -85.51 | [-87.07, -3.88] | trim | -1.73 | [-4.44, +4.12] | 99.8 | -10.68 | [-14.22, +0.61] | trim | +0.54 | [-0.18, +1.13] | no |
| Logistic gate | 0.3 | 0.0 | -5.6 | -86.63 | [-88.26, -5.01] | trim | -2.85 | [-5.08, +3.27] | 99.7 | -10.56 | [-14.34, +0.72] | trim | +0.66 | [-0.04, +1.26] | no |
| Logistic gate | 0.45 | 0.0 | -7.1 | -88.13 | [-90.12, -7.15] | trim | -4.35 | [-6.75, +1.42] | 99.7 | -10.58 | [-14.49, +0.46] | trim | +0.64 | [-0.06, +1.09] | no |
| Logistic gate | 0.6 | 0.0 | -7.7 | -88.74 | [-90.61, -7.85] | trim | -4.96 | [-7.19, +0.86] | 100.6 | -11.52 | [-15.65, -0.36] | trim | -0.30 | [-1.68, +0.57] | no |
| Half-loss gate | 0.03 | 0.0 | -0.3 | -81.39 | [-82.50, -0.14] | trim | +3.13 | [-0.52, +5.64] | 99.9 | -10.84 | [-14.69, +0.18] | trim | +0.13 | [-0.03, +0.43] | no |
| Half-loss gate | 0.06 | 0.0 | -0.8 | -81.87 | [-83.10, -0.58] | trim | +4.01 | [-0.94, +7.09] | 99.9 | -10.84 | [-15.08, +0.11] | trim | +0.31 | [-0.04, +0.58] | no |
| Half-loss gate | 0.1 | 0.0 | -1.4 | -82.45 | [-83.76, -1.08] | trim | +3.08 | [-1.64, +6.32] | 99.9 | -10.84 | [-14.73, +0.18] | trim | +0.32 | [-0.09, +0.59] | no |
| Half-loss gate | 0.15 | -0.0 | -2.6 | -2.58 | [-84.55, -1.86] | trim | +3.36 | [-2.86, +5.84] | 99.8 | -0.00 | [-0.70, +0.53] | leverage cap | +0.47 | [-0.00, +0.86] | no |
| Half-loss gate | 0.22 | -0.0 | -3.4 | -3.44 | [-85.37, -2.75] | trim | +2.50 | [-3.70, +4.93] | 100.2 | -0.33 | [-1.01, +0.16] | leverage cap | +0.10 | [-0.60, +0.59] | no |
| Half-loss gate | 0.3 | -0.0 | -4.7 | -4.68 | [-86.91, -3.91] | trim | +1.26 | [-4.91, +3.52] | 100.2 | -0.31 | [-1.05, +0.26] | leverage cap | +0.12 | [-0.61, +0.65] | no |
| Half-loss gate | 0.45 | 0.0 | -6.9 | -87.98 | [-89.78, -6.13] | trim | -4.20 | [-7.28, +1.62] | 100.2 | -11.09 | [-15.04, +0.43] | trim | +0.13 | [-0.98, +0.76] | no |
| Half-loss gate | 0.6 | 0.0 | -8.1 | -89.16 | [-91.11, -7.36] | trim | -5.38 | [-8.13, +0.24] | 100.4 | -11.31 | [-15.29, +0.17] | trim | -0.09 | [-1.36, +0.69] | no |
| g1 and trim | 0.03 | 0.0 | 81.0 | -0.05 | [-0.48, +0.30] | account stop and trim | – |  | 89.1 | +0.01 | [-0.41, +0.03] | leverage cap and trim | – |  | no |
| g1 and trim | 0.06 | 0.0 | 80.8 | -0.21 | [-0.76, +0.24] | account stop and trim | – |  | 89.1 | -0.02 | [-0.68, +0.06] | leverage cap and trim | – |  | no |
| g1 and trim | 0.1 | -0.0 | 80.3 | -0.76 | [-1.46, -0.25] | account stop and trim | – |  | 88.9 | +0.04 | [-0.88, +0.37] | leverage cap and trim | – |  | no |
| g1 and trim | 0.15 | -0.0 | 79.5 | -1.60 | [-2.42, -1.00] | account stop and trim | – |  | 88.9 | -0.82 | [-1.46, +0.26] | leverage cap and trim | – |  | no |
| g1 and trim | 0.22 | -0.0 | 78.1 | -3.00 | [-4.03, -2.27] | account stop and trim | – |  | 88.6 | +0.26 | [-0.93, +0.59] | leverage cap and trim | – |  | no |
| g1 and trim | 0.3 | -0.0 | 76.6 | -4.42 | [-5.68, -3.53] | account stop and trim | – |  | 88.3 | +0.24 | [-0.64, +0.94] | leverage cap and trim | – |  | no |
| g1 and trim | 0.45 | 0.0 | 75.9 | -5.15 | [-6.43, -4.17] | account stop and trim | – |  | 87.7 | +0.88 | [-0.23, +1.40] | leverage cap and trim | – |  | no |
| g1 and trim | 0.6 | -0.0 | 76.1 | -4.91 | [-6.17, -3.86] | account stop and trim | – |  | 87.7 | +0.92 | [-0.33, +1.41] | leverage cap and trim | – |  | no |
| g3 and trim | 0.03 | 0.0 | 80.9 | -0.14 | [-0.50, +0.14] | account stop and trim | – |  | 89.0 | +0.04 | [-0.66, +0.14] | leverage cap and trim | – |  | no |
| g3 and trim | 0.06 | -0.0 | 80.7 | -0.40 | [-0.88, -0.00] | account stop and trim | – |  | 88.9 | +0.01 | [-0.91, +0.30] | leverage cap and trim | – |  | no |
| g3 and trim | 0.1 | -0.0 | 80.2 | -0.84 | [-1.52, -0.24] | account stop and trim | – |  | 88.8 | +0.07 | [-1.10, +0.40] | leverage cap and trim | – |  | no |
| g3 and trim | 0.15 | 0.0 | 79.2 | -1.87 | [-2.71, -1.08] | account stop and trim | – |  | 88.7 | -0.61 | [-1.09, +0.29] | leverage cap and trim | – |  | no |
| g3 and trim | 0.22 | 0.0 | 78.1 | -2.97 | [-4.02, -2.14] | account stop and trim | – |  | 88.5 | +0.02 | [-0.85, +0.70] | leverage cap and trim | – |  | no |
| g3 and trim | 0.3 | -0.0 | 76.9 | -4.18 | [-5.44, -3.26] | account stop and trim | – |  | 88.0 | +1.07 | [-0.33, +1.32] | leverage cap and trim | – |  | no |
| g3 and trim | 0.45 | 0.0 | 76.1 | -5.00 | [-6.30, -4.06] | account stop and trim | – |  | 87.9 | +0.67 | [-0.62, +1.38] | leverage cap and trim | – |  | no |
| g3 and trim | 0.6 | 0.0 | 76.5 | -4.57 | [-5.95, -3.54] | account stop and trim | – |  | 88.0 | +0.49 | [-1.05, +1.20] | leverage cap and trim | – |  | no |
| g5 and trim | 0.03 | -0.0 | 80.9 | -0.13 | [-0.45, +0.13] | account stop and trim | – |  | 89.1 | -0.03 | [-0.32, +0.01] | leverage cap and trim | – |  | no |
| g5 and trim | 0.06 | 0.0 | 80.8 | -0.25 | [-0.72, +0.16] | account stop and trim | – |  | 89.1 | -0.06 | [-0.88, +0.02] | leverage cap and trim | – |  | no |
| g5 and trim | 0.1 | 0.0 | 80.8 | -0.27 | [-0.87, +0.24] | account stop and trim | – |  | 88.9 | -0.21 | [-0.89, +0.24] | leverage cap and trim | – |  | no |
| g5 and trim | 0.15 | -0.0 | 79.9 | -1.16 | [-1.92, -0.47] | account stop and trim | – |  | 88.9 | +0.13 | [-0.63, +0.47] | leverage cap and trim | – |  | no |
| g5 and trim | 0.22 | 0.0 | 79.3 | -1.74 | [-2.59, -1.03] | account stop and trim | – |  | 88.6 | +0.08 | [-0.93, +0.61] | leverage cap and trim | – |  | no |
| g5 and trim | 0.3 | 0.0 | 78.2 | -2.90 | [-3.75, -2.05] | account stop and trim | – |  | 88.5 | -0.15 | [-0.75, +0.90] | leverage cap and trim | – |  | no |
| g5 and trim | 0.45 | -0.0 | 76.4 | -4.69 | [-5.98, -3.62] | account stop and trim | – |  | 87.9 | +1.04 | [-0.38, +1.53] | leverage cap and trim | – |  | no |
| g5 and trim | 0.6 | -0.0 | 76.3 | -4.77 | [-6.16, -3.68] | account stop and trim | – |  | 87.9 | +0.69 | [-0.62, +1.26] | leverage cap and trim | – |  | no |

## Brackets: each policy under refused orders that vanish / return as GMX traders did / return at once

| Policy | Liq. avoided (vanish / emp / now) | Coll. lost | Exposure removed | Orders refused | Notional refused | Refusals resubmitted (emp) | Resubmissions admitted (emp) |
|---|---|---|---|---|---|---|---|
| R0 | 0.0 / 0.0 / 0.0 | 100.0 / 100.0 / 100.0 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | – | – |
| mon_m5_15 | 81.1 / 81.1 / 81.1 | 89.1 / 89.1 / 89.1 | 6.4 / 6.4 / 6.4 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | – | – |
| cap_N100 | 0.0 / 0.0 / -0.0 | 100.0 / 100.0 / 100.0 | 0.0 / 0.0 / 0.0 | 0.1 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | 45.0 | 22.8 |
| cap_N75 | 10.0 / 9.7 / -2.1 | 100.0 / 100.0 / 99.9 | -0.2 / -0.2 / 0.0 | 11.7 / 11.7 / 0.0 | 2.5 / 2.4 / 0.0 | 47.8 | 40.0 |
| cap_N60 | 18.1 / 17.9 / -2.2 | 99.5 / 99.5 / 99.9 | -0.3 / -0.3 / -0.0 | 16.2 / 16.1 / 0.0 | 5.2 / 5.1 / -0.0 | 53.2 | 18.3 |
| cap_N50 | 24.3 / 24.0 / -2.4 | 98.8 / 98.9 / 99.9 | -0.3 / -0.3 / -0.0 | 18.5 / 18.5 / 0.0 | 7.6 / 7.4 / 0.0 | 52.3 | 21.0 |
| cap_N40 | 35.2 / 34.9 / -3.9 | 96.9 / 96.9 / 99.7 | -0.4 / -0.4 / -0.0 | 28.1 / 28.0 / 0.0 | 11.9 / 11.7 / 0.0 | 53.2 | 19.0 |
| cap_N30 | 47.1 / 46.8 / -4.3 | 93.4 / 93.4 / 99.7 | -0.0 / -0.1 / -0.0 | 32.9 / 32.9 / 0.0 | 17.5 / 17.4 / 0.0 | 52.5 | 21.3 |
| cap_N25 | 55.9 / 55.5 / -4.3 | 90.8 / 90.9 / 99.5 | 0.8 / 0.7 / -0.1 | 36.1 / 36.1 / 0.0 | 21.6 / 21.3 / 0.0 | 52.4 | 21.9 |
| cap_N20 | 63.4 / 62.9 / -5.6 | 87.5 / 87.7 / 99.5 | 1.9 / 1.8 / -0.1 | 44.8 / 44.8 / 0.0 | 26.3 / 26.0 / 0.0 | 52.6 | 21.2 |
| cap_N17 | 73.6 / 72.8 / -6.0 | 84.0 / 84.4 / 99.3 | 2.8 / 2.6 / -0.2 | 49.2 / 49.3 / 0.0 | 31.2 / 30.8 / 0.0 | 50.1 | 31.1 |
| cap_N15 | 76.5 / 76.0 / -6.1 | 82.0 / 82.1 / 99.4 | 3.9 / 3.6 / -0.2 | 51.6 / 51.7 / 0.0 | 33.4 / 33.2 / 0.0 | 52.2 | 22.9 |
| cap_N12 | 83.3 / 82.9 / -6.7 | 76.4 / 76.8 / 99.4 | 7.3 / 7.0 / -0.1 | 58.5 / 58.6 / 0.0 | 40.0 / 39.7 / 0.0 | 52.1 | 23.1 |
| cap_N10 | 86.6 / 86.2 / -7.1 | 71.6 / 72.0 / 99.4 | 11.0 / 10.5 / -0.1 | 62.4 / 62.5 / 0.0 | 44.8 / 44.4 / 0.0 | 52.7 | 20.8 |
| cap_N7 | 95.4 / 95.2 / -7.7 | 60.0 / 60.6 / 99.8 | 23.1 / 22.0 / -0.2 | 74.7 / 74.8 / 0.0 | 57.0 / 56.4 / -0.0 | 51.8 | 24.4 |
| cap_N5 | 97.0 / 97.0 / -8.3 | 49.7 / 50.1 / 100.0 | 34.9 / 34.2 / -0.2 | 79.2 / 79.3 / 0.0 | 65.5 / 65.2 / 0.0 | 55.3 | 12.2 |
| capmon_N100 | 81.1 / 81.1 / 81.0 | 89.1 / 89.1 / 89.1 | 6.4 / 6.4 / 6.4 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 | 44.3 | 0.0 |
| capmon_N75 | 88.0 / 87.8 / 79.5 | 88.7 / 88.8 / 89.1 | 6.3 / 6.3 / 6.4 | 10.3 / 9.1 / 0.0 | 2.3 / 1.9 / 0.0 | 49.1 | 52.9 |
| capmon_N60 | 90.2 / 90.1 / 79.7 | 88.3 / 88.4 / 88.9 | 6.3 / 6.3 / 6.4 | 14.0 / 12.6 / 0.0 | 4.8 / 4.1 / -0.0 | 53.6 | 33.1 |
| capmon_N50 | 91.1 / 91.0 / 80.0 | 88.0 / 88.1 / 88.9 | 6.2 / 6.2 / 6.4 | 16.0 / 15.1 / 0.0 | 6.9 / 6.2 / 0.0 | 50.6 | 36.5 |
| capmon_N40 | 91.8 / 91.7 / 78.6 | 87.3 / 87.4 / 88.8 | 6.2 / 6.2 / 6.4 | 24.6 / 23.2 / 0.0 | 11.0 / 10.1 / -0.0 | 51.5 | 34.6 |
| capmon_N30 | 92.0 / 92.0 / 78.1 | 86.3 / 86.4 / 88.6 | 6.2 / 6.2 / 6.4 | 29.6 / 28.8 / 0.0 | 16.4 / 15.6 / -0.0 | 49.4 | 37.5 |
| capmon_N25 | 92.1 / 92.1 / 77.8 | 85.6 / 85.7 / 88.5 | 6.3 / 6.2 / 6.4 | 33.4 / 32.8 / 0.0 | 20.6 / 19.9 / 0.0 | 49.9 | 33.8 |
| capmon_N20 | 92.3 / 92.3 / 76.6 | 84.8 / 84.8 / 88.4 | 6.4 / 6.3 / 6.4 | 42.8 / 42.5 / 0.0 | 25.8 / 25.3 / 0.0 | 51.6 | 25.9 |
| capmon_N17 | 93.1 / 93.0 / 76.4 | 82.9 / 83.1 / 88.2 | 6.9 / 6.8 / 6.4 | 48.4 / 48.4 / 0.0 | 30.9 / 30.4 / 0.0 | 49.9 | 31.7 |
| capmon_N15 | 93.2 / 93.1 / 76.2 | 81.6 / 81.8 / 88.1 | 7.5 / 7.3 / 6.4 | 51.1 / 51.1 / 0.0 | 33.3 / 33.0 / 0.0 | 52.1 | 23.3 |
| capmon_N12 | 94.3 / 94.2 / 75.6 | 76.8 / 77.3 / 87.8 | 9.3 / 9.0 / 6.3 | 58.4 / 58.4 / 0.0 | 39.9 / 39.6 / 0.0 | 52.0 | 23.1 |
| capmon_N10 | 95.0 / 94.9 / 75.3 | 72.3 / 72.7 / 87.8 | 11.3 / 11.1 / 6.3 | 62.3 / 62.4 / 0.0 | 44.7 / 44.3 / 0.0 | 52.7 | 20.7 |
| capmon_N7 | 98.2 / 98.1 / 75.9 | 59.9 / 60.5 / 87.6 | 23.3 / 22.3 / 6.2 | 74.7 / 74.7 / 0.0 | 57.0 / 56.4 / -0.0 | 51.8 | 24.4 |
| capmon_N5 | 98.5 / 98.5 / 75.6 | 49.8 / 50.2 / 87.7 | 34.6 / 33.9 / 6.2 | 79.2 / 79.3 / 0.0 | 65.5 / 65.2 / 0.0 | 55.3 | 12.2 |
| acct_phi25 | 84.5 / 84.5 / 84.5 | 49.3 / 49.3 / 49.3 | 63.3 / 63.3 / 63.3 | 42.9 / 42.9 / 42.9 | 49.6 / 49.6 / 49.6 | – | – |
| acct_phi50 | 56.5 / 56.5 / 56.5 | 74.3 / 74.3 / 74.3 | 35.5 / 35.5 / 35.5 | 23.4 / 23.4 / 23.4 | 23.9 / 23.9 / 23.9 | – | – |
| acctmon_phi25 | 94.0 / 94.0 / 94.0 | 49.4 / 49.4 / 49.4 | 63.5 / 63.5 / 63.5 | 37.5 / 37.5 / 37.5 | 42.5 / 42.5 / 42.5 | – | – |
| acctmon_phi50 | 86.2 / 86.2 / 86.2 | 74.3 / 74.3 / 74.3 | 33.5 / 33.5 / 33.5 | 12.1 / 12.1 / 12.1 | 9.9 / 9.9 / 9.9 | – | – |
| g1_q0.03 | 5.0 / 3.4 / -0.6 | 100.1 / 100.0 / 100.0 | 0.1 / 0.1 / -0.0 | 4.2 / 3.7 / 0.0 | 0.4 / 0.3 / 0.0 | 48.1 | 58.7 |
| g1_q0.06 | 12.2 / 9.5 / -0.9 | 100.2 / 100.3 / 100.0 | 0.1 / 0.1 / 0.0 | 9.6 / 8.8 / 0.0 | 1.7 / 1.5 / 0.0 | 47.5 | 53.4 |
| g1_q0.1 | 23.7 / 20.0 / -2.0 | 99.5 / 99.7 / 99.9 | 0.1 / 0.1 / 0.0 | 16.5 / 15.4 / 0.0 | 4.0 / 3.6 / 0.0 | 48.8 | 46.3 |
| g1_q0.15 | 37.8 / 33.8 / -3.1 | 97.8 / 98.0 / 99.8 | 0.5 / 0.4 / -0.0 | 25.0 / 23.9 / 0.0 | 8.2 / 7.7 / 0.0 | 49.6 | 39.8 |
| g1_q0.22 | 54.9 / 52.3 / -4.6 | 94.4 / 94.7 / 99.7 | 1.5 / 1.3 / -0.0 | 36.5 / 35.8 / 0.0 | 16.9 / 16.3 / -0.0 | 50.1 | 34.4 |
| g1_q0.3 | 71.8 / 70.5 / -5.7 | 85.2 / 85.8 / 99.8 | 3.7 / 3.5 / -0.1 | 49.6 / 49.1 / 0.0 | 29.4 / 28.7 / 0.0 | 50.7 | 31.1 |
| g1_q0.45 | 90.2 / 89.7 / -7.2 | 67.4 / 68.2 / 99.5 | 16.4 / 15.9 / -0.1 | 67.8 / 67.4 / 0.0 | 48.6 / 47.9 / 0.0 | 52.2 | 24.1 |
| g1_q0.6 | 96.8 / 96.5 / -7.9 | 51.2 / 52.3 / 100.1 | 35.5 / 34.9 / -0.2 | 80.5 / 80.3 / 0.0 | 63.6 / 63.0 / -0.0 | 54.2 | 16.5 |
| g2_q0.03 | 6.4 / 5.9 / -0.8 | 99.9 / 100.0 / 100.0 | 0.1 / 0.1 / 0.0 | 8.2 / 7.9 / 0.0 | 1.0 / 0.9 / 0.0 | 56.7 | 14.1 |
| g2_q0.06 | 13.0 / 12.5 / -1.2 | 100.1 / 100.2 / 100.1 | 0.4 / 0.3 / 0.0 | 13.6 / 13.2 / 0.0 | 2.2 / 2.1 / 0.0 | 57.1 | 10.0 |
| g2_q0.1 | 22.8 / 22.1 / -2.1 | 99.8 / 99.9 / 100.0 | 0.6 / 0.4 / 0.0 | 21.1 / 20.7 / 0.0 | 4.9 / 4.7 / -0.0 | 57.6 | 7.5 |
| g2_q0.15 | 36.9 / 36.2 / -3.5 | 97.5 / 97.7 / 100.1 | 0.6 / 0.5 / 0.0 | 29.5 / 29.2 / 0.0 | 10.0 / 9.9 / 0.0 | 57.7 | 6.0 |
| g2_q0.22 | 57.8 / 57.5 / -4.6 | 90.8 / 91.2 / 99.9 | 1.6 / 1.4 / -0.1 | 42.4 / 42.1 / 0.0 | 20.6 / 20.4 / 0.0 | 57.8 | 4.7 |
| g2_q0.3 | 74.1 / 74.0 / -5.8 | 82.8 / 82.7 / 99.6 | 4.7 / 4.4 / -0.0 | 54.5 / 54.3 / 0.0 | 32.1 / 32.0 / 0.0 | 58.1 | 4.0 |
| g2_q0.45 | 90.9 / 90.7 / -7.2 | 63.9 / 64.2 / 99.6 | 18.0 / 17.7 / -0.1 | 71.7 / 71.5 / 0.0 | 53.1 / 52.9 / -0.0 | 58.2 | 3.4 |
| g2_q0.6 | 96.9 / 96.9 / -7.9 | 44.3 / 44.4 / 100.3 | 37.7 / 37.5 / -0.5 | 86.6 / 86.5 / 0.0 | 68.9 / 68.8 / 0.0 | 58.9 | 1.1 |
| g3_q0.03 | 3.7 / 3.0 / -0.7 | 100.0 / 100.0 / 100.0 | -0.1 / -0.1 / 0.0 | 4.5 / 3.9 / 0.0 | 1.1 / 1.0 / 0.0 | 48.6 | 57.1 |
| g3_q0.06 | 8.6 / 7.6 / -1.0 | 99.8 / 99.9 / 99.9 | -0.1 / -0.1 / -0.0 | 9.0 / 8.3 / 0.0 | 2.7 / 2.5 / -0.0 | 47.1 | 55.8 |
| g3_q0.1 | 18.4 / 16.9 / -2.0 | 98.9 / 99.0 / 99.8 | -0.3 / -0.4 / -0.0 | 15.6 / 15.0 / 0.0 | 6.2 / 5.7 / -0.0 | 46.5 | 53.0 |
| g3_q0.15 | 32.3 / 30.7 / -3.2 | 96.2 / 96.3 / 99.7 | -0.3 / -0.4 / -0.1 | 23.9 / 23.4 / 0.0 | 11.7 / 11.1 / 0.0 | 47.0 | 48.3 |
| g3_q0.22 | 51.2 / 49.7 / -4.3 | 90.9 / 91.8 / 99.9 | 0.5 / 0.4 / 0.0 | 35.2 / 34.8 / 0.0 | 20.7 / 20.0 / 0.0 | 48.0 | 41.4 |
| g3_q0.3 | 69.9 / 68.8 / -5.5 | 82.7 / 83.4 / 99.6 | 4.0 / 3.8 / -0.1 | 48.5 / 48.2 / 0.0 | 32.2 / 31.6 / 0.0 | 49.4 | 34.9 |
| g3_q0.45 | 89.3 / 88.8 / -7.2 | 63.6 / 64.2 / 100.0 | 18.2 / 17.7 / -0.2 | 68.9 / 68.8 / 0.0 | 53.8 / 53.2 / 0.0 | 51.7 | 25.5 |
| g3_q0.6 | 96.8 / 96.6 / -7.7 | 42.4 / 43.0 / 100.6 | 40.7 / 39.5 / -0.4 | 82.4 / 82.4 / 0.0 | 71.5 / 71.0 / 0.0 | 53.8 | 17.5 |
| g4_q0.03 | 7.6 / 6.1 / -0.5 | 100.0 / 100.0 / 100.0 | 0.0 / 0.0 / 0.0 | 6.8 / 6.5 / 0.0 | 1.0 / 1.0 / -0.0 | 58.7 | 10.7 |
| g4_q0.06 | 16.0 / 13.8 / -1.2 | 99.5 / 99.6 / 99.9 | -0.0 / -0.0 / -0.0 | 12.3 / 11.9 / 0.0 | 2.8 / 2.7 / -0.0 | 58.0 | 8.7 |
| g4_q0.1 | 26.9 / 23.9 / -2.0 | 99.1 / 99.2 / 99.9 | 0.2 / 0.1 / 0.0 | 19.2 / 18.6 / 0.0 | 5.9 / 5.6 / 0.0 | 58.2 | 7.5 |
| g4_q0.15 | 41.8 / 38.4 / -3.4 | 97.5 / 97.7 / 100.0 | 0.6 / 0.5 / 0.0 | 27.9 / 27.2 / 0.0 | 11.2 / 10.8 / 0.0 | 58.4 | 6.0 |
| g4_q0.22 | 60.5 / 58.6 / -4.5 | 91.1 / 91.2 / 99.8 | 2.1 / 2.0 / -0.1 | 40.2 / 39.7 / 0.0 | 21.1 / 20.9 / 0.0 | 58.5 | 3.8 |
| g4_q0.3 | 76.4 / 76.0 / -5.6 | 81.8 / 81.9 / 99.7 | 5.1 / 5.0 / 0.0 | 52.4 / 52.1 / 0.0 | 32.1 / 32.0 / 0.0 | 58.6 | 2.8 |
| g4_q0.45 | 91.3 / 91.2 / -7.1 | 63.5 / 63.6 / 99.7 | 18.6 / 18.4 / -0.1 | 71.0 / 70.8 / 0.0 | 52.7 / 52.5 / 0.0 | 58.6 | 2.4 |
| g4_q0.6 | 96.7 / 96.7 / -7.7 | 45.4 / 45.5 / 100.6 | 42.2 / 42.0 / -0.4 | 84.0 / 83.9 / 0.0 | 68.4 / 68.3 / 0.0 | 58.9 | 1.3 |
| g5_q0.03 | 4.1 / 2.5 / -0.3 | 99.6 / 99.7 / 99.9 | 0.2 / 0.2 / 0.0 | 2.9 / 2.4 / 0.0 | 0.7 / 0.5 / 0.0 | 50.0 | 61.5 |
| g5_q0.06 | 10.5 / 7.1 / -0.8 | 99.1 / 99.2 / 99.9 | 0.5 / 0.4 / 0.0 | 7.8 / 6.8 / 0.0 | 1.9 / 1.6 / 0.0 | 50.0 | 53.2 |
| g5_q0.1 | 21.2 / 16.2 / -1.4 | 97.6 / 97.9 / 99.9 | 1.4 / 1.2 / 0.0 | 15.1 / 13.6 / 0.0 | 4.9 / 4.4 / 0.0 | 49.9 | 48.0 |
| g5_q0.15 | 34.3 / 27.8 / -2.6 | 94.9 / 95.6 / 99.8 | 3.4 / 2.8 / 0.1 | 23.7 / 21.8 / 0.0 | 9.3 / 8.5 / -0.0 | 50.7 | 42.5 |
| g5_q0.22 | 51.8 / 44.3 / -3.4 | 91.4 / 92.0 / 100.2 | 6.1 / 5.4 / 0.1 | 35.2 / 33.0 / 0.0 | 15.9 / 14.8 / -0.0 | 51.5 | 37.1 |
| g5_q0.3 | 68.9 / 61.5 / -4.7 | 82.4 / 83.9 / 100.2 | 9.7 / 8.6 / -0.0 | 48.3 / 46.1 / 0.0 | 25.3 / 24.1 / -0.0 | 52.0 | 32.2 |
| g5_q0.45 | 90.2 / 83.3 / -6.9 | 61.4 / 62.6 / 100.2 | 24.2 / 23.3 / -0.2 | 70.8 / 69.3 / 0.0 | 49.0 / 47.6 / 0.0 | 53.3 | 23.1 |
| g5_q0.6 | 97.7 / 95.0 / -8.1 | 36.0 / 36.9 / 100.4 | 53.0 / 51.6 / -0.3 | 87.5 / 87.1 / 0.0 | 74.9 / 74.3 / 0.0 | 55.3 | 13.1 |
| g1mon_q0.03 | 84.7 / 84.1 / 81.0 | 89.0 / 89.0 / 89.1 | 6.4 / 6.4 / 6.4 | 3.9 / 3.2 / 0.0 | 0.4 / 0.3 / 0.0 | 48.5 | 67.3 |
| g1mon_q0.06 | 87.8 / 87.0 / 80.8 | 88.8 / 88.9 / 89.1 | 6.3 / 6.3 / 6.4 | 8.5 / 7.3 / 0.0 | 1.5 / 1.2 / 0.0 | 47.1 | 64.3 |
| g1mon_q0.1 | 90.4 / 89.3 / 80.3 | 88.4 / 88.5 / 88.9 | 6.3 / 6.3 / 6.4 | 14.3 / 12.7 / 0.0 | 3.5 / 3.1 / -0.0 | 47.5 | 58.7 |
| g1mon_q0.15 | 91.8 / 90.5 / 79.5 | 87.7 / 87.9 / 88.9 | 6.2 / 6.2 / 6.4 | 21.7 / 20.1 / 0.0 | 7.3 / 6.6 / -0.0 | 48.0 | 52.1 |
| g1mon_q0.22 | 92.3 / 91.7 / 78.1 | 86.1 / 86.3 / 88.6 | 6.3 / 6.3 / 6.4 | 33.2 / 31.9 / 0.0 | 15.4 / 14.5 / -0.0 | 48.7 | 43.3 |
| g1mon_q0.3 | 93.6 / 93.4 / 76.6 | 82.4 / 82.9 / 88.3 | 7.5 / 7.4 / 6.3 | 47.8 / 47.0 / 0.0 | 28.4 / 27.5 / -0.0 | 49.9 | 34.7 |
| g1mon_q0.45 | 96.7 / 96.6 / 75.9 | 67.9 / 68.6 / 87.7 | 17.3 / 16.9 / 6.3 | 67.7 / 67.3 / 0.0 | 48.5 / 47.9 / 0.0 | 52.2 | 24.3 |
| g1mon_q0.6 | 98.4 / 98.3 / 76.1 | 52.3 / 53.1 / 87.7 | 34.8 / 34.1 / 6.1 | 80.5 / 80.3 / 0.0 | 63.6 / 63.0 / -0.0 | 54.2 | 16.5 |
| g3mon_q0.03 | 86.1 / 85.8 / 80.9 | 88.9 / 88.9 / 89.0 | 6.3 / 6.3 / 6.4 | 4.0 / 3.3 / 0.0 | 1.1 / 0.9 / 0.0 | 48.9 | 65.5 |
| g3mon_q0.06 | 89.1 / 88.9 / 80.7 | 88.5 / 88.6 / 88.9 | 6.3 / 6.3 / 6.4 | 8.0 / 6.9 / 0.0 | 2.6 / 2.1 / -0.0 | 47.5 | 64.9 |
| g3mon_q0.1 | 91.2 / 91.0 / 80.2 | 87.9 / 88.0 / 88.8 | 6.2 / 6.2 / 6.4 | 13.7 / 12.3 / 0.0 | 5.8 / 5.0 / -0.0 | 46.4 | 63.5 |
| g3mon_q0.15 | 92.0 / 91.9 / 79.2 | 87.0 / 87.1 / 88.7 | 6.1 / 6.1 / 6.4 | 20.8 / 19.4 / 0.0 | 10.8 / 9.8 / 0.0 | 46.1 | 58.6 |
| g3mon_q0.22 | 92.4 / 92.3 / 78.1 | 85.2 / 85.3 / 88.5 | 6.3 / 6.2 / 6.4 | 31.7 / 30.6 / 0.0 | 19.5 / 18.6 / 0.0 | 46.9 | 50.0 |
| g3mon_q0.3 | 93.7 / 93.6 / 76.9 | 80.0 / 80.6 / 88.0 | 7.7 / 7.6 / 6.4 | 46.5 / 45.9 / 0.0 | 31.5 / 30.7 / -0.0 | 48.8 | 38.6 |
| g3mon_q0.45 | 97.0 / 96.9 / 76.1 | 63.6 / 64.2 / 87.9 | 19.0 / 18.3 / 6.1 | 68.8 / 68.6 / 0.0 | 53.7 / 53.1 / 0.0 | 51.6 | 25.7 |
| g3mon_q0.6 | 98.2 / 98.2 / 76.5 | 42.8 / 43.4 / 88.0 | 40.3 / 39.1 / 6.0 | 82.4 / 82.4 / 0.0 | 71.4 / 71.0 / 0.0 | 53.7 | 17.5 |
| g5mon_q0.03 | 82.8 / 82.1 / 80.9 | 88.9 / 88.9 / 89.1 | 6.4 / 6.4 / 6.4 | 2.5 / 1.9 / 0.0 | 0.6 / 0.5 / -0.0 | 49.4 | 72.1 |
| g5mon_q0.06 | 85.0 / 83.8 / 80.8 | 88.4 / 88.5 / 89.1 | 6.6 / 6.5 / 6.4 | 6.7 / 5.5 / 0.0 | 1.7 / 1.4 / 0.0 | 48.6 | 64.9 |
| g5mon_q0.1 | 88.4 / 86.4 / 80.8 | 87.7 / 87.9 / 88.9 | 7.0 / 6.8 / 6.4 | 13.3 / 11.5 / 0.0 | 4.4 / 3.8 / 0.0 | 48.8 | 57.0 |
| g5mon_q0.15 | 90.8 / 88.0 / 79.9 | 86.3 / 86.7 / 88.9 | 8.1 / 7.7 / 6.4 | 21.5 / 19.3 / 0.0 | 8.5 / 7.6 / -0.0 | 49.5 | 50.2 |
| g5mon_q0.22 | 93.1 / 89.6 / 79.3 | 82.9 / 83.6 / 88.6 | 10.1 / 9.6 / 6.4 | 33.1 / 30.6 / 0.0 | 15.0 / 13.8 / 0.0 | 50.6 | 42.0 |
| g5mon_q0.3 | 94.7 / 90.1 / 78.2 | 77.3 / 78.1 / 88.5 | 13.5 / 12.7 / 6.3 | 46.6 / 44.2 / 0.0 | 24.6 / 23.1 / 0.0 | 51.4 | 35.2 |
| g5mon_q0.45 | 97.1 / 90.8 / 76.4 | 61.7 / 63.0 / 87.9 | 24.9 / 23.9 / 6.2 | 70.4 / 68.8 / 0.0 | 48.7 / 47.2 / -0.0 | 53.2 | 23.5 |
| g5mon_q0.6 | 98.5 / 95.9 / 76.3 | 36.2 / 37.0 / 87.9 | 52.8 / 51.5 / 6.0 | 87.5 / 87.1 / 0.0 | 74.9 / 74.3 / -0.0 | 55.3 | 13.1 |
| chance_g1_q0.1 | 9.5 / -1.0 / -2.7 | 93.4 / 97.3 / 100.3 | 5.5 / 2.5 / -0.0 | 16.5 / 8.3 / 0.0 | 8.0 / 3.7 / 0.0 | 54.5 | 98.5 |
| chance_g1_q0.22 | 25.0 / 2.6 / -5.9 | 82.1 / 90.0 / 100.3 | 20.7 / 9.4 / -0.2 | 36.5 / 22.7 / 0.0 | 21.8 / 12.4 / -0.0 | 49.6 | 96.5 |
| chance_g1_q0.3 | 36.1 / 7.9 / -7.9 | 71.7 / 84.2 / 100.2 | 29.2 / 18.2 / -0.0 | 49.6 / 34.7 / 0.0 | 32.4 / 19.8 / 0.0 | 46.9 | 95.2 |
| oracle_g1_q0.1 | 82.4 / 82.4 / 82.4 | 78.0 / 78.0 / 78.0 | 1.6 / 1.6 / 1.6 | 15.1 / 15.1 / 15.1 | 11.7 / 11.7 / 11.7 | – | – |
