# Distributed forces in the AB harmonic section

This is a controlled six-case study, not a calculation of the short-circuit current of an actual installation. For each shell connection (bonded and isolated), a four-angle row geometry is solved with imposed RMS phasors (I, -I, 0):
- 20 kA at 2 mm metal mesh,
- 100 kA at 2 mm,
- 100 kA at 1 mm.

The two current levels are an explicit synthetic scaling test. A linear fixed-temperature harmonic model predicts a 25-fold change of the force coefficients for a 5-fold current increase. Independent FEMM block integrals and elemental integration are checked first; then phase, profile and angular-sector forces are compared with the expected scaling and finer mesh. Reports include signed coefficients, maximum mean force magnitude and sampled instantaneous peak of the resultant at 0.25 electrical degree increments. The sampled peak is not a transient fault maximum.

The 12 m domain and exterior air mesh are unchanged from the nominal pilot. The separate exterior-field study found residual sensitivity to domain radius and air mesh, so no general 1% physical accuracy is claimed. No aperiodic component, transient heating, mechanical stress, actual fault level or withstand is determined. Sharp-corner local maxima are not asserted to be converged.

[Workflow](../.github/workflows/ab-force-study.yml). Successful raw results, individual maps and summary are retained as artifacts; The six cases completed successfully in [run 47130692409](https://github.com/trashchenkov/ipb-studio/actions/runs/47130692409). The multi-series force archive includes these cases after real-data browser verification.

For engineering reference currents, see [Agrawal-based extension](agrawal-force-study.md): 122 kA short-time rating and a derived 113.46 kA two-conductor test setting. This original 20/100 kA study remains a separate scaling control.
