# KG pressure-matched stationary time-step sensitivity

Source run 48114650856, commit 25dd17253e3aee613c705402a2ed62ea91567788; unchanged 6912-cell grid, gas mass and wall temperatures.
Both branches start from the identical stationary state at t*=480. This is not transient-trajectory validation.

| Branch | Final t* | Actual median dt* | keq/k | Error % | Mean p Pa | Mass error | Stationary |
|---|---:|---:|---:|---:|---:|---:|---|
| source | 480 | 0.00740740741 | 3.443577976 | 4.873537 | 100377.8431 | 1.41e-14 | True |
| normal | 540 | 0.00740740741 | 3.443577977 | 4.873537 | 100377.8431 | 7.1054e-15 | True |
| refined | 540 | 0.00370507595 | 3.443675325 | 4.870847 | 100377.7207 | 6.6613e-14 | True |

Actual median step ratio: 0.500185254; required <= 0.8.
Normal/source maximum wall or mean change: 5.045706e-08% (limit 0.05%); source reproduced: True.
Normal/source stationary fields: relative velocity L2 8.316112e-08, temperature RMS / deltaT 2.938039e-09, relative pressure L2 9.107352e-13; pass: True.
Refined/normal maximum wall or mean change: 0.002947041% (limit 1.0%); temporal screen: True.
Original experimental tolerance remains 5.0%; all comparisons pass: True.
Source distance to that threshold: 0.00457797628 in keq/k (0.1329424% of the source result).
Maximum mean shift: 9.73486174e-05; within-window excursion: 2.52579887e-07; observed threshold guard: True.
Stationary time-step check: True.

Observed shifts are not uncertainty bounds. The dimensional model still requires its own spatial refinement.
Diagnostic mass/pressure matching does not establish the experimental pressure. No IPB operating-Ra or coupled heat-transfer validation is implied.
