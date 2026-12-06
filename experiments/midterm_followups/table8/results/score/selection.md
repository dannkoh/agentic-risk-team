# Selection on January-June 2024 (forward-chained blocks, purged)

| Target | Model | Inputs | m | Chosen setting | Pooled block log loss |
|---|---|---|---|---|---|
| y24 | hgb | A | 0 | 15 leaves, min leaf 100, 89 iterations | 0.18352 |
| y24 | hgb | A+S | 0 | 15 leaves, min leaf 100, 147 iterations | 0.18138 |
| y24 | hgb | A+S+T | 0 | 15 leaves, min leaf 100, 171 iterations | 0.17948 |
| y24 | hgb | A+S+T | 2 | 15 leaves, min leaf 100, 190 iterations | 0.17998 |
| y24 | hgb | A+S+T | 5 | 63 leaves, min leaf 100, 89 iterations | 0.17995 |
| y24 | hgb | A+S+T | 20 | 15 leaves, min leaf 100, 198 iterations | 0.17997 |
| y24 | logistic | arith_cal | 0 | C = 10.0 | 0.23198 |
| y24 | logistic | A | 0 | C = 0.1 | 0.19076 |
| y24 | logistic | A+S | 0 | C = 0.01 | 0.18934 |
| y24 | logistic | A+S+T | 0 | C = 0.01 | 0.18677 |
| y24 | logistic | A+S+T | 2 | C = 0.01 | 0.18641 |
| y24 | logistic | A+S+T | 5 | C = 0.01 | 0.18636 |
| y24 | logistic | A+S+T | 20 | C = 0.01 | 0.18644 |
| y_frozen24 | hgb | A | 0 | 15 leaves, min leaf 100, 120 iterations | 0.25658 |
| y_frozen24 | hgb | A+S | 0 | 15 leaves, min leaf 100, 152 iterations | 0.25180 |
| y_frozen24 | hgb | A+S+T | 0 | 15 leaves, min leaf 100, 141 iterations | 0.25206 |
| y_frozen24 | hgb | A+S+T | 2 | 15 leaves, min leaf 100, 192 iterations | 0.25100 |
| y_frozen24 | hgb | A+S+T | 5 | 15 leaves, min leaf 100, 151 iterations | 0.25141 |
| y_frozen24 | hgb | A+S+T | 20 | 15 leaves, min leaf 100, 180 iterations | 0.25192 |
| y_frozen24 | logistic | arith_cal | 0 | C = 10.0 | 0.27275 |
| y_frozen24 | logistic | A | 0 | C = 0.01 | 0.25863 |
| y_frozen24 | logistic | A+S | 0 | C = 0.01 | 0.25490 |
| y_frozen24 | logistic | A+S+T | 0 | C = 0.01 | 0.25502 |
| y_frozen24 | logistic | A+S+T | 2 | C = 0.01 | 0.25510 |
| y_frozen24 | logistic | A+S+T | 5 | C = 0.01 | 0.25522 |
| y_frozen24 | logistic | A+S+T | 20 | C = 0.01 | 0.25542 |
| y_half | hgb | A | 0 | 15 leaves, min leaf 100, 73 iterations | 0.39471 |
| y_half | hgb | A+S | 0 | 15 leaves, min leaf 100, 109 iterations | 0.38792 |
| y_half | hgb | A+S+T | 0 | 15 leaves, min leaf 100, 106 iterations | 0.38261 |
| y_half | hgb | A+S+T | 2 | 15 leaves, min leaf 100, 114 iterations | 0.38247 |
| y_half | hgb | A+S+T | 5 | 15 leaves, min leaf 100, 153 iterations | 0.38251 |
| y_half | hgb | A+S+T | 20 | 15 leaves, min leaf 100, 162 iterations | 0.38475 |
| y_half | logistic | arith_cal | 0 | C = 0.01 | 0.41644 |
| y_half | logistic | A | 0 | C = 0.01 | 0.39919 |
| y_half | logistic | A+S | 0 | C = 0.1 | 0.39137 |
| y_half | logistic | A+S+T | 0 | C = 0.01 | 0.38638 |
| y_half | logistic | A+S+T | 2 | C = 0.1 | 0.38573 |
| y_half | logistic | A+S+T | 5 | C = 0.1 | 0.38594 |
| y_half | logistic | A+S+T | 20 | C = 0.1 | 0.38721 |
