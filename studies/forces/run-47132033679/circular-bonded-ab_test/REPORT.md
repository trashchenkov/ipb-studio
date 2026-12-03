# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 3.98028 | -0.0249547 | 4.01074 + j(-0.0661623) | -0.0107787 + j(-0.0189583) |
| main | B | -2.23258 | 0.108802 | -2.23033 + j(-0.0463759) | 0.118974 + j(0.00120291) |
| main | C | 0.000619883 | 7.30134e-08 | 0.000617296 + j(4.65316e-05) | 6.85059e-08 + j(-4.23503e-09) |
| shell | A | -7.40323 | 0.0040216 | -0.821095 + j(0.0457244) | 0.00812353 + j(0.00615373) |
| shell | B | 4.73285 | -0.0412663 | -0.198921 + j(-0.0666627) | -0.049625 + j(0.028452) |
| shell | C | 0.769989 | 0.000172258 | -0.770853 + j(-0.0109302) | -0.000172682 + j(1.6149e-05) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
