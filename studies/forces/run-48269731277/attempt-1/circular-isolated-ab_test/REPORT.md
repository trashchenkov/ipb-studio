# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -3.97477 | -0.0278925 | -0.138051 + j(117.141) | -0.0114868 + j(-0.033216) |
| main | B | 3.93653 | 0.106161 | -0.00713462 + j(-112.954) | 0.117456 + j(-0.011357) |
| main | C | 0.0758737 | -9.11123e-07 | -0.0758413 + j(0.000516444) | 1.56665e-06 + j(-1.73166e-06) |
| shell | A | -2835.86 | 0.169052 | -2833.39 + j(-261.884) | 0.204995 + j(-0.0620313) |
| shell | B | 2797.33 | 0.171617 | 2795.12 + j(258.426) | 0.180669 + j(-0.0403553) |
| shell | C | 39.0459 | 0.00147106 | 39.2087 + j(-1.12401) | 0.00134553 + j(0.000843225) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
