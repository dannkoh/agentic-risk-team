# Liquidation-hazard model: tables_embargo

Train rows 96,730 (22,818 traders; 20% of traders held out for selection), test rows 86,032 (9,176 traders); 200 trader-bootstrap draws.

## Test scores

| Target | Subset | Features | Model | Rows | Prevalence (w) | AUROC [CI] | Log loss [CI] | Brier [CI] |
|---|---|---|---|---|---|---|---|---|
| y24 | all | arith_raw | formula | 86,032 | 0.124 | 0.879 [0.873, 0.884] | 0.3991 [0.3859, 0.4115] | 0.1340 [0.1296, 0.1382] |
| y24 | in_band | arith_raw | formula | 19,741 | 0.047 | 0.662 [0.636, 0.687] | 0.2170 [0.2074, 0.2273] | 0.0528 [0.0497, 0.0560] |
| y24 | with_history | arith_raw | formula | 64,082 | 0.123 | 0.880 [0.873, 0.886] | 0.3889 [0.3742, 0.4056] | 0.1309 [0.1260, 0.1370] |
| y24 | no_history | arith_raw | formula | 21,950 | 0.125 | 0.876 [0.866, 0.885] | 0.4165 [0.3970, 0.4371] | 0.1393 [0.1325, 0.1472] |
| y24 | all | arith_cal | logistic | 86,032 | 0.124 | 0.879 [0.873, 0.884] | 0.2613 [0.2526, 0.2697] | 0.0825 [0.0793, 0.0855] |
| y24 | in_band | arith_cal | logistic | 19,741 | 0.047 | 0.662 [0.636, 0.687] | 0.1881 [0.1769, 0.1999] | 0.0450 [0.0414, 0.0491] |
| y24 | with_history | arith_cal | logistic | 64,082 | 0.123 | 0.880 [0.873, 0.886] | 0.2594 [0.2488, 0.2705] | 0.0821 [0.0783, 0.0856] |
| y24 | no_history | arith_cal | logistic | 21,950 | 0.125 | 0.876 [0.866, 0.885] | 0.2644 [0.2508, 0.2796] | 0.0833 [0.0792, 0.0883] |
| y24 | all | A | logistic | 86,032 | 0.124 | 0.882 [0.877, 0.886] | 0.2566 [0.2489, 0.2643] | 0.0812 [0.0785, 0.0839] |
| y24 | in_band | A | logistic | 19,741 | 0.047 | 0.706 [0.682, 0.728] | 0.1846 [0.1742, 0.1963] | 0.0448 [0.0413, 0.0484] |
| y24 | with_history | A | logistic | 64,082 | 0.123 | 0.884 [0.877, 0.890] | 0.2544 [0.2448, 0.2638] | 0.0804 [0.0767, 0.0840] |
| y24 | no_history | A | logistic | 21,950 | 0.125 | 0.878 [0.870, 0.886] | 0.2604 [0.2483, 0.2757] | 0.0826 [0.0783, 0.0881] |
| y24 | all | A | hgb | 86,032 | 0.124 | 0.876 [0.871, 0.881] | 0.2623 [0.2536, 0.2709] | 0.0833 [0.0802, 0.0862] |
| y24 | in_band | A | hgb | 19,741 | 0.047 | 0.722 [0.703, 0.741] | 0.1793 [0.1668, 0.1915] | 0.0449 [0.0413, 0.0487] |
| y24 | with_history | A | hgb | 64,082 | 0.123 | 0.878 [0.871, 0.885] | 0.2597 [0.2489, 0.2706] | 0.0823 [0.0787, 0.0861] |
| y24 | no_history | A | hgb | 21,950 | 0.125 | 0.872 [0.863, 0.881] | 0.2667 [0.2534, 0.2834] | 0.0850 [0.0804, 0.0904] |
| y24 | all | A+S | logistic | 86,032 | 0.124 | 0.879 [0.874, 0.884] | 0.2588 [0.2504, 0.2675] | 0.0821 [0.0794, 0.0851] |
| y24 | in_band | A+S | logistic | 19,741 | 0.047 | 0.696 [0.671, 0.714] | 0.1847 [0.1736, 0.1972] | 0.0453 [0.0418, 0.0492] |
| y24 | with_history | A+S | logistic | 64,082 | 0.123 | 0.882 [0.875, 0.888] | 0.2559 [0.2457, 0.2655] | 0.0811 [0.0776, 0.0848] |
| y24 | no_history | A+S | logistic | 21,950 | 0.125 | 0.875 [0.866, 0.883] | 0.2637 [0.2509, 0.2795] | 0.0838 [0.0796, 0.0894] |
| y24 | all | A+S | hgb | 86,032 | 0.124 | 0.879 [0.874, 0.884] | 0.2618 [0.2527, 0.2716] | 0.0829 [0.0797, 0.0861] |
| y24 | in_band | A+S | hgb | 19,741 | 0.047 | 0.728 [0.709, 0.746] | 0.1831 [0.1699, 0.1981] | 0.0460 [0.0424, 0.0504] |
| y24 | with_history | A+S | hgb | 64,082 | 0.123 | 0.881 [0.874, 0.887] | 0.2585 [0.2474, 0.2697] | 0.0818 [0.0781, 0.0858] |
| y24 | no_history | A+S | hgb | 21,950 | 0.125 | 0.875 [0.866, 0.884] | 0.2674 [0.2531, 0.2865] | 0.0848 [0.0802, 0.0903] |
| y24 | all | A+S+T | logistic | 86,032 | 0.124 | 0.884 [0.879, 0.889] | 0.2553 [0.2471, 0.2635] | 0.0809 [0.0778, 0.0837] |
| y24 | in_band | A+S+T | logistic | 19,741 | 0.047 | 0.708 [0.685, 0.729] | 0.1840 [0.1733, 0.1968] | 0.0455 [0.0419, 0.0496] |
| y24 | with_history | A+S+T | logistic | 64,082 | 0.123 | 0.889 [0.882, 0.894] | 0.2505 [0.2402, 0.2605] | 0.0793 [0.0755, 0.0828] |
| y24 | no_history | A+S+T | logistic | 21,950 | 0.125 | 0.875 [0.866, 0.883] | 0.2636 [0.2509, 0.2794] | 0.0838 [0.0796, 0.0893] |
| y24 | all | A+S+T | hgb | 86,032 | 0.124 | 0.884 [0.879, 0.888] | 0.2590 [0.2496, 0.2679] | 0.0816 [0.0786, 0.0847] |
| y24 | in_band | A+S+T | hgb | 19,741 | 0.047 | 0.732 [0.711, 0.751] | 0.1823 [0.1680, 0.1975] | 0.0456 [0.0419, 0.0499] |
| y24 | with_history | A+S+T | hgb | 64,082 | 0.123 | 0.889 [0.882, 0.895] | 0.2547 [0.2428, 0.2656] | 0.0797 [0.0756, 0.0835] |
| y24 | no_history | A+S+T | hgb | 21,950 | 0.125 | 0.874 [0.865, 0.884] | 0.2662 [0.2521, 0.2841] | 0.0848 [0.0805, 0.0900] |
| y_ep | all | arith_raw | formula | 86,032 | 0.172 | 0.795 [0.786, 0.803] | 0.5881 [0.5660, 0.6102] | 0.1613 [0.1567, 0.1665] |
| y_ep | in_band | arith_raw | formula | 19,741 | 0.135 | 0.574 [0.556, 0.592] | 0.4223 [0.4002, 0.4425] | 0.1192 [0.1128, 0.1252] |
| y_ep | with_history | arith_raw | formula | 64,082 | 0.170 | 0.801 [0.790, 0.813] | 0.5568 [0.5284, 0.5853] | 0.1560 [0.1501, 0.1625] |
| y_ep | no_history | arith_raw | formula | 21,950 | 0.176 | 0.786 [0.772, 0.799] | 0.6415 [0.6023, 0.6786] | 0.1702 [0.1632, 0.1778] |
| y_ep | all | arith_cal | logistic | 86,032 | 0.172 | 0.795 [0.786, 0.803] | 0.3844 [0.3747, 0.3941] | 0.1217 [0.1181, 0.1253] |
| y_ep | in_band | arith_cal | logistic | 19,741 | 0.135 | 0.574 [0.556, 0.592] | 0.4043 [0.3919, 0.4155] | 0.1193 [0.1140, 0.1239] |
| y_ep | with_history | arith_cal | logistic | 64,082 | 0.170 | 0.801 [0.790, 0.813] | 0.3803 [0.3681, 0.3913] | 0.1201 [0.1157, 0.1246] |
| y_ep | no_history | arith_cal | logistic | 21,950 | 0.176 | 0.786 [0.772, 0.799] | 0.3914 [0.3780, 0.4079] | 0.1243 [0.1193, 0.1307] |
| y_ep | all | A | logistic | 86,032 | 0.172 | 0.773 [0.765, 0.779] | 0.4245 [0.4170, 0.4322] | 0.1379 [0.1349, 0.1409] |
| y_ep | in_band | A | logistic | 19,741 | 0.135 | 0.588 [0.565, 0.607] | 0.4416 [0.4309, 0.4537] | 0.1361 [0.1318, 0.1408] |
| y_ep | with_history | A | logistic | 64,082 | 0.170 | 0.776 [0.764, 0.785] | 0.4225 [0.4120, 0.4341] | 0.1368 [0.1328, 0.1414] |
| y_ep | no_history | A | logistic | 21,950 | 0.176 | 0.769 [0.756, 0.781] | 0.4279 [0.4168, 0.4404] | 0.1398 [0.1354, 0.1449] |
| y_ep | all | A | hgb | 86,032 | 0.172 | 0.769 [0.762, 0.776] | 0.3996 [0.3923, 0.4075] | 0.1270 [0.1244, 0.1301] |
| y_ep | in_band | A | hgb | 19,741 | 0.135 | 0.603 [0.585, 0.618] | 0.4185 [0.4068, 0.4295] | 0.1275 [0.1227, 0.1317] |
| y_ep | with_history | A | hgb | 64,082 | 0.170 | 0.773 [0.764, 0.783] | 0.3969 [0.3867, 0.4067] | 0.1258 [0.1218, 0.1292] |
| y_ep | no_history | A | hgb | 21,950 | 0.176 | 0.763 [0.751, 0.774] | 0.4042 [0.3937, 0.4184] | 0.1292 [0.1252, 0.1342] |
| y_ep | all | A+S | logistic | 86,032 | 0.172 | 0.773 [0.765, 0.780] | 0.4198 [0.4123, 0.4282] | 0.1365 [0.1334, 0.1397] |
| y_ep | in_band | A+S | logistic | 19,741 | 0.135 | 0.602 [0.582, 0.620] | 0.4365 [0.4248, 0.4487] | 0.1347 [0.1300, 0.1394] |
| y_ep | with_history | A+S | logistic | 64,082 | 0.170 | 0.777 [0.766, 0.786] | 0.4166 [0.4063, 0.4269] | 0.1350 [0.1308, 0.1391] |
| y_ep | no_history | A+S | logistic | 21,950 | 0.176 | 0.768 [0.755, 0.780] | 0.4254 [0.4140, 0.4390] | 0.1391 [0.1345, 0.1445] |
| y_ep | all | A+S | hgb | 86,032 | 0.172 | 0.780 [0.773, 0.786] | 0.3926 [0.3847, 0.4005] | 0.1250 [0.1219, 0.1282] |
| y_ep | in_band | A+S | hgb | 19,741 | 0.135 | 0.641 [0.623, 0.657] | 0.4048 [0.3925, 0.4181] | 0.1236 [0.1184, 0.1285] |
| y_ep | with_history | A+S | hgb | 64,082 | 0.170 | 0.783 [0.774, 0.793] | 0.3885 [0.3786, 0.3994] | 0.1233 [0.1193, 0.1271] |
| y_ep | no_history | A+S | hgb | 21,950 | 0.176 | 0.775 [0.763, 0.785] | 0.3996 [0.3887, 0.4135] | 0.1280 [0.1238, 0.1331] |
| y_ep | all | A+S+T | logistic | 86,032 | 0.172 | 0.786 [0.777, 0.794] | 0.4141 [0.4049, 0.4233] | 0.1343 [0.1307, 0.1377] |
| y_ep | in_band | A+S+T | logistic | 19,741 | 0.135 | 0.630 [0.607, 0.647] | 0.4299 [0.4177, 0.4430] | 0.1325 [0.1281, 0.1374] |
| y_ep | with_history | A+S+T | logistic | 64,082 | 0.170 | 0.798 [0.786, 0.808] | 0.4048 [0.3924, 0.4173] | 0.1304 [0.1258, 0.1352] |
| y_ep | no_history | A+S+T | logistic | 21,950 | 0.176 | 0.765 [0.752, 0.777] | 0.4300 [0.4188, 0.4433] | 0.1408 [0.1363, 0.1462] |
| y_ep | all | A+S+T | hgb | 86,032 | 0.172 | 0.794 [0.786, 0.802] | 0.3826 [0.3735, 0.3914] | 0.1218 [0.1185, 0.1252] |
| y_ep | in_band | A+S+T | hgb | 19,741 | 0.135 | 0.661 [0.642, 0.677] | 0.3984 [0.3846, 0.4131] | 0.1221 [0.1165, 0.1275] |
| y_ep | with_history | A+S+T | hgb | 64,082 | 0.170 | 0.815 [0.806, 0.826] | 0.3618 [0.3486, 0.3740] | 0.1138 [0.1090, 0.1180] |
| y_ep | no_history | A+S+T | hgb | 21,950 | 0.176 | 0.759 [0.745, 0.770] | 0.4180 [0.4071, 0.4306] | 0.1355 [0.1317, 0.1403] |
| y_half | all | arith_raw | formula | 86,032 | 0.197 | 0.782 [0.773, 0.790] | 0.6532 [0.6283, 0.6778] | 0.1692 [0.1650, 0.1740] |
| y_half | in_band | arith_raw | formula | 19,741 | 0.169 | 0.571 [0.559, 0.585] | 0.4988 [0.4801, 0.5197] | 0.1444 [0.1389, 0.1514] |
| y_half | with_history | arith_raw | formula | 64,082 | 0.198 | 0.783 [0.771, 0.793] | 0.6350 [0.5981, 0.6704] | 0.1657 [0.1600, 0.1712] |
| y_half | no_history | arith_raw | formula | 21,950 | 0.196 | 0.779 [0.766, 0.789] | 0.6842 [0.6508, 0.7287] | 0.1751 [0.1689, 0.1835] |
| y_half | all | arith_cal | logistic | 86,032 | 0.197 | 0.782 [0.773, 0.790] | 0.4196 [0.4108, 0.4293] | 0.1349 [0.1316, 0.1385] |
| y_half | in_band | arith_cal | logistic | 19,741 | 0.169 | 0.571 [0.559, 0.585] | 0.4614 [0.4523, 0.4719] | 0.1428 [0.1387, 0.1475] |
| y_half | with_history | arith_cal | logistic | 64,082 | 0.198 | 0.783 [0.771, 0.793] | 0.4214 [0.4081, 0.4332] | 0.1354 [0.1306, 0.1394] |
| y_half | no_history | arith_cal | logistic | 21,950 | 0.196 | 0.779 [0.766, 0.789] | 0.4166 [0.4048, 0.4299] | 0.1341 [0.1294, 0.1391] |
| y_half | all | A | logistic | 86,032 | 0.197 | 0.746 [0.737, 0.752] | 0.4764 [0.4692, 0.4839] | 0.1583 [0.1554, 0.1614] |
| y_half | in_band | A | logistic | 19,741 | 0.169 | 0.568 [0.547, 0.586] | 0.5122 [0.5024, 0.5220] | 0.1653 [0.1612, 0.1694] |
| y_half | with_history | A | logistic | 64,082 | 0.198 | 0.741 [0.731, 0.751] | 0.4814 [0.4705, 0.4907] | 0.1598 [0.1558, 0.1636] |
| y_half | no_history | A | logistic | 21,950 | 0.196 | 0.753 [0.738, 0.763] | 0.4680 [0.4569, 0.4804] | 0.1558 [0.1516, 0.1612] |
| y_half | all | A | hgb | 86,032 | 0.197 | 0.730 [0.723, 0.737] | 0.4576 [0.4501, 0.4661] | 0.1493 [0.1464, 0.1521] |
| y_half | in_band | A | hgb | 19,741 | 0.169 | 0.581 [0.562, 0.596] | 0.4891 [0.4796, 0.5000] | 0.1560 [0.1520, 0.1604] |
| y_half | with_history | A | hgb | 64,082 | 0.198 | 0.727 [0.718, 0.736] | 0.4613 [0.4506, 0.4703] | 0.1506 [0.1464, 0.1541] |
| y_half | no_history | A | hgb | 21,950 | 0.196 | 0.735 [0.722, 0.745] | 0.4514 [0.4397, 0.4636] | 0.1470 [0.1424, 0.1510] |
| y_half | all | A+S | logistic | 86,032 | 0.197 | 0.749 [0.741, 0.756] | 0.4703 [0.4634, 0.4779] | 0.1563 [0.1535, 0.1592] |
| y_half | in_band | A+S | logistic | 19,741 | 0.169 | 0.586 [0.568, 0.603] | 0.5055 [0.4950, 0.5163] | 0.1629 [0.1588, 0.1672] |
| y_half | with_history | A+S | logistic | 64,082 | 0.198 | 0.746 [0.736, 0.755] | 0.4744 [0.4639, 0.4843] | 0.1574 [0.1532, 0.1615] |
| y_half | no_history | A+S | logistic | 21,950 | 0.196 | 0.755 [0.740, 0.767] | 0.4631 [0.4520, 0.4784] | 0.1543 [0.1500, 0.1599] |
| y_half | all | A+S | hgb | 86,032 | 0.197 | 0.747 [0.739, 0.754] | 0.4470 [0.4396, 0.4558] | 0.1457 [0.1426, 0.1486] |
| y_half | in_band | A+S | hgb | 19,741 | 0.169 | 0.607 [0.591, 0.624] | 0.4806 [0.4686, 0.4944] | 0.1533 [0.1487, 0.1583] |
| y_half | with_history | A+S | hgb | 64,082 | 0.198 | 0.746 [0.738, 0.756] | 0.4494 [0.4378, 0.4601] | 0.1463 [0.1421, 0.1498] |
| y_half | no_history | A+S | hgb | 21,950 | 0.196 | 0.749 [0.736, 0.758] | 0.4428 [0.4323, 0.4554] | 0.1446 [0.1405, 0.1491] |
| y_half | all | A+S+T | logistic | 86,032 | 0.197 | 0.762 [0.752, 0.769] | 0.4640 [0.4569, 0.4718] | 0.1535 [0.1505, 0.1568] |
| y_half | in_band | A+S+T | logistic | 19,741 | 0.169 | 0.610 [0.592, 0.628] | 0.4976 [0.4864, 0.5090] | 0.1600 [0.1555, 0.1642] |
| y_half | with_history | A+S+T | logistic | 64,082 | 0.198 | 0.767 [0.756, 0.776] | 0.4618 [0.4500, 0.4729] | 0.1520 [0.1476, 0.1560] |
| y_half | no_history | A+S+T | logistic | 21,950 | 0.196 | 0.753 [0.738, 0.764] | 0.4678 [0.4569, 0.4828] | 0.1561 [0.1518, 0.1616] |
| y_half | all | A+S+T | hgb | 86,032 | 0.197 | 0.762 [0.754, 0.768] | 0.4345 [0.4268, 0.4432] | 0.1410 [0.1380, 0.1440] |
| y_half | in_band | A+S+T | hgb | 19,741 | 0.169 | 0.627 [0.611, 0.645] | 0.4662 [0.4534, 0.4789] | 0.1477 [0.1434, 0.1526] |
| y_half | with_history | A+S+T | hgb | 64,082 | 0.198 | 0.779 [0.770, 0.789] | 0.4202 [0.4065, 0.4311] | 0.1349 [0.1302, 0.1386] |
| y_half | no_history | A+S+T | hgb | 21,950 | 0.196 | 0.732 [0.719, 0.742] | 0.4587 [0.4489, 0.4710] | 0.1513 [0.1472, 0.1556] |
| y_sim24 (check) | all | arith_cal | logistic | 86,032 | 0.136 | 0.879 [0.874, 0.884] | 0.2778 [0.2690, 0.2861] | 0.0888 [0.0853, 0.0916] |
| y_sim24 (check) | all | A | hgb | 86,032 | 0.136 | 0.874 [0.869, 0.879] | 0.2819 [0.2723, 0.2899] | 0.0898 [0.0864, 0.0926] |
| y_sim24 (check) | all | A+S+T | hgb | 86,032 | 0.136 | 0.881 [0.876, 0.886] | 0.2801 [0.2702, 0.2885] | 0.0878 [0.0846, 0.0906] |
| y_sim24 (check) | all | A+S+T | logistic | 86,032 | 0.136 | 0.882 [0.877, 0.887] | 0.2707 [0.2624, 0.2790] | 0.0863 [0.0830, 0.0890] |

## Paired gains (A - B; log loss and Brier: negative is better; Brier skill = 1 - Brier(A)/Brier(B))

| Target | Subset | Comparison | Meaning | dAUROC [CI] | dLog loss [CI] | dBrier [CI] | Brier skill [CI] |
|---|---|---|---|---|---|---|---|
| y24 | all | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.003 [0.001, 0.005] | -0.0047 [-0.0066, -0.0026] | -0.0013 [-0.0020, -0.0006] | +1.6% [+0.8%, +2.4%] |
| y24 | all | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.003 [-0.005, -0.000] | 0.0010 [-0.0015, 0.0031] | 0.0008 [0.0000, 0.0015] | -1.0% [-1.9%, -0.1%] |
| y24 | all | A+S/logistic - A/logistic | state over arithmetic | -0.003 [-0.004, -0.001] | 0.0022 [0.0009, 0.0036] | 0.0009 [0.0004, 0.0015] | -1.2% [-1.8%, -0.5%] |
| y24 | all | A+S/hgb - A/hgb | state over arithmetic | 0.003 [0.000, 0.005] | -0.0005 [-0.0021, 0.0021] | -0.0004 [-0.0010, 0.0003] | +0.5% [-0.4%, +1.2%] |
| y24 | all | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.005 [0.003, 0.006] | -0.0034 [-0.0048, -0.0022] | -0.0012 [-0.0017, -0.0007] | +1.5% [+0.8%, +2.1%] |
| y24 | all | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.005 [0.003, 0.006] | -0.0029 [-0.0044, -0.0015] | -0.0013 [-0.0019, -0.0008] | +1.6% [+1.0%, +2.3%] |
| y24 | all | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.002 [-0.000, 0.004] | -0.0012 [-0.0030, 0.0006] | -0.0003 [-0.0009, 0.0005] | +0.3% [-0.6%, +1.1%] |
| y24 | all | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.008 [0.005, 0.010] | -0.0033 [-0.0054, -0.0006] | -0.0017 [-0.0025, -0.0008] | +2.1% [+1.0%, +2.9%] |
| y24 | all | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.005 [0.002, 0.008] | -0.0023 [-0.0053, 0.0003] | -0.0009 [-0.0019, 0.0001] | +1.1% [-0.1%, +2.3%] |
| y24 | all | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.005 [0.002, 0.008] | -0.1402 [-0.1496, -0.1323] | -0.0524 [-0.0560, -0.0495] | +39.1% [+37.2%, +40.9%] |
| y24 | all | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | -0.000 [-0.002, 0.002] | 0.0036 [0.0009, 0.0065] | 0.0007 [-0.0001, 0.0015] | -0.8% [-1.9%, +0.1%] |
| y24 | in_band | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.044 [0.020, 0.065] | -0.0035 [-0.0062, -0.0011] | -0.0002 [-0.0007, 0.0003] | +0.4% [-0.7%, +1.4%] |
| y24 | in_band | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | 0.060 [0.033, 0.086] | -0.0088 [-0.0126, -0.0055] | -0.0000 [-0.0007, 0.0005] | +0.1% [-1.2%, +1.5%] |
| y24 | in_band | A+S/logistic - A/logistic | state over arithmetic | -0.010 [-0.026, 0.006] | 0.0002 [-0.0017, 0.0022] | 0.0005 [0.0000, 0.0009] | -1.0% [-2.0%, -0.1%] |
| y24 | in_band | A+S/hgb - A/hgb | state over arithmetic | 0.006 [-0.013, 0.023] | 0.0039 [0.0001, 0.0081] | 0.0011 [0.0004, 0.0020] | -2.5% [-4.5%, -0.8%] |
| y24 | in_band | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.012 [0.003, 0.023] | -0.0007 [-0.0023, 0.0007] | 0.0002 [-0.0001, 0.0005] | -0.5% [-1.1%, +0.3%] |
| y24 | in_band | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.004 [-0.004, 0.013] | -0.0008 [-0.0032, 0.0013] | -0.0004 [-0.0009, 0.0000] | +0.9% [-0.1%, +2.0%] |
| y24 | in_band | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.002 [-0.015, 0.023] | -0.0005 [-0.0030, 0.0019] | 0.0007 [0.0002, 0.0012] | -1.6% [-2.7%, -0.3%] |
| y24 | in_band | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.010 [-0.009, 0.027] | 0.0030 [-0.0006, 0.0078] | 0.0007 [-0.0001, 0.0016] | -1.5% [-3.6%, +0.2%] |
| y24 | in_band | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.070 [0.041, 0.100] | -0.0058 [-0.0109, -0.0012] | 0.0007 [-0.0002, 0.0015] | -1.5% [-3.3%, +0.4%] |
| y24 | in_band | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.070 [0.041, 0.100] | -0.0347 [-0.0415, -0.0272] | -0.0071 [-0.0084, -0.0057] | +13.5% [+10.3%, +16.6%] |
| y24 | in_band | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.024 [0.004, 0.046] | -0.0018 [-0.0062, 0.0030] | 0.0001 [-0.0006, 0.0009] | -0.3% [-2.0%, +1.3%] |
| y24 | with_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.004 [0.002, 0.005] | -0.0050 [-0.0072, -0.0027] | -0.0017 [-0.0025, -0.0008] | +2.1% [+1.0%, +3.0%] |
| y24 | with_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.002 [-0.005, 0.000] | 0.0003 [-0.0024, 0.0032] | 0.0003 [-0.0006, 0.0012] | -0.3% [-1.6%, +0.7%] |
| y24 | with_history | A+S/logistic - A/logistic | state over arithmetic | -0.002 [-0.004, -0.001] | 0.0015 [0.0003, 0.0029] | 0.0008 [0.0003, 0.0013] | -1.0% [-1.7%, -0.3%] |
| y24 | with_history | A+S/hgb - A/hgb | state over arithmetic | 0.003 [0.001, 0.005] | -0.0011 [-0.0031, 0.0010] | -0.0005 [-0.0012, 0.0002] | +0.6% [-0.3%, +1.5%] |
| y24 | with_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.007 [0.005, 0.009] | -0.0054 [-0.0075, -0.0035] | -0.0019 [-0.0027, -0.0011] | +2.3% [+1.3%, +3.4%] |
| y24 | with_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.008 [0.006, 0.010] | -0.0038 [-0.0060, -0.0018] | -0.0021 [-0.0029, -0.0013] | +2.6% [+1.6%, +3.6%] |
| y24 | with_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.005 [0.003, 0.007] | -0.0039 [-0.0062, -0.0017] | -0.0011 [-0.0020, -0.0001] | +1.4% [+0.2%, +2.5%] |
| y24 | with_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.011 [0.008, 0.013] | -0.0050 [-0.0079, -0.0019] | -0.0026 [-0.0038, -0.0015] | +3.2% [+1.9%, +4.6%] |
| y24 | with_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.008 [0.005, 0.011] | -0.0047 [-0.0086, -0.0017] | -0.0023 [-0.0035, -0.0012] | +2.9% [+1.4%, +4.3%] |
| y24 | with_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.008 [0.005, 0.011] | -0.1342 [-0.1452, -0.1233] | -0.0511 [-0.0553, -0.0470] | +39.1% [+36.4%, +41.3%] |
| y24 | with_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | -0.000 [-0.003, 0.003] | 0.0042 [0.0010, 0.0078] | 0.0005 [-0.0005, 0.0014] | -0.6% [-1.8%, +0.7%] |
| y24 | no_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.002 [-0.001, 0.006] | -0.0041 [-0.0078, -0.0008] | -0.0007 [-0.0021, 0.0005] | +0.8% [-0.6%, +2.3%] |
| y24 | no_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.004 [-0.008, 0.001] | 0.0023 [-0.0027, 0.0063] | 0.0017 [0.0003, 0.0030] | -2.1% [-3.7%, -0.4%] |
| y24 | no_history | A+S/logistic - A/logistic | state over arithmetic | -0.003 [-0.006, -0.000] | 0.0033 [0.0008, 0.0060] | 0.0012 [0.0002, 0.0022] | -1.4% [-2.5%, -0.3%] |
| y24 | no_history | A+S/hgb - A/hgb | state over arithmetic | 0.003 [-0.001, 0.007] | 0.0007 [-0.0029, 0.0048] | -0.0002 [-0.0013, 0.0010] | +0.3% [-1.2%, +1.5%] |
| y24 | no_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | -0.000 [-0.001, 0.000] | -0.0001 [-0.0003, 0.0002] | -0.0000 [-0.0001, 0.0001] | +0.0% [-0.1%, +0.2%] |
| y24 | no_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | -0.001 [-0.002, 0.001] | -0.0012 [-0.0027, 0.0001] | 0.0000 [-0.0005, 0.0005] | -0.1% [-0.6%, +0.5%] |
| y24 | no_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | -0.003 [-0.006, -0.000] | 0.0033 [0.0007, 0.0058] | 0.0012 [0.0002, 0.0022] | -1.4% [-2.5%, -0.3%] |
| y24 | no_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.002 [-0.002, 0.006] | -0.0005 [-0.0036, 0.0033] | -0.0002 [-0.0012, 0.0011] | +0.2% [-1.3%, +1.4%] |
| y24 | no_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.001 [-0.006, 0.005] | 0.0018 [-0.0030, 0.0065] | 0.0015 [-0.0001, 0.0028] | -1.8% [-3.5%, +0.1%] |
| y24 | no_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.001 [-0.006, 0.005] | -0.1503 [-0.1652, -0.1362] | -0.0544 [-0.0605, -0.0488] | +39.1% [+36.0%, +42.3%] |
| y24 | no_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | -0.000 [-0.004, 0.003] | 0.0026 [-0.0015, 0.0062] | 0.0010 [-0.0003, 0.0021] | -1.2% [-2.6%, +0.3%] |
| y_ep | all | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.022 [-0.028, -0.016] | 0.0401 [0.0345, 0.0453] | 0.0162 [0.0139, 0.0185] | -13.3% [-15.5%, -11.2%] |
| y_ep | all | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.026 [-0.033, -0.020] | 0.0152 [0.0114, 0.0197] | 0.0054 [0.0041, 0.0069] | -4.4% [-5.8%, -3.3%] |
| y_ep | all | A+S/logistic - A/logistic | state over arithmetic | 0.000 [-0.002, 0.002] | -0.0047 [-0.0065, -0.0027] | -0.0014 [-0.0021, -0.0006] | +1.0% [+0.5%, +1.5%] |
| y_ep | all | A+S/hgb - A/hgb | state over arithmetic | 0.010 [0.007, 0.015] | -0.0070 [-0.0095, -0.0047] | -0.0020 [-0.0028, -0.0010] | +1.6% [+0.8%, +2.2%] |
| y_ep | all | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.013 [0.011, 0.016] | -0.0057 [-0.0080, -0.0032] | -0.0023 [-0.0032, -0.0013] | +1.7% [+0.9%, +2.3%] |
| y_ep | all | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.015 [0.011, 0.019] | -0.0101 [-0.0129, -0.0071] | -0.0032 [-0.0042, -0.0022] | +2.6% [+1.7%, +3.4%] |
| y_ep | all | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.013 [0.010, 0.017] | -0.0104 [-0.0132, -0.0073] | -0.0037 [-0.0047, -0.0023] | +2.7% [+1.7%, +3.4%] |
| y_ep | all | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.025 [0.021, 0.030] | -0.0170 [-0.0202, -0.0140] | -0.0052 [-0.0064, -0.0040] | +4.1% [+3.1%, +5.0%] |
| y_ep | all | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.001 [-0.008, 0.007] | -0.0018 [-0.0073, 0.0026] | 0.0002 [-0.0016, 0.0018] | -0.1% [-1.5%, +1.3%] |
| y_ep | all | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.001 [-0.008, 0.007] | -0.2056 [-0.2257, -0.1881] | -0.0395 [-0.0431, -0.0361] | +24.5% [+22.7%, +26.1%] |
| y_ep | all | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.008 [0.003, 0.013] | -0.0315 [-0.0357, -0.0269] | -0.0124 [-0.0142, -0.0105] | +9.2% [+7.9%, +10.5%] |
| y_ep | in_band | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | 0.014 [-0.013, 0.037] | 0.0373 [0.0303, 0.0444] | 0.0168 [0.0143, 0.0198] | -14.1% [-16.9%, -11.6%] |
| y_ep | in_band | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | 0.030 [0.007, 0.051] | 0.0142 [0.0090, 0.0196] | 0.0082 [0.0065, 0.0102] | -6.9% [-8.7%, -5.3%] |
| y_ep | in_band | A+S/logistic - A/logistic | state over arithmetic | 0.014 [0.007, 0.022] | -0.0051 [-0.0080, -0.0018] | -0.0014 [-0.0026, -0.0003] | +1.1% [+0.2%, +1.9%] |
| y_ep | in_band | A+S/hgb - A/hgb | state over arithmetic | 0.038 [0.024, 0.049] | -0.0136 [-0.0176, -0.0086] | -0.0039 [-0.0053, -0.0022] | +3.1% [+1.8%, +4.2%] |
| y_ep | in_band | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.028 [0.020, 0.036] | -0.0067 [-0.0106, -0.0028] | -0.0022 [-0.0037, -0.0008] | +1.6% [+0.5%, +2.7%] |
| y_ep | in_band | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.019 [0.007, 0.031] | -0.0065 [-0.0116, -0.0019] | -0.0015 [-0.0031, 0.0004] | +1.2% [-0.3%, +2.5%] |
| y_ep | in_band | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.042 [0.031, 0.054] | -0.0118 [-0.0166, -0.0065] | -0.0036 [-0.0055, -0.0018] | +2.7% [+1.3%, +4.0%] |
| y_ep | in_band | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.058 [0.041, 0.070] | -0.0201 [-0.0258, -0.0130] | -0.0054 [-0.0070, -0.0029] | +4.2% [+2.2%, +5.5%] |
| y_ep | in_band | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.087 [0.063, 0.107] | -0.0060 [-0.0131, 0.0019] | 0.0028 [0.0005, 0.0055] | -2.3% [-4.6%, -0.4%] |
| y_ep | in_band | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.087 [0.063, 0.107] | -0.0239 [-0.0347, -0.0122] | 0.0028 [0.0002, 0.0059] | -2.4% [-5.2%, -0.1%] |
| y_ep | in_band | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.031 [0.016, 0.044] | -0.0315 [-0.0390, -0.0246] | -0.0104 [-0.0131, -0.0080] | +7.9% [+5.9%, +9.8%] |
| y_ep | with_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.026 [-0.033, -0.018] | 0.0422 [0.0354, 0.0494] | 0.0166 [0.0138, 0.0193] | -13.9% [-16.3%, -11.3%] |
| y_ep | with_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.028 [-0.037, -0.021] | 0.0166 [0.0117, 0.0226] | 0.0056 [0.0042, 0.0076] | -4.7% [-6.5%, -3.4%] |
| y_ep | with_history | A+S/logistic - A/logistic | state over arithmetic | 0.001 [-0.002, 0.003] | -0.0059 [-0.0078, -0.0038] | -0.0018 [-0.0025, -0.0009] | +1.3% [+0.6%, +1.8%] |
| y_ep | with_history | A+S/hgb - A/hgb | state over arithmetic | 0.009 [0.005, 0.013] | -0.0084 [-0.0108, -0.0060] | -0.0024 [-0.0033, -0.0015] | +1.9% [+1.2%, +2.7%] |
| y_ep | with_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.022 [0.017, 0.026] | -0.0118 [-0.0155, -0.0077] | -0.0046 [-0.0060, -0.0031] | +3.4% [+2.3%, +4.5%] |
| y_ep | with_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.032 [0.027, 0.038] | -0.0267 [-0.0307, -0.0228] | -0.0095 [-0.0108, -0.0081] | +7.7% [+6.4%, +9.0%] |
| y_ep | with_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.022 [0.018, 0.028] | -0.0177 [-0.0220, -0.0131] | -0.0064 [-0.0081, -0.0047] | +4.7% [+3.4%, +5.9%] |
| y_ep | with_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.042 [0.036, 0.047] | -0.0351 [-0.0393, -0.0307] | -0.0119 [-0.0136, -0.0104] | +9.5% [+8.2%, +10.8%] |
| y_ep | with_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.014 [0.007, 0.022] | -0.0185 [-0.0247, -0.0138] | -0.0063 [-0.0083, -0.0046] | +5.3% [+3.8%, +7.0%] |
| y_ep | with_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.014 [0.007, 0.022] | -0.1950 [-0.2172, -0.1745] | -0.0422 [-0.0463, -0.0379] | +27.1% [+24.9%, +29.0%] |
| y_ep | with_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.017 [0.011, 0.022] | -0.0430 [-0.0487, -0.0360] | -0.0166 [-0.0188, -0.0142] | +12.7% [+11.0%, +14.4%] |
| y_ep | no_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.018 [-0.027, -0.009] | 0.0365 [0.0276, 0.0446] | 0.0155 [0.0120, 0.0189] | -12.5% [-15.5%, -9.5%] |
| y_ep | no_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.023 [-0.034, -0.013] | 0.0128 [0.0056, 0.0193] | 0.0049 [0.0027, 0.0069] | -4.0% [-5.8%, -2.1%] |
| y_ep | no_history | A+S/logistic - A/logistic | state over arithmetic | -0.001 [-0.004, 0.003] | -0.0025 [-0.0055, 0.0006] | -0.0007 [-0.0019, 0.0006] | +0.5% [-0.4%, +1.4%] |
| y_ep | no_history | A+S/hgb - A/hgb | state over arithmetic | 0.012 [0.005, 0.017] | -0.0046 [-0.0084, 0.0002] | -0.0013 [-0.0027, 0.0002] | +1.0% [-0.2%, +2.1%] |
| y_ep | no_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | -0.003 [-0.004, -0.003] | 0.0046 [0.0040, 0.0052] | 0.0017 [0.0014, 0.0019] | -1.2% [-1.4%, -1.0%] |
| y_ep | no_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | -0.016 [-0.020, -0.013] | 0.0183 [0.0155, 0.0208] | 0.0075 [0.0064, 0.0086] | -5.9% [-6.8%, -4.9%] |
| y_ep | no_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | -0.004 [-0.007, -0.000] | 0.0021 [-0.0007, 0.0052] | 0.0010 [-0.0001, 0.0021] | -0.7% [-1.5%, +0.1%] |
| y_ep | no_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | -0.004 [-0.011, 0.002] | 0.0137 [0.0096, 0.0186] | 0.0063 [0.0047, 0.0080] | -4.8% [-6.2%, -3.6%] |
| y_ep | no_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.028 [-0.039, -0.015] | 0.0266 [0.0183, 0.0350] | 0.0112 [0.0084, 0.0142] | -9.0% [-11.6%, -6.5%] |
| y_ep | no_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.028 [-0.039, -0.015] | -0.2235 [-0.2547, -0.1917] | -0.0347 [-0.0407, -0.0286] | +20.4% [+17.4%, +23.3%] |
| y_ep | no_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | -0.006 [-0.013, 0.002] | -0.0120 [-0.0179, -0.0064] | -0.0053 [-0.0076, -0.0030] | +3.8% [+2.1%, +5.3%] |
| y_half | all | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.036 [-0.042, -0.030] | 0.0568 [0.0512, 0.0621] | 0.0234 [0.0210, 0.0255] | -17.3% [-19.2%, -15.5%] |
| y_half | all | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.052 [-0.058, -0.045] | 0.0380 [0.0334, 0.0425] | 0.0143 [0.0128, 0.0158] | -10.6% [-12.0%, -9.3%] |
| y_half | all | A+S/logistic - A/logistic | state over arithmetic | 0.004 [0.001, 0.006] | -0.0062 [-0.0082, -0.0038] | -0.0021 [-0.0028, -0.0012] | +1.3% [+0.7%, +1.8%] |
| y_half | all | A+S/hgb - A/hgb | state over arithmetic | 0.017 [0.012, 0.021] | -0.0106 [-0.0127, -0.0077] | -0.0036 [-0.0045, -0.0025] | +2.4% [+1.7%, +3.0%] |
| y_half | all | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.013 [0.010, 0.015] | -0.0062 [-0.0082, -0.0041] | -0.0027 [-0.0035, -0.0019] | +1.7% [+1.2%, +2.3%] |
| y_half | all | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.014 [0.010, 0.018] | -0.0125 [-0.0156, -0.0097] | -0.0047 [-0.0058, -0.0036] | +3.2% [+2.5%, +4.0%] |
| y_half | all | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.016 [0.014, 0.020] | -0.0124 [-0.0155, -0.0095] | -0.0048 [-0.0060, -0.0036] | +3.0% [+2.3%, +3.8%] |
| y_half | all | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.032 [0.027, 0.036] | -0.0231 [-0.0262, -0.0200] | -0.0083 [-0.0096, -0.0072] | +5.6% [+4.8%, +6.4%] |
| y_half | all | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.020 [-0.027, -0.012] | 0.0148 [0.0097, 0.0199] | 0.0060 [0.0042, 0.0077] | -4.5% [-5.7%, -3.1%] |
| y_half | all | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.020 [-0.027, -0.012] | -0.2187 [-0.2398, -0.1986] | -0.0283 [-0.0322, -0.0252] | +16.7% [+15.1%, +18.5%] |
| y_half | all | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | -0.000 [-0.005, 0.005] | -0.0295 [-0.0353, -0.0245] | -0.0126 [-0.0149, -0.0105] | +8.2% [+6.8%, +9.7%] |
| y_half | in_band | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.003 [-0.025, 0.014] | 0.0508 [0.0428, 0.0584] | 0.0224 [0.0193, 0.0255] | -15.7% [-18.2%, -13.4%] |
| y_half | in_band | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | 0.009 [-0.010, 0.027] | 0.0277 [0.0216, 0.0343] | 0.0131 [0.0108, 0.0157] | -9.2% [-11.2%, -7.5%] |
| y_half | in_band | A+S/logistic - A/logistic | state over arithmetic | 0.018 [0.011, 0.025] | -0.0067 [-0.0093, -0.0029] | -0.0023 [-0.0034, -0.0010] | +1.4% [+0.6%, +2.1%] |
| y_half | in_band | A+S/hgb - A/hgb | state over arithmetic | 0.026 [0.011, 0.040] | -0.0084 [-0.0134, -0.0014] | -0.0026 [-0.0046, -0.0000] | +1.7% [+0.0%, +3.0%] |
| y_half | in_band | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.024 [0.018, 0.031] | -0.0079 [-0.0112, -0.0042] | -0.0030 [-0.0043, -0.0016] | +1.8% [+1.0%, +2.7%] |
| y_half | in_band | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.020 [0.009, 0.032] | -0.0145 [-0.0193, -0.0094] | -0.0056 [-0.0074, -0.0039] | +3.7% [+2.5%, +4.8%] |
| y_half | in_band | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.042 [0.033, 0.052] | -0.0146 [-0.0187, -0.0102] | -0.0053 [-0.0069, -0.0034] | +3.2% [+2.1%, +4.2%] |
| y_half | in_band | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.047 [0.032, 0.062] | -0.0229 [-0.0291, -0.0159] | -0.0083 [-0.0105, -0.0058] | +5.3% [+3.7%, +6.7%] |
| y_half | in_band | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | 0.056 [0.033, 0.075] | 0.0048 [-0.0030, 0.0129] | 0.0049 [0.0021, 0.0079] | -3.4% [-5.6%, -1.5%] |
| y_half | in_band | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | 0.056 [0.033, 0.075] | -0.0326 [-0.0434, -0.0193] | 0.0033 [-0.0006, 0.0073] | -2.3% [-5.2%, +0.4%] |
| y_half | in_band | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.017 [0.003, 0.031] | -0.0314 [-0.0388, -0.0230] | -0.0123 [-0.0149, -0.0088] | +7.7% [+5.6%, +9.4%] |
| y_half | with_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.042 [-0.049, -0.034] | 0.0600 [0.0523, 0.0674] | 0.0244 [0.0216, 0.0273] | -18.0% [-20.5%, -15.6%] |
| y_half | with_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.056 [-0.064, -0.048] | 0.0399 [0.0341, 0.0456] | 0.0152 [0.0131, 0.0173] | -11.2% [-13.0%, -9.5%] |
| y_half | with_history | A+S/logistic - A/logistic | state over arithmetic | 0.005 [0.001, 0.007] | -0.0069 [-0.0090, -0.0042] | -0.0024 [-0.0033, -0.0013] | +1.5% [+0.8%, +2.1%] |
| y_half | with_history | A+S/hgb - A/hgb | state over arithmetic | 0.019 [0.015, 0.024] | -0.0118 [-0.0150, -0.0089] | -0.0044 [-0.0056, -0.0032] | +2.9% [+2.1%, +3.6%] |
| y_half | with_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | 0.021 [0.017, 0.024] | -0.0126 [-0.0158, -0.0091] | -0.0054 [-0.0067, -0.0040] | +3.4% [+2.5%, +4.3%] |
| y_half | with_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | 0.033 [0.028, 0.038] | -0.0292 [-0.0333, -0.0253] | -0.0114 [-0.0129, -0.0100] | +7.8% [+6.8%, +8.9%] |
| y_half | with_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.025 [0.021, 0.030] | -0.0196 [-0.0238, -0.0158] | -0.0077 [-0.0094, -0.0063] | +4.8% [+3.9%, +5.9%] |
| y_half | with_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | 0.052 [0.047, 0.058] | -0.0411 [-0.0452, -0.0367] | -0.0157 [-0.0174, -0.0142] | +10.5% [+9.4%, +11.6%] |
| y_half | with_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.004 [-0.010, 0.004] | -0.0012 [-0.0072, 0.0045] | -0.0005 [-0.0027, 0.0012] | +0.4% [-0.9%, +2.0%] |
| y_half | with_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.004 [-0.010, 0.004] | -0.2148 [-0.2448, -0.1893] | -0.0309 [-0.0347, -0.0275] | +18.6% [+17.0%, +20.6%] |
| y_half | with_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | 0.013 [0.007, 0.018] | -0.0416 [-0.0483, -0.0358] | -0.0172 [-0.0198, -0.0145] | +11.3% [+9.7%, +12.8%] |
| y_half | no_history | A/logistic - arith_cal/logistic | A over the calibrated arithmetic score | -0.027 [-0.038, -0.017] | 0.0514 [0.0419, 0.0608] | 0.0217 [0.0181, 0.0254] | -16.2% [-19.6%, -13.1%] |
| y_half | no_history | A/hgb - arith_cal/logistic | A (HGB) over the calibrated arithmetic score | -0.044 [-0.056, -0.032] | 0.0347 [0.0261, 0.0419] | 0.0129 [0.0102, 0.0155] | -9.6% [-11.8%, -7.6%] |
| y_half | no_history | A+S/logistic - A/logistic | state over arithmetic | 0.002 [-0.002, 0.006] | -0.0049 [-0.0080, -0.0015] | -0.0015 [-0.0028, -0.0002] | +1.0% [+0.1%, +1.8%] |
| y_half | no_history | A+S/hgb - A/hgb | state over arithmetic | 0.014 [0.005, 0.020] | -0.0086 [-0.0125, -0.0033] | -0.0024 [-0.0040, -0.0004] | +1.6% [+0.3%, +2.7%] |
| y_half | no_history | A+S+T/logistic - A+S/logistic | trader trait over arithmetic + state | -0.002 [-0.003, -0.001] | 0.0046 [0.0040, 0.0052] | 0.0018 [0.0015, 0.0020] | -1.2% [-1.3%, -1.0%] |
| y_half | no_history | A+S+T/hgb - A+S/hgb | trader trait over arithmetic + state | -0.016 [-0.020, -0.013] | 0.0159 [0.0134, 0.0181] | 0.0067 [0.0056, 0.0075] | -4.6% [-5.3%, -3.8%] |
| y_half | no_history | A+S+T/logistic - A/logistic | state + trait over arithmetic | 0.000 [-0.004, 0.004] | -0.0003 [-0.0031, 0.0030] | 0.0003 [-0.0009, 0.0015] | -0.2% [-1.0%, +0.6%] |
| y_half | no_history | A+S+T/hgb - A/hgb | state + trait over arithmetic | -0.003 [-0.011, 0.004] | 0.0074 [0.0028, 0.0125] | 0.0043 [0.0026, 0.0063] | -2.9% [-4.2%, -1.8%] |
| y_half | no_history | A+S+T/hgb - arith_cal/logistic | full model over the calibrated arithmetic score | -0.047 [-0.058, -0.036] | 0.0421 [0.0342, 0.0503] | 0.0172 [0.0144, 0.0204] | -12.8% [-15.8%, -10.4%] |
| y_half | no_history | A+S+T/hgb - arith_raw/formula | full model over the raw arithmetic score | -0.047 [-0.058, -0.036] | -0.2255 [-0.2610, -0.1953] | -0.0238 [-0.0307, -0.0180] | +13.6% [+10.7%, +16.9%] |
| y_half | no_history | A+S+T/hgb - A+S+T/logistic | HGB over logistic, full set | -0.021 [-0.029, -0.011] | -0.0090 [-0.0169, -0.0017] | -0.0048 [-0.0082, -0.0016] | +3.1% [+1.0%, +5.1%] |

## Calibration (test rows)

| Target | Features | Model | ECE (10 equal-weight bins) | Logit slope | Logit intercept | Mean predicted | Base rate |
|---|---|---|---|---|---|---|---|
| y24 | arith_raw | formula | 0.1487 | 0.591 | -1.449 | 0.2694 | 0.1235 |
| y24 | arith_cal | logistic | 0.0200 | 1.189 | +0.335 | 0.1147 | 0.1235 |
| y24 | A | hgb | 0.0155 | 0.860 | -0.043 | 0.1142 | 0.1235 |
| y24 | A+S+T | logistic | 0.0111 | 0.955 | -0.165 | 0.1332 | 0.1235 |
| y24 | A+S+T | hgb | 0.0205 | 0.775 | -0.109 | 0.1132 | 0.1235 |
| y_ep | A+S+T | hgb | 0.0390 | 0.833 | -0.442 | 0.2086 | 0.1722 |
| y_half | A+S+T | hgb | 0.0478 | 0.762 | -0.489 | 0.2398 | 0.1970 |

## Permutation importance (HGB A+S+T, test rows, increase in weighted log loss)

| Target | Level | Name | Increase | SD |
|---|---|---|---|---|
| y24 | feature | log_dist_sigma | 0.08186 | 0.00189 |
| y24 | feature | log_rem_S | 0.06611 | 0.00041 |
| y24 | feature | log_dist | 0.01556 | 0.00081 |
| y24 | feature | order_kind | 0.00549 | 0.00039 |
| y24 | feature | logit_p_arith | 0.00424 | 0.00009 |
| y24 | feature | weekday | 0.00398 | 0.00032 |
| y24 | feature | t_share_liq | 0.00366 | 0.00017 |
| y24 | feature | log1p_hours_leg_open | 0.00292 | 0.00020 |
| y24 | feature | log_lev | 0.00280 | 0.00005 |
| y24 | feature | log_acct_coll | 0.00221 | 0.00019 |
| y24 | feature | log1p_hours_in_episode | 0.00181 | 0.00029 |
| y24 | feature | t_share_half | 0.00173 | 0.00008 |
| y24 | feature | log_notional | 0.00148 | 0.00010 |
| y24 | feature | buffer | 0.00134 | 0.00018 |
| y24 | feature | unreal_ret | 0.00104 | 0.00005 |
| y24 | feature | log_S | 0.00103 | 0.00009 |
| y24 | feature | log_C | 0.00096 | 0.00013 |
| y24 | feature | log1p_t_n_prev | 0.00072 | 0.00009 |
| y24 | feature | log1p_adds_so_far | 0.00063 | 0.00011 |
| y24 | feature | fee_rate | 0.00055 | 0.00004 |
| y24 | feature | asset_eth | 0.00049 | 0.00010 |
| y24 | feature | side_long | 0.00048 | 0.00021 |
| y24 | feature | t_adds_per_episode | 0.00045 | 0.00007 |
| y24 | feature | hold_rate_day | 0.00026 | 0.00022 |
| y24 | feature | order_vs_S | 0.00023 | 0.00002 |
| y24 | feature | t_eps_per_week | 0.00023 | 0.00002 |
| y24 | feature | t_share_adds_losing | 0.00017 | 0.00004 |
| y24 | feature | leg_share_acct | 0.00009 | 0.00007 |
| y24 | feature | log_t_med_lev | 0.00006 | 0.00012 |
| y24 | feature | volatile_collateral | 0.00005 | 0.00007 |
| y24 | feature | open_legs | 0.00001 | 0.00000 |
| y24 | feature | fee_close_rate | 0.00001 | 0.00000 |
| y24 | feature | is_add | 0.00000 | 0.00000 |
| y24 | feature | protocol_v1 | 0.00000 | 0.00000 |
| y24 | feature | legs_in_decision | 0.00000 | 0.00000 |
| y24 | feature | log_t_med_posted | -0.00004 | 0.00002 |
| y24 | feature | log_sigma_day | -0.00060 | 0.00011 |
| y24 | feature | log1p_t_hours_since_prev | -0.00073 | 0.00020 |
| y24 | feature | hour | -0.00079 | 0.00029 |
| y24 | group | A | 0.34139 | 0.00579 |
| y24 | group | S | 0.01690 | 0.00065 |
| y24 | group | T | 0.01005 | 0.00080 |
| y_ep | group | A | 0.17241 | 0.00190 |
| y_ep | group | T | 0.02174 | 0.00132 |
| y_ep | group | S | 0.01502 | 0.00039 |
| y_half | group | A | 0.18695 | 0.00179 |
| y_half | group | S | 0.01481 | 0.00082 |
| y_half | group | T | 0.01403 | 0.00132 |

## Placebo: trait columns shuffled across traders (Brier skill of A+S+T over A+S)

| Target | Model | Subset | True trait skill [CI] | Shuffled trait skill [CI] | dAUROC true | dAUROC shuffled | AUROC A+S / true / shuffled |
|---|---|---|---|---|---|---|---|
| y24 | logistic | all | +1.5% [+0.8%, +2.1%] | -1.0% [-1.6%, -0.6%] | +0.0046 | -0.0028 | 0.879 / 0.884 / 0.876 |
| y24 | logistic | with_history | +2.3% [+1.3%, +3.4%] | -1.0% [-1.8%, -0.5%] | +0.0072 | -0.0032 | 0.882 / 0.889 / 0.879 |
| y24 | hgb | all | +1.6% [+1.0%, +2.3%] | -0.6% [-1.1%, -0.0%] | +0.0047 | -0.0002 | 0.879 / 0.884 / 0.879 |
| y24 | hgb | with_history | +2.6% [+1.6%, +3.6%] | -0.5% [-1.2%, -0.0%] | +0.0076 | -0.0005 | 0.881 / 0.889 / 0.881 |
| y_ep | logistic | all | +1.7% [+0.9%, +2.3%] | -1.8% [-2.3%, -1.4%] | +0.0132 | -0.0049 | 0.773 / 0.786 / 0.768 |
| y_ep | logistic | with_history | +3.4% [+2.3%, +4.5%] | -2.0% [-2.6%, -1.4%] | +0.0217 | -0.0055 | 0.777 / 0.798 / 0.771 |
| y_ep | hgb | all | +2.6% [+1.7%, +3.4%] | -2.0% [-2.5%, -1.5%] | +0.0147 | -0.0092 | 0.780 / 0.794 / 0.770 |
| y_ep | hgb | with_history | +7.7% [+6.4%, +9.0%] | -2.2% [-2.7%, -1.7%] | +0.0324 | -0.0103 | 0.783 / 0.815 / 0.773 |
| y_half | logistic | all | +1.7% [+1.2%, +2.3%] | -2.4% [-2.8%, -2.0%] | +0.0126 | -0.0040 | 0.749 / 0.762 / 0.745 |
| y_half | logistic | with_history | +3.4% [+2.5%, +4.3%] | -2.5% [-3.0%, -2.0%] | +0.0208 | -0.0047 | 0.746 / 0.767 / 0.741 |
| y_half | hgb | all | +3.2% [+2.5%, +4.0%] | +0.0% [-0.3%, +0.4%] | +0.0145 | -0.0029 | 0.747 / 0.762 / 0.744 |
| y_half | hgb | with_history | +7.8% [+6.8%, +8.9%] | -0.1% [-0.5%, +0.3%] | +0.0331 | -0.0037 | 0.746 / 0.779 / 0.743 |

## Static decision value (test rows): share captured by clipping the top-ranked decisions

| Budget on | Budget | Score | y24 decisions captured [CI] | y_ep decisions captured | Liquidated legs captured (any decision) | Liquidated-leg collateral captured [CI] | Destroyed collateral on liquidated legs captured | Notional clipped | Decisions clipped |
|---|---|---|---|---|---|---|---|---|---|
| decisions | 5% | hgb A+S+T | +22.8% [+21.7%, +24.1%] | 17.2% | 20.4% | +6.8% [+4.1%, +9.6%] | 5.5% | 3.3% | 5.0% |
| decisions | 10% | hgb A+S+T | +41.0% [+39.6%, +42.8%] | 31.0% | 35.4% | +13.2% [+9.7%, +16.7%] | 10.8% | 7.6% | 10.0% |
| decisions | 20% | hgb A+S+T | +67.5% [+66.0%, +69.4%] | 52.6% | 57.7% | +26.6% [+20.8%, +32.7%] | 22.8% | 18.3% | 20.0% |
| decisions | 5% | hgb A+S | +22.1% [+21.0%, +23.3%] | 16.6% | 19.6% | +7.0% [+4.4%, +10.3%] | 5.5% | 4.1% | 5.0% |
| decisions | 10% | hgb A+S | +39.6% [+38.1%, +41.1%] | 30.0% | 34.3% | +12.0% [+8.5%, +15.1%] | 9.7% | 7.2% | 10.0% |
| decisions | 20% | hgb A+S | +65.6% [+64.1%, +67.3%] | 50.9% | 55.8% | +25.2% [+19.9%, +31.7%] | 21.4% | 18.3% | 20.0% |
| decisions | 5% | hgb A | +21.5% [+20.4%, +22.7%] | 16.0% | 18.3% | +7.9% [+5.1%, +11.3%] | 6.4% | 4.7% | 5.0% |
| decisions | 10% | hgb A | +39.0% [+37.6%, +40.5%] | 29.5% | 32.7% | +16.3% [+11.9%, +20.5%] | 13.8% | 8.1% | 10.0% |
| decisions | 20% | hgb A | +65.0% [+63.6%, +67.0%] | 50.8% | 54.4% | +31.5% [+24.9%, +37.8%] | 28.3% | 17.8% | 20.0% |
| decisions | 5% | logistic A+S+T | +22.7% [+21.4%, +23.9%] | 17.2% | 19.4% | +9.1% [+6.3%, +12.4%] | 7.3% | 4.3% | 5.0% |
| decisions | 10% | logistic A+S+T | +41.2% [+39.6%, +42.7%] | 31.5% | 34.8% | +15.6% [+12.5%, +19.9%] | 12.6% | 10.4% | 10.0% |
| decisions | 20% | logistic A+S+T | +67.5% [+66.0%, +69.2%] | 52.9% | 56.9% | +30.6% [+24.8%, +36.8%] | 26.0% | 20.9% | 20.0% |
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
| notional | 5% | hgb A+S+T | +30.4% [+20.4%, +42.5%] | 22.9% | 26.5% | +9.7% [+7.2%, +12.6%] | 7.9% | 5.3% | 7.0% |
| notional | 10% | hgb A+S+T | +47.9% [+38.0%, +59.2%] | 36.4% | 41.0% | +15.1% [+12.6%, +22.0%] | 12.6% | 10.0% | 12.2% |
| notional | 20% | hgb A+S+T | +70.9% [+62.2%, +78.9%] | 55.4% | 60.5% | +29.4% [+23.1%, +36.3%] | 25.7% | 20.0% | 21.6% |
| notional | 5% | hgb A+S | +27.4% [+14.0%, +39.7%] | 20.7% | 24.1% | +8.2% [+6.2%, +11.8%] | 6.5% | 5.1% | 6.5% |
| notional | 10% | hgb A+S | +47.8% [+39.5%, +57.8%] | 36.4% | 41.1% | +15.6% [+12.2%, +20.5%] | 12.7% | 10.5% | 12.7% |
| notional | 20% | hgb A+S | +70.8% [+60.9%, +80.5%] | 55.4% | 60.3% | +28.4% [+22.2%, +35.7%] | 24.4% | 20.0% | 22.4% |
| notional | 5% | hgb A | +23.0% [+10.8%, +36.8%] | 17.1% | 19.5% | +8.1% [+6.0%, +14.7%] | 6.6% | 5.0% | 5.4% |
| notional | 10% | hgb A | +45.6% [+31.9%, +56.6%] | 34.7% | 38.1% | +19.9% [+14.0%, +25.5%] | 17.1% | 10.5% | 12.3% |
| notional | 20% | hgb A | +70.9% [+61.1%, +80.8%] | 55.8% | 59.4% | +35.7% [+28.1%, +42.9%] | 32.6% | 20.0% | 22.9% |
| notional | 5% | logistic A+S+T | +25.7% [+14.7%, +36.1%] | 19.6% | 21.8% | +9.9% [+7.2%, +13.1%] | 8.0% | 5.1% | 5.7% |
| notional | 10% | logistic A+S+T | +39.4% [+30.9%, +51.8%] | 30.2% | 33.3% | +14.6% [+11.6%, +20.4%] | 11.7% | 10.0% | 9.5% |
| notional | 20% | logistic A+S+T | +65.2% [+54.8%, +75.1%] | 50.9% | 54.8% | +29.1% [+23.6%, +37.5%] | 24.5% | 20.1% | 18.9% |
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
| decisions | 5% | hgb A+S+T | leverage S/C (highest first) | +2.7% [+1.5%, +3.8%] | +2.3% [+1.5%, +3.1%] | +1.0% [-4.1%, +5.2%] |
| decisions | 10% | hgb A+S+T | leverage S/C (highest first) | +2.4% [+1.1%, +3.5%] | +2.6% [+1.6%, +3.4%] | +2.0% [-1.9%, +4.9%] |
| decisions | 20% | hgb A+S+T | leverage S/C (highest first) | +4.2% [+3.0%, +5.6%] | +4.5% [+3.5%, +5.6%] | +5.2% [+1.6%, +8.8%] |
| decisions | 5% | hgb A+S+T | hgb A | +1.4% [+0.5%, +2.1%] | +1.2% [+0.6%, +1.8%] | -1.1% [-3.0%, +0.6%] |
| decisions | 10% | hgb A+S+T | hgb A | +2.0% [+1.0%, +3.1%] | +1.5% [+0.8%, +2.3%] | -3.1% [-6.0%, -0.6%] |
| decisions | 20% | hgb A+S+T | hgb A | +2.5% [+1.5%, +3.4%] | +1.8% [+0.9%, +2.6%] | -5.0% [-9.5%, -0.7%] |
| decisions | 5% | hgb A+S+T | random | +17.8% [+16.7%, +19.3%] | +12.2% [+11.2%, +13.1%] | +1.0% [-3.6%, +4.3%] |
| decisions | 10% | hgb A+S+T | random | +31.0% [+29.2%, +33.0%] | +21.0% [+19.7%, +22.4%] | +3.1% [-2.4%, +7.8%] |
| decisions | 20% | hgb A+S+T | random | +46.9% [+44.7%, +49.0%] | +32.0% [+30.4%, +33.7%] | +7.1% [-0.5%, +15.3%] |
| decisions | 5% | hgb A+S | leverage S/C (highest first) | +2.0% [+0.7%, +3.2%] | +1.7% [+0.9%, +2.5%] | +1.3% [-2.4%, +5.0%] |
| decisions | 10% | hgb A+S | leverage S/C (highest first) | +1.0% [-0.4%, +2.1%] | +1.5% [+0.6%, +2.4%] | +0.7% [-2.5%, +3.3%] |
| decisions | 20% | hgb A+S | leverage S/C (highest first) | +2.3% [+1.0%, +3.6%] | +2.7% [+1.8%, +3.7%] | +3.8% [+0.4%, +7.8%] |
| decisions | 5% | hgb A+S | hgb A | +0.6% [-0.2%, +1.3%] | +0.5% [-0.0%, +1.1%] | -0.9% [-2.8%, +1.6%] |
| decisions | 10% | hgb A+S | hgb A | +0.6% [-0.4%, +1.4%] | +0.5% [-0.3%, +1.1%] | -4.3% [-7.2%, -1.8%] |
| decisions | 20% | hgb A+S | hgb A | +0.5% [-0.4%, +1.3%] | +0.1% [-0.7%, +0.7%] | -6.3% [-10.4%, -2.6%] |
| decisions | 5% | hgb A+S | random | +17.1% [+15.9%, +18.4%] | +11.6% [+10.7%, +12.5%] | +1.3% [-3.4%, +5.1%] |
| decisions | 10% | hgb A+S | random | +29.6% [+27.7%, +31.3%] | +20.0% [+18.7%, +21.2%] | +1.9% [-3.8%, +6.1%] |
| decisions | 20% | hgb A+S | random | +45.0% [+43.1%, +47.0%] | +30.2% [+28.8%, +32.0%] | +5.8% [-1.5%, +13.0%] |
| decisions | 5% | hgb A | leverage S/C (highest first) | +1.4% [+0.3%, +2.5%] | +1.2% [+0.4%, +2.1%] | +2.2% [-3.1%, +6.9%] |
| decisions | 10% | hgb A | leverage S/C (highest first) | +0.4% [-0.8%, +1.6%] | +1.0% [+0.2%, +1.9%] | +5.1% [+0.1%, +10.0%] |
| decisions | 20% | hgb A | leverage S/C (highest first) | +1.7% [+0.6%, +3.0%] | +2.7% [+1.7%, +3.7%] | +10.1% [+4.2%, +17.4%] |
| decisions | 5% | hgb A | random | +16.5% [+15.3%, +17.8%] | +11.0% [+10.2%, +12.1%] | +2.2% [-2.5%, +6.2%] |
| decisions | 10% | hgb A | random | +28.9% [+27.4%, +30.7%] | +19.4% [+18.4%, +20.8%] | +6.2% [-0.4%, +11.5%] |
| decisions | 20% | hgb A | random | +44.4% [+42.6%, +46.5%] | +30.1% [+28.4%, +32.0%] | +12.1% [+4.1%, +19.7%] |
| decisions | 5% | logistic A+S+T | leverage S/C (highest first) | +2.6% [+1.4%, +3.8%] | +2.4% [+1.6%, +3.2%] | +3.4% [-1.8%, +7.4%] |
| decisions | 10% | logistic A+S+T | leverage S/C (highest first) | +2.6% [+1.4%, +3.6%] | +3.0% [+2.3%, +3.9%] | +4.4% [+1.5%, +6.7%] |
| decisions | 20% | logistic A+S+T | leverage S/C (highest first) | +4.2% [+2.8%, +5.5%] | +4.8% [+3.6%, +5.8%] | +9.2% [+5.3%, +13.9%] |
| decisions | 5% | logistic A+S+T | hgb A | +1.2% [+0.3%, +2.1%] | +1.2% [+0.6%, +2.0%] | +1.2% [-0.8%, +3.2%] |
| decisions | 10% | logistic A+S+T | hgb A | +2.2% [+1.1%, +3.0%] | +2.0% [+1.2%, +2.7%] | -0.7% [-4.3%, +2.8%] |
| decisions | 20% | logistic A+S+T | hgb A | +2.5% [+1.0%, +3.5%] | +2.1% [+1.1%, +2.8%] | -0.9% [-4.9%, +2.9%] |
| decisions | 5% | logistic A+S+T | random | +17.7% [+16.5%, +19.0%] | +12.3% [+11.3%, +13.2%] | +3.4% [-1.7%, +7.2%] |
| decisions | 10% | logistic A+S+T | random | +31.1% [+29.4%, +32.8%] | +21.4% [+20.3%, +22.7%] | +5.5% [-0.3%, +11.1%] |
| decisions | 20% | logistic A+S+T | random | +46.9% [+45.1%, +48.9%] | +32.2% [+30.6%, +33.9%] | +11.1% [+4.3%, +18.6%] |
| decisions | 5% | distance/sigma (closest first) | leverage S/C (highest first) | +2.6% [+1.6%, +3.6%] | +1.7% [+1.0%, +2.5%] | +4.3% [+1.8%, +7.4%] |
| decisions | 10% | distance/sigma (closest first) | leverage S/C (highest first) | +1.7% [+0.7%, +2.5%] | +1.4% [+0.7%, +2.0%] | +3.9% [+2.4%, +5.8%] |
| decisions | 20% | distance/sigma (closest first) | leverage S/C (highest first) | +2.3% [+1.2%, +3.5%] | +1.7% [+0.8%, +2.5%] | +7.1% [+4.3%, +10.5%] |
| decisions | 5% | distance/sigma (closest first) | hgb A | +1.2% [+0.3%, +2.0%] | +0.6% [-0.1%, +1.2%] | +2.1% [-1.4%, +6.9%] |
| decisions | 10% | distance/sigma (closest first) | hgb A | +1.3% [+0.2%, +2.3%] | +0.4% [-0.5%, +1.2%] | -1.2% [-6.2%, +3.9%] |
| decisions | 20% | distance/sigma (closest first) | hgb A | +0.6% [-0.6%, +1.6%] | -1.0% [-1.9%, -0.1%] | -3.0% [-9.0%, +2.6%] |
| decisions | 5% | distance/sigma (closest first) | random | +17.7% [+16.5%, +18.9%] | +11.6% [+10.7%, +12.4%] | +4.3% [-0.9%, +10.4%] |
| decisions | 10% | distance/sigma (closest first) | random | +30.2% [+28.5%, +31.9%] | +19.8% [+18.6%, +21.0%] | +5.1% [-1.9%, +12.0%] |
| decisions | 20% | distance/sigma (closest first) | random | +45.0% [+43.3%, +46.9%] | +29.1% [+27.7%, +30.8%] | +9.1% [+1.9%, +17.0%] |
| notional | 5% | hgb A+S+T | leverage S/C (highest first) | +13.5% [+1.1%, +24.2%] | +10.4% [+1.1%, +18.6%] | +4.5% [+1.5%, +6.9%] |
| notional | 10% | hgb A+S+T | leverage S/C (highest first) | +14.7% [+7.7%, +22.0%] | +12.1% [+6.7%, +17.7%] | +5.3% [+3.1%, +10.0%] |
| notional | 20% | hgb A+S+T | leverage S/C (highest first) | +18.4% [+12.3%, +21.3%] | +16.0% [+11.5%, +18.7%] | +11.4% [+6.8%, +17.1%] |
| notional | 5% | hgb A+S+T | hgb A | +7.4% [+0.2%, +12.0%] | +5.7% [+0.0%, +9.2%] | +1.6% [-3.4%, +2.8%] |
| notional | 10% | hgb A+S+T | hgb A | +2.3% [-2.0%, +9.9%] | +1.7% [-1.6%, +7.5%] | -4.8% [-8.5%, +1.0%] |
| notional | 20% | hgb A+S+T | hgb A | +0.1% [-3.5%, +3.5%] | -0.4% [-3.7%, +2.8%] | -6.3% [-10.4%, -1.5%] |
| notional | 5% | hgb A+S+T | random | +25.0% [+14.7%, +37.4%] | +17.5% [+10.0%, +26.7%] | +3.8% [-0.1%, +7.7%] |
| notional | 10% | hgb A+S+T | random | +37.0% [+25.2%, +48.7%] | +25.5% [+15.9%, +34.7%] | +4.5% [-0.9%, +10.9%] |
| notional | 20% | hgb A+S+T | random | +51.1% [+42.6%, +59.4%] | +35.5% [+28.0%, +43.4%] | +10.4% [+3.8%, +17.6%] |
| notional | 5% | hgb A+S | leverage S/C (highest first) | +10.6% [-6.1%, +21.4%] | +8.2% [-4.3%, +16.7%] | +3.0% [+1.3%, +6.3%] |
| notional | 10% | hgb A+S | leverage S/C (highest first) | +14.7% [+9.3%, +20.4%] | +12.0% [+8.0%, +16.5%] | +5.8% [+2.9%, +9.2%] |
| notional | 20% | hgb A+S | leverage S/C (highest first) | +18.3% [+12.0%, +21.4%] | +15.9% [+10.7%, +18.8%] | +10.3% [+5.6%, +16.8%] |
| notional | 5% | hgb A+S | hgb A | +4.4% [+0.2%, +8.1%] | +3.5% [+0.2%, +6.4%] | +0.1% [-4.8%, +1.5%] |
| notional | 10% | hgb A+S | hgb A | +2.2% [-2.6%, +9.3%] | +1.7% [-2.3%, +7.2%] | -4.3% [-8.8%, +0.2%] |
| notional | 20% | hgb A+S | hgb A | -0.0% [-4.6%, +2.9%] | -0.5% [-4.3%, +2.0%] | -7.3% [-11.7%, -1.8%] |
| notional | 5% | hgb A+S | random | +22.1% [+8.5%, +34.5%] | +15.3% [+5.0%, +24.9%] | +2.3% [-1.5%, +6.8%] |
| notional | 10% | hgb A+S | random | +36.9% [+28.3%, +47.3%] | +25.5% [+18.1%, +34.0%] | +4.9% [-1.0%, +10.2%] |
| notional | 20% | hgb A+S | random | +51.0% [+40.3%, +61.5%] | +35.5% [+26.2%, +44.6%] | +9.4% [+2.4%, +17.2%] |
| notional | 5% | hgb A | leverage S/C (highest first) | +6.1% [-9.4%, +17.0%] | +4.6% [-6.6%, +13.3%] | +3.0% [+0.3%, +9.8%] |
| notional | 10% | hgb A | leverage S/C (highest first) | +12.5% [+3.2%, +17.8%] | +10.4% [+2.7%, +14.8%] | +10.1% [+3.4%, +16.9%] |
| notional | 20% | hgb A | leverage S/C (highest first) | +18.3% [+14.0%, +20.7%] | +16.4% [+12.6%, +18.6%] | +17.7% [+11.0%, +25.3%] |
| notional | 5% | hgb A | random | +17.6% [+4.9%, +31.1%] | +11.8% [+2.4%, +22.2%] | +2.2% [-1.2%, +9.9%] |
| notional | 10% | hgb A | random | +34.7% [+20.0%, +45.5%] | +23.8% [+12.1%, +32.3%] | +9.3% [+1.4%, +16.0%] |
| notional | 20% | hgb A | random | +51.1% [+41.6%, +61.2%] | +35.9% [+27.4%, +45.1%] | +16.7% [+8.1%, +24.7%] |
| notional | 5% | logistic A+S+T | leverage S/C (highest first) | +8.8% [-5.8%, +18.7%] | +7.1% [-3.7%, +14.4%] | +4.7% [+2.0%, +7.3%] |
| notional | 10% | logistic A+S+T | leverage S/C (highest first) | +6.3% [-0.7%, +14.4%] | +5.8% [+0.4%, +12.1%] | +4.8% [+2.1%, +10.5%] |
| notional | 20% | logistic A+S+T | leverage S/C (highest first) | +12.7% [+7.3%, +16.9%] | +11.4% [+7.5%, +14.9%] | +11.1% [+6.8%, +18.7%] |
| notional | 5% | logistic A+S+T | hgb A | +2.7% [-4.1%, +6.2%] | +2.4% [-2.9%, +5.0%] | +1.8% [-3.4%, +3.7%] |
| notional | 10% | logistic A+S+T | hgb A | -6.2% [-10.4%, +1.0%] | -4.5% [-7.7%, +0.9%] | -5.3% [-8.7%, +0.4%] |
| notional | 20% | logistic A+S+T | hgb A | -5.6% [-10.5%, -1.1%] | -5.0% [-8.9%, -1.1%] | -6.6% [-10.1%, -0.7%] |
| notional | 5% | logistic A+S+T | random | +20.3% [+9.0%, +30.9%] | +14.2% [+5.7%, +22.1%] | +4.0% [+0.1%, +7.7%] |
| notional | 10% | logistic A+S+T | random | +28.5% [+19.3%, +40.9%] | +19.2% [+11.7%, +28.9%] | +4.0% [-0.4%, +10.0%] |
| notional | 20% | logistic A+S+T | random | +45.4% [+35.0%, +55.3%] | +31.0% [+22.3%, +39.4%] | +10.1% [+5.0%, +18.6%] |
| notional | 5% | distance/sigma (closest first) | leverage S/C (highest first) | -4.6% [-11.5%, +1.3%] | -3.6% [-8.7%, +0.7%] | +1.3% [-0.0%, +3.6%] |
| notional | 10% | distance/sigma (closest first) | leverage S/C (highest first) | -6.1% [-13.0%, -0.3%] | -4.6% [-9.7%, -0.3%] | +1.2% [-0.9%, +2.6%] |
| notional | 20% | distance/sigma (closest first) | leverage S/C (highest first) | +0.4% [-5.2%, +2.2%] | +0.1% [-3.9%, +1.9%] | +3.4% [+0.7%, +7.8%] |
| notional | 5% | distance/sigma (closest first) | hgb A | -10.7% [-18.3%, -1.3%] | -8.3% [-13.9%, -1.3%] | -1.7% [-8.2%, +2.2%] |
| notional | 10% | distance/sigma (closest first) | hgb A | -18.6% [-26.4%, -12.9%] | -15.0% [-20.6%, -10.5%] | -8.9% [-15.3%, -3.4%] |
| notional | 20% | distance/sigma (closest first) | hgb A | -17.9% [-21.4%, -15.3%] | -16.2% [-18.9%, -14.6%] | -14.3% [-20.3%, -8.0%] |
| notional | 5% | distance/sigma (closest first) | random | +6.9% [+1.3%, +17.5%] | +3.5% [-0.7%, +10.8%] | +0.6% [-2.9%, +4.7%] |
| notional | 10% | distance/sigma (closest first) | random | +16.1% [+4.6%, +28.8%] | +8.8% [+0.0%, +18.5%] | +0.4% [-4.8%, +4.2%] |
| notional | 20% | distance/sigma (closest first) | random | +33.1% [+20.1%, +45.8%] | +19.7% [+9.6%, +29.5%] | +2.4% [-3.5%, +9.5%] |

## Model selection

```
target  features    model  n_features     C  val_logloss  iterations
   y24 arith_cal logistic           1 10.00     0.184478         NaN
   y24         A logistic          14 10.00     0.177813         NaN
   y24         A      hgb          14   NaN     0.169941       278.0
   y24       A+S logistic          30  1.00     0.171947         NaN
   y24       A+S      hgb          30   NaN     0.159894       467.0
   y24     A+S+T logistic          39  1.00     0.170135         NaN
   y24     A+S+T      hgb          39   NaN     0.158403       514.0
  y_ep arith_cal logistic           1  0.01     0.316229         NaN
  y_ep         A logistic          14 10.00     0.286603         NaN
  y_ep         A      hgb          14   NaN     0.269059       441.0
  y_ep       A+S logistic          30  1.00     0.278748         NaN
  y_ep       A+S      hgb          30   NaN     0.257390       532.0
  y_ep     A+S+T logistic          39 10.00     0.275973         NaN
  y_ep     A+S+T      hgb          39   NaN     0.255013       493.0
y_half arith_cal logistic           1  0.01     0.358109         NaN
y_half         A logistic          14 10.00     0.322078         NaN
y_half         A      hgb          14   NaN     0.301822       597.0
y_half       A+S logistic          30 10.00     0.310803         NaN
y_half       A+S      hgb          30   NaN     0.286696       577.0
y_half     A+S+T logistic          39 10.00     0.307592         NaN
y_half     A+S+T      hgb          39   NaN     0.283000       599.0
```
