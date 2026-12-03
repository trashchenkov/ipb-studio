# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -0.131307 | 0.00213978 | -0.0314632 + j(3.68971) | 0.00221265 + j(0.000316342) |
| main | B | 0.134234 | 0.00240878 | 0.035203 + j(-3.59048) | 0.00169976 + j(0.00319705) |
| main | C | 0.00210321 | -9.60014e-07 | -0.00210376 + j(2.1687e-05) | 1.00767e-06 + j(1.07704e-07) |
| shell | A | -88.0846 | -0.029251 | -87.9358 + j(-8.54033) | -0.0296228 + j(-0.00101937) |
| shell | B | 86.8839 | -0.027805 | 86.7347 + j(8.45133) | -0.0288344 + j(0.00145122) |
| shell | C | 1.21023 | -8.15277e-05 | 1.21309 + j(-0.00930794) | -8.51499e-05 + j(3.37038e-07) |
| NE | A | -12.2311 | -12.1896 | -12.1336 + j(1.04056) | -12.1623 + j(-0.0687209) |
| NW | A | 12.1552 | -12.1472 | 12.1099 + j(0.801745) | -12.1038 + j(-0.727313) |
| SW | A | 12.1633 | 12.1562 | 12.1163 + j(0.804083) | 12.1123 + j(0.729845) |
| SE | A | -12.2187 | 12.1827 | -12.1241 + j(1.04332) | 12.1559 + j(0.0665055) |
| NE | B | -12.1577 | -12.1414 | -12.1107 + j(-0.762738) | -12.096 + j(-0.764572) |
| NW | B | 12.2225 | -12.1883 | 12.1279 + j(-1.03639) | -12.1607 + j(-0.0917264) |
| SW | B | 12.2244 | 12.1787 | 12.1277 + j(-1.03074) | 12.1533 + j(0.0898906) |
| SE | B | -12.155 | 12.1534 | -12.1096 + j(-0.760613) | 12.1052 + j(0.769605) |
| NE | C | -0.00045082 | -0.000405286 | 0.00044969 + j(-2.49189e-05) | 0.000404756 + j(-9.70146e-06) |
| NW | C | 0.0015007 | -5.60603e-06 | -0.00149986 + j(3.58527e-05) | 4.65335e-06 + j(5.008e-05) |
| SW | C | 0.00150284 | 6.34515e-06 | -0.00150202 + j(3.58203e-05) | -5.314e-06 + j(-5.0159e-05) |
| SE | C | -0.000449502 | 0.000403587 | 0.000448435 + j(-2.5067e-05) | -0.000403088 + j(9.88813e-06) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
