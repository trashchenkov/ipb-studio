# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 0.10029 | 0.00960452 | 0.0995496 + j(0.0633482) | 0.00916784 + j(0.00293414) |
| main | B | 0.00555788 | 0.0160052 | -0.106921 + j(-0.0554643) | -0.011852 + j(0.0103288) |
| main | C | -0.0776772 | 0.00115685 | 0.0943346 + j(0.0359127) | -0.000299812 + j(-0.000534306) |
| shell | A | -0.159945 | -0.00132003 | -0.0592774 + j(-0.00711038) | -0.00135605 + j(-0.000439992) |
| shell | B | -0.00307394 | -0.00147338 | 0.00782032 + j(0.00633806) | 0.000953674 + j(-0.00135668) |
| shell | C | 0.152874 | 0.00107803 | -0.0316735 + j(-0.0465571) | 0.000342505 + j(-0.00133544) |
| NE | A | -12.118 | -12.1445 | -12.1114 + j(0.0121887) | -12.14 + j(0.00862898) |
| NW | A | 12.1614 | -12.1646 | 12.157 + j(0.00492289) | -12.1574 + j(-0.0177679) |
| SW | A | 12.1691 | 12.1703 | 12.1617 + j(0.0201845) | 12.1653 + j(0.00743202) |
| SE | A | -12.1121 | 12.1483 | -12.1077 + j(0.0260521) | 12.1413 + j(0.00464104) |
| NE | B | -12.1342 | -12.1575 | 6.04301 + j(-10.515) | 6.05942 + j(-10.5348) |
| NW | B | 12.1387 | -12.1595 | -6.08796 + j(10.4965) | 6.09276 + j(-10.515) |
| SW | B | 12.1416 | 12.1653 | -6.1004 + j(10.4894) | -6.08749 + j(10.5271) |
| SE | B | -12.1406 | 12.1677 | 6.03843 + j(-10.5264) | -6.07654 + j(10.533) |
| NE | C | -12.1599 | -12.1569 | 6.08327 + j(10.5219) | 6.09216 + j(10.5156) |
| NW | C | 12.1206 | -12.1499 | -6.0471 + j(-10.4992) | 6.06268 + j(10.521) |
| SW | C | 12.1235 | 12.1404 | -6.03546 + j(-10.5063) | -6.07356 + j(-10.5069) |
| SE | C | -12.1619 | 12.1676 | 6.09361 + j(10.5195) | -6.08159 + j(-10.5302) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
