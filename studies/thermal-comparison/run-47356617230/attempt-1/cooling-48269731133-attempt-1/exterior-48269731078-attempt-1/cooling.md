# One-at-a-time cooling sensitivity

Source: converged FEMM surface cases. Same electrical losses for all variations of each source. The changed cooling is not fed back to FEMM.

| Parameter variation | Circular bonded, delta max conductor K | Four angles bonded | Four angles isolated |
|---|---:|---:|---:|
| reference | +0.00000 | +0.00000 | +0.00000 |
| outside_h5 | +5.98062 | +6.57947 | +9.60998 |
| outside_h20 | -4.70708 | -5.21698 | -7.86857 |
| outer_eps03 | +2.12193 | +2.36574 | +3.74925 |
| outer_eps09 | -1.13775 | -1.26573 | -1.97271 |
| conductor_eps01 | +5.74423 | +5.05244 | +5.72181 |
| inner_shell_eps01 | +4.48122 | +6.07281 | +6.28467 |
| gap_half | +11.91869 | +10.54472 | +10.46235 |
| gap_double | -10.23284 | -9.54620 | -9.65592 |
| ambient40 | +13.35816 | +13.20877 | +12.84803 |

These are hypothetical sensitivity perturbations, not measured bounds. Recompute electrical losses for selected cooling conditions before design conclusions.

Source: https://github.com/trashchenkov/ipb-studio/actions/runs/48269731133/attempts/1, commit c6690c30b9eb160f5f6a18776688dd93009425ba.
Source run created at: 2026-12-09T09:20:31Z.
