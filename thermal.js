/*
 * Coaxial conductor/enclosure steady thermal balance, 1 metre of busduct.
 * Losses are fixed inputs from a separately performed FEMM harmonic solve.
 * This module solves fixed electrical losses; electrothermal.js supplies the
 * outer temperature/resistivity iteration. Optional Agrawal natural convection
 * and solar absorption do not add airflow, axial conduction, supports,
 * interaction between adjacent enclosures, or convection inside a closed tube.
 */
(function(root,factory){
 const api=factory();
 if(typeof module==='object'&&module.exports)module.exports=api;
 if(root)root.IPBThermal=api;
})(typeof globalThis==='object'?globalThis:this,function(){
'use strict';
const SB=5.670374419e-8;
const K0=273.15;
const INCH_M=.0254;
function boundedRoot(fun,low,high){
 let fa=fun(low),fb=fun(high);
 if(!Number.isFinite(fa)||!Number.isFinite(fb)||fa>1e-8||fb<0)throw Error('Не найдено физически допустимое стационарное решение в выбранном температурном диапазоне (до 600 °C)');
 for(let i=0;i<100;i++){
   const mid=(low+high)/2,fm=fun(mid);
   if(!Number.isFinite(fm))throw Error('Невычислимая тепловая мощность');
   if(fm>0)high=mid;else low=mid;
 }
 return (high+low)/2;
}
function prepare(x){
 if(x===null||typeof x!=='object'||Array.isArray(x))throw Error('Ожидаются тепловые параметры');
 const keys=['conductor_d_mm','shell_d_mm','shell_wall_mm','ambient_C','eps_conductor','eps_shell'];
 for(const name of keys){if(!Number.isFinite(x[name]))throw Error('Некорректный тепловой параметр '+name);}
 const rc=x.conductor_d_mm/2000,rs=x.shell_d_mm/2000,rsi=rs-x.shell_wall_mm/1000;
 if(!(rc>0&&rc<rsi&&rsi<rs))throw Error('Неверная геометрия коаксиального зазора');
 const Tamb=x.ambient_C;
 if(Tamb<=-K0||Tamb>=200)throw Error('Неверная температура окружающей среды');
 const convection=x.convection_model===undefined?'constant_h':x.convection_model;
 if(!['constant_h','agrawal_natural'].includes(convection))throw Error('Неизвестная модель конвекции');
 for(const key of ['h_gap_W_m2K','h_out_W_m2K']){
  if(convection==='constant_h'||x[key]!==undefined){
   if(!Number.isFinite(x[key])||x[key]<=0)throw Error('Коэффициенты теплоотдачи должны быть положительными');
  }
 }
 const pressure=x.pressure_factor===undefined?1:x.pressure_factor;
 if(!Number.isFinite(pressure)||pressure<=0)throw Error('Коэффициент давления должен быть положительным');
 const irradiance=x.solar_irradiance_W_m2===undefined?0:x.solar_irradiance_W_m2;
 const absorptivity=x.solar_absorptivity===undefined?.65:x.solar_absorptivity;
 if(!Number.isFinite(irradiance)||irradiance<0)throw Error('Солнечное облучение должно быть неотрицательным');
 if(!Number.isFinite(absorptivity)||absorptivity<0||absorptivity>1)throw Error('Поглощение солнечного излучения должно быть в [0,1]');
 const solarAreaModel=x.solar_area_model===undefined?'projected':x.solar_area_model;
 if(!['projected','agrawal_half_circumference'].includes(solarAreaModel))throw Error('Неизвестная модель облучённой площади');
 const ec=x.eps_conductor,es=x.eps_shell;
 // Legacy jobs use one emissivity for both faces. Prefer a separately measured inner-face value.
 const esi=x.eps_shell_inner===undefined?es:x.eps_shell_inner;
 if(!(ec>0&&ec<=1&&es>0&&es<=1&&Number.isFinite(esi)&&esi>0&&esi<=1))
  throw Error('Излучательная способность должна быть в (0,1]');
 const perimeterC=2*Math.PI*rc,perimeterS=2*Math.PI*rs;
 const radiationDenominator=1/ec+(rc/rsi)*(1/esi-1);
 const solarArea=solarAreaModel==='projected'?2*rs:perimeterS/2;
 const solarGain=absorptivity*irradiance*solarArea;
 if(!Number.isFinite(solarGain))throw Error('Невычислимая мощность солнечного нагрева');
 return {Tamb,rc,rs,perimeterC,perimeterS,radiationDenominator,ec,es,esi,
  convection,pressure,irradiance,absorptivity,solarAreaModel,solarArea,solarGain,
  hGap:x.h_gap_W_m2K,hOut:x.h_out_W_m2K};
}
function effectiveH(v,diameterM,deltaT,constantH){
 if(v.convection==='constant_h')return constantH;
 // Agrawal Q=.0022*A[in²/ft]*sqrt(p)*|dT|^1.25/D[in]^0.25.
 // A[in²/ft]/.3048 = perimeter[m]/.0254², giving h in W/(m² K).
 // h(0)=0 and multiplying by signed dT keeps reverse heat flow physical.
 return (.0022/(INCH_M**2))*Math.sqrt(v.pressure)*Math.abs(deltaT)**.25/(diameterM/INCH_M)**.25;
}
function flows(v,Tc,Ts){
 const gapDelta=Tc-Ts,outerDelta=Ts-v.Tamb;
 const hGap=effectiveH(v,2*v.rc,gapDelta,v.hGap);
 const hOut=effectiveH(v,2*v.rs,outerDelta,v.hOut);
 const gapConvDensity=hGap*gapDelta;
 const gapRadDensity=SB*((Tc+K0)**4-(Ts+K0)**4)/v.radiationDenominator;
 const outerConvDensity=hOut*outerDelta;
 const outerRadDensity=v.es*SB*((Ts+K0)**4-(v.Tamb+K0)**4);
 // Preserve the original order of operations for legacy constant-h solves.
 const values={
  gap_transfer_W_per_m:v.perimeterC*(gapConvDensity+gapRadDensity),
  outer_transfer_W_per_m:v.perimeterS*(outerConvDensity+outerRadDensity),
  gap_convection_W_per_m:v.perimeterC*gapConvDensity,
  gap_radiation_W_per_m:v.perimeterC*gapRadDensity,
  outer_convection_W_per_m:v.perimeterS*outerConvDensity,
  outer_radiation_W_per_m:v.perimeterS*outerRadDensity,
  solar_gain_W_per_m:v.solarGain,
  solar_exposed_area_m2_per_m:v.solarArea,
  h_gap_effective_W_m2K:hGap,h_out_effective_W_m2K:hOut
 };
 if(Object.values(values).some(value=>!Number.isFinite(value)))throw Error('Невычислимая тепловая мощность');
 return {...values,convection_model:v.convection,solar_area_model:v.solarAreaModel,
  radiation_model:'gray_coaxial',emissivity_shell_inner_used:v.esi,emissivity_shell_outer_used:v.es};
}
function heatFlows(x,T_conductor_C,T_shell_C){
 const v=prepare(x);
 for(const temperature of [T_conductor_C,T_shell_C]){
  if(!Number.isFinite(temperature)||temperature<=-K0)throw Error('Некорректная температура для расчёта тепловых потоков');
 }
 return flows(v,T_conductor_C,T_shell_C);
}
function solve(x){
 const v=prepare(x),Pc=x.P_conductor_W_per_m,Ps=x.P_shell_W_per_m;
 if(!Number.isFinite(Pc)||!Number.isFinite(Ps))throw Error('Некорректные электрические потери');
 if(Pc<0||Ps<0)throw Error('Потери не могут быть отрицательными');
 const Tamb=v.Tamb;
 const T_shell=boundedRoot(Ts=>flows(v,Ts,Ts).outer_transfer_W_per_m-Pc-Ps-v.solarGain,Tamb,600);
 const T_conductor=boundedRoot(Tc=>flows(v,Tc,T_shell).gap_transfer_W_per_m-Pc,T_shell,600);
 const f=flows(v,T_conductor,T_shell);
 const limit=Math.max(T_conductor,T_shell);
 return {T_conductor_C:T_conductor,T_shell_C:T_shell,T_ambient_C:Tamb,
  conductor_rise_K:T_conductor-Tamb,shell_rise_K:T_shell-Tamb,
  ...f,
  conductor_energy_residual_W_per_m:Pc-f.gap_transfer_W_per_m,
  shell_energy_residual_W_per_m:Ps+f.gap_transfer_W_per_m+v.solarGain-f.outer_transfer_W_per_m,
  validity:limit>200?'HIGH_TEMPERATURE_EXTRAPOLATION':'ILLUSTRATIVE',
  model:v.convection==='constant_h'&&v.solarGain===0?
   '2-node steady coaxial convection+radiation; constant losses; independent phases':
   '2-node steady coaxial convection+radiation+solar; fixed electrical losses; independent phases',
  notes:v.convection==='constant_h'&&v.solarGain===0?
   'The h coefficients, emissivities and FEMM assumed temperatures are not iteratively coupled.':
   'Solar absorption enters the shell only. No convection inside the closed conductor; the Agrawal gap correlation is an explicit approximation. Electrical losses are fixed within this heat solve.'};
}
return {solve,heatFlows};
});
