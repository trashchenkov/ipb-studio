# Exterior field sensitivity
Follow-up to the [24-case geometry study](experiments/geometry-study-47112762777.md).
Four-angle conductor, both layouts and both shell modes. Six states per case:

| State | Metal, mm | Exterior air, mm | Boundary radius, m |
|---|---:|---:|---:|
| base | 2 | 250 | 12 |
| air125 | 2 | 125 | 12 |
| air62 | 2 | 62.5 | 12 |
| radius18 | 2 | 62.5 | 18 |
| radius24 | 2 | 62.5 | 24 |
| metal1 | 1 | 62.5 | 24 |

The 72 identical probe locations, current, material, geometry and thermal assumptions remain fixed. The generator adds optional `solver.external_air_mesh_mm` (default 250), preserving legacy jobs. Interior air mesh remains unchanged. Reports retain signed relative and absolute point differences, integrated losses, currents, area, forces and actual mesh counts. Passing one increment is not proof of convergence. No new physical design or material model is assumed.

[Workflow](../.github/workflows/external-field-study.yml). New cases are not automatically published to the existing interactive result index.

## Interactive study view
[External magnetic field](https://trashchenkov.github.io/ipb-studio/external-field.html) compares two actual study cases on the same angular and radial axes, showing direct probe values in microtesla. The data are distinct from the interpolated color map and the current design form. The complete report and source run metadata are published only after successful FEMM summary and actual-data Chromium verification. Numerical REVIEW states remain visible. The publication workflow can also backfill a successful run by ID.

## Recovery of incomplete run 47115651386
The row/isolated metal1 case reached the previous 600 s FEMM process timeout. The recovery workflow downloads each group's archived output, checks the exact job and raw CSVs, reuses only complete cases, and runs missing cases with an explicit 30-minute solver timeout. The final report preserves the previous run ID for every reused case and revalidates all 24. A manual dispatch with a blank resume ID starts a clean study.
