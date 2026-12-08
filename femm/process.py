#!/usr/bin/env python3
"""Validate FEMM output and create an importable IPB Studio result JSON."""
import argparse,csv,json,math
from pathlib import Path
from shell_currents import prescribed_currents, return_config
from material_properties import validate_materials

def check_field(saved_field,field):
    # The RMS map is derived from four squared CSV components. Python/platform
    # arithmetic can differ in its last bits; grid metadata and raw quantities
    # still require exact equality. ULPs avoid an absolute tolerance near zero.
    if not isinstance(saved_field,dict) or {k:v for k,v in saved_field.items() if k!='values'}!={k:v for k,v in field.items() if k!='values'}:
        raise ValueError('Saved result field metadata does not match raw FEMM output')
    saved_values=saved_field.get('values')
    if not isinstance(saved_values,list) or len(saved_values)!=len(field['values']):
        raise ValueError('Saved result field values do not match raw FEMM output')
    for index,(observed,recomputed) in enumerate(zip(saved_values,field['values'])):
        matches=False
        if type(observed) in (int,float):
            try:
                matches=(math.isfinite(observed) and observed>=0 and
                         abs(observed-recomputed)<=4*max(math.ulp(observed),math.ulp(recomputed)))
            except OverflowError:
                pass
        if not matches:
            raise ValueError(f'Saved result field value {index} does not match raw FEMM output')

p=argparse.ArgumentParser()
p.add_argument('--dir',type=Path,required=True)
p.add_argument('--check-only',action='store_true',help='Recheck saved JSON against raw FEMM files without replacing coupled metadata')
p.add_argument('--historical-run',type=int,choices=[45641343638],help='Replay the explicitly allowlisted pre-WST archive; requires --check-only')
args=p.parse_args()
if args.historical_run and not args.check_only:p.error('--historical-run requires --check-only')
base=args.dir
job=json.loads((base/'job.json').read_text(encoding='utf-8'))
legacy=None
if args.historical_run:
    archived=Path(__file__).resolve().parents[1]/'results'/f'run-{args.historical_run}.json'
    legacy=json.loads(archived.read_text(encoding='utf-8'))
    saved=json.loads((base/'ipb_result.json').read_text(encoding='utf-8'))
    assert legacy['provenance']['workflow_run_id']==args.historical_run
    assert job==legacy['job'] and all(saved.get(k)==legacy[k] for k in ('schema','job','result')), 'Historical archive identity mismatch'
    check_field(saved.get('field'),legacy['field'])
validate_materials(job['materials'])
mode=job['electrical']['mode']
shell_targets=prescribed_currents(job)
ret=return_config(job)
expected_regions={(a,b) for a in ("main","shell") for b in "ABC"} | ({("return","G")} if ret else set())
regions_file=base/f'results_{mode}.csv'
field_file=base/f'field_{mode}.csv'
if not regions_file.exists() or not field_file.exists():
    raise SystemExit('FEMM output missing: '+str([x.name for x in (regions_file,field_file) if not x.exists()]))
with regions_file.open(newline='',encoding='utf-8-sig') as f:
    raw=list(csv.DictReader(f))
assert len(raw)==len(expected_regions),'Unexpected number of metal regions'
regions=[]
for row in raw:
    typ=row['region'];ph='ABCG'[int(row['phase'])-1]
    out={'region':typ,'phase':ph}
    for name in ('I_re_peak_A','I_im_peak_A','P_W_per_m','area_m2'):
        out[name]=float(row[name] if name in row else row['area_mm2'] if name=='area_m2' else row[name])
        assert math.isfinite(out[name]),name
    assert out['P_W_per_m']>=0 and out['area_m2']>0
    out['area_mm2']=out.pop('area_m2')*1000000  # Convert FEMM mo_blockintegral(5) m² to mm²
    regions.append(out)
assert {(r['region'],r['phase']) for r in regions}==expected_regions
expected=job['electrical']['phase_current_rms_A']
fault_phasors=job['electrical'].get('fault_phasors_rms_A')
if fault_phasors:
    assert len(fault_phasors)==3 and job.get('fault_case',{}).get('type')=='harmonic_section'
    expected_by_phase=[complex(float(v['re']),float(v['im'])) for v in fault_phasors]
else:
    expected_by_phase=[expected*complex(math.cos(math.radians(a)),math.sin(math.radians(a))) for a in (0,-120,120)]
for r in regions:
    if r['region']=='main':
        ph='ABC'.index(r['phase'])
        observed=complex(r['I_re_peak_A'],r['I_im_peak_A'])/math.sqrt(2)
        target=expected_by_phase[ph]
        assert abs(observed-target)<=max(10,abs(target)*.01), f'Phase {r["phase"]} current phasor mismatch'
expected=max(abs(v) for v in expected_by_phase)
# Check prescribed net currents and complete return closure.
shells=[r for r in regions if r['region']=='shell']
def rms_current(r):return complex(r['I_re_peak_A'],r['I_im_peak_A'])/math.sqrt(2)
if ret:
    ret_row=next(r for r in regions if r['region']=='return')
    G=rms_current(ret_row)
    assert abs(ret_row['area_mm2']/(math.pi*ret['radius_mm']**2)-1)<.002
    assert abs(sum(rms_current(r) for r in shells)+G)<.2,'Unbalanced shell and return currents'
    if mode=='floating_return':
        assert abs(G)<.05,'Open return circuit carries net current'
    if mode=='prescribed_return':
        assert abs(G+sum(shell_targets))<=max(.05,abs(sum(shell_targets))*1e-5)
if mode in ('bonded','floating_return'):
    assert abs(sum(rms_current(r) for r in shells))<expected*.02
elif mode=='isolated':
    for r in shells:assert abs(rms_current(r))<expected*.02
elif mode in ('prescribed_shells','prescribed_return'):
    for r in shells:
        target=shell_targets['ABC'.index(r['phase'])]
        assert abs(rms_current(r)-target)<=max(.05,abs(target)*1e-5),'Prescribed shell current mismatch'
    if not ret:assert abs(sum(rms_current(r) for r in shells))<.15
# Explicit diagnostics for parallel circuit connection; old jobs may lack file.
circ_path=base/f'circuits_{mode}.csv'
circuit_properties=[]
if circ_path.exists():
    with circ_path.open(newline='',encoding='utf-8-sig') as f:
        circuit_properties=list(csv.DictReader(f))
    expected_names=({'bonded_return'} if mode=='bonded_return' else {'bonded_shells'} if mode in ('bonded','floating_return') else {f"{'prescribed' if mode in ('prescribed_shells','prescribed_return') else 'isolated'}_shell_{i}" for i in range(1,4)})
    if ret and mode!='bonded_return':expected_names.add('return_wire')
    expected_names.update({f'phase_{i}' for i in range(1,4)})
    assert {r['circuit'] for r in circuit_properties}==expected_names,'Circuit properties missing'
    for r in circuit_properties:
        for key in ('I_re_peak_A','I_im_peak_A','V_re_V','V_im_V','flux_re','flux_im'):
            r[key]=float(r[key])
            assert math.isfinite(r[key]),'Bad FEMM circuit property: '+key
    for r in circuit_properties:
        if r['circuit'].startswith(('bonded_shells','bonded_return','isolated_shell')):
            shell_total=math.hypot(r['I_re_peak_A'],r['I_im_peak_A'])
            assert shell_total < max(1.0,expected)*0.02,'Unexpected nonzero imposed shell circuit current'
        elif r['circuit'].startswith('prescribed_shell_'):
            target=shell_targets[int(r['circuit'].rsplit('_',1)[1])-1]
            actual=complex(r['I_re_peak_A'],r['I_im_peak_A'])/math.sqrt(2)
            assert abs(actual-target)<=max(.05,abs(target)*1e-5),'Prescribed shell circuit current mismatch'
        elif r['circuit']=='return_wire':
            target=-sum(shell_targets) if mode=='prescribed_return' else 0j
            assert abs(rms_current(r)-target)<=max(.05,abs(target)*1e-5),'Return circuit mismatch'
elif ret or mode=='prescribed_shells' or (job.get('fault_case',{}).get('type')=='harmonic_section' and job.get('require_circuit_diagnostics')):
    raise AssertionError('Shell circuit diagnostics missing')
# FEMM force units N/m for 1 metre planar depth.
forces_file=base/f'forces_{mode}.csv'
forces=[]
if forces_file.exists():
    with forces_file.open(newline='',encoding='utf-8-sig') as f:
        ff=list(csv.DictReader(f))
    assert len(ff)==len(expected_regions), 'Unexpected number of force regions'
    for row in ff:
        item={'region':row['region'],'phase':'ABCG'[int(row['phase'])-1]}
        assert (item['region'],item['phase']) in expected_regions
        base_cols=('Fx_dc_N_per_m','Fy_dc_N_per_m','Fx_2f_re_N_per_m','Fx_2f_im_N_per_m','Fy_2f_re_N_per_m','Fy_2f_im_N_per_m')
        wst_cols=('Fx_wst_dc_N_per_m','Fy_wst_dc_N_per_m','Fx_wst_2f_re_N_per_m','Fx_wst_2f_im_N_per_m','Fy_wst_2f_re_N_per_m','Fy_wst_2f_im_N_per_m')
        assert all(col in row for col in base_cols),'Missing Lorentz force columns'
        has_wst=[col in row for col in wst_cols]
        assert all(has_wst) or not any(has_wst),'Incomplete weighted stress tensor columns'
        if job.get('fault_case') and not legacy and not all(has_wst):
            raise AssertionError('New fault calculations require FEMM weighted stress tensor outputs')
        for col in base_cols+wst_cols:
            if col not in row: continue  # Historical results can omit WST
            item[col]=float(row[col])
            assert math.isfinite(item[col]),'Invalid force: '+col
        forces.append(item)
    assert {(x['region'],x['phase']) for x in forces}==expected_regions
elif fault_phasors or ret:
    raise AssertionError('Fault phasor case requires FEMM forces output')
with field_file.open(newline='',encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
xs=sorted({float(r['x_mm']) for r in rows})
ys=sorted({float(r['y_mm']) for r in rows})
assert len(xs)==121 and len(ys)==61 and len(rows)==len(xs)*len(ys),'Unexpected field grid'
values={}
for row in rows:
    x,y=float(row['x_mm']),float(row['y_mm'])
    v=math.sqrt(sum(float(row[k])**2 for k in ('Bx_re_T','Bx_im_T','By_re_T','By_im_T'))/2)
    assert math.isfinite(v)
    values[(x,y)]=v
assert len(values)==len(rows),'Duplicate field sample'
field={'schema':'ipb-field-grid-v1','nx':len(xs),'ny':len(ys),'unit':'T',
       'bounds_m':[xs[0]/1000,ys[0]/1000,xs[-1]/1000,ys[-1]/1000],
       'values':[values[(x,y)] for y in ys for x in xs],
       'metadata':{'quantity':'RMS vector magnitude of magnetic induction','source':'FEMM 4.2 Windows GitHub Actions'}}
result={'schema':'ipb-return-section-result-v1' if ret else 'ipb-femm-result-v2','job':job,
        'result':{'mode':mode,'regions':regions},'field':field}
result['result']['shell_connection_assumption']=(
    'Ideal shared parallel zero-net-current circuit; same longitudinal voltage, perfect end bonding, no external ground return'
    if mode=='bonded' else
    'Three separate zero-net-current parallel circuits; no longitudinal end connection'
    if mode=='isolated' else
    'Three independently prescribed balanced shell currents; external circuit closure must be checked separately'
)
if ret:
    result['result']['shell_connection_assumption']='Explicit metallic return conductor; independent external circuit closure or ideal shared circuit; no earth conduction'
if legacy and 'shell_connection_assumption' not in legacy['result']:
    result['result'].pop('shell_connection_assumption')
if circuit_properties:
    result['result']['circuits']=circuit_properties
if forces:
    result['result']['forces']=forces
    result['result']['force_method']='FEMM planar conductor/shell Lorentz block integral; DC and complex 2f, N/m'
if fault_phasors:
    result['result']['interpretation']='Harmonic section response; not short-circuit transient, peak force or thermal withstand'
output=base/'ipb_result.json'
if args.check_only:
    saved=json.loads(output.read_text(encoding='utf-8'))
    for key in ('schema','job'):
        if saved.get(key)!=result[key]:
            raise ValueError(f'Saved result {key} does not match raw FEMM output')
    check_field(saved.get('field'),field)
    saved_physics={key:value for key,value in saved.get('result',{}).items() if key!='thermal'}
    if saved_physics!=result['result']:
        raise ValueError('Saved electromagnetic result does not match raw FEMM output')
    print('Saved electromagnetic result matches the job and raw FEMM files; metadata preserved.')
    if legacy:print('Historical Lorentz-only result; no WST or modern circuit diagnostics asserted.')
    raise SystemExit(0)
output.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
total=sum(r['P_W_per_m'] for r in regions)
report=f'''# FEMM calculation results

Mode: {mode}
Frequency: {job["electrical"]["frequency_hz"]} Hz
Maximum specified phase current: {expected} A RMS\nPer-phase currents: {[round(abs(v),6) for v in expected_by_phase]} A RMS
Mesh: {job["solver"]["mesh_mm"]} mm
Outer boundary radius: {job["solver"]["outer_radius_mm"]} mm
Total Joule losses: {total:.4f} W/m

Output JSON: ipb_result.json ({'dedicated return-path study format, not standard editor import' if ret else 'can be imported into IPB Studio'}).\nFEMM Lorentz force regions: {len(forces)} (mean and complex 2f, N/m).
Note: Results are from an idealized 2D harmonic model; no validation of actual connectors or transient fault response.
'''
(base/'RESULTS.md').write_text(report,encoding='utf-8')
print(report)
