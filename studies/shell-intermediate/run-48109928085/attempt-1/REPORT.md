# Intermediate floating bonding stations

100 m uniform IPB, 20 kA RMS, same verified cross-section as run 47163476667.
Eight independent direct FEMM cross-section solves. All station currents are computed by current continuity; KVL and power are checked using direct FEMM terminal voltages.
Resistances in microohms are synthetic. Each section is a 2D approximation away from connection locations.

| Case | Lengths m | Max B at 3 m, section 1 uT | Section 2 uT | Max intermediate link current kA | Intermediate loss kW | All link losses kW | Max field error / peak % |
|---|---|---:|---:|---:|---:|---:|---:|
| symmetric | [50, 50] | 30.4412 | 30.4412 | 0 | 0 | 24.0494 | 0.000252535 |
| ideal_middle | [50, 50] | 121.89 | 30.4412 | 8.79236 | 0 | 318.819 | 0.000252535 |
| finite_middle | [50, 50] | 92.4328 | 60.7611 | 4.53609 | 30.8642 | 339.268 | 0.000183748 |
| off_center | [20, 80] | 156.658 | 29.1053 | 2.89953 | 0.149989 | 95.2102 | 0.000259805 |

No intermediate station, reference b_start1000: Bmax 3 m = 76.8072 uT.
The ideal midpoint may redistribute the shielding effectiveness along the duct; it need not reduce the worst field.
No field value at a joint or thermal rating is inferred.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48109928085/attempts/1, commit 7961cb210d54db825b45f32cf605dc4429c12f59.
Source run created at: 2026-12-08T16:45:40Z.
