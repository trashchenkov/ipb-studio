# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 3.7203 | 0.0683324 | 3.74151 + j(-0.179762) | 0.0799289 + j(-0.0649986) |
| main | B | -2.02269 | 0.0883468 | -2.04187 + j(0.0746941) | 0.0775014 + j(0.0308104) |
| main | C | 0.000442302 | 2.13364e-07 | 0.000443501 + j(6.82822e-06) | 2.07377e-07 + j(-1.29397e-08) |
| shell | A | -6.82335 | -0.0257683 | -1.26008 + j(-0.0745517) | -0.0233602 + j(-0.0273359) |
| shell | B | 4.3627 | 0.0482699 | 0.176832 + j(0.0175736) | 0.0430097 + j(0.043357) |
| shell | C | 0.637858 | 0.000177031 | -0.639089 + j(0.0197101) | -0.000177336 + j(1.36737e-05) |
| NE | A | -390.69 | -391.794 | -389.999 + j(-2.83176) | -391.112 + j(-2.86155) |
| NW | A | 392.219 | -392.286 | 391.61 + j(2.6359) | -391.637 + j(-2.71483) |
| SW | A | 392.481 | 392.573 | 391.82 + j(2.71392) | 391.913 + j(2.80111) |
| SE | A | -390.29 | 391.575 | -389.69 + j(-2.69782) | 390.916 + j(2.71027) |
| NE | B | -391.85 | -392.06 | -391.188 + j(-2.75338) | -391.464 + j(-2.64128) |
| NW | B | 390.761 | -392.014 | 390.151 + j(2.70156) | -391.336 + j(-2.78136) |
| SW | B | 390.829 | 391.713 | 390.148 + j(2.80915) | 391.107 + j(2.6447) |
| SE | B | -391.763 | 392.45 | -391.152 + j(-2.68263) | 391.77 + j(2.80874) |
| NE | C | -0.00011643 | -9.63855e-05 | -0.000116336 + j(1.9803e-07) | -9.62114e-05 + j(-3.15718e-06) |
| NW | C | 0.000337221 | -1.14944e-05 | 0.000337739 + j(3.17129e-06) | -1.0667e-05 + j(-1.27998e-05) |
| SW | C | 0.000337782 | 1.17574e-05 | 0.000338295 + j(3.19727e-06) | 1.09096e-05 + j(1.28396e-05) |
| SE | C | -0.000116271 | 9.63358e-05 | -0.000116198 + j(2.6163e-07) | 9.61762e-05 + j(3.10443e-06) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
