# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 0.115599 | 0.00212325 | 0.116258 + j(-0.00558562) | 0.00248358 + j(-0.00201966) |
| main | B | -0.0628499 | 0.00274515 | -0.0634457 + j(0.00232092) | 0.00240815 + j(0.000957351) |
| main | C | 1.37434e-05 | 6.62971e-09 | 1.37806e-05 + j(2.12169e-07) | 6.44369e-09 + j(-4.02067e-10) |
| shell | A | -0.212018 | -0.000800682 | -0.0391537 + j(-0.0023165) | -0.000725858 + j(-0.000849392) |
| shell | B | 0.135559 | 0.00149986 | 0.00549459 + j(0.000546054) | 0.00133641 + j(0.00134721) |
| shell | C | 0.0198198 | 5.50077e-06 | -0.019858 + j(0.000612439) | -5.51026e-06 + j(4.24873e-07) |
| NE | A | -12.1397 | -12.174 | -12.1182 + j(-0.0879895) | -12.1528 + j(-0.0889153) |
| NW | A | 12.1872 | -12.1893 | 12.1683 + j(0.0819035) | -12.1691 + j(-0.0843563) |
| SW | A | 12.1953 | 12.1982 | 12.1748 + j(0.084328) | 12.1777 + j(0.0870372) |
| SE | A | -12.1272 | 12.1672 | -12.1086 + j(-0.0838276) | 12.1467 + j(0.0842147) |
| NE | B | -12.1757 | -12.1822 | -12.1551 + j(-0.0855541) | -12.1637 + j(-0.0820707) |
| NW | B | 12.1419 | -12.1808 | 12.1229 + j(0.083944) | -12.1597 + j(-0.0864233) |
| SW | B | 12.144 | 12.1714 | 12.1228 + j(0.0872868) | 12.1526 + j(0.0821773) |
| SE | B | -12.173 | 12.1943 | -12.154 + j(-0.0833558) | 12.1732 + j(0.0872741) |
| NE | C | -3.61776e-06 | -2.99493e-06 | -3.61483e-06 + j(6.15326e-09) | -2.98952e-06 + j(-9.81011e-08) |
| NW | C | 1.04782e-05 | -3.57157e-07 | 1.04944e-05 + j(9.85396e-08) | -3.31449e-07 + j(-3.97721e-07) |
| SW | C | 1.04957e-05 | 3.65331e-07 | 1.05116e-05 + j(9.93468e-08) | 3.38986e-07 + j(3.98958e-07) |
| SE | C | -3.61282e-06 | 2.99338e-06 | -3.61054e-06 + j(8.12945e-09) | 2.98842e-06 + j(9.64619e-08) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
