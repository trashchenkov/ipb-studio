"""Planar IPB geometry helpers. All lengths are in millimetres."""
import math


def number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def phase_centers(g, shell_radius):
    pitch = number(g["phase_pitch_mm"], "phase_pitch_mm")
    if pitch <= 0:
        raise ValueError("phase_pitch_mm must be positive")
    raw = g.get("phase_centers_mm", [[-pitch, 0], [0, 0], [pitch, 0]])
    if not isinstance(raw, list) or len(raw) != 3:
        raise ValueError("phase_centers_mm must contain three [x,y] pairs in ABC order")
    centers = []
    for point in raw:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("Expected an [x,y] pair")
        centers.append(tuple(number(v, "phase center") for v in point))
    for k, a in enumerate(centers):
        for b in centers[k+1:]:
            if math.dist(a, b) <= 2*shell_radius:
                raise ValueError("Overlapping or touching phase shells")
    return centers


def four_angles(g, inner_shell_radius):
    """Return four disjoint L profiles with label points inside their metal."""
    w, h, t, gx, gy = (number(g[k], k) for k in (
        "conductor_width_mm", "conductor_height_mm", "conductor_profile_thickness_mm",
        "conductor_gap_x_mm", "conductor_gap_y_mm"))
    a, b = (w-gx)/2, (h-gy)/2
    if not (gx > 0 and gy > 0 and 0 < t < min(a,b)):
        raise ValueError("Positive gaps and thickness smaller than both angle legs required")
    if math.hypot(w/2,h/2) >= inner_shell_radius:
        raise ValueError("Conductor touches or exceeds the circular shell interior")
    template = [(gx/2,h/2),(w/2,h/2),(w/2,gy/2),
                (w/2-t,gy/2),(w/2-t,h/2-t),(gx/2,h/2-t)]
    label = ((gx+w)/4,h/2-t/2)
    profiles=[]
    for sx, sy in ((1,1),(-1,1),(-1,-1),(1,-1)):
        profiles.append(([(sx*x,sy*y) for x,y in template],(sx*label[0],sy*label[1])))
    return profiles, 4*t*(a+b-t)


def field_extents(centers, shell_radius):
    return (max(3500, max(abs(x)+shell_radius+250 for x,y in centers)),
            max(1750, max(abs(y)+shell_radius+800 for x,y in centers)))

def required_outer_radius(centers, shell_radius, pitch):
    """Minimum radius covering shells with margin and the entire field grid."""
    # FEMM discretizes the outer circle with arc segments of at most 3 degrees.
    # Use the inscribed polygon radius, not just the nominal circle radius.
    return max(4000, pitch+2*shell_radius,
               math.hypot(*field_extents(centers, shell_radius))/math.cos(math.pi/120),
               max(math.hypot(x,y)+shell_radius+500 for x,y in centers))


def exterior_air_label_y(centers, shell_radius, boundary, custom):
    """Preserve the historical label if it is actually in exterior air."""
    y=min(3500,boundary-500)
    if not custom and all(math.hypot(x,cy-y)>shell_radius for x,cy in centers):
        return y
    return boundary-500
