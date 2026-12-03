"""Internal field/circuit coupling excitation. No ground return is allowed."""
import math

def prescribed_currents(job):
    e=job["electrical"]
    mode=e["mode"]
    if mode not in ("bonded","isolated","prescribed_shells"):
        raise ValueError("Unknown shell mode")
    if mode!="prescribed_shells":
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
    if abs(sum(values))>max(1e-7,1e-9*max(map(abs,values))):
        raise ValueError("No external ground return: shell currents must sum to zero")
    return values
