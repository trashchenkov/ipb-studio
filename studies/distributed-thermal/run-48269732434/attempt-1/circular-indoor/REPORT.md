# Verified user-defined distributed electrothermal result

Case: circular-indoor; run 48269732434; attempt 1; source commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:32Z.
Current 5000 A RMS, frequency 50 Hz, ambient 15 C.
Gap model: agrawal_circular; external convection 15 W/(m² K).
FEMM iterations: 5; temperature residual 0.023411948 K; regional loss change 0.00047257693.
Replayed final thermal field maximum absolute difference: 0 K.

| Phase | Region | Mean C | Max C | Span K | Loss W/m |
|---|---|---:|---:|---:|---:|
| A | main | 29.066425 | 29.098630 | 0.071511 | 75.575978 |
| A | shell | 17.985670 | 18.075296 | 0.288740 | 68.049807 |
| B | main | 29.136973 | 29.146974 | 0.027971 | 75.59812 |
| B | shell | 18.055464 | 18.231592 | 0.421793 | 71.395875 |
| C | main | 29.225065 | 29.246924 | 0.052230 | 75.622522 |
| C | shell | 18.143037 | 18.230868 | 0.135071 | 75.597122 |

Independent exterior convection and radiation; no external mutual radiation, solar, CFD, axial or support heat transfer.
Effective gap k excludes radiation and is not a measured coefficient. Agrawal correlation only for circular geometry.
Six metal area means update electrical conductivity; one thermal conductivity per metal type.

Raw FEMM/NPZ artifacts: https://github.com/trashchenkov/ipb-studio/actions/runs/48269732434/attempts/1
Numerical replay is not experimental or mesh-convergence validation.
