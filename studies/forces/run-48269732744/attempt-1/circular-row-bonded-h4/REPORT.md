# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 0.0871455 | -0.00207198 | 0.0882369 + j(0.059045) | -0.00162688 + j(-0.0113137) |
| main | B | -0.000117978 | -0.00283651 | -0.103805 + j(-0.058353) | 0.0109984 + j(0.0035759) |
| main | C | -0.0918124 | 0.0010487 | 0.0913821 + j(0.0524866) | -0.00532285 + j(0.00190971) |
| shell | A | -0.168268 | -8.19683e-05 | -0.0522902 + j(0.0051428) | 6.5169e-05 + j(0.000254893) |
| shell | B | -0.000790029 | 0.000482798 | -0.0083769 + j(-0.00680311) | -0.0010805 + j(-0.000378464) |
| shell | C | 0.16853 | -0.000525539 | -0.0233478 + j(-0.0461602) | 0.000555678 + j(0.000328083) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
