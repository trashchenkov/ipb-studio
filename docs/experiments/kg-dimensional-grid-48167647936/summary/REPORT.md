# Dimensional KG spatial refinement

Fixed 144-chord polygon, graded nested meshes, identical cold pressure, temperature and gas mass.
Medium normal branch: run 48159205174, commit a8c8a79fb90afaeca6e75c5ae279d48e0b79a57f.

| Grid | Cells | t* | keq/k | Reference error % | Mean p Pa | Ra | Mass error | Confirmed |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| coarse | 1728 | 180 | 3.458521221 | 4.46074 | 100465.6984 | 95710.959 | 1.037e-13 | True |
| medium | 6912 | 540 | 3.443577977 | 4.873537 | 100377.8431 | 95543.637 | 7.105e-15 | True |
| fine | 27648 | 180 | 3.446783902 | 4.784975 | 100380.1045 | 95547.942 | 1.179e-13 | True |

Spatial diagnostic complete; fine-grid actual-step refinement remains untested

All grids confirmed: True; spatial screen: False; fine/extrapolated reference screen: False.

| Quantity | Medium/fine change % | Order | Fine GCI % | Credible | Reason |
|---|---:|---:|---:|---|---|
| keq_hot | 0.09273604 | — | — | False | nonmonotonic sequence |
| keq_cold | 0.0932881 | — | — | False | nonmonotonic sequence |
| keq_mean | 0.09301207 | — | — | False | nonmonotonic sequence |

Fine distance to the original 5% threshold: 0.00778390226 keq/k.
Observed spatial mean shift: 0.00320592518; medium temporal shift: 9.73478203e-05; fine stationary excursion: 0.000114875223.
Conditional threshold guard: False; cross-grid final mass spread: 1.23586404e-13.

Experimental tolerance remains 5%; spatial change/GCI screens remain 3%. Coarse experimental agreement is not required for a spatial convergence estimate.
The medium temporal shift and conditional GCI are diagnostics, not statistical bounds or a fine-grid temporal test.
Fine-grid actual-step refinement, experimental pressure certainty, IPB operating-Ra and FEMM coupling are outside this evidence.
Full spatial/temporal validation: False.
