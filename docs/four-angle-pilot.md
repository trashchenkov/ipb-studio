# Four-angle conductor: first electromagnetic pilot

Status: experimental generator support; no solved or validated FEMM results yet.
Source: K. C. Agrawal, *Industrial Power Engineering and Applications Handbook*,
§31.11, Figure 31.15, printed page 31/943 (PDF p. 962): fabricated conductors
with slots of about 50 mm to improve heat dissipation, closed enclosures;
§31.12 stresses that dimensions are tailored. The book does not establish
the rectangular four-angle shape or dimensions used here. That shape was
proposed by N. V. Korovkin on 2 December 2026. Demirchyan et al., §3.4 and
Fig. 3.29, remain to be checked against the original scan.

`femm/four_angles_job.json` is an explicitly synthetic equal-metal-area
comparison with the existing circular reference (951.5 mm OD, 10.9 mm wall),
not a manufacturer design. The outer rectangle is 850 × 850 mm; four
equal L profiles have a 50 mm opening along each side and a thickness of
10.195339 mm to preserve 32209.304 mm² of aluminium per phase.
The circular shell, operating current, frequency, materials, and temperatures
are retained from the existing example.

Each profile is a separate solid region. A common parallel FEMM circuit
(type 0) per phase specifies the total current, not one full current in
every angle. This models ideal end connections and equal axial voltage
drop. See FEMM 4.2 User Manual, §2.2.7, p. 32, Circuit Properties.
The four block labels share the phase group so the existing integration
exports aggregate current, power, force, and metal area. The shell
connection modes are unchanged.

Optional `geometry.phase_centers_mm` gives three [x,y] pairs in ABC order.
The default remains [-pitch,0], [0,0], [pitch,0]. Equilateral example:
[-pitch/2,0], [pitch/2,0], [0,sqrt(3)*pitch/2]. Overlap is rejected.

Generate without solving:
`python femm/generate.py --job femm/four_angles_job.json --outdir out`.
The existing manual Windows FEMM workflow can accept the JSON via job_json.
Do not publish custom-geometry results to the legacy circular web renderer:
it has not yet been adapted. Thermal coupling is explicitly rejected for
custom geometry. No per-angle force or current outputs yet. Before treating
results as validated, check the four-angle phase total currents, shell
current balance, metal areas, mesh convergence (including sharp corners),
boundary convergence and symmetry. Compare both shell modes and the
horizontal/triangular layouts; do not infer thermal ratings from equal area.

The dedicated **Four-angle IPB electromagnetic pilot** workflow runs a single
4 mm nominal case on Windows, on changes to the pilot job/workflow or manual
dispatch. Its artifact is separate from the published circular results.
The legacy results publisher also explicitly skips noncircular or custom
phase-center jobs submitted through the original manual workflow.

## UI and end-to-end validation
The design page supports circular and four-angle conductors, row/triangle/vertical/custom centers, real-scale sections, projected 3D and matching contours on FEMM maps. Geometry is serialized in the job and matching key. Unsupported thermal and approximate fault calculations are blocked. The two pilot workflows run actual FEMM (horizontal bonded, triangle isolated), then Chromium imports the resulting JSON, checks the area, phase currents, geometry round-trip and plots, and saves screenshots and metrics. Only successful browser-tested pilot runs are eligible for publication to the main results index. This does not constitute mesh convergence or experimental validation.
