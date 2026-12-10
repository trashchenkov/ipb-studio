#!/usr/bin/env python3
"""Independent exterior-field replay from actual complex metal current exports.

A_z=0 on an ideal circular boundary is reproduced by opposite image currents.
The same frozen source distribution is also integrated in unbounded air.
This is a diagnostic, not a self-consistent open-boundary FEMM solution.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import geometry_study as gs
import workflow_artifacts as wa

SOURCE_SHA = "c6690c30b9eb160f5f6a18776688dd93009425ba"
FORCE_RUN = 48269732744
GEOMETRY_RUN = 48269732217
PINNED = {
    FORCE_RUN: (
        ("force-raw-circular-row-bonded-h4-1", 16267867792, "29e50c00dc2a9a01e8c966da0661b782a43b6c4743acd47685a145e82dec8e55"),
        ("force-raw-four_angles-row-bonded-h4-1", 16267596563, "f3c0dc761032c0460eba2c900a2f3fd6d1cc7501db6d2d06b1722d8600f63cd7"),
        ("force-raw-four_angles-row-bonded-h2-1", 16267462583, "49be32c0933f000bd02cc5864557c1cc493d0fa4872fa1e7a2086115a27dca6e"),
        ("force-raw-four_angles-triangle-isolated-h4-1", 16267909171, "e64d83b5fc8fa6344bd4f1f7f16e675e87ed9cf93bf6deae7a56a01205504d36"),
    ),
    GEOMETRY_RUN: (
        ("geometry-circular-row-bonded-1", 16269100087, "bb03965af251f960c345352d00c4d803dafdd0f8f570ba33d6ee344f254ccd78"),
        ("geometry-four_angles-row-bonded-1", 16266599414, "cc6dc9c58d597584dcd053307062dd66d22c41f0a91990a04621850ca30bf01b"),
        ("geometry-four_angles-triangle-isolated-1", 16268034633, "6e5a65b27c68a60c15a1896765198cf84ac46b5595cdee7247719c20defec2e0"),
    ),
}
CASES = (
    ("circular", "row", "bonded", 4),
    ("four_angles", "row", "bonded", 4),
    ("four_angles", "row", "bonded", 2),
    ("four_angles", "triangle", "isolated", 4),
)
GROUPS = (1, 2, 3, 11, 12, 13)
MU0_OVER_2PI = 2e-7


def field_from_currents(point, xy, currents, radius=None):
    """Peak complex Bx, By; positions in m, complex line currents in A.

    All sources are nonmagnetic, z-directed and within the circle, if given.
    The algebraic image kernel avoids constructing very distant image points.
    """
    import numpy as np
    p = np.asarray(point, dtype=float)
    xy = np.asarray(xy, dtype=float)
    currents = np.asarray(currents, dtype=complex)
    if p.shape != (2,) or xy.ndim != 2 or xy.shape[1] != 2 or currents.shape != (len(xy),):
        raise ValueError("Invalid source dimensions")
    if not (np.isfinite(p).all() and np.isfinite(xy).all() and np.isfinite(currents).all()):
        raise ValueError("Nonfinite source")
    d = p - xy
    d2 = np.einsum("ij,ij->i", d, d)
    if np.any(d2 <= 0):
        raise ValueError("Probe coincides with a source")
    kernel = np.column_stack((-d[:, 1], d[:, 0])) / d2[:, None]
    if radius is not None:
        r2 = radius**2
        a2 = np.einsum("ij,ij->i", xy, xy)
        if not math.isfinite(radius) or radius <= 0 or np.any(a2 >= r2) or np.dot(p, p) > r2*(1+1e-12):
            raise ValueError("Point or source outside circular boundary")
        # Image at R^2*a/|a|^2 with current -I. Multiply numerator
        # and denominator by |a|^2/R^4 to avoid division at the origin.
        z = p[None, :]*(a2/r2)[:, None] - xy
        denom = 1 - 2*(xy @ p)/r2 + a2*np.dot(p, p)/r2**2
        if np.any(denom <= 0):
            raise ValueError("Singular image kernel")
        image = np.column_stack((-z[:, 1], z[:, 0])) / (r2*denom[:, None])
        kernel -= image
    return MU0_OVER_2PI * np.sum(kernel*currents[:, None], axis=0)


def pin_sources(repo, root):
    root.mkdir(parents=True, exist_ok=False)
    evidence = []
    for run_id, pins in PINNED.items():
        run = wa.fetch_run(repo, run_id, 1)
        wa.check_run(run, repo)
        assert run["id"] == run_id and run["run_attempt"] == 1 and run["head_sha"] == SOURCE_SHA
        wa.require_current(run, repo)
        records = wa.list_artifacts(repo, run_id)
        for name, artifact_id, sha in pins:
            selected = wa.select_artifact(run, repo, records, name)
            assert selected["id"] == artifact_id and selected["digest"] == "sha256:" + sha
            meta = wa.download_artifact(run, repo, [selected], name, root/name)
            assert meta["id"] == artifact_id and meta["digest"] == selected["digest"]
            evidence.append(dict(meta, run_id=run_id, run_attempt=1,
                                 source_commit_sha=SOURCE_SHA,
                                 url=f"https://github.com/{repo}/actions/runs/{run_id}/attempts/1"))
        wa.require_current(run, repo)
    return evidence


def paired_job(force_job, geometry_job):
    # These historical runs differ only in what is exported after solving.
    def normalized(job, key):
        import copy
        copy_job = copy.deepcopy(job)
        del copy_job["solver"][key]
        return copy_job
    if force_job["solver"].get("force_density_export") is not True:
        raise ValueError("Missing metal current export")
    if geometry_job["solver"].get("external_probe_points_mm") != gs.points():
        raise ValueError("Unexpected probe positions")
    if normalized(force_job, "force_density_export") != normalized(geometry_job, "external_probe_points_mm"):
        raise ValueError("Mismatched physical or numerical inputs")
    if any(k in force_job for k in ("thermal", "fault_case", "return_conductor")):
        raise ValueError("Replay is restricted to the pinned nominal ABC cases")


def read_elements(path, result):
    import numpy as np
    coords, vertices, currents, groups = [], [], [], []
    seen = set()
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            el, group = int(row["element"]), int(row["group"])
            assert el > 0 and el not in seen and group in GROUPS
            seen.add(el)
            x, y, area = (float(row[k]) for k in ("x_mm", "y_mm", "area_mm2"))
            tri = [(float(row[f"x{i}_mm"]), float(row[f"y{i}_mm"])) for i in (1, 2, 3)]
            (ax, ay), (bx, by), (cx, cy) = tri
            check_area = abs((bx-ax)*(cy-ay)-(by-ay)*(cx-ax))/2
            assert area > 0 and abs(check_area-area) <= max(1e-7, area*1e-5)
            assert abs(x-(ax+bx+cx)/3) < 1e-6 and abs(y-(ay+by+cy)/3) < 1e-6
            # MA/m² times mm² = A. FEMM exports peak phasors.
            current = area * complex(float(row["J_re_MA_m2"]), float(row["J_im_MA_m2"]))
            assert all(math.isfinite(v) for v in (x, y, area, current.real, current.imag))
            coords.append((x,y))
            vertices.append(tri)
            currents.append(current)
            groups.append((group, area))
    xy = np.asarray(coords)*1e-3
    tri = np.asarray(vertices)*1e-3
    current = np.asarray(currents, dtype=complex)
    ga = np.asarray(groups)
    assert len(xy) and np.isfinite(tri).all()
    checks = []
    for group in GROUPS:
        phase = "ABC"[(group-1)%10]
        kind = "main" if group < 10 else "shell"
        ref, = [r for r in result["regions"] if r["phase"] == phase and r["region"] == kind]
        mask = ga[:,0] == group
        assert np.any(mask)
        target = complex(ref["I_re_peak_A"], ref["I_im_peak_A"])
        error = abs(np.sum(current[mask])-target)
        area_error = abs(np.sum(ga[mask,1])/ref["area_mm2"]-1)
        assert error <= max(.02, abs(target)*.0001) and area_error < .0001
        checks.append(dict(group=group, elements=int(mask.sum()), current_error_A_peak=float(error),
                           relative_area_error=float(area_error)))
    return xy, tri, current, checks


def read_direct(path, expected):
    import numpy as np
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(expected)
    values = []
    for i, (row, (x, y)) in enumerate(zip(rows, expected)):
        assert int(row["index"]) == i
        assert abs(float(row["x_mm"])-x) < 1e-5 and abs(float(row["y_mm"])-y) < 1e-5
        values.append([complex(float(row[f"B{a}_re_T"]), float(row[f"B{a}_im_T"])) for a in ("x","y")])
    v = np.asarray(values)
    assert np.isfinite(v).all()
    return v


def compare(a, b):
    """Vector and magnitude errors, RMS in time, peak over sampled probes."""
    import numpy as np
    a, b = np.asarray(a), np.asarray(b)
    norm = lambda v: np.linalg.norm(v, axis=1)/math.sqrt(2)*1e6
    scale = float(np.max(norm(b)))
    vector = float(np.max(norm(a-b)))
    magnitude = float(np.max(np.abs(norm(a)-norm(b))))
    return dict(reference_peak_uT=scale, vector_delta_uT=vector,
                magnitude_delta_uT=magnitude,
                vector_delta_percent=100*vector/scale if scale > 1e-12 else None,
                magnitude_delta_percent=100*magnitude/scale if scale > 1e-12 else None)


def row_vectors(rows):
    keys = ("Fx_dc_N_per_m","Fy_dc_N_per_m","Fx_2f_re_N_per_m","Fx_2f_im_N_per_m",
            "Fy_2f_re_N_per_m","Fy_2f_im_N_per_m")
    return {(str(r["phase"]), str(r.get("profile",r.get("region")))): [float(r[k]) for k in keys]
            for r in rows}


def force_change(a,b):
    assert a.keys() == b.keys()
    result = []
    for k in sorted(a):
        for part, sl in (("mean",slice(0,2)),("2f",slice(2,6))):
            ref = math.hypot(*b[k][sl])
            delta = math.hypot(*(x-y for x,y in zip(a[k][sl],b[k][sl])))
            result.append(dict(phase=k[0], region_or_profile=k[1], part=part,
                               reference_norm_N_per_m=ref, delta_N_per_m=delta,
                               relative_percent=100*delta/ref if ref > 1e-12 else None))
    return result


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def analyze(root, out):
    import numpy as np
    rows, force_rows = [], {}
    for shape, layout, mode, h in CASES:
        case = gs.case_id(shape,layout,mode,h)
        froot = root/f"force-raw-{case}-1"
        groot = root/f"geometry-{shape}-{layout}-{mode}-1"/case
        fjob, gjob = (gs.read(p/"job.json") for p in (froot,groot))
        assert gjob == gs.make_job(shape,layout,mode,h)
        paired_job(fjob,gjob)
        for p in (froot,groot):
            subprocess.run([sys.executable,str(gs.HERE/"process.py"),"--dir",str(p),"--check-only"],check=True)
        fr, gr = (gs.read(p/"ipb_result.json")["result"] for p in (froot,groot))
        # The two real solves must reproduce the same currents, losses and forces.
        # Compare core fields and the shared, pre-export raster exactly. Do not
        # attribute differences between unrelated solutions to the field kernel.
        assert fr["regions"] == gr["regions"] and fr["forces"] == gr["forces"], f"Different core solutions: {case}"
        raster = f"field_{mode}.csv"
        assert sha256(froot/raster) == sha256(groot/raster), f"Different field raster: {case}"
        xy, tri, current, checks = read_elements(froot/f"force_elements_{mode}.csv",fr)
        radius = gjob["solver"]["outer_radius_mm"]*1e-3
        points = np.asarray(gs.points())*1e-3
        direct = read_direct(groot/f"external_{mode}.csv",gs.points())
        # Three-point quadrature for a frozen constant J on each triangle;
        # its difference from centroid quadrature is a kernel integration
        # diagnostic, not a rigorous error bound on J or the FEM solution.
        qxy = ((2/3)*tri + (tri.sum(axis=1)[:,None,:]-tri)/6).reshape(-1,2)
        qcurrent = np.repeat(current/3,3)
        disk = np.asarray([field_from_currents(p,xy,current,radius) for p in points])
        disk3 = np.asarray([field_from_currents(p,qxy,qcurrent,radius) for p in points])
        open3 = np.asarray([field_from_currents(p,qxy,qcurrent) for p in points])
        pair = dict(case=case, metal_elements=len(xy), current_checks=checks, radius_m=radius,
                    raster_sha256=sha256(froot/raster), core_solutions_equal=True,
                    disk_vs_direct=compare(disk3,direct), centroid_vs_three_point=compare(disk,disk3),
                    open_vs_disk=compare(open3,disk3), rings=[],
                    samples=[dict(x_mm=float(p[0]*1e3),y_mm=float(p[1]*1e3),
                                  direct_peak_T=[[float(z.real),float(z.imag)] for z in d],
                                  disk_peak_T=[[float(z.real),float(z.imag)] for z in b],
                                  open_frozen_peak_T=[[float(z.real),float(z.imag)] for z in u])
                             for p,d,b,u in zip(points,direct,disk3,open3)])
        for i,r in enumerate(gs.RADII):
            sl = slice(i*gs.ANGLES,(i+1)*gs.ANGLES)
            pair["rings"].append(dict(radius_m=r/1000,
                disk_vs_direct=compare(disk3[sl],direct[sl]),
                centroid_vs_three_point=compare(disk[sl],disk3[sl]),
                open_vs_disk=compare(open3[sl],disk3[sl])))
        rows.append(pair)
        print(case,pair["disk_vs_direct"],pair["open_vs_disk"],flush=True)
        if shape == "four_angles" and layout == "row" and mode == "bonded":
            with (froot/f"profile_forces_{mode}.csv").open(newline="",encoding="utf-8-sig") as stream:
                profiles = list(csv.DictReader(stream))
            force_rows[h] = (row_vectors(fr["forces"]),row_vectors(profiles))
    force = dict(region_changes=force_change(force_rows[4][0],force_rows[2][0]),
                 profile_changes=force_change(force_rows[4][1],force_rows[2][1]))
    return dict(schema="ipb-exterior-current-replay-v1",cases=rows,
                nominal_force_mesh_4_to_2=force,
                limitations=["Separate identical-input paired FEMM solves, not a new field solve",
                             "Ideal circular A_z=0 boundary, FEMM arc discretization not reproduced",
                             "Frozen source J; open-air reconstruction does not recompute induced currents",
                             "Constant centroid J per triangle; no independent local J convergence",
                             "72 probes; not a continuous field maximum",
                             "Force comparison is 4 to 2 mm only; not local force or stress convergence"])


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--repo",required=True)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    provenance=pin_sources(a.repo,a.root)
    result=analyze(a.root,a.out)
    result["source_artifacts"]=provenance
    for run_id in PINNED:
        wa.require_current(wa.fetch_run(a.repo,run_id,1),a.repo)
    a.out.mkdir(parents=True,exist_ok=False)
    gs.dump(a.out/"result.json",result)
    lines=["# Independent exterior current reconstruction","",
           "Four paired real FEMM cases, 72 probes each; no new FEMM solves.",
           "Disk is the analytic circular Dirichlet Green function; open uses the same frozen J.",
           "Vector differences include phase and direction, not just magnitude.","",
           "| Case | Elements | Disk/direct vector % | Disk/direct magnitude % | Open/disk vector % | Centroid/3pt vector % |",
           "|---|---:|---:|---:|---:|---:|"]
    for row in result["cases"]:
        lines.append(f"| {row['case']} | {row['metal_elements']} | {row['disk_vs_direct']['vector_delta_percent']:.6g} | {row['disk_vs_direct']['magnitude_delta_percent']:.6g} | {row['open_vs_disk']['vector_delta_percent']:.6g} | {row['centroid_vs_three_point']['vector_delta_percent']:.6g} |")
    lines += ["","## Nominal four-angle row bonded force mesh 4 to 2 mm","",
              "Mean and complex 2f coefficient norms are compared separately. Near-zero resultants require absolute errors.",
              "| Category | Max absolute change, N/m | Max reference coefficient norm, N/m |",
              "|---|---:|---:|"]
    for kind in ("region_changes","profile_changes"):
        for part in ("mean","2f"):
            items=[r for r in result["nominal_force_mesh_4_to_2"][kind] if r["part"]==part]
            lines.append(f"| {kind} {part} | {max(r['delta_N_per_m'] for r in items):.6g} | {max(r['reference_norm_N_per_m'] for r in items):.6g} |")
    lines += ["","## Limits","", *("- "+s for s in result["limitations"])]
    (a.out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
