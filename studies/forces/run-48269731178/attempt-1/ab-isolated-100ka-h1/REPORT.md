# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -2.97837 | -0.00107245 | -0.737922 + j(92.5301) | 0.00688906 + j(0.0712926) |
| main | B | 3.53704 | -0.189657 | 1.22741 + j(-89.6291) | -0.159894 + j(-0.0852105) |
| main | C | 0.0524518 | 4.2729e-05 | -0.0524389 + j(0.000177094) | -4.09808e-05 + j(-1.08084e-05) |
| shell | A | -2202.47 | -0.991564 | -2197.3 + j(-218.709) | -0.970263 + j(-0.168553) |
| shell | B | 2172.43 | -0.617727 | 2167.31 + j(216.25) | -0.616393 + j(-0.0793111) |
| shell | C | 30.2732 | 0.0159335 | 30.3317 + j(-0.159453) | 0.0160005 + j(0.00145362) |
| NE | A | -305.213 | -304.476 | -302.816 + j(25.7911) | -303.716 + j(-2.06253) |
| NW | A | 303.884 | -303.461 | 302.585 + j(20.5831) | -302.272 + j(-18.5735) |
| SW | A | 304.156 | 303.577 | 302.832 + j(20.673) | 302.373 + j(18.6443) |
| SE | A | -305.806 | 304.359 | -303.339 + j(25.483) | 303.623 + j(2.06298) |
| NE | B | -303.663 | -303.684 | -302.416 + j(-19.374) | -302.359 + j(-19.6888) |
| NW | B | 305.705 | -304.433 | 303.251 + j(-25.3234) | -303.676 + j(-2.71574) |
| SW | B | 305.432 | 304.475 | 303.024 + j(-25.4101) | 303.707 + j(2.73806) |
| SE | B | -303.938 | 303.452 | -302.632 + j(-19.5216) | 302.169 + j(19.5812) |
| NE | C | -0.0112383 | -0.0100622 | 0.0112093 + j(-0.000553153) | 0.0100482 + j(-0.000188288) |
| NW | C | 0.037445 | -9.73356e-05 | -0.03741 + j(0.000644797) | 6.78906e-05 + j(0.00124701) |
| SW | C | 0.0374688 | 0.000103757 | -0.0374332 + j(0.000638619) | -7.28425e-05 + j(-0.00125349) |
| SE | C | -0.0112236 | 0.0100985 | 0.0111951 + j(-0.000553169) | -0.0100843 + j(0.00018396) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
