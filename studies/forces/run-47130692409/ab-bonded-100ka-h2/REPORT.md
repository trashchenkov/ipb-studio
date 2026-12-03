# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | 2.88996 | 0.0530813 | 2.90644 + j(-0.13964) | 0.0620895 + j(-0.0504915) |
| main | B | -1.57125 | 0.0686286 | -1.58614 + j(0.058023) | 0.0602038 + j(0.0239338) |
| main | C | 0.000343584 | 1.65743e-07 | 0.000344516 + j(5.30423e-06) | 1.61092e-07 + j(-1.00517e-08) |
| shell | A | -5.30044 | -0.020017 | -0.978843 + j(-0.0579125) | -0.0181465 + j(-0.0212348) |
| shell | B | 3.38898 | 0.0374965 | 0.137365 + j(0.0136514) | 0.0334103 + j(0.0336801) |
| shell | C | 0.495494 | 0.000137519 | -0.49645 + j(0.015311) | -0.000137756 + j(1.06218e-05) |
| NE | A | -303.491 | -304.349 | -302.954 + j(-2.19974) | -303.82 + j(-2.22288) |
| NW | A | 304.68 | -304.731 | 304.206 + j(2.04759) | -304.227 + j(-2.10891) |
| SW | A | 304.883 | 304.954 | 304.369 + j(2.1082) | 304.441 + j(2.17593) |
| SE | A | -303.181 | 304.179 | -302.715 + j(-2.09569) | 303.667 + j(2.10537) |
| NE | B | -304.393 | -304.556 | -303.878 + j(-2.13885) | -304.093 + j(-2.05177) |
| NW | B | 303.547 | -304.52 | 303.073 + j(2.0986) | -303.993 + j(-2.16058) |
| SW | B | 303.599 | 304.286 | 303.07 + j(2.18217) | 303.816 + j(2.05443) |
| SE | B | -304.325 | 304.859 | -303.851 + j(-2.0839) | 304.331 + j(2.18185) |
| NE | C | -9.0444e-05 | -7.48732e-05 | -9.03708e-05 + j(1.53832e-07) | -7.47379e-05 + j(-2.45253e-06) |
| NW | C | 0.000261956 | -8.92892e-06 | 0.000262359 + j(2.46349e-06) | -8.28623e-06 + j(-9.94301e-06) |
| SW | C | 0.000262392 | 9.13328e-06 | 0.000262791 + j(2.48367e-06) | 8.47465e-06 + j(9.97394e-06) |
| SE | C | -9.03205e-05 | 7.48346e-05 | -9.02635e-05 + j(2.03236e-07) | 7.47106e-05 + j(2.41155e-06) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
