# Coupled distributed temperature field

Six area-mean electrical temperatures; distributed Joule sources and nonlinear thermal FEM. Surface model adds group radiosity and temperature-dependent effective gap convection; outside h stays fixed.

| Case | Iterations | Initial P W/m | Final P W/m | Max conductor C | Max shell C | Max shell span K | Final residual K |
|---|---:|---:|---:|---:|---:|---:|---:|
| circular-bonded-fixed | 6 | 2847.69 | 2402.36 | 56.05808 | 37.31767 | 0.55768 | 0.0305772 |
| circular-bonded-surface | 6 | 2847.69 | 2449.64 | 67.41710 | 37.56875 | 0.60318 | 0.0238208 |
| four_angles-bonded-fixed | 6 | 3160.71 | 2699.38 | 58.97929 | 40.08370 | 2.97478 | 0.03023 |
| four_angles-bonded-surface | 6 | 3160.71 | 2743.75 | 68.77161 | 40.19434 | 2.79845 | 0.0234353 |
| four_angles-isolated-fixed | 6 | 3606.61 | 3116.04 | 67.91539 | 58.90853 | 20.94004 | 0.0344588 |
| four_angles-isolated-surface | 6 | 3606.61 | 3160.28 | 77.10520 | 60.39454 | 22.87844 | 0.0280451 |

Fixed and surface models differ in both internal radiation and convection. Differences are model sensitivity, not measured temperature error.
No CFD, local radiative view factors per FE node, interphase thermal coupling or spatial conductivity within one metal region.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48269732291/attempts/1, commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:32Z.
