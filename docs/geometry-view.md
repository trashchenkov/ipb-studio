# Engineering geometry view

The initial view is a true-proportion orthogonal cross section with a separate
enlarged section for phase A, B or C. The 3D preview uses the same dimensions and
centers as the FEMM job. It constructs triangulated annular ends and outer and
inner walls for tubes, triangulated L-profile end faces and extrusion faces.
Opaque geometry is rendered using a per-pixel depth buffer rather than
sorting polygons by mean depth. The display-only cutaway removes the negative-X 180-degree half of each shell
(including its end rings). The cutting plane is parallel to YZ and passes
through each phase axis, fixed in model coordinates. Rotation changes the
projection, not the cut or conductor mesh. Viewing from the intact side can
therefore naturally hide the conductor.
Shell opacity is replaced by this explicit cutaway and independent visibility
toggles. No physical modification of the job occurs. The circular geometry is
approximated by 128 angular divisions in the 3D view, not in the FEMM job.

Tests verify depth-order independence, annular end areas, exact angle profile
end area, absence of triangles in the central cavity, and the half-shell cut.
Tests also require identical cutaway vertices and normals for different camera
angles, including a real browser rotation with restored FEMM geometry.
The browser workflow imports three previously validated, actual FEMM outputs
(46935699434, 47110565550, 47110565527), checks whole, cutaway, section, individual
phase detail, rotation, visibility, and exact job round trip, and saves images.
No new FEMM solve is necessary for this rendering-only change.

The design form uses the same section order for all conductor shapes: conductor (shape and dimensions), enclosure, phase arrangement, longitudinal section, viewing options. Only the shape-specific dimension fields change. Browser tests check actual visible control order, form switching and restored FEMM jobs.

The fifth navigation tab, Studies, provides direct access to the archived external-field and force studies. Each study links back to the tab. The geometry-view Chromium workflow follows both links, waits for real charts and returns to the hub.
