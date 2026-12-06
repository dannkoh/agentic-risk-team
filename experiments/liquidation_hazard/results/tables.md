# Liquidation-hazard model: tables

Train rows 113,818 (23,344 traders; 20% of traders held out for selection), test rows 86,032 (9,176 traders); 200 trader-bootstrap draws.

## Test scores

| Target | Subset | Features | Model | Rows | Prevalence (w) | AUROC [CI] | Log loss [CI] | Brier [CI] |
|---|---|---|---|---|---|---|---|---|
| y24 | all | arith_raw | formula | 86,032 | 0.124 | 0.879 [0.873, 0.884] | 0.3991 [0.3859, 0.4115] | 0.1340 [0.1296, 0.1382] |
| y24 | in_band | arith_raw | formula | 19,741 | 0.047 | 0.662 [0.636, 0.687] | 0.2170 [0.2074, 0.2273] | 0.0528 [0.0497, 0.0560] |
| y24 | with_history | arith_raw | formula | 64,082 | 0.123 | 0.880 [0.873, 0.886] | 0.3889 [0.3742, 0.4056] | 0.1309 [0.1260, 0.1370] |
| y24 | no_history | arith_raw | formula | 21,950 | 0.125 | 0.876 [0.866, 0.885] | 0.4165 [0.3970, 0.4371] | 0.1393 [0.1325, 0.1472] |
| y24 | all | arith_cal | logistic | 86,032 | 0.124 | 0.879 [0.873, 0.884] | 0.2612 [0.2525, 0.2698] | 0.0825 [0.0793, 0.0855] |
| y24 | in_band | arith_cal | logistic | 19,741 | 0.047 | 0.662 [0.636, 0.687] | 0.1875 [0.1762, 0.1994] | 0.0449 [0.0413, 0.0491] |
| y24 | with_history | arith_cal | logistic | 64,082 | 0.123 | 0.880 [0.873, 0.886] | 0.2593 [0.2486, 0.2705] | 0.0820 [0.0783, 0.0856] |
| y24 | no_history | arith_cal | logistic | 21,950 | 0.125 | 0.876 [0.866, 0.885] | 0.2645 [0.2507, 0.2797] | 0.0833 [0.0792, 0.0883] |
| y24 | all | A | logistic | 86,032 | 0.124 | 0.882 [0.877, 0.887] | 0.2562 [0.2482, 0.2638] | 0.0810 [0.0783, 0.0838] |
| y24 | in_band | A | logistic | 19,741 | 0.047 | 0.700 [0.676, 0.723] | 0.1845 [0.1741, 0.1964] | 0.0447 [0.0411, 0.0484] |
| y24 | with_history | A | logistic | 64,082 | 0.123 | 0.884 [0.877, 0.889] | 0.2540 [0.2444, 0.2635] | 0.0802 [0.0765, 0.0838] |
| y24 | no_history | A | logistic | 21,950 | 0.125 | 0.879 [0.870, 0.887] | 0.2600 [0.2478, 0.2754] | 0.0825 [0.0781, 0.0880] |
| y24 | all | A | hgb | 86,032 | 0.124 | 0.874 [0.869, 0.880] | 0.2663 [0.2570, 0.2753] | 0.0839 [0.0808, 0.0868] |
| y24 | in_band | A | hgb | 19,741 | 0.047 | 0.706 [0.687, 0.728] | 0.1831 [0.1693, 0.1971] | 0.0450 [0.0412, 0.0492] |
| y24 | with_history | A | hgb | 64,082 | 0.123 | 0.877 [0.869, 0.883] | 0.2632 [0.2516, 0.2745] | 0.0829 [0.0790, 0.0866] |
| y24 | no_history | A | hgb | 21,950 | 0.125 | 0.870 [0.860, 0.880] | 0.2716 [0.2558, 0.2878] | 0.0856 [0.0806, 0.0907] |
| y24 | all | A+S | logistic | 86,032 | 0.124 | 0.880 [0.876, 0.885] | 0.2576 [0.2491, 0.2663] | 0.0817 [0.0789, 0.0847] |
| y24 | in_band | A+S | logistic | 19,741 | 0.047 | 0.700 [0.676, 0.719] | 0.1832 [0.1719, 0.1957] | 0.0448 [0.0413, 0.0488] |
| y24 | with_history | A+S | logistic | 64,082 | 0.123 | 0.883 [0.876, 0.889] | 0.2546 [0.2443, 0.2645] | 0.0807 [0.0771, 0.0843] |
| y24 | no_history | A+S | logistic | 21,950 | 0.125 | 0.876 [0.868, 0.885] | 0.2626 [0.2497, 0.2781] | 0.0834 [0.0792, 0.0889] |
| y24 | all | A+S | hgb | 86,032 | 0.124 | 0.881 [0.876, 0.886] | 0.2622 [0.2525, 0.2714] | 0.0828 [0.0795, 0.0859] |
| y24 | in_band | A+S | hgb | 19,741 | 0.047 | 0.743 [0.722, 0.761] | 0.1816 [0.1681, 0.1967] | 0.0456 [0.0419, 0.0499] |
| y24 | with_history | A+S | hgb | 64,082 | 0.123 | 0.884 [0.878, 0.890] | 0.2583 [0.2466, 0.2687] | 0.0815 [0.0778, 0.0851] |
| y24 | no_history | A+S | hgb | 21,950 | 0.125 | 0.876 [0.865, 0.885] | 0.2688 [0.2535, 0.2878] | 0.0849 [0.0800, 0.0902] |
| y24 | all | A+S+T | logistic | 86,032 | 0.124 | 0.885 [0.880, 0.890] | 0.2537 [0.2452, 0.2620] | 0.0804 [0.0773, 0.0831] |
| y24 | in_band | A+S+T | logistic | 19,741 | 0.047 | 0.713 [0.689, 0.733] | 0.1818 [0.1707, 0.1948] | 0.0449 [0.0414, 0.0490] |
| y24 | with_history | A+S+T | logistic | 64,082 | 0.123 | 0.890 [0.883, 0.896] | 0.2486 [0.2381, 0.2584] | 0.0786 [0.0748, 0.0821] |
| y24 | no_history | A+S+T | logistic | 21,950 | 0.125 | 0.876 [0.867, 0.885] | 0.2625 [0.2498, 0.2779] | 0.0834 [0.0791, 0.0889] |
| y24 | all | A+S+T | hgb | 86,032 | 0.124 | 0.885 [0.881, 0.890] | 0.2570 [0.2476, 0.2656] | 0.0810 [0.0779, 0.0840] |
| y24 | in_band | A+S+T | hgb | 19,741 | 0.047 | 0.748 [0.727, 0.768] | 0.1794 [0.1653, 0.1943] | 0.0452 [0.0416, 0.0494] |
| y24 | with_history | A+S+T | hgb | 64,082 | 0.123 | 0.891 [0.884, 0.896] | 0.2529 [0.2407, 0.2636] | 0.0791 [0.0750, 0.0830] |
| y24 | no_history | A+S+T | hgb | 21,950 | 0.125 | 0.876 [0.866, 0.886] | 0.2641 [0.2502, 0.2812] | 0.0841 [0.0795, 0.0892] |
| y_ep | all | arith_raw | formula | 86,032 | 0.172 | 0.795 [0.786, 0.803] | 0.5881 [0.5660, 0.6102] | 0.1613 [0.1567, 0.1665] |
| y_ep | in_band | arith_raw | formula | 19,741 | 0.135 | 0.574 [0.556, 0.592] | 0.4223 [0.4002, 0.4425] | 0.1192 [0.1128, 0.1252] |
| y_ep | with_history | arith_raw | formula | 64,082 | 0.170 | 0.801 [0.790, 0.813] | 0.5568 [0.5284, 0.5853] | 0.1560 [0.1501, 0.1625] |
| y_ep | no_history | arith_raw | formula | 21,950 | 0.176 | 0.786 [0.772, 0.799] | 0.6415 [0.6023, 0.6786] | 0.1702 [0.1632, 0.1778] |
| y_ep | all | arith_cal | logistic | 86,032 | 0.172 | 0.795 [0.786, 0.803] | 0.3840 [0.3745, 0.3937] | 0.1215 [0.1179, 0.1251] |
| y_ep | in_band | arith_cal | logistic | 19,741 | 0.135 | 0.574 [0.556, 0.592] | 0.4052 [0.3929, 0.4163] | 0.1196 [0.1143, 0.1241] |
| y_ep | with_history | arith_cal | logistic | 64,082 | 0.170 | 0.801 [0.790, 0.813] | 0.3799 [0.3677, 0.3909] | 0.1199 [0.1155, 0.1243] |
| y_ep | no_history | arith_cal | logistic | 21,950 | 0.176 | 0.786 [0.772, 0.799] | 0.3911 [0.3778, 0.4075] | 0.1241 [0.1191, 0.1304] |
| y_ep | all | A | logistic | 86,032 | 0.172 | 0.776 [0.768, 0.782] | 0.4209 [0.4133, 0.4285] | 0.1367 [0.1338, 0.1398] |
| y_ep | in_band | A | logistic | 19,741 | 0.135 | 0.583 [0.560, 0.600] | 0.4405 [0.4294, 0.4527] | 0.1359 [0.1312, 0.1405] |
| y_ep | with_history | A | logistic | 64,082 | 0.170 | 0.779 [0.767, 0.788] | 0.4184 [0.4078, 0.4304] | 0.1354 [0.1311, 0.1400] |
| y_ep | no_history | A | logistic | 21,950 | 0.176 | 0.771 [0.759, 0.783] | 0.4252 [0.4141, 0.4383] | 0.1389 [0.1345, 0.1442] |
| y_ep | all | A | hgb | 86,032 | 0.172 | 0.785 [0.777, 0.792] | 0.3834 [0.3749, 0.3929] | 0.1215 [0.1182, 0.1249] |
| y_ep | in_band | A | hgb | 19,741 | 0.135 | 0.622 [0.604, 0.638] | 0.3987 [0.3859, 0.4109] | 0.1199 [0.1145, 0.1247] |
| y_ep | with_history | A | hgb | 64,082 | 0.170 | 0.792 [0.781, 0.801] | 0.3785 [0.3671, 0.3890] | 0.1193 [0.1150, 0.1231] |
| y_ep | no_history | A | hgb | 21,950 | 0.176 | 0.776 [0.764, 0.787] | 0.3917 [0.3791, 0.4070] | 0.1254 [0.1207, 0.1313] |
| y_ep | all | A+S | logistic | 86,032 | 0.172 | 0.779 [0.771, 0.786] | 0.4119 [0.4042, 0.4201] | 0.1334 [0.1303, 0.1367] |
| y_ep | in_band | A+S | logistic | 19,741 | 0.135 | 0.600 [0.578, 0.617] | 0.4297 [0.4173, 0.4422] | 0.1317 [0.1266, 0.1363] |
| y_ep | with_history | A+S | logistic | 64,082 | 0.170 | 0.782 [0.771, 0.791] | 0.4079 [0.3972, 0.4188] | 0.1316 [0.1274, 0.1356] |
| y_ep | no_history | A+S | logistic | 21,950 | 0.176 | 0.773 [0.761, 0.785] | 0.4186 [0.4064, 0.4329] | 0.1365 [0.1317, 0.1420] |
| y_ep | all | A+S | hgb | 86,032 | 0.172 | 0.795 [0.788, 0.801] | 0.3797 [0.3712, 0.3888] | 0.1211 [0.1181, 0.1243] |
| y_ep | in_band | A+S | hgb | 19,741 | 0.135 | 0.654 [0.637, 0.671] | 0.3992 [0.3852, 0.4122] | 0.1223 [0.1171, 0.1273] |
| y_ep | with_history | A+S | hgb | 64,082 | 0.170 | 0.800 [0.790, 0.809] | 0.3740 [0.3636, 0.3848] | 0.1189 [0.1149, 0.1228] |
| y_ep | no_history | A+S | hgb | 21,950 | 0.176 | 0.788 [0.775, 0.799] | 0.3893 [0.3776, 0.4035] | 0.1250 [0.1207, 0.1308] |
| y_ep | all | A+S+T | logistic | 86,032 | 0.172 | 0.792 [0.783, 0.799] | 0.4042 [0.3945, 0.4134] | 0.1306 [0.1271, 0.1340] |
| y_ep | in_band | A+S+T | logistic | 19,741 | 0.135 | 0.629 [0.605, 0.647] | 0.4203 [0.4077, 0.4335] | 0.1287 [0.1238, 0.1336] |
| y_ep | with_history | A+S+T | logistic | 64,082 | 0.170 | 0.804 [0.792, 0.814] | 0.3923 [0.3801, 0.4045] | 0.1259 [0.1211, 0.1306] |
| y_ep | no_history | A+S+T | logistic | 21,950 | 0.176 | 0.770 [0.757, 0.782] | 0.4244 [0.4123, 0.4381] | 0.1386 [0.1339, 0.1438] |
| y_ep | all | A+S+T | hgb | 86,032 | 0.172 | 0.809 [0.800, 0.816] | 0.3691 [0.3592, 0.3781] | 0.1172 [0.1136, 0.1206] |
| y_ep | in_band | A+S+T | hgb | 19,741 | 0.135 | 0.677 [0.658, 0.693] | 0.3856 [0.3708, 0.4013] | 0.1172 [0.1118, 0.1228] |
| y_ep | with_history | A+S+T | hgb | 64,082 | 0.170 | 0.827 [0.816, 0.837] | 0.3519 [0.3389, 0.3637] | 0.1109 [0.1063, 0.1150] |
| y_ep | no_history | A+S+T | hgb | 21,950 | 0.176 | 0.779 [0.767, 0.789] | 0.3984 [0.3877, 0.4118] | 0.1279 [0.1237, 0.1331] |
| y_half | all | arith_raw | formula | 86,032 | 0.197 | 0.782 [0.773, 0.790] | 0.6532 [0.6283, 0.6778] | 0.1692 [0.1650, 0.1740] |
| y_half | in_band | arith_raw | formula | 19,741 | 0.169 | 0.571 [0.559, 0.585] | 0.4988 [0.4801, 0.5197] | 0.1444 [0.1389, 0.1514] |
| y_half | with_history | arith_raw | formula | 64,082 | 0.198 | 0.783 [0.771, 0.793] | 0.6350 [0.5981, 0.6704] | 0.1657 [0.1600, 0.1712] |
| y_half | no_history | arith_raw | formula | 21,950 | 0.196 | 0.779 [0.766, 0.789] | 0.6842 [0.6508, 0.7287] | 0.1751 [0.1689, 0.1835] |
| y_half | all | arith_cal | logistic | 86,032 | 0.197 | 0.782 [0.773, 0.790] | 0.4196 [0.4108, 0.4292] | 0.1349 [0.1316, 0.1384] |
| y_half | in_band | arith_cal | logistic | 19,741 | 0.169 | 0.571 [0.559, 0.585] | 0.4624 [0.4534, 0.4727] | 0.1432 [0.1391, 0.1478] |
| y_half | with_history | arith_cal | logistic | 64,082 | 0.198 | 0.783 [0.771, 0.793] | 0.4213 [0.4081, 0.4332] | 0.1353 [0.1306, 0.1393] |
| y_half | no_history | arith_cal | logistic | 21,950 | 0.196 | 0.779 [0.766, 0.789] | 0.4166 [0.4049, 0.4298] | 0.1341 [0.1294, 0.1390] |
| y_half | all | A | logistic | 86,032 | 0.197 | 0.752 [0.743, 0.758] | 0.4668 [0.4599, 0.4742] | 0.1546 [0.1518, 0.1576] |
| y_half | in_band | A | logistic | 19,741 | 0.169 | 0.566 [0.546, 0.582] | 0.5036 [0.4943, 0.5137] | 0.1620 [0.1583, 0.1662] |
| y_half | with_history | A | logistic | 64,082 | 0.198 | 0.748 [0.738, 0.758] | 0.4707 [0.4605, 0.4803] | 0.1557 [0.1518, 0.1595] |
| y_half | no_history | A | logistic | 21,950 | 0.196 | 0.758 [0.744, 0.768] | 0.4601 [0.4499, 0.4726] | 0.1527 [0.1486, 0.1576] |
| y_half | all | A | hgb | 86,032 | 0.197 | 0.761 [0.752, 0.769] | 0.4277 [0.4186, 0.4376] | 0.1380 [0.1345, 0.1413] |
| y_half | in_band | A | hgb | 19,741 | 0.169 | 0.607 [0.589, 0.625] | 0.4585 [0.4478, 0.4717] | 0.1433 [0.1388, 0.1486] |
| y_half | with_history | A | hgb | 64,082 | 0.198 | 0.763 [0.752, 0.776] | 0.4276 [0.4153, 0.4393] | 0.1377 [0.1331, 0.1417] |
| y_half | no_history | A | hgb | 21,950 | 0.196 | 0.758 [0.745, 0.769] | 0.4279 [0.4145, 0.4413] | 0.1386 [0.1336, 0.1436] |
| y_half | all | A+S | logistic | 86,032 | 0.197 | 0.756 [0.747, 0.763] | 0.4610 [0.4537, 0.4685] | 0.1526 [0.1497, 0.1557] |
| y_half | in_band | A+S | logistic | 19,741 | 0.169 | 0.585 [0.566, 0.601] | 0.4970 [0.4880, 0.5073] | 0.1596 [0.1560, 0.1638] |
| y_half | with_history | A+S | logistic | 64,082 | 0.198 | 0.753 [0.743, 0.763] | 0.4643 [0.4538, 0.4738] | 0.1534 [0.1494, 0.1573] |
| y_half | no_history | A+S | logistic | 21,950 | 0.196 | 0.761 [0.747, 0.774] | 0.4554 [0.4446, 0.4694] | 0.1513 [0.1470, 0.1567] |
| y_half | all | A+S | hgb | 86,032 | 0.197 | 0.774 [0.768, 0.781] | 0.4221 [0.4138, 0.4305] | 0.1371 [0.1339, 0.1403] |
| y_half | in_band | A+S | hgb | 19,741 | 0.169 | 0.633 [0.617, 0.649] | 0.4627 [0.4517, 0.4765] | 0.1473 [0.1428, 0.1523] |
| y_half | with_history | A+S | hgb | 64,082 | 0.198 | 0.776 [0.766, 0.785] | 0.4221 [0.4111, 0.4329] | 0.1368 [0.1327, 0.1410] |
| y_half | no_history | A+S | hgb | 21,950 | 0.196 | 0.772 [0.761, 0.781] | 0.4221 [0.4100, 0.4341] | 0.1376 [0.1334, 0.1424] |
| y_half | all | A+S+T | logistic | 86,032 | 0.197 | 0.768 [0.759, 0.776] | 0.4525 [0.4449, 0.4612] | 0.1492 [0.1461, 0.1528] |
| y_half | in_band | A+S+T | logistic | 19,741 | 0.169 | 0.609 [0.591, 0.627] | 0.4853 [0.4749, 0.4965] | 0.1551 [0.1509, 0.1596] |
| y_half | with_history | A+S+T | logistic | 64,082 | 0.198 | 0.773 [0.762, 0.782] | 0.4467 [0.4350, 0.4575] | 0.1464 [0.1417, 0.1506] |
| y_half | no_history | A+S+T | logistic | 21,950 | 0.196 | 0.759 [0.745, 0.771] | 0.4624 [0.4521, 0.4762] | 0.1540 [0.1497, 0.1594] |
| y_half | all | A+S+T | hgb | 86,032 | 0.197 | 0.787 [0.780, 0.794] | 0.4124 [0.4042, 0.4213] | 0.1333 [0.1304, 0.1366] |
| y_half | in_band | A+S+T | hgb | 19,741 | 0.169 | 0.656 [0.639, 0.672] | 0.4480 [0.4358, 0.4618] | 0.1411 [0.1369, 0.1465] |
| y_half | with_history | A+S+T | hgb | 64,082 | 0.198 | 0.805 [0.794, 0.814] | 0.3990 [0.3852, 0.4109] | 0.1281 [0.1232, 0.1321] |
| y_half | no_history | A+S+T | hgb | 21,950 | 0.196 | 0.763 [0.751, 0.772] | 0.4351 [0.4244, 0.4469] | 0.1422 [0.1381, 0.1468] |
| y_sim24 (check) | all | arith_cal | logistic | 86,032 | 0.136 | 0.879 [0.874, 0.884] | 0.2779 [0.2690, 0.2863] | 0.0888 [0.0853, 0.0916] |
| y_sim24 (check) | all | A | hgb | 86,032 | 0.136 | 0.872 [0.867, 0.877] | 0.2874 [0.2771, 0.2964] | 0.0906 [0.0871, 0.0934] |
| y_sim24 (check) | all | A+S+T | hgb | 86,032 | 0.136 | 0.883 [0.878, 0.888] | 0.2783 [0.2685, 0.2868] | 0.0873 [0.0840, 0.0902] |
| y_sim24 (check) | all | A+S+T | logistic | 86,032 | 0.136 | 0.884 [0.879, 0.889] | 0.2692 [0.2607, 0.2773] | 0.0857 [0.0825, 0.0884] |

## Paired gains (A - B; log loss and Brier: negative is better; Brier skill = 1 - Brier(A)/Brier(B))

| Target | Subset | Comparison | Meaning | dAUROC [CI] | dLog loss [CI] | dBrier [CI] | Brier skill [CI] |
|---|---|---|---|---|---|---|---|
| y24 | all | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.003 [0.001, 0.005] | -0.0050 [-0.0068, -0.0030] | -0.0015 [-0.0021, -0.0008] | +1.8% [+1.0%, +2.6%] |
| y24 | all | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.004 [-0.007, -0.002] | 0.0051 [0.0020, 0.0075] | 0.0014 [0.0005, 0.0023] | -1.7% [-2.8%, -0.6%] |
| y24 | all | A+S/logistic - A/logistic | state over arithmetic | -0.001 [-0.003, 0.000] | 0.0013 [0.0001, 0.0026] | 0.0007 [0.0002, 0.0011] | -0.8% [-1.4%, -0.3%] |
| y24 | all | A+S/hgb - A/hgb | state over arithmetic | 0.007 [0.004, 0.008] | -0.0041 [-0.0060, -0.0018] | -0.0012 [-0.0019, -0.0004] | +1.4% [+0.4%, +2.2%] |
| y24 | all | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.005 [0.003, 0.006] | -0.0038 [-0.0051, -0.0027] | -0.0013 [-0.0018, -0.0008] | +1.6% [+1.0%, +2.2%] |
| y24 | all | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.005 [0.003, 0.006] | -0.0052 [-0.0066, -0.0036] | -0.0018 [-0.0023, -0.0013] | +2.2% [+1.5%, +2.8%] |
| y24 | all | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.003 [0.002, 0.005] | -0.0025 [-0.0042, -0.0008] | -0.0007 [-0.0013, -0.0000] | +0.8% [+0.0%, +1.6%] |
| y24 | all | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.011 [0.009, 0.013] | -0.0093 [-0.0114, -0.0067] | -0.0030 [-0.0037, -0.0021] | +3.5% [+2.5%, +4.4%] |
| y24 | all | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.007 [0.004, 0.010] | -0.0042 [-0.0071, -0.0019] | -0.0015 [-0.0023, -0.0007] | +1.8% [+0.8%, +2.8%] |
| y24 | all | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.007 [0.004, 0.010] | -0.1421 [-0.1512, -0.1343] | -0.0530 [-0.0565, -0.0500] | +39.6% [+37.7%, +41.3%] |
| y24 | all | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.000 [-0.002, 0.003] | 0.0033 [0.0008, 0.0057] | 0.0006 [-0.0002, 0.0015] | -0.8% [-1.9%, +0.2%] |
| y24 | in_band | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.039 [0.014, 0.059] | -0.0030 [-0.0055, -0.0007] | -0.0002 [-0.0007, 0.0002] | +0.4% [-0.6%, +1.4%] |
| y24 | in_band | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | 0.044 [0.018, 0.068] | -0.0044 [-0.0091, -0.0004] | 0.0001 [-0.0004, 0.0007] | -0.3% [-1.6%, +1.0%] |
| y24 | in_band | A+S/logistic - A/logistic | state over arithmetic | -0.001 [-0.014, 0.014] | -0.0013 [-0.0030, 0.0005] | 0.0001 [-0.0002, 0.0005] | -0.3% [-1.1%, +0.5%] |
| y24 | in_band | A+S/hgb - A/hgb | state over arithmetic | 0.037 [0.015, 0.054] | -0.0015 [-0.0058, 0.0034] | 0.0005 [-0.0002, 0.0012] | -1.2% [-2.9%, +0.3%] |
| y24 | in_band | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.013 [0.003, 0.023] | -0.0014 [-0.0028, -0.0003] | 0.0001 [-0.0002, 0.0003] | -0.2% [-0.7%, +0.5%] |
| y24 | in_band | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.005 [-0.003, 0.013] | -0.0022 [-0.0045, 0.0000] | -0.0003 [-0.0008, 0.0002] | +0.7% [-0.5%, +1.8%] |
| y24 | in_band | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.012 [-0.004, 0.034] | -0.0027 [-0.0051, -0.0005] | 0.0002 [-0.0003, 0.0006] | -0.5% [-1.5%, +0.6%] |
| y24 | in_band | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.042 [0.020, 0.061] | -0.0037 [-0.0079, 0.0014] | 0.0002 [-0.0005, 0.0010] | -0.5% [-2.2%, +1.0%] |
| y24 | in_band | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.086 [0.053, 0.116] | -0.0081 [-0.0125, -0.0037] | 0.0004 [-0.0003, 0.0011] | -0.8% [-2.5%, +0.7%] |
| y24 | in_band | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.086 [0.053, 0.116] | -0.0376 [-0.0441, -0.0306] | -0.0075 [-0.0088, -0.0062] | +14.2% [+11.3%, +17.0%] |
| y24 | in_band | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.035 [0.017, 0.057] | -0.0024 [-0.0069, 0.0016] | 0.0003 [-0.0003, 0.0011] | -0.7% [-2.3%, +0.7%] |
| y24 | with_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.003 [0.002, 0.005] | -0.0053 [-0.0072, -0.0031] | -0.0018 [-0.0026, -0.0010] | +2.2% [+1.3%, +3.2%] |
| y24 | with_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.004 [-0.007, -0.001] | 0.0039 [0.0008, 0.0073] | 0.0009 [-0.0000, 0.0020] | -1.1% [-2.4%, +0.0%] |
| y24 | with_history | A+S/logistic - A/logistic | state over arithmetic | -0.001 [-0.002, 0.000] | 0.0006 [-0.0007, 0.0018] | 0.0005 [-0.0000, 0.0009] | -0.6% [-1.2%, +0.0%] |
| y24 | with_history | A+S/hgb - A/hgb | state over arithmetic | 0.007 [0.004, 0.009] | -0.0049 [-0.0074, -0.0023] | -0.0014 [-0.0022, -0.0005] | +1.7% [+0.7%, +2.7%] |
| y24 | with_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.007 [0.005, 0.009] | -0.0060 [-0.0080, -0.0042] | -0.0021 [-0.0029, -0.0013] | +2.6% [+1.6%, +3.6%] |
| y24 | with_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.007 [0.005, 0.008] | -0.0054 [-0.0073, -0.0032] | -0.0024 [-0.0031, -0.0016] | +2.9% [+1.9%, +3.8%] |
| y24 | with_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.006 [0.004, 0.008] | -0.0054 [-0.0076, -0.0035] | -0.0016 [-0.0024, -0.0008] | +2.0% [+0.9%, +3.0%] |
| y24 | with_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.014 [0.011, 0.016] | -0.0103 [-0.0130, -0.0070] | -0.0038 [-0.0048, -0.0028] | +4.6% [+3.3%, +5.8%] |
| y24 | with_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.010 [0.008, 0.014] | -0.0064 [-0.0100, -0.0035] | -0.0029 [-0.0042, -0.0019] | +3.6% [+2.3%, +5.0%] |
| y24 | with_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.010 [0.008, 0.014] | -0.1360 [-0.1473, -0.1252] | -0.0517 [-0.0560, -0.0477] | +39.5% [+37.0%, +41.9%] |
| y24 | with_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.001 [-0.002, 0.003] | 0.0043 [0.0010, 0.0076] | 0.0005 [-0.0004, 0.0017] | -0.7% [-2.1%, +0.5%] |
| y24 | no_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.003 [-0.001, 0.006] | -0.0045 [-0.0082, -0.0012] | -0.0008 [-0.0021, 0.0003] | +1.0% [-0.3%, +2.4%] |
| y24 | no_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.006 [-0.010, -0.001] | 0.0071 [0.0019, 0.0119] | 0.0024 [0.0007, 0.0037] | -2.8% [-4.5%, -0.9%] |
| y24 | no_history | A+S/logistic - A/logistic | state over arithmetic | -0.002 [-0.004, 0.000] | 0.0026 [0.0003, 0.0049] | 0.0010 [0.0001, 0.0018] | -1.2% [-2.2%, -0.1%] |
| y24 | no_history | A+S/hgb - A/hgb | state over arithmetic | 0.006 [0.002, 0.009] | -0.0027 [-0.0062, 0.0014] | -0.0008 [-0.0019, 0.0005] | +0.9% [-0.6%, +2.2%] |
| y24 | no_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | -0.000 [-0.001, -0.000] | -0.0001 [-0.0003, 0.0002] | -0.0001 [-0.0002, 0.0001] | +0.1% [-0.1%, +0.2%] |
| y24 | no_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.000 [-0.001, 0.002] | -0.0048 [-0.0071, -0.0029] | -0.0008 [-0.0014, -0.0002] | +0.9% [+0.2%, +1.6%] |
| y24 | no_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | -0.002 [-0.005, 0.000] | 0.0025 [0.0002, 0.0046] | 0.0009 [0.0000, 0.0017] | -1.1% [-2.1%, -0.0%] |
| y24 | no_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.006 [0.002, 0.010] | -0.0075 [-0.0112, -0.0036] | -0.0015 [-0.0026, -0.0002] | +1.8% [+0.3%, +3.1%] |
| y24 | no_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.001 [-0.004, 0.006] | -0.0004 [-0.0047, 0.0040] | 0.0009 [-0.0005, 0.0023] | -1.0% [-2.7%, +0.6%] |
| y24 | no_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.001 [-0.004, 0.006] | -0.1525 [-0.1669, -0.1381] | -0.0551 [-0.0613, -0.0496] | +39.6% [+36.5%, +42.4%] |
| y24 | no_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.000 [-0.003, 0.004] | 0.0016 [-0.0017, 0.0052] | 0.0007 [-0.0005, 0.0019] | -0.9% [-2.4%, +0.6%] |
| y_ep | all | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.020 [-0.025, -0.014] | 0.0369 [0.0312, 0.0415] | 0.0152 [0.0129, 0.0174] | -12.5% [-14.6%, -10.5%] |
| y_ep | all | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.010 [-0.015, -0.006] | -0.0006 [-0.0036, 0.0030] | 0.0001 [-0.0009, 0.0013] | -0.0% [-1.1%, +0.8%] |
| y_ep | all | A+S/logistic - A/logistic | state over arithmetic | 0.003 [0.001, 0.005] | -0.0090 [-0.0108, -0.0073] | -0.0033 [-0.0040, -0.0027] | +2.4% [+1.9%, +2.9%] |
| y_ep | all | A+S/hgb - A/hgb | state over arithmetic | 0.010 [0.006, 0.015] | -0.0037 [-0.0068, -0.0008] | -0.0004 [-0.0013, 0.0007] | +0.3% [-0.5%, +1.1%] |
| y_ep | all | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.013 [0.010, 0.016] | -0.0077 [-0.0100, -0.0054] | -0.0028 [-0.0037, -0.0019] | +2.1% [+1.4%, +2.7%] |
| y_ep | all | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.014 [0.010, 0.018] | -0.0105 [-0.0136, -0.0078] | -0.0040 [-0.0049, -0.0031] | +3.3% [+2.5%, +4.1%] |
| y_ep | all | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.016 [0.013, 0.020] | -0.0167 [-0.0194, -0.0141] | -0.0061 [-0.0073, -0.0050] | +4.5% [+3.7%, +5.2%] |
| y_ep | all | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.024 [0.019, 0.029] | -0.0142 [-0.0174, -0.0109] | -0.0044 [-0.0054, -0.0032] | +3.6% [+2.6%, +4.5%] |
| y_ep | all | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.014 [0.009, 0.020] | -0.0149 [-0.0193, -0.0111] | -0.0043 [-0.0060, -0.0030] | +3.5% [+2.4%, +4.8%] |
| y_ep | all | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.014 [0.009, 0.020] | -0.2190 [-0.2376, -0.2026] | -0.0441 [-0.0476, -0.0410] | +27.3% [+25.7%, +28.9%] |
| y_ep | all | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.017 [0.013, 0.022] | -0.0350 [-0.0391, -0.0302] | -0.0134 [-0.0151, -0.0116] | +10.3% [+8.9%, +11.5%] |
| y_ep | in_band | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.009 [-0.019, 0.031] | 0.0353 [0.0288, 0.0419] | 0.0163 [0.0138, 0.0191] | -13.6% [-16.2%, -11.3%] |
| y_ep | in_band | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | 0.048 [0.025, 0.070] | -0.0065 [-0.0113, -0.0018] | 0.0003 [-0.0014, 0.0019] | -0.3% [-1.6%, +1.2%] |
| y_ep | in_band | A+S/logistic - A/logistic | state over arithmetic | 0.017 [0.010, 0.025] | -0.0108 [-0.0137, -0.0081] | -0.0042 [-0.0052, -0.0032] | +3.1% [+2.3%, +3.9%] |
| y_ep | in_band | A+S/hgb - A/hgb | state over arithmetic | 0.032 [0.016, 0.047] | 0.0006 [-0.0045, 0.0062] | 0.0024 [0.0006, 0.0044] | -2.0% [-3.7%, -0.5%] |
| y_ep | in_band | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.029 [0.021, 0.038] | -0.0094 [-0.0131, -0.0061] | -0.0030 [-0.0045, -0.0017] | +2.3% [+1.3%, +3.4%] |
| y_ep | in_band | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.023 [0.011, 0.035] | -0.0136 [-0.0186, -0.0092] | -0.0051 [-0.0067, -0.0038] | +4.2% [+3.1%, +5.4%] |
| y_ep | in_band | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.046 [0.037, 0.057] | -0.0202 [-0.0244, -0.0155] | -0.0071 [-0.0089, -0.0055] | +5.3% [+4.0%, +6.6%] |
| y_ep | in_band | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.055 [0.038, 0.072] | -0.0131 [-0.0188, -0.0072] | -0.0027 [-0.0044, -0.0007] | +2.2% [+0.6%, +3.8%] |
| y_ep | in_band | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.103 [0.080, 0.126] | -0.0196 [-0.0260, -0.0119] | -0.0024 [-0.0043, -0.0002] | +2.0% [+0.1%, +3.6%] |
| y_ep | in_band | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.103 [0.080, 0.126] | -0.0367 [-0.0473, -0.0249] | -0.0020 [-0.0046, 0.0008] | +1.7% [-0.7%, +3.7%] |
| y_ep | in_band | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.048 [0.031, 0.063] | -0.0347 [-0.0409, -0.0271] | -0.0115 [-0.0139, -0.0088] | +8.9% [+6.8%, +10.8%] |
| y_ep | with_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.023 [-0.030, -0.016] | 0.0386 [0.0320, 0.0448] | 0.0155 [0.0128, 0.0180] | -12.9% [-15.2%, -10.6%] |
| y_ep | with_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.010 [-0.016, -0.005] | -0.0014 [-0.0046, 0.0034] | -0.0006 [-0.0019, 0.0010] | +0.5% [-0.9%, +1.6%] |
| y_ep | with_history | A+S/logistic - A/logistic | state over arithmetic | 0.004 [0.001, 0.007] | -0.0105 [-0.0121, -0.0085] | -0.0038 [-0.0046, -0.0031] | +2.8% [+2.3%, +3.3%] |
| y_ep | with_history | A+S/hgb - A/hgb | state over arithmetic | 0.008 [0.003, 0.015] | -0.0045 [-0.0086, -0.0008] | -0.0004 [-0.0016, 0.0009] | +0.4% [-0.8%, +1.3%] |
| y_ep | with_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.021 [0.017, 0.025] | -0.0157 [-0.0190, -0.0121] | -0.0057 [-0.0070, -0.0043] | +4.3% [+3.3%, +5.3%] |
| y_ep | with_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.027 [0.022, 0.033] | -0.0221 [-0.0262, -0.0178] | -0.0080 [-0.0094, -0.0066] | +6.7% [+5.5%, +8.0%] |
| y_ep | with_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.025 [0.021, 0.030] | -0.0261 [-0.0303, -0.0221] | -0.0095 [-0.0112, -0.0079] | +7.0% [+5.8%, +8.3%] |
| y_ep | with_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.035 [0.030, 0.041] | -0.0265 [-0.0309, -0.0222] | -0.0084 [-0.0100, -0.0067] | +7.1% [+5.5%, +8.4%] |
| y_ep | with_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.026 [0.019, 0.032] | -0.0279 [-0.0336, -0.0235] | -0.0091 [-0.0112, -0.0074] | +7.5% [+6.1%, +9.3%] |
| y_ep | with_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.026 [0.019, 0.032] | -0.2049 [-0.2256, -0.1855] | -0.0452 [-0.0490, -0.0413] | +28.9% [+26.9%, +31.0%] |
| y_ep | with_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.023 [0.016, 0.029] | -0.0403 [-0.0461, -0.0334] | -0.0150 [-0.0170, -0.0125] | +11.9% [+10.0%, +13.5%] |
| y_ep | no_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.015 [-0.024, -0.007] | 0.0341 [0.0258, 0.0419] | 0.0148 [0.0114, 0.0182] | -11.9% [-14.9%, -9.1%] |
| y_ep | no_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.011 [-0.019, -0.003] | 0.0006 [-0.0051, 0.0060] | 0.0012 [-0.0008, 0.0028] | -1.0% [-2.3%, +0.6%] |
| y_ep | no_history | A+S/logistic - A/logistic | state over arithmetic | 0.002 [-0.001, 0.005] | -0.0066 [-0.0095, -0.0035] | -0.0025 [-0.0036, -0.0013] | +1.8% [+1.0%, +2.6%] |
| y_ep | no_history | A+S/hgb - A/hgb | state over arithmetic | 0.013 [0.006, 0.019] | -0.0024 [-0.0066, 0.0022] | -0.0003 [-0.0019, 0.0012] | +0.3% [-0.9%, +1.5%] |
| y_ep | no_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | -0.003 [-0.004, -0.003] | 0.0058 [0.0051, 0.0064] | 0.0021 [0.0018, 0.0024] | -1.6% [-1.8%, -1.3%] |
| y_ep | no_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | -0.009 [-0.012, -0.006] | 0.0091 [0.0068, 0.0111] | 0.0029 [0.0021, 0.0036] | -2.3% [-2.9%, -1.7%] |
| y_ep | no_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | -0.001 [-0.005, 0.002] | -0.0008 [-0.0035, 0.0022] | -0.0003 [-0.0014, 0.0007] | +0.2% [-0.5%, +1.0%] |
| y_ep | no_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.004 [-0.004, 0.011] | 0.0067 [0.0022, 0.0115] | 0.0026 [0.0010, 0.0044] | -2.0% [-3.6%, -0.8%] |
| y_ep | no_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.007 [-0.017, 0.003] | 0.0073 [-0.0003, 0.0152] | 0.0038 [0.0014, 0.0064] | -3.0% [-5.2%, -1.1%] |
| y_ep | no_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.007 [-0.017, 0.003] | -0.2431 [-0.2726, -0.2112] | -0.0423 [-0.0480, -0.0368] | +24.9% [+22.2%, +27.3%] |
| y_ep | no_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.009 [0.002, 0.016] | -0.0260 [-0.0316, -0.0207] | -0.0107 [-0.0131, -0.0085] | +7.7% [+6.2%, +9.4%] |
| y_half | all | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.030 [-0.035, -0.025] | 0.0472 [0.0417, 0.0522] | 0.0197 [0.0175, 0.0217] | -14.6% [-16.3%, -12.9%] |
| y_half | all | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.020 [-0.026, -0.016] | 0.0082 [0.0052, 0.0122] | 0.0032 [0.0021, 0.0045] | -2.4% [-3.4%, -1.6%] |
| y_half | all | A+S/logistic - A/logistic | state over arithmetic | 0.004 [0.002, 0.006] | -0.0058 [-0.0074, -0.0039] | -0.0020 [-0.0027, -0.0012] | +1.3% [+0.8%, +1.7%] |
| y_half | all | A+S/hgb - A/hgb | state over arithmetic | 0.013 [0.008, 0.018] | -0.0056 [-0.0088, -0.0020] | -0.0009 [-0.0019, 0.0003] | +0.7% [-0.3%, +1.4%] |
| y_half | all | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.012 [0.009, 0.014] | -0.0085 [-0.0105, -0.0065] | -0.0034 [-0.0042, -0.0026] | +2.2% [+1.7%, +2.8%] |
| y_half | all | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.013 [0.009, 0.017] | -0.0097 [-0.0129, -0.0069] | -0.0038 [-0.0048, -0.0029] | +2.8% [+2.1%, +3.5%] |
| y_half | all | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.016 [0.013, 0.019] | -0.0143 [-0.0173, -0.0117] | -0.0054 [-0.0066, -0.0043] | +3.5% [+2.8%, +4.3%] |
| y_half | all | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.026 [0.021, 0.031] | -0.0153 [-0.0188, -0.0118] | -0.0047 [-0.0060, -0.0035] | +3.4% [+2.5%, +4.3%] |
| y_half | all | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.006 [0.000, 0.012] | -0.0072 [-0.0118, -0.0026] | -0.0016 [-0.0029, -0.0001] | +1.2% [+0.1%, +2.1%] |
| y_half | all | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.006 [0.000, 0.012] | -0.2408 [-0.2617, -0.2236] | -0.0359 [-0.0394, -0.0331] | +21.2% [+20.0%, +22.6%] |
| y_half | all | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.019 [0.014, 0.024] | -0.0401 [-0.0448, -0.0352] | -0.0159 [-0.0178, -0.0140] | +10.7% [+9.3%, +11.9%] |
| y_half | in_band | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.005 [-0.027, 0.013] | 0.0412 [0.0343, 0.0483] | 0.0188 [0.0162, 0.0217] | -13.1% [-15.4%, -11.1%] |
| y_half | in_band | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | 0.036 [0.013, 0.055] | -0.0038 [-0.0096, 0.0023] | 0.0001 [-0.0016, 0.0023] | -0.1% [-1.6%, +1.1%] |
| y_half | in_band | A+S/logistic - A/logistic | state over arithmetic | 0.019 [0.012, 0.026] | -0.0066 [-0.0091, -0.0033] | -0.0024 [-0.0035, -0.0011] | +1.5% [+0.7%, +2.1%] |
| y_half | in_band | A+S/hgb - A/hgb | state over arithmetic | 0.026 [0.009, 0.042] | 0.0042 [-0.0024, 0.0115] | 0.0039 [0.0014, 0.0065] | -2.7% [-4.6%, -1.0%] |
| y_half | in_band | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.025 [0.017, 0.033] | -0.0117 [-0.0151, -0.0082] | -0.0045 [-0.0060, -0.0031] | +2.8% [+1.9%, +3.7%] |
| y_half | in_band | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.022 [0.013, 0.033] | -0.0147 [-0.0200, -0.0106] | -0.0061 [-0.0080, -0.0047] | +4.2% [+3.2%, +5.4%] |
| y_half | in_band | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.043 [0.034, 0.053] | -0.0182 [-0.0216, -0.0142] | -0.0069 [-0.0083, -0.0052] | +4.2% [+3.2%, +5.1%] |
| y_half | in_band | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.048 [0.032, 0.067] | -0.0106 [-0.0170, -0.0046] | -0.0022 [-0.0044, 0.0000] | +1.5% [-0.0%, +3.1%] |
| y_half | in_band | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.084 [0.064, 0.102] | -0.0144 [-0.0220, -0.0069] | -0.0021 [-0.0049, 0.0006] | +1.4% [-0.5%, +3.4%] |
| y_half | in_band | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.084 [0.064, 0.102] | -0.0508 [-0.0626, -0.0370] | -0.0033 [-0.0069, 0.0005] | +2.3% [-0.4%, +4.6%] |
| y_half | in_band | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.046 [0.034, 0.060] | -0.0374 [-0.0445, -0.0307] | -0.0140 [-0.0169, -0.0111] | +9.0% [+7.1%, +10.8%] |
| y_half | with_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.035 [-0.042, -0.029] | 0.0494 [0.0430, 0.0563] | 0.0204 [0.0178, 0.0231] | -15.1% [-17.5%, -12.8%] |
| y_half | with_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.020 [-0.026, -0.014] | 0.0063 [0.0027, 0.0105] | 0.0024 [0.0012, 0.0038] | -1.8% [-2.8%, -0.8%] |
| y_half | with_history | A+S/logistic - A/logistic | state over arithmetic | 0.005 [0.002, 0.008] | -0.0065 [-0.0083, -0.0042] | -0.0023 [-0.0032, -0.0013] | +1.5% [+0.8%, +2.0%] |
| y_half | with_history | A+S/hgb - A/hgb | state over arithmetic | 0.012 [0.007, 0.019] | -0.0055 [-0.0099, -0.0010] | -0.0009 [-0.0022, 0.0005] | +0.6% [-0.4%, +1.6%] |
| y_half | with_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.020 [0.016, 0.024] | -0.0176 [-0.0206, -0.0143] | -0.0070 [-0.0083, -0.0057] | +4.6% [+3.7%, +5.4%] |
| y_half | with_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.029 [0.023, 0.035] | -0.0231 [-0.0278, -0.0185] | -0.0088 [-0.0103, -0.0074] | +6.4% [+5.4%, +7.8%] |
| y_half | with_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.025 [0.021, 0.030] | -0.0240 [-0.0281, -0.0208] | -0.0093 [-0.0111, -0.0079] | +6.0% [+5.1%, +7.0%] |
| y_half | with_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.041 [0.035, 0.047] | -0.0286 [-0.0325, -0.0244] | -0.0097 [-0.0111, -0.0082] | +7.0% [+6.0%, +8.1%] |
| y_half | with_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.021 [0.015, 0.028] | -0.0223 [-0.0271, -0.0170] | -0.0073 [-0.0090, -0.0057] | +5.4% [+4.2%, +6.6%] |
| y_half | with_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.021 [0.015, 0.028] | -0.2359 [-0.2641, -0.2128] | -0.0377 [-0.0415, -0.0344] | +22.7% [+21.1%, +24.5%] |
| y_half | with_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.031 [0.026, 0.037] | -0.0477 [-0.0541, -0.0415] | -0.0183 [-0.0207, -0.0157] | +12.5% [+10.8%, +14.0%] |
| y_half | no_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.021 [-0.032, -0.012] | 0.0435 [0.0341, 0.0523] | 0.0187 [0.0153, 0.0222] | -13.9% [-17.0%, -11.1%] |
| y_half | no_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.021 [-0.030, -0.013] | 0.0113 [0.0062, 0.0167] | 0.0045 [0.0028, 0.0064] | -3.4% [-4.8%, -2.0%] |
| y_half | no_history | A+S/logistic - A/logistic | state over arithmetic | 0.003 [0.000, 0.007] | -0.0046 [-0.0076, -0.0016] | -0.0014 [-0.0026, -0.0002] | +0.9% [+0.2%, +1.7%] |
| y_half | no_history | A+S/hgb - A/hgb | state over arithmetic | 0.015 [0.007, 0.021] | -0.0058 [-0.0105, -0.0002] | -0.0010 [-0.0028, 0.0010] | +0.7% [-0.7%, +2.0%] |
| y_half | no_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | -0.003 [-0.003, -0.002] | 0.0070 [0.0062, 0.0077] | 0.0027 [0.0024, 0.0030] | -1.8% [-2.0%, -1.6%] |
| y_half | no_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | -0.010 [-0.013, -0.007] | 0.0130 [0.0105, 0.0157] | 0.0047 [0.0037, 0.0056] | -3.4% [-4.1%, -2.6%] |
| y_half | no_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.001 [-0.003, 0.004] | 0.0024 [-0.0003, 0.0053] | 0.0013 [0.0002, 0.0024] | -0.9% [-1.6%, -0.1%] |
| y_half | no_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.005 [-0.004, 0.012] | 0.0072 [0.0015, 0.0129] | 0.0036 [0.0015, 0.0056] | -2.6% [-4.1%, -1.1%] |
| y_half | no_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.017 [-0.026, -0.007] | 0.0185 [0.0117, 0.0253] | 0.0082 [0.0056, 0.0106] | -6.1% [-8.1%, -4.1%] |
| y_half | no_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.017 [-0.026, -0.007] | -0.2491 [-0.2847, -0.2160] | -0.0329 [-0.0387, -0.0273] | +18.8% [+16.0%, +21.4%] |
| y_half | no_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.004 [-0.004, 0.013] | -0.0273 [-0.0340, -0.0203] | -0.0118 [-0.0147, -0.0088] | +7.7% [+5.8%, +9.4%] |

## Calibration (test rows)

| Target | Features | Model | ECE (10 equal-weight bins) | Logit slope | Logit intercept | Mean predicted | Base rate |
|---|---|---|---|---|---|---|---|
| y24 | arith_raw | formula | 0.1487 | 0.591 | -1.449 | 0.2694 | 0.1235 |
| y24 | arith_cal | logistic | 0.0197 | 1.173 | +0.326 | 0.1139 | 0.1235 |
| y24 | A | hgb | 0.0214 | 0.776 | -0.098 | 0.1109 | 0.1235 |
| y24 | A+S+T | logistic | 0.0097 | 0.962 | -0.111 | 0.1292 | 0.1235 |
| y24 | A+S+T | hgb | 0.0196 | 0.789 | -0.058 | 0.1103 | 0.1235 |
| y_ep | A+S+T | hgb | 0.0241 | 0.866 | -0.313 | 0.1940 | 0.1722 |
| y_half | A+S+T | hgb | 0.0287 | 0.847 | -0.318 | 0.2224 | 0.1970 |

## Permutation importance (HGB A+S+T, test rows, increase in weighted log loss)

| Target | Level | Name | Increase | SD |
|---|---|---|---|---|
| y24 | feature | 10 | 0.09312 | 0.00193 |
| y24 | feature | 7 | 0.06385 | 0.00048 |
| y24 | feature | 8 | 0.01446 | 0.00082 |
| y24 | feature | 20 | 0.00511 | 0.00040 |
| y24 | feature | 34 | 0.00395 | 0.00015 |
| y24 | feature | 23 | 0.00315 | 0.00038 |
| y24 | feature | 11 | 0.00304 | 0.00003 |
| y24 | feature | 5 | 0.00264 | 0.00021 |
| y24 | feature | 25 | 0.00247 | 0.00009 |
| y24 | feature | 30 | 0.00185 | 0.00025 |
| y24 | feature | 31 | 0.00171 | 0.00012 |
| y24 | feature | 35 | 0.00165 | 0.00003 |
| y24 | feature | 15 | 0.00154 | 0.00013 |
| y24 | feature | 14 | 0.00125 | 0.00028 |
| y24 | feature | 28 | 0.00112 | 0.00004 |
| y24 | feature | 6 | 0.00098 | 0.00028 |
| y24 | feature | 33 | 0.00077 | 0.00008 |
| y24 | feature | 4 | 0.00069 | 0.00002 |
| y24 | feature | 3 | 0.00065 | 0.00002 |
| y24 | feature | 18 | 0.00049 | 0.00018 |
| y24 | feature | 17 | 0.00046 | 0.00009 |
| y24 | feature | 22 | 0.00045 | 0.00031 |
| y24 | feature | 12 | 0.00039 | 0.00008 |
| y24 | feature | 29 | 0.00032 | 0.00008 |
| y24 | feature | 39 | 0.00032 | 0.00009 |
| y24 | feature | 40 | 0.00017 | 0.00004 |
| y24 | feature | 16 | 0.00011 | 0.00003 |
| y24 | feature | 38 | 0.00010 | 0.00003 |
| y24 | feature | 21 | 0.00008 | 0.00003 |
| y24 | feature | 13 | 0.00003 | 0.00001 |
| y24 | feature | 26 | 0.00003 | 0.00001 |
| y24 | feature | 24 | 0.00002 | 0.00003 |
| y24 | feature | 19 | 0.00000 | 0.00000 |
| y24 | feature | 27 | 0.00000 | 0.00000 |
| y24 | feature | 32 | 0.00000 | 0.00000 |
| y24 | feature | 41 | -0.00007 | 0.00019 |
| y24 | feature | 37 | -0.00010 | 0.00013 |
| y24 | feature | 9 | -0.00031 | 0.00007 |
| y24 | feature | 36 | -0.00031 | 0.00005 |
| y24 | group | 0 | 0.34430 | 0.00587 |
| y24 | group | 1 | 0.01556 | 0.00083 |
| y24 | group | 2 | 0.00991 | 0.00053 |
| y_ep | group | 42 | 0.18851 | 0.00262 |
| y_ep | group | 44 | 0.02377 | 0.00128 |
| y_ep | group | 43 | 0.02025 | 0.00064 |
| y_half | group | 45 | 0.20222 | 0.00242 |
| y_half | group | 46 | 0.02325 | 0.00060 |
| y_half | group | 47 | 0.01817 | 0.00135 |

## Placebo: trait columns shuffled across traders (Brier skill of A+S+T over A+S)

| Target | Model | Subset | True trait skill [CI] | Shuffled trait skill [CI] | dAUROC true | dAUROC shuffled | AUROC A+S / true / shuffled |
|---|---|---|---|---|---|---|---|
| y24 | logistic | all | +1.6% [+1.0%, +2.2%] | -1.2% [-1.6%, -0.7%] | +0.0047 | -0.0025 | 0.880 / 0.885 / 0.878 |
| y24 | logistic | with_history | +2.6% [+1.6%, +3.6%] | -1.3% [-1.8%, -0.7%] | +0.0073 | -0.0029 | 0.883 / 0.890 / 0.880 |
| y24 | hgb | all | +2.2% [+1.5%, +2.8%] | -0.5% [-0.9%, -0.2%] | +0.0046 | -0.0011 | 0.881 / 0.885 / 0.880 |
| y24 | hgb | with_history | +2.9% [+1.9%, +3.8%] | -0.5% [-1.0%, -0.1%] | +0.0069 | -0.0010 | 0.884 / 0.891 / 0.883 |
| y_ep | logistic | all | +2.1% [+1.4%, +2.7%] | -2.1% [-2.5%, -1.8%] | +0.0129 | -0.0019 | 0.779 / 0.792 / 0.777 |
| y_ep | logistic | with_history | +4.3% [+3.3%, +5.3%] | -2.2% [-2.7%, -1.8%] | +0.0214 | -0.0027 | 0.782 / 0.804 / 0.780 |
| y_ep | hgb | all | +3.3% [+2.5%, +4.1%] | -0.2% [-0.5%, +0.1%] | +0.0139 | -0.0005 | 0.795 / 0.809 / 0.795 |
| y_ep | hgb | with_history | +6.7% [+5.5%, +8.0%] | -0.3% [-0.6%, +0.1%] | +0.0273 | -0.0004 | 0.800 / 0.827 / 0.799 |
| y_half | logistic | all | +2.2% [+1.7%, +2.8%] | -1.4% [-1.7%, -1.1%] | +0.0116 | -0.0020 | 0.756 / 0.768 / 0.754 |
| y_half | logistic | with_history | +4.6% [+3.7%, +5.4%] | -1.5% [-1.8%, -1.2%] | +0.0200 | -0.0024 | 0.753 / 0.773 / 0.751 |
| y_half | hgb | all | +2.8% [+2.1%, +3.5%] | -0.0% [-0.4%, +0.3%] | +0.0128 | -0.0008 | 0.774 / 0.787 / 0.774 |
| y_half | hgb | with_history | +6.4% [+5.4%, +7.8%] | -0.2% [-0.5%, +0.3%] | +0.0287 | -0.0009 | 0.776 / 0.805 / 0.775 |

## Static decision value (test rows): share captured by clipping the top-ranked decisions

| Budget on | Budget | Score | y24 decisions captured [CI] | y_ep decisions captured | Liquidated legs captured (any decision) | Liquidated-leg collateral captured [CI] | Destroyed collateral on liquidated legs captured | Notional clipped | Decisions clipped |
|---|---|---|---|---|---|---|---|---|---|
| decisions | 5% | hgb A+S+T | +23.1% [+22.0%, +24.5%] | 17.3% | 20.6% | +6.5% [+4.0%, +10.1%] | 5.0% | 4.5% | 5.0% |
| decisions | 10% | hgb A+S+T | +41.4% [+40.0%, +43.2%] | 31.2% | 35.8% | +12.1% [+8.8%, +16.0%] | 9.4% | 8.8% | 10.0% |
| decisions | 20% | hgb A+S+T | +67.6% [+66.1%, +69.1%] | 52.6% | 57.6% | +26.4% [+21.3%, +33.6%] | 22.3% | 18.3% | 20.0% |
| decisions | 5% | hgb A+S | +22.1% [+21.1%, +23.4%] | 16.6% | 19.8% | +7.1% [+4.4%, +10.2%] | 5.4% | 4.2% | 5.0% |
| decisions | 10% | hgb A+S | +39.4% [+38.1%, +41.1%] | 29.8% | 34.2% | +11.9% [+8.7%, +15.7%] | 9.5% | 8.7% | 10.0% |
| decisions | 20% | hgb A+S | +66.5% [+64.8%, +68.1%] | 51.6% | 56.8% | +24.2% [+19.4%, +30.9%] | 19.9% | 18.2% | 20.0% |
| decisions | 5% | hgb A | +21.7% [+20.7%, +23.0%] | 16.0% | 19.0% | +7.2% [+4.4%, +10.1%] | 5.5% | 5.3% | 5.0% |
| decisions | 10% | hgb A | +39.1% [+37.6%, +40.7%] | 29.2% | 33.5% | +14.6% [+10.6%, +18.0%] | 11.8% | 9.5% | 10.0% |
| decisions | 20% | hgb A | +64.8% [+63.4%, +66.5%] | 50.1% | 55.0% | +29.3% [+22.7%, +36.0%] | 25.5% | 18.7% | 20.0% |
| decisions | 5% | logistic A+S+T | +22.9% [+21.7%, +24.0%] | 17.3% | 19.6% | +8.3% [+5.5%, +11.4%] | 6.3% | 4.5% | 5.0% |
| decisions | 10% | logistic A+S+T | +41.6% [+40.0%, +43.1%] | 31.6% | 35.0% | +13.9% [+11.2%, +18.7%] | 11.1% | 9.9% | 10.0% |
| decisions | 20% | logistic A+S+T | +67.5% [+66.2%, +69.4%] | 52.6% | 56.5% | +30.5% [+24.2%, +36.7%] | 25.5% | 21.0% | 20.0% |
| decisions | 5% | arithmetic p (first passage) | +22.7% [+21.5%, +23.8%] | 16.6% | 20.0% | +10.0% [+6.0%, +15.2%] | 6.9% | 8.9% | 5.0% |
| decisions | 10% | arithmetic p (first passage) | +40.3% [+38.7%, +41.9%] | 29.9% | 34.6% | +15.1% [+11.1%, +21.6%] | 11.2% | 15.3% | 10.0% |
| decisions | 20% | arithmetic p (first passage) | +65.6% [+64.1%, +67.2%] | 49.8% | 54.5% | +28.6% [+22.8%, +35.8%] | 23.9% | 26.3% | 20.0% |
| decisions | 5% | distance/sigma (closest first) | +22.7% [+21.5%, +23.8%] | 16.6% | 20.0% | +10.0% [+6.0%, +15.2%] | 6.9% | 8.9% | 5.0% |
| decisions | 10% | distance/sigma (closest first) | +40.3% [+38.7%, +41.9%] | 29.9% | 34.6% | +15.1% [+11.1%, +21.6%] | 11.2% | 15.3% | 10.0% |
| decisions | 20% | distance/sigma (closest first) | +65.6% [+64.1%, +67.2%] | 49.8% | 54.5% | +28.6% [+22.8%, +35.8%] | 23.9% | 26.3% | 20.0% |
| decisions | 5% | leverage S/C (highest first) | +20.1% [+18.9%, +21.4%] | 14.8% | 18.1% | +5.7% [+2.8%, +10.4%] | 3.7% | 5.5% | 5.0% |
| decisions | 10% | leverage S/C (highest first) | +38.6% [+37.2%, +40.1%] | 28.5% | 34.2% | +11.2% [+7.1%, +16.4%] | 7.3% | 12.4% | 10.0% |
| decisions | 20% | leverage S/C (highest first) | +63.3% [+61.7%, +64.9%] | 48.1% | 54.8% | +21.4% [+15.5%, +27.9%] | 15.7% | 25.5% | 20.0% |
| decisions | 5% | random | +5.0% [+4.5%, +5.5%] | 5.0% | 6.4% | +5.7% [+3.9%, +9.1%] | 6.0% | 4.6% | 5.0% |
| decisions | 10% | random | +10.0% [+9.3%, +10.7%] | 10.1% | 12.6% | +10.1% [+7.4%, +14.0%] | 10.7% | 9.4% | 10.0% |
| decisions | 20% | random | +20.6% [+19.6%, +21.6%] | 20.7% | 25.0% | +19.5% [+16.1%, +23.6%] | 20.3% | 21.3% | 20.0% |
| decisions | 5% | oracle (y24) | +40.5% [+38.7%, +42.5%] | 29.0% | 27.0% | +51.6% [+43.6%, +61.0%] | 47.8% | 10.6% | 5.0% |
| decisions | 10% | oracle (y24) | +81.0% [+77.5%, +85.0%] | 58.1% | 59.9% | +52.6% [+44.4%, +62.1%] | 48.6% | 11.0% | 10.0% |
| decisions | 20% | oracle (y24) | +100.0% [+100.0%, +100.0%] | 74.4% | 79.4% | +58.6% [+52.2%, +66.0%] | 55.1% | 18.8% | 20.0% |
| notional | 5% | hgb A+S+T | +25.5% [+16.2%, +38.4%] | 19.1% | 22.6% | +7.2% [+5.3%, +10.6%] | 5.5% | 5.0% | 5.6% |
| notional | 10% | hgb A+S+T | +45.7% [+31.7%, +57.8%] | 34.6% | 39.4% | +15.0% [+10.1%, +19.8%] | 11.8% | 10.2% | 11.4% |
| notional | 20% | hgb A+S+T | +70.2% [+62.5%, +79.7%] | 54.9% | 59.8% | +28.4% [+23.2%, +35.4%] | 24.1% | 20.0% | 21.3% |
| notional | 5% | hgb A+S | +26.5% [+15.1%, +35.4%] | 20.0% | 23.4% | +8.4% [+5.8%, +10.5%] | 6.5% | 5.5% | 6.2% |
| notional | 10% | hgb A+S | +45.4% [+33.3%, +58.6%] | 34.5% | 39.2% | +14.3% [+10.3%, +20.0%] | 11.7% | 10.0% | 11.9% |
| notional | 20% | hgb A+S | +70.9% [+61.7%, +80.8%] | 55.5% | 60.5% | +26.7% [+21.4%, +33.8%] | 22.4% | 20.5% | 22.2% |
| notional | 5% | hgb A | +20.6% [+10.4%, +31.9%] | 15.1% | 18.0% | +6.9% [+4.8%, +9.5%] | 5.3% | 5.1% | 4.7% |
| notional | 10% | hgb A | +42.4% [+26.6%, +55.2%] | 31.8% | 36.3% | +15.3% [+10.5%, +22.5%] | 12.4% | 10.0% | 11.1% |
| notional | 20% | hgb A | +68.3% [+60.7%, +79.0%] | 53.3% | 58.2% | +31.3% [+25.1%, +38.2%] | 27.5% | 20.0% | 21.7% |
| notional | 5% | logistic A+S+T | +25.1% [+14.5%, +37.5%] | 19.0% | 21.4% | +9.0% [+5.7%, +11.9%] | 6.9% | 5.3% | 5.5% |
| notional | 10% | logistic A+S+T | +41.8% [+31.0%, +52.8%] | 31.8% | 35.3% | +14.8% [+11.2%, +19.8%] | 11.6% | 10.5% | 10.1% |
| notional | 20% | logistic A+S+T | +66.1% [+54.9%, +76.0%] | 51.4% | 55.3% | +28.6% [+22.1%, +36.3%] | 23.8% | 20.0% | 19.2% |
| notional | 5% | arithmetic p (first passage) | +12.3% [+6.7%, +23.2%] | 8.9% | 11.0% | +6.5% [+4.8%, +10.4%] | 4.3% | 5.0% | 2.5% |
| notional | 10% | arithmetic p (first passage) | +27.0% [+16.4%, +39.0%] | 19.7% | 23.6% | +11.1% [+7.9%, +14.5%] | 7.7% | 10.3% | 6.1% |
| notional | 20% | arithmetic p (first passage) | +52.9% [+40.9%, +64.3%] | 39.6% | 44.6% | +21.5% [+16.1%, +28.3%] | 17.1% | 20.0% | 14.5% |
| notional | 5% | distance/sigma (closest first) | +12.3% [+6.7%, +23.2%] | 8.9% | 11.0% | +6.5% [+4.8%, +10.4%] | 4.3% | 5.0% | 2.5% |
| notional | 10% | distance/sigma (closest first) | +27.0% [+16.4%, +39.0%] | 19.7% | 23.6% | +11.1% [+7.9%, +14.5%] | 7.7% | 10.3% | 6.1% |
| notional | 20% | distance/sigma (closest first) | +52.9% [+40.9%, +64.3%] | 39.6% | 44.6% | +21.5% [+16.1%, +28.3%] | 17.1% | 20.0% | 14.5% |
| notional | 5% | leverage S/C (highest first) | +16.9% [+15.3%, +23.4%] | 12.5% | 15.4% | +5.2% [+3.1%, +8.4%] | 3.4% | 5.1% | 4.3% |
| notional | 10% | leverage S/C (highest first) | +33.1% [+26.7%, +41.7%] | 24.3% | 29.8% | +9.8% [+6.9%, +13.8%] | 6.3% | 10.0% | 8.3% |
| notional | 20% | leverage S/C (highest first) | +52.6% [+44.0%, +65.2%] | 39.5% | 44.9% | +18.1% [+13.4%, +23.3%] | 12.8% | 20.0% | 14.9% |
| notional | 5% | random | +5.4% [+4.5%, +6.6%] | 5.4% | 6.9% | +5.9% [+4.1%, +9.2%] | 6.2% | 5.1% | 5.4% |
| notional | 10% | random | +10.9% [+9.3%, +12.4%] | 10.9% | 13.6% | +10.7% [+7.5%, +15.0%] | 11.3% | 10.1% | 10.8% |
| notional | 20% | random | +19.8% [+17.6%, +22.2%] | 19.9% | 24.2% | +19.0% [+14.8%, +23.3%] | 19.9% | 20.0% | 19.3% |
| notional | 5% | oracle (y24) | +1.6% [+0.5%, +5.7%] | 1.1% | 1.0% | +25.0% [+16.0%, +37.7%] | 23.5% | 5.0% | 0.2% |
| notional | 10% | oracle (y24) | +22.7% [+5.6%, +100.0%] | 16.3% | 14.1% | +49.6% [+38.0%, +57.6%] | 46.1% | 10.0% | 2.8% |
| notional | 20% | oracle (y24) | +100.0% [+100.0%, +100.0%] | 74.9% | 80.0% | +59.2% [+53.7%, +67.1%] | 55.7% | 20.0% | 21.5% |

## Paired differences in capture (score - reference, same budget)

| Budget on | Budget | Score | Reference | d y24 captured [CI] | d y_ep captured [CI] | d liquidated collateral captured [CI] |
|---|---|---|---|---|---|---|
| decisions | 5% | hgb A+S+T | leverage S/C (highest first) | +3.0% [+1.9%, +4.1%] | +2.5% [+1.8%, +3.2%] | +0.7% [-4.3%, +5.2%] |
| decisions | 10% | hgb A+S+T | leverage S/C (highest first) | +2.8% [+1.7%, +3.9%] | +2.8% [+1.9%, +3.6%] | +0.8% [-2.2%, +3.2%] |
| decisions | 20% | hgb A+S+T | leverage S/C (highest first) | +4.3% [+3.0%, +5.7%] | +4.5% [+3.4%, +5.6%] | +5.0% [+2.2%, +9.3%] |
| decisions | 5% | hgb A+S+T | hgb A | +1.4% [+0.6%, +2.2%] | +1.4% [+0.8%, +2.0%] | -0.7% [-2.7%, +1.4%] |
| decisions | 10% | hgb A+S+T | hgb A | +2.4% [+1.5%, +3.4%] | +2.1% [+1.3%, +2.9%] | -2.6% [-5.3%, -0.1%] |
| decisions | 20% | hgb A+S+T | hgb A | +2.8% [+1.9%, +3.8%] | +2.5% [+1.7%, +3.2%] | -2.8% [-6.6%, +1.1%] |
| decisions | 5% | hgb A+S+T | random | +18.1% [+17.0%, +19.6%] | +12.4% [+11.4%, +13.3%] | +0.7% [-4.1%, +4.7%] |
| decisions | 10% | hgb A+S+T | random | +31.4% [+29.5%, +33.3%] | +21.2% [+19.8%, +22.4%] | +2.0% [-4.0%, +6.7%] |
| decisions | 20% | hgb A+S+T | random | +47.0% [+45.0%, +49.1%] | +31.9% [+30.3%, +33.6%] | +7.0% [-0.0%, +15.2%] |
| decisions | 5% | hgb A+S | leverage S/C (highest first) | +2.0% [+0.8%, +3.2%] | +1.8% [+0.9%, +2.7%] | +1.3% [-2.7%, +5.1%] |
| decisions | 10% | hgb A+S | leverage S/C (highest first) | +0.8% [-0.3%, +2.0%] | +1.4% [+0.6%, +2.2%] | +0.7% [-2.2%, +3.0%] |
| decisions | 20% | hgb A+S | leverage S/C (highest first) | +3.2% [+1.8%, +4.4%] | +3.5% [+2.6%, +4.5%] | +2.8% [-0.4%, +6.0%] |
| decisions | 5% | hgb A+S | hgb A | +0.4% [-0.5%, +1.2%] | +0.7% [+0.0%, +1.3%] | -0.1% [-1.7%, +1.3%] |
| decisions | 10% | hgb A+S | hgb A | +0.4% [-0.4%, +1.3%] | +0.6% [+0.0%, +1.3%] | -2.7% [-5.6%, -0.0%] |
| decisions | 20% | hgb A+S | hgb A | +1.7% [+0.9%, +2.6%] | +1.5% [+0.9%, +2.2%] | -5.1% [-9.7%, -1.1%] |
| decisions | 5% | hgb A+S | random | +17.1% [+15.9%, +18.5%] | +11.7% [+10.8%, +12.6%] | +1.3% [-3.4%, +5.3%] |
| decisions | 10% | hgb A+S | random | +29.4% [+27.7%, +31.3%] | +19.8% [+18.7%, +21.0%] | +1.9% [-3.7%, +6.5%] |
| decisions | 20% | hgb A+S | random | +45.9% [+43.6%, +48.0%] | +31.0% [+29.4%, +32.6%] | +4.7% [-3.1%, +12.0%] |
| decisions | 5% | hgb A | leverage S/C (highest first) | +1.6% [+0.6%, +2.7%] | +1.1% [+0.3%, +1.9%] | +1.4% [-3.3%, +5.5%] |
| decisions | 10% | hgb A | leverage S/C (highest first) | +0.4% [-0.8%, +1.4%] | +0.7% [-0.1%, +1.5%] | +3.4% [-0.8%, +7.3%] |
| decisions | 20% | hgb A | leverage S/C (highest first) | +1.5% [+0.5%, +2.5%] | +2.0% [+1.2%, +2.8%] | +7.8% [+3.1%, +13.8%] |
| decisions | 5% | hgb A | random | +16.7% [+15.6%, +18.0%] | +11.0% [+10.1%, +11.8%] | +1.4% [-3.2%, +5.0%] |
| decisions | 10% | hgb A | random | +29.0% [+27.3%, +30.8%] | +19.1% [+18.0%, +20.5%] | +4.6% [-1.6%, +8.9%] |
| decisions | 20% | hgb A | random | +44.2% [+42.4%, +46.0%] | +29.5% [+28.0%, +31.3%] | +9.8% [+2.1%, +17.3%] |
| decisions | 5% | logistic A+S+T | leverage S/C (highest first) | +2.8% [+1.7%, +4.0%] | +2.5% [+1.8%, +3.3%] | +2.6% [-2.3%, +7.0%] |
| decisions | 10% | logistic A+S+T | leverage S/C (highest first) | +3.0% [+1.9%, +4.0%] | +3.1% [+2.3%, +4.0%] | +2.7% [-0.1%, +6.3%] |
| decisions | 20% | logistic A+S+T | leverage S/C (highest first) | +4.2% [+3.0%, +5.6%] | +4.5% [+3.5%, +5.6%] | +9.0% [+5.1%, +13.9%] |
| decisions | 5% | logistic A+S+T | hgb A | +1.2% [+0.3%, +2.1%] | +1.4% [+0.7%, +2.1%] | +1.1% [-1.0%, +3.6%] |
| decisions | 10% | logistic A+S+T | hgb A | +2.5% [+1.6%, +3.7%] | +2.4% [+1.6%, +3.3%] | -0.7% [-2.5%, +2.5%] |
| decisions | 20% | logistic A+S+T | hgb A | +2.7% [+1.5%, +3.9%] | +2.5% [+1.6%, +3.5%] | +1.2% [-2.2%, +4.4%] |
| decisions | 5% | logistic A+S+T | random | +17.9% [+16.7%, +19.2%] | +12.4% [+11.3%, +13.2%] | +2.6% [-2.3%, +6.6%] |
| decisions | 10% | logistic A+S+T | random | +31.5% [+29.8%, +33.3%] | +21.5% [+20.4%, +22.9%] | +3.8% [-1.1%, +8.9%] |
| decisions | 20% | logistic A+S+T | random | +46.9% [+45.1%, +49.1%] | +32.0% [+30.4%, +33.8%] | +11.0% [+3.2%, +18.6%] |
| decisions | 5% | arithmetic p (first passage) | leverage S/C (highest first) | +2.6% [+1.6%, +3.6%] | +1.7% [+1.0%, +2.5%] | +4.3% [+1.8%, +7.4%] |
| decisions | 10% | arithmetic p (first passage) | leverage S/C (highest first) | +1.7% [+0.7%, +2.5%] | +1.4% [+0.7%, +2.0%] | +3.9% [+2.4%, +5.8%] |
| decisions | 20% | arithmetic p (first passage) | leverage S/C (highest first) | +2.3% [+1.2%, +3.5%] | +1.7% [+0.8%, +2.5%] | +7.1% [+4.3%, +10.5%] |
| decisions | 5% | arithmetic p (first passage) | hgb A | +0.9% [+0.1%, +1.9%] | +0.6% [+0.0%, +1.2%] | +2.9% [-0.5%, +6.8%] |
| decisions | 10% | arithmetic p (first passage) | hgb A | +1.2% [+0.3%, +2.3%] | +0.7% [-0.0%, +1.4%] | +0.5% [-3.0%, +4.6%] |
| decisions | 20% | arithmetic p (first passage) | hgb A | +0.8% [-0.1%, +1.9%] | -0.3% [-1.2%, +0.4%] | -0.7% [-5.7%, +3.8%] |
| decisions | 5% | arithmetic p (first passage) | random | +17.7% [+16.5%, +18.9%] | +11.6% [+10.7%, +12.4%] | +4.3% [-0.9%, +10.4%] |
| decisions | 10% | arithmetic p (first passage) | random | +30.2% [+28.5%, +31.9%] | +19.8% [+18.6%, +21.0%] | +5.1% [-1.9%, +12.0%] |
| decisions | 20% | arithmetic p (first passage) | random | +45.0% [+43.3%, +46.9%] | +29.1% [+27.7%, +30.8%] | +9.1% [+1.9%, +17.0%] |
| decisions | 5% | distance/sigma (closest first) | leverage S/C (highest first) | +2.6% [+1.6%, +3.6%] | +1.7% [+1.0%, +2.5%] | +4.3% [+1.8%, +7.4%] |
| decisions | 10% | distance/sigma (closest first) | leverage S/C (highest first) | +1.7% [+0.7%, +2.5%] | +1.4% [+0.7%, +2.0%] | +3.9% [+2.4%, +5.8%] |
| decisions | 20% | distance/sigma (closest first) | leverage S/C (highest first) | +2.3% [+1.2%, +3.5%] | +1.7% [+0.8%, +2.5%] | +7.1% [+4.3%, +10.5%] |
| decisions | 5% | distance/sigma (closest first) | hgb A | +0.9% [+0.1%, +1.9%] | +0.6% [+0.0%, +1.2%] | +2.9% [-0.5%, +6.8%] |
| decisions | 10% | distance/sigma (closest first) | hgb A | +1.2% [+0.3%, +2.3%] | +0.7% [-0.0%, +1.4%] | +0.5% [-3.0%, +4.6%] |
| decisions | 20% | distance/sigma (closest first) | hgb A | +0.8% [-0.1%, +1.9%] | -0.3% [-1.2%, +0.4%] | -0.7% [-5.7%, +3.8%] |
| decisions | 5% | distance/sigma (closest first) | random | +17.7% [+16.5%, +18.9%] | +11.6% [+10.7%, +12.4%] | +4.3% [-0.9%, +10.4%] |
| decisions | 10% | distance/sigma (closest first) | random | +30.2% [+28.5%, +31.9%] | +19.8% [+18.6%, +21.0%] | +5.1% [-1.9%, +12.0%] |
| decisions | 20% | distance/sigma (closest first) | random | +45.0% [+43.3%, +46.9%] | +29.1% [+27.7%, +30.8%] | +9.1% [+1.9%, +17.0%] |
| notional | 5% | hgb A+S+T | leverage S/C (highest first) | +8.6% [-3.5%, +19.5%] | +6.6% [-2.3%, +14.8%] | +2.0% [-0.3%, +5.3%] |
| notional | 10% | hgb A+S+T | leverage S/C (highest first) | +12.6% [+1.6%, +19.6%] | +10.3% [+1.7%, +16.3%] | +5.2% [+1.0%, +9.8%] |
| notional | 20% | hgb A+S+T | leverage S/C (highest first) | +17.7% [+12.3%, +21.4%] | +15.4% [+11.4%, +18.7%] | +10.4% [+6.9%, +16.1%] |
| notional | 5% | hgb A+S+T | hgb A | +4.9% [-3.9%, +14.0%] | +4.0% [-2.4%, +10.8%] | +0.3% [-1.3%, +2.8%] |
| notional | 10% | hgb A+S+T | hgb A | +3.3% [-4.0%, +11.7%] | +2.8% [-2.9%, +9.4%] | -0.4% [-5.7%, +2.9%] |
| notional | 20% | hgb A+S+T | hgb A | +1.9% [-1.6%, +5.9%] | +1.6% [-1.4%, +5.2%] | -2.9% [-7.5%, +1.9%] |
| notional | 5% | hgb A+S+T | random | +20.2% [+10.2%, +33.0%] | +13.8% [+6.2%, +23.6%] | +1.3% [-1.9%, +5.5%] |
| notional | 10% | hgb A+S+T | random | +34.8% [+19.6%, +47.7%] | +23.7% [+11.9%, +34.6%] | +4.3% [-1.9%, +9.9%] |
| notional | 20% | hgb A+S+T | random | +50.4% [+42.1%, +60.9%] | +35.0% [+27.6%, +44.5%] | +9.4% [+3.4%, +17.0%] |
| notional | 5% | hgb A+S | leverage S/C (highest first) | +9.6% [-4.5%, +17.7%] | +7.5% [-3.2%, +13.7%] | +3.2% [+0.8%, +5.0%] |
| notional | 10% | hgb A+S | leverage S/C (highest first) | +12.2% [+4.1%, +19.2%] | +10.2% [+3.9%, +15.4%] | +4.5% [+0.8%, +8.9%] |
| notional | 20% | hgb A+S | leverage S/C (highest first) | +18.3% [+10.9%, +22.2%] | +16.0% [+10.1%, +19.9%] | +8.7% [+4.6%, +14.5%] |
| notional | 5% | hgb A+S | hgb A | +5.9% [+1.1%, +9.2%] | +4.9% [+1.2%, +7.4%] | +1.5% [-0.9%, +2.8%] |
| notional | 10% | hgb A+S | hgb A | +3.0% [-3.2%, +8.5%] | +2.7% [-2.2%, +7.0%] | -1.0% [-6.4%, +2.2%] |
| notional | 20% | hgb A+S | hgb A | +2.5% [-2.3%, +6.0%] | +2.2% [-2.0%, +5.3%] | -4.6% [-9.8%, +0.6%] |
| notional | 5% | hgb A+S | random | +21.2% [+9.9%, +30.5%] | +14.7% [+5.9%, +21.4%] | +2.5% [-1.7%, +5.4%] |
| notional | 10% | hgb A+S | random | +34.5% [+21.5%, +48.5%] | +23.6% [+13.6%, +34.4%] | +3.7% [-2.4%, +9.4%] |
| notional | 20% | hgb A+S | random | +51.1% [+41.5%, +61.6%] | +35.6% [+27.3%, +44.4%] | +7.7% [+1.7%, +16.2%] |
| notional | 5% | hgb A | leverage S/C (highest first) | +3.7% [-9.7%, +14.0%] | +2.6% [-7.0%, +10.5%] | +1.7% [-1.0%, +4.7%] |
| notional | 10% | hgb A | leverage S/C (highest first) | +9.3% [-2.3%, +17.1%] | +7.5% [-1.7%, +13.6%] | +5.5% [+0.7%, +13.0%] |
| notional | 20% | hgb A | leverage S/C (highest first) | +15.8% [+11.4%, +18.2%] | +13.8% [+10.8%, +16.3%] | +13.3% [+7.9%, +21.2%] |
| notional | 5% | hgb A | random | +15.2% [+5.0%, +26.8%] | +9.8% [+2.3%, +18.4%] | +1.0% [-2.5%, +4.4%] |
| notional | 10% | hgb A | random | +31.5% [+14.4%, +44.6%] | +20.9% [+7.9%, +31.2%] | +4.7% [-2.3%, +12.2%] |
| notional | 20% | hgb A | random | +48.5% [+40.0%, +59.2%] | +33.4% [+25.8%, +43.0%] | +12.3% [+5.6%, +20.2%] |
| notional | 5% | logistic A+S+T | leverage S/C (highest first) | +8.2% [-6.1%, +19.6%] | +6.5% [-4.1%, +15.3%] | +3.9% [+1.1%, +6.7%] |
| notional | 10% | logistic A+S+T | leverage S/C (highest first) | +8.7% [-0.1%, +16.7%] | +7.5% [+0.6%, +13.3%] | +5.0% [+1.9%, +8.8%] |
| notional | 20% | logistic A+S+T | leverage S/C (highest first) | +13.5% [+8.0%, +16.6%] | +11.9% [+8.0%, +14.6%] | +10.6% [+6.1%, +17.6%] |
| notional | 5% | logistic A+S+T | hgb A | +4.5% [-0.1%, +9.6%] | +3.9% [+0.4%, +7.8%] | +2.2% [-0.4%, +4.4%] |
| notional | 10% | logistic A+S+T | hgb A | -0.6% [-7.7%, +6.7%] | -0.0% [-5.6%, +5.3%] | -0.5% [-6.0%, +3.3%] |
| notional | 20% | logistic A+S+T | hgb A | -2.2% [-7.2%, +0.8%] | -1.9% [-6.2%, +0.9%] | -2.7% [-7.3%, +1.8%] |
| notional | 5% | logistic A+S+T | random | +19.7% [+9.1%, +32.3%] | +13.7% [+5.3%, +22.9%] | +3.2% [-1.3%, +7.0%] |
| notional | 10% | logistic A+S+T | random | +30.9% [+19.2%, +42.3%] | +20.9% [+11.7%, +29.6%] | +4.1% [-1.6%, +9.2%] |
| notional | 20% | logistic A+S+T | random | +46.3% [+35.0%, +55.8%] | +31.5% [+22.2%, +39.7%] | +9.6% [+3.5%, +18.0%] |
| notional | 5% | arithmetic p (first passage) | leverage S/C (highest first) | -4.6% [-11.5%, +1.3%] | -3.6% [-8.7%, +0.7%] | +1.3% [-0.0%, +3.6%] |
| notional | 10% | arithmetic p (first passage) | leverage S/C (highest first) | -6.1% [-13.0%, -0.3%] | -4.6% [-9.7%, -0.3%] | +1.2% [-0.9%, +2.6%] |
| notional | 20% | arithmetic p (first passage) | leverage S/C (highest first) | +0.4% [-5.2%, +2.2%] | +0.1% [-3.9%, +1.9%] | +3.4% [+0.7%, +7.8%] |
| notional | 5% | arithmetic p (first passage) | hgb A | -8.3% [-14.2%, -0.5%] | -6.2% [-10.8%, -0.5%] | -0.4% [-3.4%, +3.1%] |
| notional | 10% | arithmetic p (first passage) | hgb A | -15.4% [-25.2%, -7.6%] | -12.1% [-19.6%, -5.8%] | -4.3% [-11.3%, +0.1%] |
| notional | 20% | arithmetic p (first passage) | hgb A | -15.4% [-20.5%, -13.1%] | -13.7% [-16.7%, -12.2%] | -9.9% [-15.6%, -5.3%] |
| notional | 5% | arithmetic p (first passage) | random | +6.9% [+1.3%, +17.5%] | +3.5% [-0.7%, +10.8%] | +0.6% [-2.9%, +4.7%] |
| notional | 10% | arithmetic p (first passage) | random | +16.1% [+4.6%, +28.8%] | +8.8% [+0.0%, +18.5%] | +0.4% [-4.8%, +4.2%] |
| notional | 20% | arithmetic p (first passage) | random | +33.1% [+20.1%, +45.8%] | +19.7% [+9.6%, +29.5%] | +2.4% [-3.5%, +9.5%] |
| notional | 5% | distance/sigma (closest first) | leverage S/C (highest first) | -4.6% [-11.5%, +1.3%] | -3.6% [-8.7%, +0.7%] | +1.3% [-0.0%, +3.6%] |
| notional | 10% | distance/sigma (closest first) | leverage S/C (highest first) | -6.1% [-13.0%, -0.3%] | -4.6% [-9.7%, -0.3%] | +1.2% [-0.9%, +2.6%] |
| notional | 20% | distance/sigma (closest first) | leverage S/C (highest first) | +0.4% [-5.2%, +2.2%] | +0.1% [-3.9%, +1.9%] | +3.4% [+0.7%, +7.8%] |
| notional | 5% | distance/sigma (closest first) | hgb A | -8.3% [-14.2%, -0.5%] | -6.2% [-10.8%, -0.5%] | -0.4% [-3.4%, +3.1%] |
| notional | 10% | distance/sigma (closest first) | hgb A | -15.4% [-25.2%, -7.6%] | -12.1% [-19.6%, -5.8%] | -4.3% [-11.3%, +0.1%] |
| notional | 20% | distance/sigma (closest first) | hgb A | -15.4% [-20.5%, -13.1%] | -13.7% [-16.7%, -12.2%] | -9.9% [-15.6%, -5.3%] |
| notional | 5% | distance/sigma (closest first) | random | +6.9% [+1.3%, +17.5%] | +3.5% [-0.7%, +10.8%] | +0.6% [-2.9%, +4.7%] |
| notional | 10% | distance/sigma (closest first) | random | +16.1% [+4.6%, +28.8%] | +8.8% [+0.0%, +18.5%] | +0.4% [-4.8%, +4.2%] |
| notional | 20% | distance/sigma (closest first) | random | +33.1% [+20.1%, +45.8%] | +19.7% [+9.6%, +29.5%] | +2.4% [-3.5%, +9.5%] |

## Model selection

```
target  features    model  n_features    C  val_logloss  iterations
   y24 arith_cal logistic           1 10.0     0.182960         NaN
   y24         A logistic          14  0.1     0.176057         NaN
   y24         A      hgb          14  NaN     0.166194       574.0
   y24       A+S logistic          30  0.1     0.171039         NaN
   y24       A+S      hgb          30  NaN     0.155979       556.0
   y24     A+S+T logistic          39  0.1     0.169036         NaN
   y24     A+S+T      hgb          39  NaN     0.154617       490.0
  y_ep arith_cal logistic           1 10.0     0.310547         NaN
  y_ep         A logistic          14  1.0     0.288519         NaN
  y_ep         A      hgb          14  NaN     0.269233       595.0
  y_ep       A+S logistic          30  1.0     0.280422         NaN
  y_ep       A+S      hgb          30  NaN     0.257601       588.0
  y_ep     A+S+T logistic          39  1.0     0.275929         NaN
  y_ep     A+S+T      hgb          39  NaN     0.254454       591.0
y_half arith_cal logistic           1 10.0     0.355607         NaN
y_half         A logistic          14 10.0     0.327862         NaN
y_half         A      hgb          14  NaN     0.311532       568.0
y_half       A+S logistic          30 10.0     0.317627         NaN
y_half       A+S      hgb          30  NaN     0.295650       600.0
y_half     A+S+T logistic          39 10.0     0.313177         NaN
y_half     A+S+T      hgb          39  NaN     0.292097       589.0
```
