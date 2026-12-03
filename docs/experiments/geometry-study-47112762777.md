# IPB: controlled geometry and mesh comparison

24 actual nominal harmonic FEMM solves, 20 kA RMS, 50 Hz, 105/95 °C.
Equal metal area, circular enclosures, 12 m boundary. B values are RMS vector magnitude.
Rings at 3/4/5 m use 24 direct FEMM samples each; maxima are sampled, not continuous.
The 4 mm case uses a 2 mm shell mesh cap; air mesh and boundary were not refined.

| Shape | Layout | Shells | h mm | Elements | Main W/m | Shell W/m | Total W/m | Bmax 3m mT | Bmax 4m mT | Bmax 5m mT |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| circular | row | bonded | 4 | 213363 | 1461.121 | 1386.759 | 2847.880 | 0.024324 | 0.011806 | 0.007277 |
| circular | row | bonded | 2 | 287285 | 1460.936 | 1386.759 | 2847.695 | 0.024323 | 0.011806 | 0.007277 |
| circular | row | bonded | 1 | 769152 | 1460.935 | 1386.542 | 2847.478 | 0.024340 | 0.011801 | 0.007317 |
| circular | row | isolated | 4 | 213363 | 1463.626 | 1754.459 | 3218.085 | 1.165881 | 0.579263 | 0.362599 |
| circular | row | isolated | 2 | 287285 | 1463.436 | 1754.440 | 3217.876 | 1.165880 | 0.579263 | 0.362599 |
| circular | row | isolated | 1 | 769152 | 1463.433 | 1753.758 | 3217.192 | 1.166964 | 0.579306 | 0.364703 |
| circular | triangle | bonded | 4 | 213650 | 1461.167 | 1387.176 | 2848.343 | 0.016614 | 0.009080 | 0.005776 |
| circular | triangle | bonded | 2 | 287332 | 1460.936 | 1387.176 | 2848.113 | 0.016614 | 0.009080 | 0.005776 |
| circular | triangle | bonded | 1 | 766201 | 1460.936 | 1386.924 | 2847.860 | 0.016807 | 0.008996 | 0.005792 |
| circular | triangle | isolated | 4 | 213650 | 1463.144 | 1426.805 | 2889.949 | 0.437781 | 0.239251 | 0.152174 |
| circular | triangle | isolated | 2 | 287332 | 1462.910 | 1426.814 | 2889.724 | 0.437781 | 0.239251 | 0.152174 |
| circular | triangle | isolated | 1 | 766201 | 1462.909 | 1427.062 | 2889.971 | 0.443038 | 0.237141 | 0.152690 |
| four_angles | row | bonded | 4 | 224015 | 1717.183 | 1443.842 | 3161.026 | 0.025839 | 0.011446 | 0.007209 |
| four_angles | row | bonded | 2 | 297883 | 1716.981 | 1443.730 | 3160.711 | 0.026511 | 0.011449 | 0.007222 |
| four_angles | row | bonded | 1 | 782212 | 1715.981 | 1443.476 | 3159.457 | 0.026613 | 0.011421 | 0.007288 |
| four_angles | row | isolated | 4 | 224015 | 1719.332 | 1886.905 | 3606.237 | 1.169020 | 0.577309 | 0.361174 |
| four_angles | row | isolated | 2 | 297883 | 1719.134 | 1887.480 | 3606.614 | 1.165660 | 0.578779 | 0.362408 |
| four_angles | row | isolated | 1 | 782212 | 1718.109 | 1887.006 | 3605.115 | 1.171802 | 0.578377 | 0.365201 |
| four_angles | triangle | bonded | 4 | 222510 | 1717.018 | 1444.005 | 3161.023 | 0.016924 | 0.009098 | 0.005798 |
| four_angles | triangle | bonded | 2 | 295221 | 1716.879 | 1443.955 | 3160.834 | 0.017242 | 0.009066 | 0.005819 |
| four_angles | triangle | bonded | 1 | 783389 | 1715.819 | 1443.613 | 3159.432 | 0.016861 | 0.009151 | 0.005797 |
| four_angles | triangle | isolated | 4 | 222510 | 1720.110 | 1481.948 | 3202.057 | 0.438221 | 0.238544 | 0.152549 |
| four_angles | triangle | isolated | 2 | 295221 | 1719.978 | 1481.514 | 3201.492 | 0.438306 | 0.238737 | 0.153032 |
| four_angles | triangle | isolated | 1 | 783389 | 1718.889 | 1481.233 | 3200.122 | 0.434311 | 0.239963 | 0.152902 |

## Mesh refinement (2 mm vs 1 mm)

Screen: max integrated region loss change and maximum external-field point change normalized by the reference peak <= 1%. Not a certification or a force convergence criterion.

| Case | Total loss delta % | Worst region loss % | Field delta / peak % | Lorentz DC delta N/m | Lorentz 2f delta N/m | Screen |
|---|---:|---:|---:|---:|---:|---|
| circular-row-bonded-h2 | 0.007619 | 0.023035 | 2.2595 | 0.0052272 | 0.0060363 | REVIEW |
| circular-row-isolated-h2 | 0.021273 | 0.05443 | 2.1523 | 0.27222 | 0.36766 | REVIEW |
| circular-triangle-bonded-h2 | 0.0088672 | 0.018455 | 3.48 | 0.0051054 | 0.0040171 | REVIEW |
| circular-triangle-isolated-h2 | -0.0085247 | 0.027529 | 3.5257 | 0.10332 | 0.16778 | REVIEW |
| four_angles-row-bonded-h2 | 0.039684 | 0.067084 | 2.5316 | 0.040407 | 0.038761 | REVIEW |
| four_angles-row-isolated-h2 | 0.041592 | 0.067754 | 1.62 | 0.2602 | 0.37509 | REVIEW |
| four_angles-triangle-bonded-h2 | 0.044386 | 0.077757 | 2.6277 | 0.024044 | 0.022705 | REVIEW |
| four_angles-triangle-isolated-h2 | 0.042808 | 0.080082 | 2.3985 | 0.11063 | 0.18513 | REVIEW |

## Controlled single-factor differences (h=1 mm)

| Factor | From | To | Total loss change % | Bmax 3m from mT | Bmax 3m to mT | Bmax change % |
|---|---|---|---:|---:|---:|---:|
| shape | circular-row-bonded-h1 | four_angles-row-bonded-h1 | 10.956 | 0.02434 | 0.026613 | 9.3376 |
| shape | circular-row-isolated-h1 | four_angles-row-isolated-h1 | 12.058 | 1.167 | 1.1718 | 0.41456 |
| shape | circular-triangle-bonded-h1 | four_angles-triangle-bonded-h1 | 10.941 | 0.016807 | 0.016861 | 0.32636 |
| shape | circular-triangle-isolated-h1 | four_angles-triangle-isolated-h1 | 10.732 | 0.44304 | 0.43431 | -1.9699 |
| layout | circular-row-bonded-h1 | circular-triangle-bonded-h1 | 0.013433 | 0.02434 | 0.016807 | -30.951 |
| layout | circular-row-isolated-h1 | circular-triangle-isolated-h1 | -10.171 | 1.167 | 0.44304 | -62.035 |
| layout | four_angles-row-bonded-h1 | four_angles-triangle-bonded-h1 | -0.00081263 | 0.026613 | 0.016861 | -36.642 |
| layout | four_angles-row-isolated-h1 | four_angles-triangle-isolated-h1 | -11.234 | 1.1718 | 0.43431 | -62.937 |
| mode | circular-row-bonded-h1 | circular-row-isolated-h1 | 12.984 | 0.02434 | 1.167 | 4694.4 |
| mode | circular-triangle-bonded-h1 | circular-triangle-isolated-h1 | 1.4787 | 0.016807 | 0.44304 | 2536.1 |
| mode | four_angles-row-bonded-h1 | four_angles-row-isolated-h1 | 14.106 | 0.026613 | 1.1718 | 4303.1 |
| mode | four_angles-triangle-bonded-h1 | four_angles-triangle-isolated-h1 | 1.2879 | 0.016861 | 0.43431 | 2475.8 |

All individual phase currents, loss bounds, force components, force method differences and probe values are in study.json.
Mesh convergence screening is not validation of the physical geometry or of local force density. Boundary convergence, corner resolution, actual profile data and thermal field remain open.

Source: GitHub Actions run 47112762777, summarize job 144279378507, commit d57162377c009be2e6c9a63b829c483113639d2b. This is the exact report recovered from the successful run log, with this provenance appended.
