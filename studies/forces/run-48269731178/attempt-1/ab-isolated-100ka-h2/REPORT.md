# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -3.28267 | 0.0534944 | -0.78658 + j(92.2426) | 0.0553163 + j(0.00790855) |
| main | B | 3.35584 | 0.0602195 | 0.880075 + j(-89.762) | 0.042494 + j(0.0799263) |
| main | C | 0.0525803 | -2.40004e-05 | -0.0525941 + j(0.000542176) | 2.51917e-05 + j(2.69261e-06) |
| shell | A | -2202.12 | -0.731274 | -2198.4 + j(-213.508) | -0.740569 + j(-0.0254842) |
| shell | B | 2172.1 | -0.695126 | 2168.37 + j(211.283) | -0.720861 + j(0.0362805) |
| shell | C | 30.2558 | -0.00203819 | 30.3273 + j(-0.232698) | -0.00212875 + j(8.42596e-06) |
| NE | A | -305.777 | -304.739 | -303.339 + j(26.014) | -304.057 + j(-1.71802) |
| NW | A | 303.879 | -303.681 | 302.748 + j(20.0436) | -302.594 + j(-18.1828) |
| SW | A | 304.082 | 303.905 | 302.907 + j(20.1021) | 302.808 + j(18.2461) |
| SE | A | -305.467 | 304.568 | -303.103 + j(26.083) | 303.898 + j(1.66264) |
| NE | B | -303.942 | -303.535 | -302.768 + j(-19.0685) | -302.401 + j(-19.1143) |
| NW | B | 305.563 | -304.708 | 303.197 + j(-25.9098) | -304.018 + j(-2.29316) |
| SW | B | 305.609 | 304.467 | 303.192 + j(-25.7684) | 303.831 + j(2.24727) |
| SE | B | -303.874 | 303.836 | -302.741 + j(-19.0153) | 302.63 + j(19.2401) |
| NE | C | -0.0112705 | -0.0101322 | 0.0112423 + j(-0.000622972) | 0.0101189 + j(-0.000242536) |
| NW | C | 0.0375175 | -0.000140151 | -0.0374966 + j(0.000896317) | 0.000116334 + j(0.001252) |
| SW | C | 0.0375709 | 0.000158629 | -0.0375506 + j(0.000895508) | -0.00013285 + j(-0.00125397) |
| SE | C | -0.0112375 | 0.0100897 | 0.0112109 + j(-0.000626676) | -0.0100772 + j(0.000247203) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
