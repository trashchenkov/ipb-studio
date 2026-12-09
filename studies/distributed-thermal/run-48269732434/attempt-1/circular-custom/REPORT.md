# Verified user-defined distributed electrothermal result

Case: circular-custom; run 48269732434; attempt 1; source commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:32Z.
Current 8000 A RMS, frequency 60 Hz, ambient 35 C.
Gap model: effective_k; external convection 8 W/(m² K).
FEMM iterations: 5; temperature residual 0.011750634 K; regional loss change 0.00017380209.
Replayed final thermal field maximum absolute difference: 3.7516656e-12 K.

| Phase | Region | Mean C | Max C | Span K | Loss W/m |
|---|---|---:|---:|---:|---:|
| A | main | 51.698220 | 51.786368 | 0.160895 | 115.11757 |
| A | shell | 37.876379 | 38.075696 | 0.286901 | 10.53236 |
| B | main | 52.134407 | 52.364273 | 0.432194 | 115.26838 |
| B | shell | 38.318678 | 38.687260 | 0.690446 | 29.816766 |
| C | main | 51.740301 | 51.792535 | 0.109178 | 115.13879 |
| C | shell | 37.918198 | 38.162330 | 0.352156 | 12.347469 |

Independent exterior convection and radiation; no external mutual radiation, solar, CFD, axial or support heat transfer.
Effective gap k excludes radiation and is not a measured coefficient. Agrawal correlation only for circular geometry.
Six metal area means update electrical conductivity; one thermal conductivity per metal type.

Raw FEMM/NPZ artifacts: https://github.com/trashchenkov/ipb-studio/actions/runs/48269732434/attempts/1
Numerical replay is not experimental or mesh-convergence validation.
