# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -29.2916 | -0.0275744 | -25.7025 + j(123.184) | -0.00914175 + j(-0.0356665) |
| main | B | -225.362 | 0.13604 | 113.163 + j(-195.685) | -0.0587581 + j(0.13935) |
| main | C | -19.3621 | 0.0253571 | -92.0758 + j(79.6522) | -0.100901 + j(0.0296527) |
| shell | A | -2894.06 | 0.157824 | -2778.37 + j(-1031.82) | 0.236018 + j(-0.00420357) |
| shell | B | 329.503 | 1.01214 | 4587.99 + j(3245.85) | -0.439739 + j(-0.655227) |
| shell | C | 2853.36 | 0.948441 | -1803.36 + j(-2220.9) | -0.531748 + j(-0.791526) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
