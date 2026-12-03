# Distributed electromagnetic forces (first pilot)

FEMM 4.2's [element-by-element integration example](https://www.femm.info/doku/doku.php?id=integralexample) is the basis for the export: read the metal elements, their vertices and area, and unsmoothed centroid values Jz = Je + Js (MA/m² from FEMM, converted to A/m²) and Bx, By (T). The existing raster field export remains unchanged.

With peak complex phasors, mean force density is (-Re[J conj(By)], Re[J conj(Bx)])/2; the complex 2f amplitude is (-J By, J Bx)/2. At electrical angle theta the real instantaneous density equals mean + Re(2f amplitude exp(j 2 theta)). Integration uses triangle areas in m² (per longitudinal metre); the density in N/m³ gives N/m. Current and area are independently checked as well as all six signed force coefficients for every region. Four-angle profiles are also separately selected in FEMM and integrated, with 12 independent comparisons.

First pilot: circular row bonded h4; four-angle row bonded h4/h2; four-angle triangle isolated h4. Fixed 20 kA, 50 Hz, material temperatures 105/95 °C and 12 m boundary. The actual element triangles are used for maps of mean magnitude and instantaneous y force at electrical angle zero. Angular sector data (5 degree bins) retain mean and complex 2f radial/tangential integrated force. These are volume loads in N/m, **not** surface pressure or mechanical stress. Sharp-corner maxima and local field convergence remain open. No transient fault model or structural analysis is claimed.

[Workflow](../.github/workflows/force-density-study.yml) retains raw field tables, independently checked reports and figures. This first pilot does not yet publish a new interactive force panel.
