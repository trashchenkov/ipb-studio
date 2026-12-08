# Verified user-defined distributed electrothermal result

Case: four-angles-triangle; run 48095778289; source commit 9973d2f95a4eff60df8566cb2bcaf112e3dd0b25.
Current 9000 A RMS, frequency 50 Hz, ambient 30 C.
Gap model: effective_k; external convection 12 W/(m² K).
FEMM iterations: 5; temperature residual 0.018633588 K; regional loss change 0.00029639421.
Replayed final thermal field maximum absolute difference: 6.3238303e-12 K.

| Phase | Region | Mean C | Max C | Span K | Loss W/m |
|---|---|---:|---:|---:|---:|
| A | main | 41.014144 | 41.510841 | 0.924160 | 127.87952 |
| A | shell | 33.734853 | 35.763816 | 3.085823 | 114.01389 |
| B | main | 41.059240 | 41.942301 | 1.341232 | 128.59969 |
| B | shell | 33.740388 | 35.619138 | 2.925938 | 113.65157 |
| C | main | 40.959696 | 41.822990 | 1.305678 | 128.34594 |
| C | shell | 33.629469 | 35.390014 | 2.669572 | 106.68486 |

Independent exterior convection and radiation; no external mutual radiation, solar, CFD, axial or support heat transfer.
Effective gap k excludes radiation and is not a measured coefficient. Agrawal correlation only for circular geometry.
Six metal area means update electrical conductivity; one thermal conductivity per metal type.

Raw FEMM/NPZ artifacts: https://github.com/trashchenkov/ipb-studio/actions/runs/48095778289
Numerical replay is not experimental or mesh-convergence validation.
