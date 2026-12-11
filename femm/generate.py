#!/usr/bin/env python3
"""Generate the FEMM 4.2 harmonic three-phase IPB model from an IPB Studio job."""
import argparse, json, math
from pathlib import Path
from geometry import phase_centers, four_angles, field_extents, required_outer_radius, exterior_air_label_y
from shell_currents import prescribed_currents, return_config, RETURN_MODES
from material_properties import validate_materials, conductivity_ms_m

p=argparse.ArgumentParser()
p.add_argument("--job",required=True,type=Path)
p.add_argument("--outdir",required=True,type=Path)
a=p.parse_args()
job=json.loads(a.job.read_text(encoding="utf-8"))
assert job["schema"]=="ipb-femm-job-v1", "Unexpected job schema"
g,e,m,s=(job[k] for k in ("geometry","electrical","materials","solver"))
mode=e["mode"]
assert mode in ("bonded","isolated","prescribed_shells")+RETURN_MODES
shell_currents=prescribed_currents(job)
ret=return_config(job)
shared=mode in ("bonded","bonded_return","floating_return")
shared_name="bonded_return" if mode=="bonded_return" else "bonded_shells"
shape=g.get("conductor_shape","circular")
assert shape in ("circular","four_angles"), "Unsupported conductor shape"
Do=float(g["shell_outer_diameter_mm"]); ts=float(g["shell_wall_mm"])
pitch=float(g["phase_pitch_mm"])
ro=Do/2; rsi=ro-ts
assert 0<rsi<ro, "Invalid shell geometry"
centers=phase_centers(g,ro)
custom=shape!="circular" or "phase_centers_mm" in g
heat_export=s.get("heat_field_export",False)
if type(heat_export) is not bool:
    raise ValueError("heat_field_export must be boolean")
if heat_export and (mode not in ("bonded","isolated","prescribed_shells","prescribed_return") or "thermal" in job or "fault_case" in job or "fault_phasors_rms_A" in e):
    raise ValueError("Heat-field export requires nominal bonded, isolated or prescribed balanced shell currents with fixed material temperatures")
if "heat_air_mesh_mm" in s and not heat_export:
    raise ValueError("heat_air_mesh_mm requires heat_field_export")

if custom and "thermal" in job:
    raise ValueError("Custom geometry requires an electromagnetic-only job")
if shape=="circular":
    D=float(g["conductor_outer_diameter_mm"]); tc=float(g["conductor_wall_mm"])
    r=D/2; ri=r-tc
    assert 0<ri<r<rsi, "Invalid circular conductor geometry"
else:
    profiles, profile_area=four_angles(g,rsi)
def finite_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)

validate_materials(m)
# Separate material law for each metal type, evaluated at the six temperatures.
conductivities={phase:{"Conductor":conductivity_ms_m(m,"main",phase),
                       "Shell":conductivity_ms_m(m,"shell",phase)} for phase in "ABC"}
freq=float(e["frequency_hz"]); rms=float(e["phase_current_rms_A"])
phasors=e.get("fault_phasors_rms_A")
if phasors is not None:
    assert len(phasors)==3 and job.get("fault_case",{}).get("type")=="harmonic_section", "Expected explicit 3 phase fault phasors"
    phase_currents=[]
    for v in phasors:
        assert isinstance(v,dict) and all(math.isfinite(float(v[k])) for k in ("re","im")), "Bad fault phasor"
        phase_currents.append(complex(float(v["re"]),float(v["im"])))
    assert max(abs(i) for i in phase_currents)>0
    assert abs(sum(phase_currents)) < 1e-5*max(abs(i) for i in phase_currents), "Three-wire three-phase current balance required"
else:
    phase_currents=[complex(rms*math.cos(math.radians(ang)),rms*math.sin(math.radians(ang))) for ang in (0,-120,120)]
mesh=finite_number(s["mesh_mm"],"mesh_mm"); boundary=finite_number(s["outer_radius_mm"],"outer_radius_mm")
# Optional exterior-air mesh refinement. Preserve all historical jobs.
air_mesh=finite_number(s.get("external_air_mesh_mm",250),"external_air_mesh_mm")
if not 10<=air_mesh<=1000:
    raise ValueError("external_air_mesh_mm must be in [10,1000]")
# Research-only open boundary. The strict public nominal contract does not
# accept this extra key; the ordinary finite-domain Lua is unchanged.
iabc=s.get("iabc_layers")
if "iabc_layers" in s:
    if type(iabc) is not int or not 1<=iabc<=10:
        raise ValueError("iabc_layers must be an integer in [1,10]")
    if mode not in ("bonded","isolated") or ret or heat_export or "thermal" in job or "fault_case" in job or phasors is not None:
        raise ValueError("IABC pilot supports only fixed-temperature nominal ABC sections")
assert freq>0 and rms>0 and 0<mesh<=10
heat_air=finite_number(s.get("heat_air_mesh_mm",35),"heat_air_mesh_mm")
if heat_export and not 5<=heat_air<=100:
    raise ValueError("heat_air_mesh_mm must be in [5,100]")
assert boundary>required_outer_radius(centers,ro,pitch), "Outer boundary too close to geometry or field grid"
half_x,half_y=field_extents(centers,ro)
if ret:
    rx,ry=ret["center_mm"];rr=ret["radius_mm"]
    assert math.hypot(rx,ry)+rr<boundary-500,"Return outside field domain"
    assert all(math.hypot(rx-cx,ry-cy)>rr+ro for cx,cy in centers),"Return overlaps shell"
    sigma=1e-6/(ret["rho20_ohm_m"]*(1+ret["alpha_per_K"]*(ret["temperature_C"]-20)))
    if s.get("include_return_in_field_grid",False):
        half_x=max(half_x,abs(rx)+rr+250);half_y=max(half_y,abs(ry)+rr+250)
        assert math.hypot(half_x,half_y)/math.cos(math.pi/120)<boundary,"Return field grid exceeds outer boundary"
def n(x):return format(x,'.12g')
L=[]
def add(x):L.append(x)
add("-- FEMM 4.2: generated from checked IPB Studio job.")
add("-- Currents are PEAK phasors; losses W per metre.")
add("newdocument(0)")
add(f'mi_probdef({n(freq)},"millimeters","planar",1e-8,1000,30)')
add('mi_addmaterial("Air",1,1,0,0,0)')
for phase in "ABC":
    for material in ("Conductor", "Shell"):
        add(f'mi_addmaterial("{material}_{phase}",1,1,0,0,{n(conductivities[phase][material])})')
add('mi_addboundprop("A0",0,0,0,0,0,0,0,0,0)')
for k,cur in enumerate(phase_currents,1):
    peak=cur*math.sqrt(2)
    circuit_type=0 if shape=="four_angles" else 1
    add(f'mi_addcircprop("phase_{k}",({n(peak.real)}+I*({n(peak.imag)})),{circuit_type})')
# FEMM parallel circuit (type=0) enforces equal longitudinal voltage drop
# across all regions and conserved specified total current. This is an
# ideal zero-resistance bonded-end approximation, not a physical 3-D
# end-bond/ground-loop model. Isolated=three independent zero-current nets.
if shared:
    add('-- Idealized shared parallel zero-total-current circuit.')
    add(f'mi_addcircprop("{shared_name}",0,0)')
elif mode=="isolated":
    add('-- Shell sections isolated in longitudinal direction: 3 independent zero-current parallel circuits.')
    for k in range(1,4):add(f'mi_addcircprop("isolated_shell_{k}",0,0)')
else:
    add('-- Independent prescribed shell current phasors; electrical closure verified by the external circuit model.')
    for k,cur in enumerate(shell_currents,1):
        peak=cur*math.sqrt(2)
        add(f'mi_addcircprop("prescribed_shell_{k}",({n(peak.real)}+I*({n(peak.imag)})),0)')
if ret:
    add(f'mi_addmaterial("Return_Cu",1,1,0,0,{n(sigma)})')
    if mode!="bonded_return":
        peak=(-sum(shell_currents) if mode=="prescribed_return" else 0j)*math.sqrt(2)
        add(f'mi_addcircprop("return_wire",({n(peak.real)}+I*({n(peak.imag)})),0)')
add('function circle(cx,cy,rad,bc)')
add('  local px={cx+rad,cx,cx-rad,cx}; local py={cy,cy+rad,cy,cy-rad}')
add('  for k=1,4 do mi_addnode(px[k],py[k]) end')
add('  for k=1,4 do')
add('    local q=mod(k,4)+1')
add('    mi_addarc(px[k],py[k],px[q],py[q],90,3)')
add('    if bc~="" then')
add('      local angle=(k-0.5)*pi/2')
add('      mi_selectarcsegment(cx+rad*cos(angle),cy+rad*sin(angle))')
add('      mi_setarcsegmentprop(3,bc,0,0)')
add('      mi_clearselected()')
add('    end')
add('  end')
add('end')
add('function label(x,y,material,circuit,group,h)')
add('  mi_addblocklabel(x,y);mi_selectlabel(x,y)')
add('  mi_setblockprop(material,0,h,circuit,0,group,1)')
add('  mi_clearselected()')
add('end')
if iabc is None:
    add(f'circle(0,0,{n(boundary)},"A0")')
air_y=exterior_air_label_y(centers,ro,boundary,custom)
if ret and math.hypot(rx,ry-air_y)<=rr and s.get("include_return_in_field_grid",False):
    air_y=boundary-500
if ret:assert math.hypot(rx,ry-air_y)>rr,"Return overlaps exterior air label"
add(f'label(0,{n(air_y)},"Air","<None>",0,{n(air_mesh)})')
for k,(x,y) in enumerate(centers,1):
    phase="ABC"[k-1]
    if shape=="circular":
        for radius in (ri,r,rsi,ro):add(f'circle({n(x)},{n(y)},{n(radius)},"")')
        add(f'label({n(x)},{n(y)},"Air","<None>",{30+k if heat_export else 0},{n(heat_air if heat_export else 35)})')
        add(f'label({n(x+(ri+r)/2)},{n(y)},"Conductor_{phase}","phase_{k}",{k},{n(mesh)})')
        add(f'label({n(x+(r+rsi)/2)},{n(y)},"Air","<None>",{40+k if heat_export else 0},{n(heat_air if heat_export else 45)})')
    else:
        for radius in (rsi,ro):add(f'circle({n(x)},{n(y)},{n(radius)},"")')
        # Gaps connect the internal air to the shell gap: one air block.
        add(f'label({n(x)},{n(y)},"Air","<None>",{40+k if heat_export else 0},{n(heat_air if heat_export else 35)})')
        # Four solid blocks in a parallel circuit, common longitudinal voltage.
        for polygon,point in profiles:
            pts=[(x+px,y+py) for px,py in polygon]
            for px,py in pts:add(f'mi_addnode({n(px)},{n(py)})')
            for (ax,ay),(bx,by) in zip(pts,pts[1:]+pts[:1]):
                add(f'mi_addsegment({n(ax)},{n(ay)},{n(bx)},{n(by)})')
            add(f'label({n(x+point[0])},{n(y+point[1])},"Conductor_{phase}","phase_{k}",{k},{n(min(mesh,g["conductor_profile_thickness_mm"]/2))})')
    shell_circuit=shared_name if shared else f"{'prescribed' if mode in ('prescribed_shells','prescribed_return') else 'isolated'}_shell_{k}"
    add(f'label({n(x+(rsi+ro)/2)},{n(y)},"Shell_{phase}","{shell_circuit}",{10+k},{n(min(mesh,2))})')
if ret:
    return_circuit=shared_name if mode=="bonded_return" else "return_wire"
    add(f'circle({n(rx)},{n(ry)},{n(rr)},"")')
    add(f'label({n(rx)},{n(ry)},"Return_Cu","{return_circuit}",20,{n(min(mesh,2,rr/4))})')
if iabc is not None:
    # Build the layers after the entire physical geometry has been drawn.
    # R is the inner radius of the IABC region; the outer edge is Dirichlet.
    add(f'mi_makeABC({iabc},{n(boundary)},0,0,0)')
add(f'mi_saveas("case_{mode}.fem")')
add('mi_analyze(1)')
add('mi_loadsolution()')
add(f'local out=openfile("results_{mode}.csv","w")')
add('write(out,"region,phase,I_re_peak_A,I_im_peak_A,P_W_per_m,area_m2\\n")')
add('for k=1,3 do')
add('  mo_clearblock();mo_groupselectblock(k)')
add('  local cur=mo_blockintegral(7);local loss=mo_blockintegral(4);local area=mo_blockintegral(5)')
add('  write(out,format("main,%d,%.10g,%.10g,%.10g,%.10g\\n",k,re(cur),im(cur),re(loss),re(area)))')
add('  mo_clearblock();mo_groupselectblock(k+10)')
add('  cur=mo_blockintegral(7);loss=mo_blockintegral(4);area=mo_blockintegral(5)')
add('  write(out,format("shell,%d,%.10g,%.10g,%.10g,%.10g\\n",k,re(cur),im(cur),re(loss),re(area)))')
add('end')
if ret:
    add('mo_clearblock();mo_groupselectblock(20)')
    add('local cur=mo_blockintegral(7);local loss=mo_blockintegral(4);local area=mo_blockintegral(5)')
    add('write(out,format("return,4,%.10g,%.10g,%.10g,%.10g\\n",re(cur),im(cur),re(loss),re(area)))')
add('closefile(out)')
# Record FEMM circuit properties for reproducible verification of the
# aggregate zero-current, common-voltage shell approximation.
add(f'local circ=openfile("circuits_{mode}.csv","w")')
add('write(circ,"circuit,I_re_peak_A,I_im_peak_A,V_re_V,V_im_V,flux_re,flux_im\\n")')
if shared:
    circuits=[shared_name]
else:
    circuits=[f"{'prescribed' if mode in ('prescribed_shells','prescribed_return') else 'isolated'}_shell_{k}" for k in range(1,4)]
if ret and mode!="bonded_return":circuits.append("return_wire")
for circuit in circuits+[f"phase_{k}" for k in range(1,4)]:
    add(f'local ci,cv,cf=mo_getcircuitproperties("{circuit}")')
    add(f'write(circ,format("{circuit},%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\\n",re(ci),im(ci),re(cv),im(cv),re(cf),im(cf)))')
add('closefile(circ)')
# Lorentz force integrals from FEMM 4.2: 11/12 = steady (time average);
# 13/14 = complex 2*f component. 2D depth=1000 mm, so N/m.
add(f'local force=openfile("forces_{mode}.csv","w")')
add('write(force,"region,phase,Fx_dc_N_per_m,Fy_dc_N_per_m,Fx_2f_re_N_per_m,Fx_2f_im_N_per_m,Fy_2f_re_N_per_m,Fy_2f_im_N_per_m,Fx_wst_dc_N_per_m,Fy_wst_dc_N_per_m,Fx_wst_2f_re_N_per_m,Fx_wst_2f_im_N_per_m,Fy_wst_2f_re_N_per_m,Fy_wst_2f_im_N_per_m\\n")')
add('for typ=1,2 do')
add('  for k=1,3 do')
add('    local group=k;if typ==2 then group=k+10 end')
add('    mo_clearblock();mo_groupselectblock(group)')
add('    local fx=mo_blockintegral(11);local fy=mo_blockintegral(12)')
add('    local fx2=mo_blockintegral(13);local fy2=mo_blockintegral(14)')
add('    local wfx=mo_blockintegral(18);local wfy=mo_blockintegral(19)')
add('    local wfx2=mo_blockintegral(20);local wfy2=mo_blockintegral(21)')
add('    local region="main";if typ==2 then region="shell" end')
add('    write(force,format("%s,%d,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\\n",region,k,re(fx),re(fy),re(fx2),im(fx2),re(fy2),im(fy2),re(wfx),re(wfy),re(wfx2),im(wfx2),re(wfy2),im(wfy2)))')
add('  end')
add('end')
if ret:
    add('mo_clearblock();mo_groupselectblock(20)')
    add('local fx=mo_blockintegral(11);local fy=mo_blockintegral(12)')
    add('local fx2=mo_blockintegral(13);local fy2=mo_blockintegral(14)')
    add('local wfx=mo_blockintegral(18);local wfy=mo_blockintegral(19)')
    add('local wfx2=mo_blockintegral(20);local wfy2=mo_blockintegral(21)')
    add('write(force,format("return,4,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\\n",re(fx),re(fy),re(fx2),im(fx2),re(fy2),im(fy2),re(wfx),re(wfy),re(wfx2),im(wfx2),re(wfy2),im(wfy2)))')
add('closefile(force)')
add(f'local fld=openfile("field_{mode}.csv","w")')
add('write(fld,"x_mm,y_mm,Bx_re_T,Bx_im_T,By_re_T,By_im_T\\n")')
add('for iy=0,60 do')
add('  for ix=0,120 do')
add(f'    local xx=-{n(half_x)}+ix*{n(2*half_x)}/120')
add(f'    local yy=-{n(half_y)}+iy*{n(2*half_y)}/60')
add('    local A,Bx,By=mo_getpointvalues(xx,yy)')
add('    write(fld,format("%.8g,%.8g,%.10g,%.10g,%.10g,%.10g\\n",xx,yy,re(Bx),im(Bx),re(By),im(By)))')
add('  end')
add('end')
add('closefile(fld)')
# Optional exact external-field samples for a controlled comparison study.
if "external_probe_points_mm" in s:
    raw=s["external_probe_points_mm"]
    if not isinstance(raw,list) or not 1<=len(raw)<=500:
        raise ValueError("Expected 1 to 500 external field probe points")
    points=[]
    for point in raw:
        if not isinstance(point,list) or len(point)!=2:
            raise ValueError("Expected external probe [x,y]")
        x,y=(finite_number(v,"external probe coordinate") for v in point)
        if math.hypot(x,y)>=boundary or any(math.hypot(x-cx,y-cy)<=ro for cx,cy in centers):
            raise ValueError("External probe must lie outside every shell and inside the domain")
        if ret and math.hypot(x-rx,y-ry)<=rr:
            raise ValueError("External probe inside return conductor")
        if (x,y) in points:
            raise ValueError("Duplicate external probe")
        points.append((x,y))
    add(f'local ext=openfile("external_{mode}.csv","w")')
    add('write(ext,"index,x_mm,y_mm,Bx_re_T,Bx_im_T,By_re_T,By_im_T\\n")')
    for i,(x,y) in enumerate(points):
        add('do')
        add(f'local A,Bx,By=mo_getpointvalues({n(x)},{n(y)})')
        add(f'write(ext,format("{i},{n(x)},{n(y)},%.12g,%.12g,%.12g,%.12g\\n",re(Bx),im(Bx),re(By),im(By)))')
        add('end')
    add('closefile(ext)')
    add(f'local diag=openfile("mesh_{mode}.csv","w")')
    add('write(diag,"nodes,elements\\n")')
    add('write(diag,format("%d,%d\\n",mo_numnodes(),mo_numelements()))')
    add('closefile(diag)')
# Export the conforming interior mesh and mean Joule source from the actual
# harmonic solve. Three interior degree-2 quadrature points integrate |J|².
# Air groups 31–33 (closed hollow conductor), 41–43 (enclosure interior)
# are explicit; exterior air is not part of the thermal domain.
if heat_export:
    add('mo_smooth("off")')
    add(f'local hn=openfile("heat_nodes_{mode}.csv","w")')
    add('write(hn,"node,x_mm,y_mm\\n")')
    add('for k=1,mo_numnodes() do')
    add('  local x,y=mo_getnode(k);write(hn,format("%d,%.15g,%.15g\\n",k,x,y))')
    add('end')
    add('closefile(hn)')
    add('function heat_sample(x,y,sigma)')
    add('  local A,Bx,By,Sig,E,Hx,Hy,Je,Js,Mu1,Mu2,Pe=mo_getpointvalues(x,y)')
    add('  local J=Je+Js')
    add('  return re(Pe),0.5*(re(J)*re(J)+im(J)*im(J))*1e6/sigma')
    add('end')
    add('local conductivity={'+','.join(n(conductivities[p]["Conductor"]) for p in "ABC")+'}')
    add('local shellconductivity={'+','.join(n(conductivities[p]["Shell"]) for p in "ABC")+'}')
    add(f'local he=openfile("heat_elements_{mode}.csv","w")')
    add('write(he,"element,group,n1,n2,n3,area_mm2,q1_W_m3,q2_W_m3,q3_W_m3,jq1_W_m3,jq2_W_m3,jq3_W_m3\\n")')
    add('for k=1,mo_numelements() do')
    add('  local p1,p2,p3,xc,yc,ar,grp=mo_getelement(k)')
    add('  if (grp>=1 and grp<=3) or (grp>=11 and grp<=13) or (grp>=31 and grp<=33) or (grp>=41 and grp<=43)'+(' or grp==20' if ret else '')+' then')
    add('    local q1,q2,q3,jq1,jq2,jq3=0,0,0,0,0,0')
    add('    if grp<'+('21' if ret else '20')+' then')
    add('      local sigma;if grp<10 then sigma=conductivity[grp]'+(f' elseif grp==20 then sigma={n(sigma)}' if ret else '')+' else sigma=shellconductivity[grp-10] end')
    add('      local x1,y1=mo_getnode(p1);local x2,y2=mo_getnode(p2);local x3,y3=mo_getnode(p3)')
    add('      q1,jq1=heat_sample((4*x1+x2+x3)/6,(4*y1+y2+y3)/6,sigma)')
    add('      q2,jq2=heat_sample((x1+4*x2+x3)/6,(y1+4*y2+y3)/6,sigma)')
    add('      q3,jq3=heat_sample((x1+x2+4*x3)/6,(y1+y2+4*y3)/6,sigma)')
    add('    end')
    add('    write(he,format("%d,%d,%d,%d,%d,%.15g,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g\\n",k,grp,p1,p2,p3,ar,q1,q2,q3,jq1,jq2,jq3))')
    add('  end')
    add('end')
    add('closefile(he)')

# Optional element-wise force density export, after the existing field map.
# FEMM's official element-by-element example:
# https://www.femm.info/doku/doku.php?id=integralexample
if "force_density_export" in s and not isinstance(s["force_density_export"],bool):
    raise ValueError("force_density_export must be boolean")
if s.get("force_density_export",False):
    if "thermal" in job:
        raise ValueError("Force-density export currently supports a single harmonic solve only")
    add('mo_smooth("off")')
    add(f'local fd=openfile("force_elements_{mode}.csv","w")')
    add('write(fd,"element,group,x_mm,y_mm,area_mm2,x1_mm,y1_mm,x2_mm,y2_mm,x3_mm,y3_mm,J_re_MA_m2,J_im_MA_m2,Bx_re_T,Bx_im_T,By_re_T,By_im_T\\n")')
    add('for el=1,mo_numelements() do')
    add('  local p1,p2,p3,xc,yc,ar,grp=mo_getelement(el)')
    add('  if (grp>=1 and grp<=3) or (grp>=11 and grp<=13) then')
    add('    local x1,y1=mo_getnode(p1);local x2,y2=mo_getnode(p2);local x3,y3=mo_getnode(p3)')
    add('    local A,Bx,By,Sig,E,Hx,Hy,Je,Js=mo_getpointvalues(xc,yc)')
    add('    local J=Je+Js')
    fmt="%d,%d,"+",".join(["%.12g"]*15)+"\\n"
    add(f'    write(fd,format("{fmt}",el,grp,xc,yc,ar,x1,y1,x2,y2,x3,y3,re(J),im(J),re(Bx),im(Bx),re(By),im(By)))')
    add('  end')
    add('end')
    add('closefile(fd)')
    # Independent FEMM block integrals of individual disconnected profiles.
    if shape=="four_angles":
        add(f'local fp=openfile("profile_forces_{mode}.csv","w")')
        add('write(fp,"phase,profile,area_m2,I_re_peak_A,I_im_peak_A,Fx_dc_N_per_m,Fy_dc_N_per_m,Fx_2f_re_N_per_m,Fx_2f_im_N_per_m,Fy_2f_re_N_per_m,Fy_2f_im_N_per_m\\n")')
        for k,(cx,cy) in enumerate(centers,1):
            for idx,(_,point) in enumerate(profiles,1):
                add('do')
                add(f'mo_clearblock();mo_selectblock({n(cx+point[0])},{n(cy+point[1])})')
                add('local ar=mo_blockintegral(5);local cur=mo_blockintegral(7)')
                add('local fx=mo_blockintegral(11);local fy=mo_blockintegral(12)')
                add('local fx2=mo_blockintegral(13);local fy2=mo_blockintegral(14)')
                add(f'write(fp,format("{k},{idx},%.12g,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g\\n",re(ar),re(cur),im(cur),re(fx),re(fy),re(fx2),im(fx2),re(fy2),im(fy2)))')
                add('end')
        add('closefile(fp)')
        add('mo_clearblock()')
add('mo_close()')
add('quit()')
a.outdir.mkdir(parents=True,exist_ok=True)
(a.outdir/f"case_{mode}.lua").write_text("\n".join(L)+"\n",encoding="utf-8")
(a.outdir/"job.json").write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding="utf-8")
print(f"Prepared {a.outdir / ('case_'+mode+'.lua')}")
