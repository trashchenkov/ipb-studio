# Nominal geometry comparison
Controlled 24-case study: equal-area circular tube and four-angle conductor,
row and centroid-centered equilateral triangle, bonded and isolated shells,
metal mesh prescriptions 4/2/1 mm. The shell mesh is capped at 2 mm. Fixed
20 kA RMS balanced, 50 Hz, conductor 105 °C and shell 95 °C, 12 m outer radius.
The four-angle geometry is synthetic, not a manufacturer's drawing.

At each case FEMM directly samples B at 24 angles on three rings (3,4,5 m
from the centroid of the three-phase system). Reported B is RMS vector
magnitude, not peak-in-time or continuous maximum along a ring.
These points are outside all enclosures. Air mesh remains unchanged.
The study logs actual element and node counts. Results are checked against
raw CSVs, phase current balance, metal areas and an ohmic lower bound.
The report compares losses, field and both Lorentz/WST force components
between meshes, plus one-factor-at-a-time differences at 1 mm.
The 1% screen is only a diagnostic for losses and external fields;
no guarantee of convergence of local force density at sharp corners.
No thermal field, longitudinal connections, boundary convergence or
experimental validation is claimed.

Workflow: .github/workflows/geometry-study.yml. Full reports and raw
results are retained as GitHub Actions artifacts. The result archive
is not populated automatically with every refinement case.

## Completed series (2026-12-03)
[Actual 24-case report](experiments/geometry-study-47112762777.md) from [run 47112762777](https://github.com/trashchenkov/ipb-studio/actions/runs/47112762777). All solves and raw checks passed; all eight 2-to-1 mm comparisons failed the 1% external field screen (1.62–3.53%), despite integrated region loss changes below 0.081%. The next study therefore isolates external air and finite-boundary effects.
