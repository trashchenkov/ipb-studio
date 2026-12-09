-- FEMM 4.2: generated from checked IPB Studio job.
-- Currents are PEAK phasors; losses W per metre.
newdocument(0)
mi_probdef(50,"millimeters","planar",1e-8,1000,30)
mi_addmaterial("Air",1,1,0,0,0)
mi_addmaterial("Conductor_A",1,1,0,0,26.0413153802)
mi_addmaterial("Shell_A",1,1,0,0,26.836408741)
mi_addmaterial("Conductor_B",1,1,0,0,26.0413153802)
mi_addmaterial("Shell_B",1,1,0,0,26.836408741)
mi_addmaterial("Conductor_C",1,1,0,0,26.0413153802)
mi_addmaterial("Shell_C",1,1,0,0,26.836408741)
mi_addboundprop("A0",0,0,0,0,0,0,0,0,0)
mi_addcircprop("phase_1",(28284.2712475+I*(0)),1)
mi_addcircprop("phase_2",(-14142.1356237+I*(-24494.8974278)),1)
mi_addcircprop("phase_3",(-14142.1356237+I*(24494.8974278)),1)
-- Idealized shells cross-bonded at both ends: one parallel 0 A circuit; not ground impedance.
mi_addcircprop("bonded_shells",0,0)
function circle(cx,cy,rad,bc)
  local px={cx+rad,cx,cx-rad,cx}; local py={cy,cy+rad,cy,cy-rad}
  for k=1,4 do mi_addnode(px[k],py[k]) end
  for k=1,4 do
    local q=mod(k,4)+1
    mi_addarc(px[k],py[k],px[q],py[q],90,3)
    if bc~="" then
      local angle=(k-0.5)*pi/2
      mi_selectarcsegment(cx+rad*cos(angle),cy+rad*sin(angle))
      mi_setarcsegmentprop(3,bc,0,0)
      mi_clearselected()
    end
  end
end
function label(x,y,material,circuit,group,h)
  mi_addblocklabel(x,y);mi_selectlabel(x,y)
  mi_setblockprop(material,0,h,circuit,0,group,1)
  mi_clearselected()
end
circle(0,0,12000,"A0")
label(0,3500,"Air","<None>",0,250)
circle(-1727.2,0,464.82,"")
circle(-1727.2,0,475.742,"")
circle(-1727.2,0,742.442,"")
circle(-1727.2,0,749.3,"")
label(-1727.2,0,"Air","<None>",0,35)
label(-1256.919,0,"Conductor_A","phase_1",1,2)
label(-1118.108,0,"Air","<None>",0,45)
label(-981.329,0,"Shell_A","bonded_shells",11,2)
circle(0,0,464.82,"")
circle(0,0,475.742,"")
circle(0,0,742.442,"")
circle(0,0,749.3,"")
label(0,0,"Air","<None>",0,35)
label(470.281,0,"Conductor_B","phase_2",2,2)
label(609.092,0,"Air","<None>",0,45)
label(745.871,0,"Shell_B","bonded_shells",12,2)
circle(1727.2,0,464.82,"")
circle(1727.2,0,475.742,"")
circle(1727.2,0,742.442,"")
circle(1727.2,0,749.3,"")
label(1727.2,0,"Air","<None>",0,35)
label(2197.481,0,"Conductor_C","phase_3",3,2)
label(2336.292,0,"Air","<None>",0,45)
label(2473.071,0,"Shell_C","bonded_shells",13,2)
mi_saveas("case_bonded.fem")
mi_analyze(1)
mi_loadsolution()
local out=openfile("results_bonded.csv","w")
write(out,"region,phase,I_re_peak_A,I_im_peak_A,P_W_per_m,area_m2\n")
for k=1,3 do
  mo_clearblock();mo_groupselectblock(k)
  local cur=mo_blockintegral(7);local loss=mo_blockintegral(4);local area=mo_blockintegral(5)
  write(out,format("main,%d,%.10g,%.10g,%.10g,%.10g\n",k,re(cur),im(cur),re(loss),re(area)))
  mo_clearblock();mo_groupselectblock(k+10)
  cur=mo_blockintegral(7);loss=mo_blockintegral(4);area=mo_blockintegral(5)
  write(out,format("shell,%d,%.10g,%.10g,%.10g,%.10g\n",k,re(cur),im(cur),re(loss),re(area)))
end
closefile(out)
local circ=openfile("circuits_bonded.csv","w")
write(circ,"circuit,I_re_peak_A,I_im_peak_A,V_re_V,V_im_V,flux_re,flux_im\n")
local ci,cv,cf=mo_getcircuitproperties("bonded_shells")
write(circ,format("bonded_shells,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\n",re(ci),im(ci),re(cv),im(cv),re(cf),im(cf)))
local ci,cv,cf=mo_getcircuitproperties("phase_1")
write(circ,format("phase_1,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\n",re(ci),im(ci),re(cv),im(cv),re(cf),im(cf)))
local ci,cv,cf=mo_getcircuitproperties("phase_2")
write(circ,format("phase_2,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\n",re(ci),im(ci),re(cv),im(cv),re(cf),im(cf)))
local ci,cv,cf=mo_getcircuitproperties("phase_3")
write(circ,format("phase_3,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\n",re(ci),im(ci),re(cv),im(cv),re(cf),im(cf)))
closefile(circ)
local force=openfile("forces_bonded.csv","w")
write(force,"region,phase,Fx_dc_N_per_m,Fy_dc_N_per_m,Fx_2f_re_N_per_m,Fx_2f_im_N_per_m,Fy_2f_re_N_per_m,Fy_2f_im_N_per_m,Fx_wst_dc_N_per_m,Fy_wst_dc_N_per_m,Fx_wst_2f_re_N_per_m,Fx_wst_2f_im_N_per_m,Fy_wst_2f_re_N_per_m,Fy_wst_2f_im_N_per_m\n")
for typ=1,2 do
  for k=1,3 do
    local group=k;if typ==2 then group=k+10 end
    mo_clearblock();mo_groupselectblock(group)
    local fx=mo_blockintegral(11);local fy=mo_blockintegral(12)
    local fx2=mo_blockintegral(13);local fy2=mo_blockintegral(14)
    local wfx=mo_blockintegral(18);local wfy=mo_blockintegral(19)
    local wfx2=mo_blockintegral(20);local wfy2=mo_blockintegral(21)
    local region="main";if typ==2 then region="shell" end
    write(force,format("%s,%d,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\n",region,k,re(fx),re(fy),re(fx2),im(fx2),re(fy2),im(fy2),re(wfx),re(wfy),re(wfx2),im(wfx2),re(wfy2),im(wfy2)))
  end
end
closefile(force)
local fld=openfile("field_bonded.csv","w")
write(fld,"x_mm,y_mm,Bx_re_T,Bx_im_T,By_re_T,By_im_T\n")
for iy=0,60 do
  for ix=0,120 do
    local xx=-3500+ix*7000/120
    local yy=-1750+iy*3500/60
    local A,Bx,By=mo_getpointvalues(xx,yy)
    write(fld,format("%.8g,%.8g,%.10g,%.10g,%.10g,%.10g\n",xx,yy,re(Bx),im(Bx),re(By),im(By)))
  end
end
closefile(fld)
mo_close()
quit()
