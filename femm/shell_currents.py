"""Internal field/circuit coupling excitation with an optional explicit metallic return."""
import math

RETURN_MODES=("prescribed_return","bonded_return","floating_return")

def return_config(job):
    mode=job["electrical"]["mode"];p=job.get("return_path")
    if mode not in RETURN_MODES:
        if p is not None:raise ValueError("Explicit return requires a return-specific mode")
        return None
    if "thermal" in job or job["solver"].get("force_density_export"):
        raise ValueError("Return pilot supports electromagnetic cross-section only")
    if not isinstance(p,dict) or set(p)!={"center_mm","radius_mm","rho20_ohm_m","alpha_per_K","temperature_C"}:
        raise ValueError("Explicit circular return geometry and material required")
    c=p["center_mm"]
    if not isinstance(c,list) or len(c)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in c):
        raise ValueError("Invalid return center")
    for k in ("radius_mm","rho20_ohm_m","alpha_per_K","temperature_C"):
        if type(p[k]) not in (int,float) or not math.isfinite(p[k]):raise ValueError("Invalid return parameter "+k)
    if not (p["radius_mm"]>0 and p["rho20_ohm_m"]>0 and p["alpha_per_K"]>=0 and p["temperature_C"]>-273.15 and 1+p["alpha_per_K"]*(p["temperature_C"]-20)>0):raise ValueError("Nonphysical return geometry or material")
    return p

def prescribed_currents(job):
    e=job["electrical"]
    mode=e["mode"]
    ret=return_config(job)
    if mode not in ("bonded","isolated","prescribed_shells")+RETURN_MODES:
        raise ValueError("Unknown shell mode")
    if mode not in ("prescribed_shells","prescribed_return"):
        if "shell_phasors_rms_A" in e:
            raise ValueError("Prescribed shell phasors require prescribed_shells mode")
        return None
    if "thermal" in job:
        raise ValueError("Prescribed shell currents are not a coupled thermal job")
    raw=e.get("shell_phasors_rms_A")
    if not isinstance(raw,list) or len(raw)!=3:
        raise ValueError("Three explicit shell RMS phasors required")
    values=[]
    for p in raw:
        if not isinstance(p,dict) or set(p)!={"re","im"}:
            raise ValueError("Expected shell phasor {re,im}")
        if any(type(v) not in (float,int) or not math.isfinite(v) for v in p.values()):
            raise ValueError("Non-finite shell phasor")
        values.append(complex(p["re"],p["im"]))
    if ret is None and abs(sum(values))>max(1e-7,1e-9*max(map(abs,values))):
        raise ValueError("No external ground return: shell currents must sum to zero")
    return values
