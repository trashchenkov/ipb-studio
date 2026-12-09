# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 3.42095 | -0.000381941 | 3.35217 + j(0.201563) | 0.0194585 + j(0.0315945) |
| main | B | -1.59919 | -0.191873 | -1.60228 + j(0.106133) | -0.178068 + j(-0.0503604) |
| main | C | 0.000342158 | -3.49337e-08 | 0.00034283 + j(9.17423e-06) | -4.06777e-08 + j(1.08422e-08) |
| shell | A | -5.18692 | -0.101618 | -0.975845 + j(-0.0557442) | -0.0953015 + j(-0.0515736) |
| shell | B | 3.28823 | 0.0821436 | 0.0864554 + j(0.0193979) | 0.0790901 + j(0.0365149) |
| shell | C | 0.494988 | 3.66956e-05 | -0.495853 + j(0.0117356) | -3.58571e-05 + j(-9.02347e-06) |
| NE | A | -302.852 | -304.087 | -302.308 + j(-2.41482) | -303.486 + j(-2.54819) |
| NW | A | 304.727 | -304.548 | 304.119 + j(2.59559) | -303.961 + j(-2.5339) |
| SW | A | 304.999 | 304.665 | 304.371 + j(2.68277) | 304.067 + j(2.607) |
| SE | A | -303.454 | 303.97 | -302.83 + j(-2.66198) | 303.399 + j(2.50668) |
| NE | B | -304.153 | -304.745 | -303.583 + j(-2.47303) | -304.123 + j(-2.64399) |
| NW | B | 303.624 | -304.251 | 303.008 + j(2.65954) | -303.667 + j(-2.54207) |
| SW | B | 303.36 | 304.292 | 302.781 + j(2.53226) | 303.685 + j(2.59434) |
| SE | B | -304.429 | 304.513 | -303.808 + j(-2.61263) | 303.927 + j(2.54135) |
| NE | C | -9.02261e-05 | -7.44957e-05 | -9.01124e-05 + j(-8.23421e-07) | -7.43167e-05 + j(-3.20197e-06) |
| NW | C | 0.000261186 | -8.55706e-06 | 0.000261411 + j(5.39856e-06) | -7.83392e-06 + j(-9.93646e-06) |
| SW | C | 0.000261302 | 8.51474e-06 | 0.00026153 + j(5.39792e-06) | 7.78528e-06 + j(9.95451e-06) |
| SE | C | -9.01032e-05 | 7.45031e-05 | -8.99985e-05 + j(-7.98827e-07) | 7.43247e-05 + j(3.19476e-06) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
