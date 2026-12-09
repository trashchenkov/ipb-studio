# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -30.4788 | 0.0605706 | -27.4577 + j(124.252) | 0.0661991 + j(-0.00253729) |
| main | B | -230.737 | 0.241025 | 117.293 + j(-199.456) | -0.169871 + j(0.149314) |
| main | C | -20.1303 | -0.177245 | -93.5204 + j(80.747) | -0.078398 + j(0.211303) |
| shell | A | -2888.96 | -1.02978 | -2769.33 + j(-1039.8) | -1.03942 + j(-0.142468) |
| shell | B | 325.762 | -0.289358 | 4569.18 + j(3266.16) | -1.45461 + j(-0.875892) |
| shell | C | 2858.24 | 0.625945 | -1795.81 + j(-2231.72) | -0.487251 + j(-0.434265) |
| NE | A | -463.008 | -453.767 | -459.9 + j(34.9506) | -452.775 + j(-2.76971) |
| NW | A | 447.385 | -447.401 | 445.874 + j(27.08) | -445.94 + j(-24.3981) |
| SW | A | 447.679 | 447.727 | 446.106 + j(27.1626) | 446.252 + j(24.4856) |
| SE | A | -462.535 | 453.501 | -459.537 + j(35.0586) | 452.529 + j(2.67969) |
| NE | B | -512.657 | -474.462 | 251.981 + j(-445.134) | 251.942 + j(-401.001) |
| NW | B | 397.178 | -431.135 | -193.197 + j(345.438) | 227.424 + j(-365.19) |
| SW | B | 397.303 | 430.838 | -193.367 + j(345.393) | -227.242 + j(365.044) |
| SE | B | -512.561 | 474.999 | 251.876 + j(-445.153) | -252.293 + j(401.296) |
| NE | C | -457.478 | -456.76 | 204.259 + j(408.468) | 206.185 + j(406.623) |
| NW | C | 446.94 | -452.883 | -250.96 + j(-367.676) | 223.808 + j(392.607) |
| SW | C | 447.24 | 453.132 | -251.015 + j(-367.909) | -223.888 + j(-392.824) |
| SE | C | -456.832 | 456.333 | 204.195 + j(407.864) | -206.183 + j(-406.195) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
