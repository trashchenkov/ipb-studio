# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 0.0820666 | 0.00209683 | 0.082588 + j(0.0541263) | 0.00245136 + j(-0.00198106) |
| main | B | 0.00721671 | 0.00270122 | -0.107188 + j(-0.0547212) | -0.00195021 + j(0.0016242) |
| main | C | -0.0811918 | -0.00439141 | 0.0940392 + j(0.0402763) | -0.000616194 + j(0.00493502) |
| shell | A | -0.15535 | -0.000757831 | -0.0548946 + j(-0.00607758) | -0.000723496 + j(-0.000869662) |
| shell | B | -0.00129944 | 0.00156427 | 0.00621489 + j(0.00748742) | -0.00183111 + j(0.000482987) |
| shell | C | 0.155361 | 4.70892e-05 | -0.0334367 + j(-0.0483256) | -0.000279406 + j(0.00011811) |
| NE | A | -12.1499 | -12.1755 | -12.1284 + j(-0.0695848) | -12.1542 + j(-0.0873778) |
| NW | A | 12.1806 | -12.1831 | 12.1616 + j(0.0933681) | -12.1629 + j(-0.0946258) |
| SW | A | 12.1887 | 12.192 | 12.1681 + j(0.095794) | 12.1714 + j(0.0973101) |
| SE | A | -12.1374 | 12.1687 | -12.1188 + j(-0.0654509) | 12.1481 + j(0.0827125) |
| NE | B | -12.1582 | -12.1756 | 6.11742 + j(-10.4835) | 6.13848 + j(-10.4937) |
| NW | B | 12.1594 | -12.1875 | -6.16838 + j(10.4571) | 6.1692 + j(-10.4867) |
| SW | B | 12.1615 | 12.1781 | -6.17119 + j(10.4553) | -6.16194 + j(10.4827) |
| SE | B | -12.1555 | 12.1876 | 6.11496 + j(-10.4836) | -6.14769 + j(10.4994) |
| NE | C | -12.1959 | -12.1929 | 6.02154 + j(10.5819) | 6.01714 + j(10.5806) |
| NW | C | 12.1427 | -12.1639 | -5.97349 + j(-10.5501) | 5.99785 + j(10.5595) |
| SW | C | 12.1508 | 12.1708 | -5.97334 + j(-10.5572) | -5.99816 + j(-10.5664) |
| SE | C | -12.1788 | 12.1816 | 6.01932 + j(10.5657) | -6.01746 + j(-10.5688) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
