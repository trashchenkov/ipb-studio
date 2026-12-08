# Verified user-defined distributed electrothermal result

Case: circular-mixed; run 48095778289; source commit 9973d2f95a4eff60df8566cb2bcaf112e3dd0b25.
Current 5000 A RMS, frequency 50 Hz, ambient 15 C.
Gap model: agrawal_circular; external convection 15 W/(m² K).
FEMM iterations: 5; temperature residual 0.02280329 K; regional loss change 0.00046791224.
Replayed final thermal field maximum absolute difference: 4.8316906e-12 K.

| Phase | Region | Mean C | Max C | Span K | Loss W/m |
|---|---|---:|---:|---:|---:|
| A | main | 28.530538 | 28.543401 | 0.028942 | 75.417358 |
| A | shell | 17.454728 | 17.482644 | 0.081850 | 42.612326 |
| B | main | 28.560633 | 28.565283 | 0.013131 | 75.426577 |
| B | shell | 17.484543 | 17.549366 | 0.139270 | 44.040328 |
| C | main | 28.590982 | 28.598832 | 0.018997 | 75.43539 |
| C | shell | 17.514690 | 17.552057 | 0.058203 | 45.484736 |

Independent exterior convection and radiation; no external mutual radiation, solar, CFD, axial or support heat transfer.
Effective gap k excludes radiation and is not a measured coefficient. Agrawal correlation only for circular geometry.
Six metal area means update electrical conductivity; one thermal conductivity per metal type.

Raw FEMM/NPZ artifacts: https://github.com/trashchenkov/ipb-studio/actions/runs/48095778289
Numerical replay is not experimental or mesh-convergence validation.
