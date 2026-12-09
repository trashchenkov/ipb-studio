# Element-wise Lorentz forces

All six group integrals and the individual L-profile integrals (if present) agree with independent FEMM block integrals within the documented thresholds.
Values are forces per longitudinal metre, not stress or pressure.

| Region | Phase | Mean Fx N/m | Mean Fy N/m | 2f Fx (complex) N/m | 2f Fy (complex) N/m |
|---|---|---:|---:|---:|---:|
| main | A | -4.22584 | 0.0688643 | -1.01258 + j(118.746) | 0.0712097 + j(0.0101808) |
| main | B | 4.32004 | 0.0775216 | 1.13294 + j(-115.552) | 0.0547033 + j(0.10289) |
| main | C | 0.0676875 | -3.08961e-05 | -0.0677052 + j(0.000697953) | 3.24297e-05 + j(3.46624e-06) |
| shell | A | -2834.82 | -0.941382 | -2830.03 + j(-274.853) | -0.953347 + j(-0.0328062) |
| shell | B | 2796.18 | -0.894847 | 2791.38 + j(271.988) | -0.927977 + j(0.0467045) |
| shell | C | 38.9488 | -0.0026238 | 39.0408 + j(-0.299557) | -0.00274037 + j(1.08469e-05) |
| NE | A | -393.632 | -392.296 | -390.494 + j(33.4882) | -391.417 + j(-2.21164) |
| NW | A | 391.189 | -390.934 | 389.733 + j(25.8025) | -389.534 + j(-23.4071) |
| SW | A | 391.45 | 391.222 | 389.937 + j(25.8778) | 389.81 + j(23.4885) |
| SE | A | -393.233 | 392.076 | -390.189 + j(33.5771) | 391.213 + j(2.14034) |
| NE | B | -391.27 | -390.746 | -389.758 + j(-24.5471) | -389.286 + j(-24.6062) |
| NW | B | 393.356 | -392.255 | 390.31 + j(-33.3541) | -391.367 + j(-2.95202) |
| SW | B | 393.416 | 391.946 | 390.304 + j(-33.1721) | 391.127 + j(2.89294) |
| SE | B | -391.182 | 391.133 | -389.723 + j(-24.4788) | 389.58 + j(24.7681) |
| NE | C | -0.0145087 | -0.0130433 | 0.0144723 + j(-0.000801963) | 0.0130262 + j(-0.000312221) |
| NW | C | 0.0482969 | -0.000180419 | -0.04827 + j(0.00115384) | 0.000149758 + j(0.00161172) |
| SW | C | 0.0483657 | 0.000204205 | -0.0483395 + j(0.0011528) | -0.00017102 + j(-0.00161426) |
| SE | C | -0.0144663 | 0.0129886 | 0.0144319 + j(-0.00080673) | -0.0129726 + j(0.000318229) |

![Mean force density](mean.png)

![Instantaneous y force density](instant_y.png)

72 angular sectors per region, DC and complex 2f, radial/tangential force contributions in force-study.json.
Threshold = max(0.005 N/m, 0.1% of sum of absolute elemental contributions), separately for each component. Near-cancelling resultant forces require care. Passing this check establishes the integration contract, not mesh convergence.
