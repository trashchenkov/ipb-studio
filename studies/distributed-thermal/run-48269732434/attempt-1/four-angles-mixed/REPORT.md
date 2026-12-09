# Verified user-defined distributed electrothermal result

Case: four-angles-mixed; run 48269732434; attempt 1; source commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:32Z.
Current 9000 A RMS, frequency 50 Hz, ambient 30 C.
Gap model: effective_k; external convection 12 W/(m² K).
FEMM iterations: 5; temperature residual 0.01740469 K; regional loss change 0.00027068998.
Replayed final thermal field maximum absolute difference: 8.1783469e-12 K.

| Phase | Region | Mean C | Max C | Span K | Loss W/m |
|---|---|---:|---:|---:|---:|
| A | main | 37.754208 | 38.112512 | 0.639084 | 82.206525 |
| A | shell | 33.031317 | 35.076994 | 3.078438 | 113.96209 |
| B | main | 37.787827 | 38.394242 | 0.929716 | 82.704886 |
| B | shell | 33.036870 | 34.952970 | 2.930037 | 113.82252 |
| C | main | 37.690417 | 38.229837 | 0.849042 | 82.52809 |
| C | shell | 32.924557 | 34.672662 | 2.627498 | 106.70028 |

Independent exterior convection and radiation; no external mutual radiation, solar, CFD, axial or support heat transfer.
Effective gap k excludes radiation and is not a measured coefficient. Agrawal correlation only for circular geometry.
Six metal area means update electrical conductivity; one thermal conductivity per metal type.

Raw FEMM/NPZ artifacts: https://github.com/trashchenkov/ipb-studio/actions/runs/48269732434/attempts/1
Numerical replay is not experimental or mesh-convergence validation.
