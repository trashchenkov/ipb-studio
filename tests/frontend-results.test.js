// Integration boundaries in the browser: imported coupled metadata must survive
// records, local storage, project serialization and a repeated calculation.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const IPBGeometry=require('../geometry_ui.js');
const electrothermal=require('../electrothermal.js'),thermal=require('../thermal.js');
const html=fs.readFileSync('index.html','utf8');
const copy=value=>JSON.parse(JSON.stringify(value));
function source(start,end){const a=html.indexOf(start),b=html.indexOf(end,a);assert(a>=0&&b>a,'Missing browser code boundary: '+start);return html.slice(a,b);}
function browserRecords(){
 const storage=new Map(),elements=new Map();
 const $=id=>{if(!elements.has(id))elements.set(id,{value:id==='projectName'?'Test project':'',textContent:''});return elements.get(id);};
 const context=vm.createContext({window:{IPBElectrothermal:electrothermal},IPBGeometry,copy,console,
  GKEYS:['conductor_outer_diameter_mm','conductor_wall_mm','shell_outer_diameter_mm','shell_wall_mm','phase_pitch_mm','display_length_m'],
  records:[],selectedId:null,notice:'',$,refreshSelects(){},workflowUpdated(){},
  localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v)}});
 vm.runInContext(source('function canonical(','let activePage=')+
  source('function geometryValidation(','function renderProjectRequests(')+
  source('function luaFromJob(','// Save fully specified results')+
  source('function normalizeResult(','for(const nav of '),context);
 return context;
}
async function fixture(settings={}){
 const job=JSON.parse(fs.readFileSync('femm/example_job.json','utf8'));
 job.thermal={...electrothermal.DEFAULT_SETTINGS,...settings};
 return electrothermal.solve(job,async actual=>({schema:'ipb-femm-result-v2',job:actual,result:{mode:actual.electrical.mode,regions:[...'ABC'].flatMap((phase,i)=>[
  {region:'main',phase,P_W_per_m:(120+10*i)*(1+actual.materials.alpha_per_K*(actual.materials.phase_temperatures_C[phase].conductor_C-20))},
  {region:'shell',phase,P_W_per_m:(40+5*i)*(1+actual.materials.alpha_per_K*(actual.materials.phase_temperatures_C[phase].shell_C-20))}
 ])}}));
}
test('coupled import, saved browser record and project envelope retain validated metadata',async()=>{
 const input=await fixture(),ctx=browserRecords();
 const rec=ctx.addRecord(input,'Coupled fixture');
 assert.deepEqual(copy(rec.thermal),input.result.thermal);
 assert.deepEqual(copy(rec.requested_job),input.requested_job);
 assert.deepEqual(copy(rec.job),input.job);
 assert.deepEqual(copy(ctx.recordAsResult(rec).result.thermal),input.result.thermal);
 const saved=JSON.parse(ctx.localStorage.getItem('ipb_studio_workspaces_v1'));
 assert.equal(saved.projects.length,1);assert.equal(saved.active,'initial');
 ctx.records.length=0;
 vm.runInContext("records=parseWorkspace(JSON.parse(localStorage.getItem('ipb_studio_workspaces_v1')).projects[0]).results",ctx);
 assert.equal(ctx.records.length,1);
 assert.deepEqual(copy(ctx.records[0].thermal),input.result.thermal);
 assert.deepEqual(copy(ctx.requestedJob(ctx.records[0])),input.requested_job);
 // The project importer uses this same serialized record envelope.
 const restored=ctx.normalizeResult(ctx.recordAsResult(copy(ctx.records[0])));
 assert.deepEqual(copy(restored.thermal),input.result.thermal);
 assert.deepEqual(copy(restored.requested_job),input.requested_job);
});
test('coupled result cannot silently lose its thermal evidence on import',async()=>{
 const input=await fixture(),ctx=browserRecords();
 const missing=copy(input);delete missing.result.thermal;
 assert.throws(()=>ctx.normalizeResult(missing),/metadata/);
 const corrupted=copy(input);corrupted.result.thermal.final_temperatures_C.B.shell_C+=1;
 assert.throws(()=>ctx.normalizeResult(corrupted),/mismatch/);
 const missingRequest=copy(input);delete missingRequest.requested_job;
 assert.throws(()=>ctx.normalizeResult(missingRequest));
});
test('matching includes thermal settings and phase temperatures, restoration uses requested job',async()=>{
 const input=await fixture(),ctx=browserRecords(),rec=ctx.addRecord(input,'Coupled');
 const nominal=copy(input.requested_job);delete nominal.thermal;
 assert.equal(ctx.recordMatches(rec,nominal),false);
 assert.equal(ctx.recordMatches(rec,input.requested_job),true);
 const changed=copy(input.requested_job);changed.thermal.h_out_W_m2K+=1;
 assert.equal(ctx.recordMatches(rec,changed),false);
 assert.notEqual(ctx.cfgKey(input.job),ctx.cfgKey(input.requested_job));
 const differentPhase=copy(input.job);differentPhase.materials.phase_temperatures_C.C.shell_C+=1;
 assert.notEqual(ctx.cfgKey(input.job),ctx.cfgKey(differentPhase));
});
test('static Lua rejects coupled jobs and uses each phase temperature for a single solve',async()=>{
 const input=await fixture(),ctx=browserRecords();
 assert.throws(()=>ctx.luaFromJob(input.job),/JSON.*GitHub Actions/);
 const single=copy(input.job);delete single.thermal;
 const lua=ctx.luaFromJob(single),m=single.materials;
 for(const phase of 'ABC')for(const [part,key] of [['conductor','conductor_C'],['shell','shell_C']]){
  const sigma=1/(m.rho20_ohm_m*(1+m.alpha_per_K*(m.phase_temperatures_C[phase][key]-20)))/1e6;
  assert(lua.includes('mi_addmaterial("Al_'+part+'_'+phase+'",1,1,0,0,'+sigma+')'));
  assert(lua.includes(',"Al_'+part+'_'+phase+'",'));
 }
});
function thermalBrowser(rec){
 const elements={},listeners={};
 const defaults={thermalAmbient:'25',thermalGapH:'5',thermalOutH:'10',thermalEc:'.3',thermalEsi:'.3',thermalEs:'.65',thermalConvection:'constant_h',thermalPressure:'1',thermalSolar:'0',thermalAbsorptivity:'.65',thermalSolarArea:'projected'};
 function element(id=''){return elements[id]??=(
  {id,_value:defaults[id]||'',get value(){return this._value},set value(v){this._value=String(v)},textContent:'',innerHTML:'',hidden:false,disabled:false,style:{},children:[],listeners:{},
   append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items},
   addEventListener(event,fn){this.listeners[event]=fn},focus(){},select(){}});}
 const context={window:{IPBThermal:thermal,IPBElectrothermal:electrothermal,IPBActiveResult:copy(rec)},
  document:{getElementById:element,createElement:()=>element('created-'+Math.random()),addEventListener:(type,fn)=>{listeners[type]=fn}},console};
 vm.runInNewContext(fs.readFileSync('thermal_ui.js','utf8'),context);
 return {context,elements,listeners};
}
test('thermal panel prepares original nominal job, clears stale JSON and preserves saved result',async()=>{
 const result=await fixture(),ctx=browserRecords(),rec=ctx.addRecord(result,'Coupled');
 const ui=thermalBrowser(rec),saved=copy(ui.context.window.IPBActiveResult.thermal);
 ui.elements.thermalPrepareCoupled.onclick();
 const prepared=JSON.parse(ui.elements.thermalJobJson.value);
 assert.deepEqual(prepared.materials.phase_temperatures_C,electrothermal.temperaturesFromJob(result.requested_job));
 assert.notDeepEqual(prepared.materials.phase_temperatures_C,result.job.materials.phase_temperatures_C);
 assert.equal(prepared.thermal.mode,'steady_coupled');
 ui.elements.thermalOutH.value='12';ui.elements.thermalOutH.listeners.input();
 assert.equal(ui.elements.thermalJobJson.value,'');assert.equal(ui.elements.thermalCopyCoupled.disabled,true);
 assert.deepEqual(copy(ui.context.window.IPBActiveResult.thermal),saved);
 assert.match(ui.elements.thermalStatus.textContent,/фиксированы/);
 ui.elements.thermalPrepareCoupled.onclick();
 assert.equal(JSON.parse(ui.elements.thermalJobJson.value).thermal.h_out_W_m2K,12);
});
test('thermal panel rejects fault heating even if a nominal form remains on screen',async()=>{
 const result=await fixture(),ctx=browserRecords(),rec=ctx.addRecord(result,'Fault copy');
 delete rec.thermal;delete rec.requested_job;delete rec.job.thermal;rec.job.fault_case={type:'harmonic_section'};
 const ui=thermalBrowser(rec);assert.equal(ui.elements.thermalPrepareCoupled.disabled,true);
 ui.elements.thermalPrepareCoupled.onclick();assert.equal(ui.elements.thermalJobJson.value,'');
 assert.match(ui.elements.thermalCoupledStatus.textContent,/только для номинального/);
});
function visibleText(element){return [element.textContent,...element.children.map(visibleText)].join(' ');}
test('outdoor cooling preset preserves the selected geometry and explicitly prepares natural convection and solar settings',async()=>{
 const input=await fixture(),rec=browserRecords().addRecord(input,'Legacy indoor'),ui=thermalBrowser(rec);
 const before=copy(ui.context.window.IPBActiveResult);
 assert.equal(ui.elements.thermalConvection.value,'constant_h');
 assert.equal(ui.elements.thermalSolar.value,'0');
 ui.elements.thermalAgrawalPreset.onclick();
 assert.equal(ui.elements.thermalConstantH.hidden,true);
 assert.equal(ui.elements.thermalNatural.hidden,false);
 ui.elements.thermalPrepareCoupled.onclick();
 const prepared=JSON.parse(ui.elements.thermalJobJson.value),s=prepared.thermal;
 assert.deepEqual(prepared.geometry,input.requested_job.geometry);
 assert.deepEqual(prepared.electrical,input.requested_job.electrical);
 assert.equal(s.convection_model,'agrawal_natural');assert.equal(s.pressure_factor,1);
 assert.equal(s.ambient_C,48);assert.equal(s.eps_conductor,.85);assert.equal(s.eps_shell_inner,1);assert.equal(s.eps_shell,.65);
 assert.equal(s.solar_irradiance_W_m2,1100);assert.equal(s.solar_absorptivity,.65);assert.equal(s.solar_area_model,'agrawal_half_circumference');
 assert.match(visibleText(ui.elements.thermalTable),/Солнце → оболочка/);
 assert.deepEqual(copy(ui.context.window.IPBActiveResult),before,'A preset must not modify the saved FEMM result');
 ui.elements.thermalSolarArea.value='projected';ui.elements.thermalSolarArea.listeners.change();
 assert.equal(ui.elements.thermalJobJson.value,'');assert.equal(ui.elements.thermalCopyCoupled.disabled,true);
 ui.elements.thermalPrepareCoupled.onclick();
 assert.equal(JSON.parse(ui.elements.thermalJobJson.value).thermal.solar_area_model,'projected');
 ui.elements.thermalRestoreSettings.onclick();
 assert.equal(ui.elements.thermalConvection.value,'constant_h');assert.equal(ui.elements.thermalSolar.value,'0');
 assert.equal(ui.elements.thermalConstantH.hidden,false);assert.equal(ui.elements.thermalNatural.hidden,true);
 assert.equal(ui.elements.thermalJobJson.value,'');
});
test('an outdoor result keeps its checked solar evidence across import, restoration and an edited estimate',async()=>{
 const settings={ambient_C:48,eps_conductor:.85,eps_shell_inner:1,eps_shell:.65,
  convection_model:'agrawal_natural',pressure_factor:1,solar_irradiance_W_m2:1100,solar_absorptivity:.65,solar_area_model:'agrawal_half_circumference'};
 const input=await fixture(settings),ctx=browserRecords(),rec=ctx.addRecord(input,'Outdoor synthetic fixture');
 const restored=ctx.normalizeResult(ctx.recordAsResult(rec));
 assert.deepEqual(copy(restored.thermal.history.at(-1).heat_balance_by_phase),input.result.thermal.history.at(-1).heat_balance_by_phase);
 const ui=thermalBrowser(rec),savedText=visibleText(ui.elements.thermalSaved);
 assert.match(savedText,/естественная конвекция по Агравалу/);
 assert.match(savedText,/Солнце → оболочка/);assert.match(savedText,/площадь πD\/2/);
 assert.equal(ui.elements.thermalSolar.value,'1100');assert.equal(ui.elements.thermalNatural.hidden,false);
 ui.elements.thermalSolar.value='0';ui.elements.thermalSolar.listeners.input();
 ui.elements.thermalPrepareCoupled.onclick();
 assert.equal(JSON.parse(ui.elements.thermalJobJson.value).thermal.solar_irradiance_W_m2,0);
 assert.equal(visibleText(ui.elements.thermalSaved),savedText,'Editing a quick estimate cannot alter saved heat-flow evidence');
 ui.elements.thermalRestoreSettings.onclick();assert.equal(ui.elements.thermalSolar.value,'1100');
});
function fullBrowser(saved){
 const elements={},storage=new Map(),downloads=[];
 const values={runShellMode:'bonded'};
 for(const match of html.matchAll(/<input\b[^>]*>/g)){
  const id=match[0].match(/\bid="([^"]+)"/),value=match[0].match(/\bvalue="([^"]+)"/);
  if(id&&value)values[id[1]]=value[1];
 }
 function element(id){return elements[id]??={id,_value:values[id]||'',get value(){return this._value},set value(v){this._value=String(v)},textContent:'',innerHTML:'',style:{},dataset:{},children:[],classList:{toggle(){}},addEventListener(){},append(...children){this.children.push(...children)},replaceChildren(...children){this.children=children},add(){},click(){},remove(){}};}
 if(saved)storage.set('ipb_studio_records_v2',JSON.stringify(saved));
 const context={window:{IPBElectrothermal:electrothermal},IPBGeometry,document:{getElementById:element,querySelectorAll:()=>[],querySelector:s=>element(s),createElement:tag=>element(tag+'-'+Math.random()),body:element('body')},
  localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v)},
  Option:function(text,value){this.text=text;this.value=value},renderParametric(){},setTimeout(){},console,
  fetch:async()=>({ok:true,json:async()=>({schema:'ipb-results-index-v1',runs:[]})}),
  Blob:class{constructor(parts){this.parts=parts}},URL:{createObjectURL(blob){downloads.push(blob.parts.join(''));return 'blob:test'},revokeObjectURL(){}},
  alert(message){throw Error(message)}};
 const app=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].find(m=>m[1].includes('function normalizeResult('))[1];
 vm.runInNewContext(app,context);
 return {elements,downloads,context};
}
test('full page restores a coupled project and exports the original job without dropping metadata',async()=>{
 const result=await fixture(),record=browserRecords().addRecord(result,'Restorable coupled');
 const browser=fullBrowser([record]);
 browser.elements.exportProject.onclick();
 const first=JSON.parse(browser.downloads.at(-1));
 assert.deepEqual(first.results[0].thermal,result.result.thermal);
 assert.deepEqual(first.results[0].requested_job,result.requested_job);
 first.construction=result.requested_job;
 const target={files:[{text:async()=>JSON.stringify(first)}],value:'fixture.json'};
 await browser.elements.importProject.onchange({target});
 assert.equal(target.value,'');assert.equal(browser.elements.exportLua.disabled,true);
 browser.elements.exportJob.onclick();
 const reexported=JSON.parse(browser.downloads.at(-1));
 assert.deepEqual(reexported,result.requested_job);
 browser.elements.exportProject.onclick();
 const second=JSON.parse(browser.downloads.at(-1));
 assert.deepEqual(second.results[0].thermal,result.result.thermal);
 assert.deepEqual(second.results[0].requested_job,result.requested_job);
 browser.elements.singlePassJob.onclick();browser.elements.exportJob.onclick();
 assert.equal(JSON.parse(browser.downloads.at(-1)).thermal,undefined);
 assert.equal(browser.elements.exportLua.disabled,false);
});
test('restored fault keeps explicit phasors and locks the nominal scalar current until mode reset',async()=>{
 const fault=JSON.parse(fs.readFileSync('femm/fault_smoke_job.json','utf8')),browser=fullBrowser();
 await browser.elements.importProject.onchange({target:{files:[{text:async()=>JSON.stringify({schema:'ipb-studio-project-v2',construction:fault,results:[]})}],value:'fault.json'}});
 assert.equal(browser.elements.currentA.disabled,true);
 browser.elements.currentA.value='30000';
 browser.elements.exportJob.onclick();
 const restored=JSON.parse(browser.downloads.at(-1));
 assert.equal(restored.electrical.phase_current_rms_A,20000);
 assert.deepEqual(restored.electrical.fault_phasors_rms_A,fault.electrical.fault_phasors_rms_A);
 browser.elements.singlePassJob.onclick();
 assert.equal(browser.elements.currentA.disabled,false);
 browser.elements.currentA.value='30000';browser.elements.exportJob.onclick();
 const nominal=JSON.parse(browser.downloads.at(-1));
 assert.equal(nominal.electrical.phase_current_rms_A,30000);
 assert.equal(nominal.electrical.fault_phasors_rms_A,undefined);
 assert.equal(nominal.fault_case,undefined);
});

test('four angles and arbitrary phase centers survive project restore and job export',async()=>{
 const job=JSON.parse(fs.readFileSync('femm/four_angles_job.json','utf8')),browser=fullBrowser();
 job.geometry.phase_centers_mm=IPBGeometry.layout('triangle',job.geometry.phase_pitch_mm);
 await browser.elements.importProject.onchange({target:{files:[{text:async()=>JSON.stringify({schema:'ipb-studio-project-v2',construction:job,results:[]})}],value:'angles.json'}});
 assert.equal(browser.elements.mShape.value,'four_angles');
 assert.equal(browser.elements.mLayout.value,'custom');
 assert.equal(browser.elements.exportLua.disabled,true);
 browser.elements.exportJob.onclick();
 assert.deepEqual(JSON.parse(browser.downloads.at(-1)),job);
 const ctx=browserRecords(),other=copy(job);other.geometry.conductor_gap_x_mm+=1;
 assert.notEqual(ctx.cfgKey(job),ctx.cfgKey(other));
 other.geometry=copy(job.geometry);other.geometry.phase_centers_mm[2][1]+=1;
 assert.notEqual(ctx.cfgKey(job),ctx.cfgKey(other));
 assert.deepEqual(IPBGeometry.errors(job.geometry),[]);
 assert.equal(IPBGeometry.profiles(job.geometry).length,4);
});

test('distributed job export preserves arbitrary geometry and rejects old coupled/fault inputs',()=>{
 const b=fullBrowser([]),e=b.elements;
 // Browser fixture has no select default processing.
 e.distGapModel.value='effective_k';
 e.mShape.value='four_angles';e.mLayout.value='triangle';
 e.exportDistributedJob.onclick();
 const request=JSON.parse(b.downloads.at(-1));
 assert.equal(request.schema,'ipb-distributed-thermal-job-v1');
 assert.equal(request.electromagnetic_job.geometry.conductor_shape,'four_angles');
 assert.equal(request.electromagnetic_job.geometry.phase_centers_mm.length,3);
 assert.equal(request.thermal.gap_k_W_mK,.5);
 const before=b.downloads.length;
 e.distGapModel.value='agrawal_circular';e.exportDistributedJob.onclick();
 assert.equal(b.downloads.length,before);
 assert.match(e.distributedStatus.textContent,/только для круглого/);
 assert.equal(e.distributedJson.value,'');
});

test('independent material and density controls restore/export without modifying old jobs',async()=>{
 const original=JSON.parse(fs.readFileSync('femm/parameter_cases/small-bonded-mixed-shell.json','utf8')),b=fullBrowser();
 await b.elements.importProject.onchange({target:{files:[{text:async()=>JSON.stringify({schema:'ipb-studio-project-v2',construction:original,results:[]})}],value:'mixed.json'}});
 const e=b.elements;
 assert.equal(e.shellMaterialMode.value,'separate');
 assert.equal(Number(e.shellRho.value),1.724e-8);
 assert.equal(Number(e.shellAlpha.value),.00393);
 assert.equal(Number(e.shellDensity.value),8960);
 e.exportJob.onclick();
 assert.deepEqual(JSON.parse(b.downloads.at(-1)),original);
 const ctx=browserRecords(),lua=ctx.luaFromJob(original);
 const sigma=1/(1.724e-8*(1+.00393*(original.materials.shell_C-20)))/1e6;
 assert(lua.includes('mi_addmaterial("Al_shell_A",1,1,0,0,'+sigma+')'));
 const legacy=copy(original);delete legacy.materials.shell_rho20_ohm_m;delete legacy.materials.shell_alpha_per_K;
 assert.notEqual(ctx.cfgKey(legacy),ctx.cfgKey(original));
 e.shellMaterialMode.value='shared';
 e.exportJob.onclick();
 assert.deepEqual(JSON.parse(b.downloads.at(-1)),legacy);
 const half=copy(original);delete half.materials.shell_alpha_per_K;
 assert(ctx.validate(half).length>0);
});

test('network job uses current geometry and distinct materials with explicit physical lengths',()=>{
 const b=fullBrowser([]),e=b.elements;
 e.mShape.value='four_angles';e.mLayout.value='triangle';e.shellMaterialMode.value='separate';
 e.shellRho.value='1.724e-8';e.shellAlpha.value='.00393';
 e.networkLengths.value='[20,80]';e.networkLinks.value='[[0,10,20],[10,10,10],[20,10,0]]';
 e.exportNetworkJob.onclick();
 const r=JSON.parse(b.downloads.at(-1));
 assert.equal(r.schema,'ipb-shell-network-job-v1');
 assert.equal(r.electromagnetic_job.geometry.conductor_shape,'four_angles');
 assert.equal(r.electromagnetic_job.materials.shell_rho20_ohm_m,1.724e-8);
 assert.deepEqual(r.lengths_m,[20,80]);assert.equal(r.links_microohm.length,3);
 const before=b.downloads.length;
 e.networkLinks.value='[[0,0,0]]';e.exportNetworkJob.onclick();
 assert.equal(b.downloads.length,before);assert.equal(e.networkJson.value,'');
});

test('restoring all three extended job schemas preserves exact request and advanced settings',async()=>{
 for(const [name,button,field] of [
  ['femm/network_cases/circular-custom.json','exportNetworkJob','networkJson'],
  ['femm/return_network_cases/angles-one-attachment.json','exportReturnNetworkJob','networkJson'],
  ['femm/distributed_cases/four-angles-mixed.json','exportDistributedJob','distributedJson']]){
  const request=JSON.parse(fs.readFileSync(name,'utf8')),b=fullBrowser([]),e=b.elements;
  if(request.thermal)request.thermal={...request.thermal,cavity_k_W_mK:.03,temperature_tolerance_K:.07,max_iterations:16,relaxation:.65};
  await e.importCalculationJob.onchange({target:{files:[{text:async()=>JSON.stringify(request)}],value:name}});
  assert.match(e.restoreCalculationStatus.textContent,/восстановлено/);
  e[button].onclick();assert.deepEqual(JSON.parse(e[field].value),request);
 }
});

test('unified preparation routes restored extended requests to the same exact JSON',async()=>{
 for(const name of ['femm/parameter_cases/custom-centers.json','femm/distributed_cases/four-angles-mixed.json','femm/network_cases/circular-custom.json','femm/return_network_cases/angles-one-attachment.json']){
  const request=JSON.parse(fs.readFileSync(name,'utf8')),b=fullBrowser([]),e=b.elements;
  await e.importCalculationJob.onchange({target:{files:[{text:async()=>JSON.stringify(request)}],value:name}});
  assert.match(e.restoreCalculationStatus.textContent,/восстановлено/);
  assert.deepEqual(JSON.parse(e.githubJobJson.value),request);
  assert.equal(e.unifiedKind.value,request.schema==='ipb-femm-job-v1'?'femm':request.schema==='ipb-distributed-thermal-job-v1'?'distributed':'network');
 }
});

test('comparison identifies shell modes and complex fault phasors',()=>{
 const ctx=browserRecords(),a=JSON.parse(fs.readFileSync('femm/fault_smoke_job.json','utf8')),b=copy(a);
 b.electrical.mode='isolated';
 assert.deepEqual(copy(ctx.comparisonDifferences(a,b)),['схема оболочек']);
 b.electrical.fault_phasors_rms_A=[{re:0,im:20000},{re:0,im:-20000},{re:0,im:0}];
 assert.deepEqual(copy(ctx.comparisonDifferences(a,b)),['схема оболочек','фазоры аварийных токов']);
});
test('untraceable embedded results are never registered',()=>{
 assert(!html.includes('id="rawData"'),'The unused embedded field payload must not be shipped');
 const b=fullBrowser([]);
 b.elements.exportProject.onclick();
 assert.equal(JSON.parse(b.downloads.at(-1)).results.length,0);
 assert(!html.includes("makeRecord('builtin-"));
});
