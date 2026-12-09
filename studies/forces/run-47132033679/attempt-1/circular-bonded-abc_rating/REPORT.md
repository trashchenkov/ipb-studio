# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 3.35193 | -0.0287645 | 3.39455 + j(2.15171) | -0.0123295 + j(-0.0222581) |
| main | B | 0.00873009 | 0.125579 | -3.74352 + j(-2.12952) | -0.0696645 + j(0.118346) |
| main | C | -3.18531 | 0.0325331 | 3.4853 + j(1.65364) | -0.0612663 + j(-0.000884315) |
| shell | A | -6.30503 | 0.00400258 | -1.98946 + j(0.186217) | 0.00934396 + j(0.00757969) |
| shell | B | -0.0364502 | -0.047377 | -0.309097 + j(-0.259655) | 0.000901041 + j(-0.0656947) |
| shell | C | 6.19584 | -0.012385 | -0.839465 + j(-1.64723) | 0.0169796 + j(0.00597158) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
