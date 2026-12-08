"""Independent homogeneous, non-magnetic conductor and enclosure materials.

Backward-compatible ipb-femm-job-v1: rho20_ohm_m and alpha_per_K describe
the conductor. Without an explicit shell pair they also describe the shell.
Optional densities are metadata for mass, not inputs to the magnetic solver.
"""
import math
from geometry import number

SHELL_KEYS=("shell_rho20_ohm_m","shell_alpha_per_K")
DENSITY_KEYS=("conductor_density_kg_m3","shell_density_kg_m3")
OPTIONAL_KEYS=SHELL_KEYS+DENSITY_KEYS
PHASES="ABC"
TEMPS=("conductor_C","shell_C")

def material_law(m,kind):
    if kind not in ("main","shell"):
        raise ValueError("Unknown metal region")
    if not isinstance(m,dict):
        raise ValueError("materials must be an object")
    explicit=[k in m for k in SHELL_KEYS]
    if any(explicit) and not all(explicit):
        raise ValueError("Specify both shell_rho20_ohm_m and shell_alpha_per_K or neither")
    rho_key,alpha_key=SHELL_KEYS if kind=="shell" and all(explicit) else ("rho20_ohm_m","alpha_per_K")
    rho=number(m[rho_key],rho_key)
    alpha=number(m[alpha_key],alpha_key)
    if not (rho>0 and alpha>=0):
        raise ValueError("Nonphysical resistivity law for "+kind)
    return rho,alpha

def resistivity_at(m,kind,temp):
    rho,alpha=material_law(m,kind)
    temp=number(temp,"metal temperature")
    value=rho*(1+alpha*(temp-20))
    if temp<=-273.15 or not math.isfinite(value) or value<=0:
        raise ValueError("Non-physical temperature or resistivity for "+kind)
    sigma=1e-6/value
    if not math.isfinite(sigma) or sigma<=0:
        raise ValueError("Invalid conductivity for "+kind)
    return value

def phase_resistivity(m,kind,phase):
    if phase not in PHASES or len(phase)!=1:
        raise ValueError("Unknown phase")
    key="conductor_C" if kind=="main" else "shell_C"
    values=m["phase_temperatures_C"][phase] if "phase_temperatures_C" in m else m
    return resistivity_at(m,kind,values[key])

def validate_materials(m):
    """Validate scalars and all supplied temperatures, without changing input."""
    for kind,key in zip(("main","shell"),TEMPS):
        material_law(m,kind)
        resistivity_at(m,kind,m[key])
    for key in DENSITY_KEYS:
        if key in m and number(m[key],key)<=0:
            raise ValueError("Density must be positive: "+key)
    if "phase_temperatures_C" in m:
        t=m["phase_temperatures_C"]
        if not isinstance(t,dict) or set(t)!=set(PHASES):
            raise ValueError("phase_temperatures_C must contain exactly A, B and C")
        for p in PHASES:
            if not isinstance(t[p],dict) or set(t[p])!=set(TEMPS):
                raise ValueError("Missing or unsupported conductor_C or shell_C for phase "+p)
            for k in ("main","shell"):phase_resistivity(m,k,p)
    return m

def conductivity_ms_m(m,kind,phase):
    return 1e-6/phase_resistivity(m,kind,phase)

def mass_per_m(m,main_area_mm2,shell_area_mm2):
    """Three phases, geometric metal areas. Unknown density stays unknown."""
    validate_materials(m)
    result={}
    for kind,area,key in (("main",main_area_mm2,DENSITY_KEYS[0]),("shell",shell_area_mm2,DENSITY_KEYS[1])):
        result[kind]=3*area*1e-6*m[key] if key in m else None
    result["total"]=sum(result.values()) if all(v is not None for v in result.values()) else None
    return result
