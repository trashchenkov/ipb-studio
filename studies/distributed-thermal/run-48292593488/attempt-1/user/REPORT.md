# Verified user-defined distributed electrothermal result

Case: user; run 48292593488; attempt 1; source commit a0d154557bb481fa8faaa6f0466759e4724e265d.
Source run created at: 2026-12-09T11:33:32Z.
Current 6500 A RMS, frequency 50 Hz, ambient 26 C.
Gap model: effective_k; external convection 14 W/(m² K).
FEMM iterations: 5; temperature residual 0.009815727 K; regional loss change 0.00017450694.
Replayed final thermal field maximum absolute difference: 1.7799096e-12 K.

| Phase | Region | Mean C | Max C | Span K | Loss W/m |
|---|---|---:|---:|---:|---:|
| A | main | 31.467330 | 31.718475 | 0.461667 | 64.58225 |
| A | shell | 27.667034 | 28.612288 | 1.436249 | 58.202554 |
| B | main | 31.490034 | 31.925617 | 0.660642 | 64.935898 |
| B | shell | 27.669417 | 28.545361 | 1.363109 | 58.024277 |
| C | main | 31.445357 | 31.876314 | 0.650316 | 64.818346 |
| C | shell | 27.619778 | 28.439954 | 1.240356 | 54.47775 |

Independent exterior convection and radiation; no external mutual radiation, solar, CFD, axial or support heat transfer.
Effective gap k excludes radiation and is not a measured coefficient. Agrawal correlation only for circular geometry.
Six metal area means update electrical conductivity; one thermal conductivity per metal type.

Raw FEMM/NPZ artifacts: https://github.com/trashchenkov/ipb-studio/actions/runs/48292593488/attempts/1
Numerical replay is not experimental or mesh-convergence validation.
