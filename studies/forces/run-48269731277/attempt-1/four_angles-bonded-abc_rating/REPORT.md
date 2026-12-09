# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 3.0537 | 0.078023 | 3.0731 + j(2.01404) | 0.0912151 + j(-0.0737153) |
| main | B | 0.268534 | 0.100512 | -3.98845 + j(-2.03618) | -0.0725672 + j(0.0604366) |
| main | C | -3.02115 | -0.163405 | 3.4992 + j(1.49868) | -0.0229285 + j(0.183632) |
| shell | A | -5.78057 | -0.0281989 | -2.04263 + j(-0.226147) | -0.0269213 + j(-0.0323601) |
| shell | B | -0.0483521 | 0.0582063 | 0.231256 + j(0.278607) | -0.0681357 + j(0.0179719) |
| shell | C | 5.78099 | 0.00175217 | -1.24418 + j(-1.79819) | -0.0103967 + j(0.00439489) |
| NE | A | -452.096 | -453.05 | -451.297 + j(-2.58925) | -452.258 + j(-3.25133) |
| NW | A | 453.241 | -453.335 | 452.534 + j(3.47423) | -452.58 + j(-3.52102) |
| SW | A | 453.543 | 453.666 | 452.776 + j(3.56449) | 452.899 + j(3.62091) |
| SE | A | -451.634 | 452.796 | -450.94 + j(-2.43543) | 452.03 + j(3.07773) |
| NE | B | -452.407 | -453.053 | 227.629 + j(-390.091) | 228.413 + j(-390.472) |
| NW | B | 452.452 | -453.497 | -229.525 + j(389.109) | 229.556 + j(-390.211) |
| SW | B | 452.529 | 453.148 | -229.63 + j(389.043) | -229.286 + j(390.062) |
| SE | B | -452.306 | 453.502 | 227.538 + j(-390.096) | -228.755 + j(390.682) |
| NE | C | -453.81 | -453.697 | 224.062 + j(393.751) | 223.898 + j(393.704) |
| NW | C | 451.83 | -452.619 | -222.274 + j(-392.569) | 223.18 + j(392.92) |
| SW | C | 452.131 | 452.874 | -222.268 + j(-392.833) | -223.191 + j(-393.175) |
| SE | C | -453.172 | 453.279 | 223.979 + j(393.15) | -223.91 + j(-393.266) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
