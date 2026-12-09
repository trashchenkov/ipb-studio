# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -0.92641 | 1.8168 | -0.882883 + j(3.0582) | 1.84525 + j(1.93066) |
| main | B | -0.662402 | -2.07288 | 2.87796 + j(0.832706) | -0.64626 + j(-2.7461) |
| main | C | 2.1425 | 0.271925 | -1.07145 + j(-1.8593) | -3.54452 + j(1.75848) |
| shell | A | -69.0808 | -41.3022 | -39.0696 + j(-27.6386) | -26.0504 + j(38.6003) |
| shell | B | 69.6934 | -38.6756 | -4.06517 + j(46.2854) | 47.7703 + j(3.60434) |
| shell | C | -1.15122 | 79.9772 | 42.4451 + j(-20.8161) | -19.2328 + j(-42.8967) |
| NE | A | -12.1276 | -11.1496 | -12.0541 + j(1.20229) | -11.0988 + j(1.17198) |
| NW | A | 12.0247 | -11.7706 | 12.0026 + j(0.654617) | -11.7469 + j(-0.360804) |
| SW | A | 12.1591 | 12.2056 | 12.125 + j(0.80331) | 12.1765 + j(0.752) |
| SE | A | -12.9826 | 12.5314 | -12.9564 + j(0.397985) | 12.5144 + j(0.367484) |
| NE | B | -12.251 | -12.4474 | 6.69198 + j(-10.2549) | 6.47237 + j(-10.6147) |
| NW | B | 12.3587 | -13.4242 | -5.18107 + j(11.1959) | 5.69626 + j(-12.1622) |
| SW | B | 11.3323 | 11.7519 | -5.33254 + j(9.9649) | -6.15001 + j(10.0046) |
| SE | B | -12.1024 | 12.0468 | 6.69958 + j(-10.0732) | -6.66487 + j(10.0262) |
| NE | C | -11.9549 | -12.066 | 5.36236 + j(10.6741) | 5.33951 + j(10.8152) |
| NW | C | 12.251 | -12.1763 | -5.5394 + j(-10.9185) | 5.37378 + j(10.9192) |
| SW | C | 13.1375 | 13.3602 | -6.95912 + j(-11.1333) | -7.66182 + j(-10.9644) |
| SE | C | -11.2912 | 11.1541 | 6.06472 + j(9.51842) | -6.59599 + j(-9.01165) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
