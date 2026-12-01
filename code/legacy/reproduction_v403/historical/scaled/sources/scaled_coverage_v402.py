#!/usr/bin/env python3
"""Public scaled-coverage selection under the original v175 cold contract.

Web planning draft; scientific execution is reserved for the authorized native
runner. No protected counts, private release, refit, or future clock reset.
Only pinned v175 function definitions are bound; its top-level constants,
supervisor and historical clock are never executed. Protocol is sealed before
model risk or cold tracing.
"""
from __future__ import annotations
import argparse,ast,hashlib,importlib.util,json,math,os,resource,signal,socket,subprocess,sys,time,tracemalloc
from pathlib import Path
ABSOLUTE_DEADLINE=1795847389.9161437
ROOT=None
BF_SHA='61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020'
E2_SHA='a20f0f96bd43459e2e71b0255a32bb3fdc7d18598705ad15ebe881fa48e12baf'
GUARD_SHA='bdda04ac16b70e8becb1ff40c35a44ec8722f8d5687963204932fc763054513e'
CORE_SHA='12c149eefb49e0b5acc6dd34e601b6daab660c0fa9a2b1036280170c63d46dc1'
LEGACY_SHA='183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f'
BASE_SHA='57f5601ae07ed57ca854a34f95507259a344be767aad62f8dc31ac95821c8eef'
PRIOR_SHA='040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f'
GATE_SHA='c27291723489339b96a8412b24dca208d110215a1950b8cbdc6f646baa90bd28'
QUERY_GENERATOR_SHA='7bc9c2468f6becf6d2796a0dc7fced41908e604b15e3c03c05fec2810654bb01'
SOURCE_PINS={'basis_free_ieee_v78.py':BF_SHA,'e2e5_taxi_v85.py':E2_SHA,
'public_interval_runtime_guard_draft.py':GUARD_SHA,'core_experiment_v78.py':CORE_SHA,
'legacy_private_index.py':LEGACY_SHA,'public_physical_plan_gate_v175.py':GATE_SHA,
'preprocess_public_freeze.py':QUERY_GENERATOR_SHA}
N,T,Q,C=4096,368,128,8
RESERVE=262144
BLOCKS=(1,8,32,128)
BUDGETS_MIB=(16,32,64,128,256)
ALPHA=.01
W=[1,7,30,90]
NP=None
np=None


def bind_helpers():
  # Compile only this whitelist of immutable function definitions. No old
  # module import, top-level assignment, supervisor or main is executed.
  sources=[('public_physical_plan_gate_v175.py',GATE_SHA,
   {'check_time','sha','native_path','checked','pinned_json','write_json','write_npz',
   'module','load_modules','inventory','rss','blocked_generic_class','common_arrays','compare_arrays'}),
   ('preprocess_public_freeze.py',QUERY_GENERATOR_SHA,{'public128','cover512'})]
  for name,digest,wanted in sources:
    path=ROOT/'work/repro/src'/name;raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('pure function source changed: '+name)
    definitions=[n for n in ast.parse(raw,filename=str(path)).body if isinstance(n,ast.FunctionDef) and n.name in wanted]
    if {n.name for n in definitions}!=wanted:raise ValueError('pure function inventory')
    for node in definitions:
      if node.name=='load_modules':node.name='_v175_load_modules'
    code=ast.fix_missing_locations(ast.Module(body=definitions,type_ignores=[]))
    exec(compile(code,str(path),'exec'),globals())


def load_modules():
  global np
  e2,bf,guard=_v175_load_modules()
  e2.N=N;e2.T=T
  np=NP
  return e2,bf,guard


def worker(args):
  spec=pinned_json(args.spec,args.spec_sha)
  if spec['cpu']!=args.cpu or spec['host']!=socket.gethostname():raise ValueError('worker CPU/host changed')
  checked(spec['protocol'],spec['protocol_sha256'])
  if spec['driver_sha256']!=sha(__file__):raise ValueError('worker driver changed')
  deadline=min(float(spec['deadline_epoch']),ABSOLUTE_DEADLINE)
  check_time(deadline)
  signal.signal(signal.SIGALRM,lambda *_:(_ for _ in ()).throw(TimeoutError('worker bound')))
  signal.setitimer(signal.ITIMER_REAL,max(.001,deadline-time.time()))
  e2,bf,guard=load_modules()
  out=native_path(spec['out']);out.mkdir(exist_ok=False)
  bundle=native_path(spec['bundle']);block=int(spec['block_rows'])
  if block not in BLOCKS:raise ValueError('unfrozen block')
  before=rss()
  tracemalloc.start()
  checked(bundle,spec['bundle_sha256'])
  with NP.load(bundle,allow_pickle=False) as z:
    p,w,totals=z['p'],z['w'],z['totals']
    tm=dict(T=int(z['T'].item()),k=int(z['k'].item()),mu=z['mu'],prefix=z['prefix'])
    selected=None if bool(z['identity'].item()) else z['selected']
    group=z['actual_group'];Z=z['Z'];rows=z['queries'];coef=z['contrasts']
    if rows.shape!=(Q,3) or coef.shape!=(Q,C) or NP.count_nonzero(Z):
      raise ValueError('public-zero fixed complete-service contract')
    if spec['backend']=='BF':
      dec=bf.BFDecoder(p,w,tm,totals,selected=selected,cache=bool(spec['cache']))
    elif spec['backend']=='Generic':
      cls=blocked_generic_class(e2);dec=cls.__new__(cls)
      dec.p,dec.w,dec.totals=p,w,totals
      dec.T,dec.k=tm['T'],tm['k'];dec.mu,dec.prefix=tm['mu'],tm['prefix']
      dec.identity=selected is None;dec.group=group;dec.m=int(Z.shape[0])
      dec.basis,dec.alpha=z['generic_basis'],z['generic_alpha']
      dec.cross=None if dec.identity else z['generic_cross']
      dec.state=None;dec.block_rows=block
      if dec.basis.shape!=(dec.m,dec.m) or dec.alpha.shape!=(dec.m,):
        raise ValueError('complete Generic basis required')
    else:raise ValueError('backend')
    if not NP.array_equal(dec.group,group):raise ValueError('group mismatch')
    dec.load_projected(Z)
    q=dec.queries(*rows.T)
  del z,p,w,totals,tm,selected,group,Z,rows
  outputs={'answers':dec.answers(q)}
  outputs['full_cov']=(dec.full_cov(q,block_rows=block) if spec['backend']=='BF'
            else dec.full_cov(q))
  c=dec.contrasts(q,coef)
  outputs['contrast_variance']=c['variance'];outputs['contrast_covariance']=c['covariance']
  del c
  expected={'answers':(Q,),'full_cov':(Q,Q),'contrast_variance':(C,),'contrast_covariance':(C,C)}
  for key,value in outputs.items():
    if value.shape!=expected[key] or not NP.isfinite(value).all():
      raise ArithmeticError('nonfinite/wrong output: '+key)
  write_npz(out/'outputs.npz',outputs)
  current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
  inv=inventory(dec,q,coef,outputs)
  represented=inv['array_payload_bytes']+inv['python_metadata_bytes']
  charge=max(represented,peak)+RESERVE
  report=dict(status='MEASURED_PUBLIC_SERVICE',measurement_id=spec['measurement_id'],
   physical_plan_id=spec['physical_plan_id'],backend=spec['backend'],cache=spec['cache'],
   block_rows=block,q=Q,r=C,public_J=spec['public_J'],public_J_components=spec['public_J_components'],state='public_zero',
   outputs={k:list(v.shape) for k,v in outputs.items()},
   all_requested_outputs_resident_through_serialization=True,
   cold_loading_through_serialization_in_trace=True,
   generic_key_svd_preparation_is_separate=True,
   bf_mode_cache_construction_in_cold_trace=True,
   inventory=inv,represented_live_bytes=represented,
   allocator_traced_current_bytes=current,allocator_traced_peak_bytes=peak,
   native_reserve_bytes=RESERVE,native_reserve_basis=spec['native_reserve_basis'],
   charged_peak_bytes=charge,budget_pass={str(b):not inv['foreign_backing_types'] and charge<b*2**20 for b in BUDGETS_MIB},
   budget_metric='max(reachable_array_plus_metadata,scoped_tracemalloc_peak)+native_reserve',
   strict_less=True,budget_is_process_rss=False,native_allocator_bound_proved=False,
   process_rss_after_imports_bytes=before,process_rss_end_bytes=rss(),
   process_lifetime_rss_peak_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024,
   input_bundle_sha256=spec['bundle_sha256'],outputs_sha256=sha(out/'outputs.npz'),
   source_sha256=sha(__file__),bf_sha256=BF_SHA,e2_sha256=E2_SHA,runtime_guard=guard,
   instrumented_timings_are_not_latency_results=True,protected_relation_read=False,
   elapsed_end_epoch=time.time(),original_science_deadline=ABSOLUTE_DEADLINE)
  # Separate untraced nonzero-state check. All v175 charge/RSS fields above
  # were captured before this check; noise covariance is state-independent.
  synthetic=NP.random.Generator(NP.random.PCG64(1934)).standard_normal((dec.m,dec.k))
  synthetic_sha=hashlib.sha256(synthetic.tobytes(order='C')).hexdigest()
  dec.load_projected(synthetic)
  nonzero=dict(outputs,answers=dec.answers(q))
  if nonzero['answers'].shape!=(Q,) or not NP.isfinite(nonzero['answers']).all():raise ArithmeticError('nonzero answer check')
  write_npz(out/'nonzero_outputs.npz',nonzero)
  report.update(nonzero_outputs_sha256=sha(out/'nonzero_outputs.npz'),
   nonzero_state_sha256=synthetic_sha,nonzero_state_shape=list(synthetic.shape),
   nonzero_public_seed=1934,nonzero_check_after_trace=True,
   zero_trace_contract_unchanged=True,protocol_sha256=spec['protocol_sha256'])
  write_json(out/'report.json',report)
  print(json.dumps(dict(status=report['status'],id=spec['physical_plan_id'],charged_peak_bytes=charge)),flush=True)
  signal.setitimer(signal.ITIMER_REAL,0)


def preparation(out,e2,bf,deadline):
  started=time.perf_counter()
  prior=checked(ROOT/'results/taxi_core_e05_v78/public_prior.npz',PRIOR_SHA)
  with NP.load(prior,allow_pickle=False) as z:g,t=[NP.array(z[n],copy=True) for n in ('g','public_time_totals')]
  if g.shape!=(T,) or t.shape!=(T,) or not NP.isfinite(g).all() or NP.any(g<0):raise ValueError('frozen time primitives')
  p=NP.power(NP.arange(1,N+1,dtype=NP.float64),-1.1);p/=p.sum(dtype=NP.float64);w=NP.sqrt(p)
  design=NP.asarray(public128(N,T),dtype=NP.int64)
  coverage=NP.asarray(cover512(N,T-3,1931,None),dtype=NP.int64)
  selected=NP.unique(design[:,0])
  if design.shape!=(128,3) or coverage.shape!=(512,3) or len(selected)!=8:raise ValueError('frozen scaled cohorts')
  queries=dict(public128=design.tolist(),uniform512=coverage.tolist(),selected_keys=selected.tolist())
  write_json(out/'public_queries.json',queries)
  core=module(ROOT/'work/repro/src/core_experiment_v78.py',CORE_SHA,'scaled_coverage_core')
  old=module(ROOT/'work/repro/src/legacy_private_index.py',LEGACY_SHA,'scaled_coverage_legacy')
  ts=time.perf_counter();V,layout=core.time_layout('HashTime8',.5,old);tm=bf.time_factors(V,g)
  time_seconds=time.perf_counter()-ts;totals=NP.r_[0.,NP.cumsum(t)]
  coef=NP.zeros((Q,C));j=NP.arange(C);coef[2*j,j]=1.;coef[2*j+1,j]=-1.
  write_npz(out/'scaled_public_inputs.npz',dict(p=p,w=w,g=g,t=t,Vbar=V,public128=design,uniform512=coverage,selected=selected))
  prepared=[];costs=[];scores=[]
  for partition,S in [('identity',None),('Sother',selected)]:
    check_time(deadline,90)
    mid='HashTime8_'+partition
    ts=time.perf_counter();dec=bf.BFDecoder(p,w,tm,totals,selected=S,cache=True)
    cohort_J={name:NP.asarray(dec.public_J(dec.queries(*rows.T),tm)['per_query'])
         for name,rows in [('public128',design),('uniform512',coverage)]}
    if not all(NP.isfinite(a).all() and NP.all(a>=0) for a in cohort_J.values()):raise ArithmeticError('invalid public model risk')
    means={name:float(a.mean()) for name,a in cohort_J.items()}
    score=(1.-ALPHA)*means['public128']+ALPHA*means['uniform512']
    risk_seconds=time.perf_counter()-ts
    scores.append(dict(id=mid,partition=partition,J_alpha=score,J=means))
    d=out/'bundles'/mid;d.mkdir()
    write_npz(d/'public_risks.npz',cohort_J)
    common=common_arrays(p,w,tm,totals,S,dec.group.copy(),design,coef,NP.zeros((dec.m,tm['k'])))
    ts=time.perf_counter();write_npz(d/'BF_public_zero.npz',common);bf_serialization=time.perf_counter()-ts
    ts=time.perf_counter();gen=e2.GenericSpectral(p,w,tm,totals,S);generic_seconds=time.perf_counter()-ts
    if not NP.array_equal(gen.group,common['actual_group']):raise ValueError('different key partitions')
    factors=dict(generic_basis=gen.basis,generic_alpha=gen.alpha,
          generic_cross=NP.empty((0,0)) if gen.cross is None else gen.cross)
    ts=time.perf_counter();write_npz(d/'Generic_public_zero.npz',dict(common,**factors));generic_serialization=time.perf_counter()-ts
    costs.append(dict(measurement_id=mid,public_risk_seconds=risk_seconds,
             generic_key_factor_seconds=generic_seconds,
             generic_serialization_seconds=generic_serialization,bf_serialization_seconds=bf_serialization,
             generic_key_basis_shape=list(gen.basis.shape),all_key_modes_retained=True,
             offline_key_svd_excluded_from_cold_service=True,
             preparation_process_lifetime_rss_peak_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024))
    prepared.append(dict(id=mid,partition=partition,public_J=score,J=means,groups=dec.m,
              time_modes=tm['k'],complete_public_risk_time_modes=tm['t'],
              bundles={backend:dict(path=str(d/(backend+'_public_zero.npz')),
               sha256=sha(d/(backend+'_public_zero.npz'))) for backend in ('BF','Generic')}))
    del dec,gen,factors,common,cohort_J
  write_json(out/'public_model_scores.json',dict(alpha=ALPHA,rows=scores,
    meaning='working-model mean risk, not protected-data MSE',full_right_time_basis_including_null_modes=True,
    public_queries_sha256=sha(out/'public_queries.json'),public_inputs_sha256=sha(out/'scaled_public_inputs.npz')))
  write_json(out/'offline_preparation.json',dict(time_factor_seconds=time_seconds,layouts=costs,
    total_preparation_seconds=time.perf_counter()-started,prior='Zipf exponent1.1, normalized in binary64, w=sqrt(p)',
    time_layout=layout,source_prior_sha256=PRIOR_SHA,
    process_lifetime_rss_peak_includes_offline_key_svd=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024))
  return prepared


def pick(rows,budget):
  eligible=[r for r in rows if int(r['charged_peak_bytes'])<budget]
  best=min(eligible,key=lambda r:(r['public_J'],r['charged_peak_bytes'],r['measurement_id'],r['physical_plan_id'])) if eligible else None
  return dict(budget_bytes=budget,budget_mib=budget/2**20,feasible_cells=len(eligible),
   feasible_layouts=sorted({r['measurement_id'] for r in eligible}),selected=None if best is None else
   {k:best[k] for k in ('measurement_id','physical_plan_id','backend','cache','block_rows','public_J','public_J_components','charged_peak_bytes')})


def supervisor(args):
  start=time.time();deadline=min(start+args.max_seconds,ABSOLUTE_DEADLINE-10.)
  check_time(deadline,120)
  signal.signal(signal.SIGALRM,signal.SIG_DFL);signal.setitimer(signal.ITIMER_REAL,max(.001,deadline-time.time()))
  out=native_path(args.out);out.mkdir(exist_ok=False)
  for name in ('bundles','specs','workers','logs'):(out/name).mkdir()
  src=ROOT/'work/repro/src'
  pins={str((src/n).relative_to(ROOT)):h for n,h in SOURCE_PINS.items()}
  for rel,digest in pins.items():checked(ROOT/rel,digest)
  checked(ROOT/'results/taxi_core_e05_v78/public_prior.npz',PRIOR_SHA)
  base=pinned_json(ROOT/'results/taxi_core_e05_v78/public_design.json',BASE_SHA)
  contracts=[r['gate']['contract'] for r in base['candidates']]
  if len(contracts)!=8:raise ValueError('original contract inventory')
  for c in contracts:
    if (c['q']!=Q or c['r']!=C or c['native_reserve_bytes']!=RESERVE or
        not c['all_outputs_resident'] or c['block_rows']!=8):raise ValueError('original contract changed')
  reserve_basis=contracts[0]['native_reserve_basis']
  if any(c['native_reserve_basis']!=reserve_basis for c in contracts):raise ValueError('original allowance differs')
  configurations=[dict(backend='Generic',cache=None,block_rows=b) for b in BLOCKS]
  configurations += [dict(backend='BF',cache=c,block_rows=b) for c in (False,True) for b in BLOCKS]
  protocol=dict(status='PUBLIC_SCALED_COVERAGE_PROTOCOL_FROZEN',N=N,T=T,alpha=ALPHA,
   epsilon=.5,delta=1e-6,calibration='original sufficient-zCDP, unchanged HashTime8 strategy',
   layouts=['HashTime8_identity','HashTime8_Sother'],configurations=configurations,expected_cells=24,
   prior='p_i=i^-1.1 / sum_j j^-1.1; w=sqrt(p); same binary64 construction as E3 Zipf4096',
   time_prior='unchanged stored Taxi g and public_time_totals',source_prior_sha256=PRIOR_SHA,
   objective='0.99*mean Public128 J + 0.01*mean Uniform512 J',
   cohorts=dict(public128=dict(seed=931,queries=128,construction='exact preprocess_public_freeze.public128(N=4096,T=368)'),
         uniform512=dict(seed=1931,queries=512,normal_days=365,construction='exact cover512(N=4096,normal=365,seed=1931,p=None)')),
   query_widths=W,duplicates_retained=True,risk_full_time_basis_including_null_modes=True,
   budgets_mib=list(BUDGETS_MIB),policies=['TunedBF','TunedGeneric','Combined'],
   frontier_rule='all distinct charges across all24 plans plus one byte; retain every threshold for every policy',
   selection_rule='minimum (J_alpha,charged_peak_bytes,measurement_id,physical_plan_id)',
   contract=dict(q=Q,r=C,outputs=['answers','full_cov','contrast_variance','contrast_covariance'],
    contrasts='column j=e_(2j)-e_(2j+1), j=0..7; generated Public128 order',
    all_outputs_resident_through_serialization=True,cold_loading_through_serialization=True,
    native_reserve_bytes=RESERVE,native_reserve_basis=reserve_basis,
    budget_metric='max(reachable_array_plus_metadata,scoped_tracemalloc_peak)+native_reserve',strict_less=True),
   gate_source_sha256=GATE_SHA,query_generator_source_sha256=QUERY_GENERATOR_SHA,
   gate_model='verbatim v175 inventory, blocked Generic and cold-trace body; scaled N and new declared inputs',
   generic_preparation='complete key SVD prepared offline once per layout and serialized before cold measurement',
   bf_cache_preparation='G/Q cache constructed during cold loading and charged',
   numerical_tolerance='v175: maxabs <=1e-8*max(1,maxabs(reference)) and relative Frobenius <=1e-8',
   public_nonzero_check='after trace, same PCG64 seed1934 projected state per layout; nonzero answers plus unchanged noise covariance',
   public_risk_and_memory_measurements_started=False,protected_relation_read=False,
   clock_source='current authorized original absolute deadline; historical v175 supervisor/clock not imported',
   original_absolute_deadline=ABSOLUTE_DEADLINE,start_epoch=start,deadline_epoch=deadline,
   hard_local_cap_seconds=args.max_seconds,worker_seconds=args.worker_seconds,cpu=args.cpu,threads=1,workers=1,
   host=socket.gethostname(),source_pins=pins,base_contract_source_sha256=BASE_SHA,driver_sha256=sha(__file__),
   no_strategy_refit=True,no_conditional_mse_join=True,interval_certificate_extended=False)
  write_json(out/'protocol.json',protocol);protocol_sha=sha(out/'protocol.json')
  print(json.dumps(dict(phase='PROTOCOL_FROZEN',sha256=protocol_sha)),flush=True)
  e2,bf,guard=load_modules()
  write_json(out/'runtime_guard.json',guard)
  measured=preparation(out,e2,bf,deadline)
  tasks=[]
  for m in measured:
    for c in configurations:
      suffix=c['backend']+('_cache'+str(int(c['cache'])) if c['backend']=='BF' else '')+'_b'+str(c['block_rows'])
      pid=m['id']+'__'+suffix;bundle=m['bundles'][c['backend']]
      spec=dict(measurement_id=m['id'],physical_plan_id=pid,public_J=m['public_J'],public_J_components=m['J'],**c,
        bundle=bundle['path'],bundle_sha256=bundle['sha256'],out=str(out/'workers'/pid),
        native_reserve_basis=reserve_basis,deadline_epoch=deadline,protocol=str(out/'protocol.json'),
        protocol_sha256=protocol_sha,driver_sha256=sha(__file__),cpu=args.cpu,host=socket.gethostname())
      sp=out/'specs'/(pid+'.json');write_json(sp,spec);tasks.append((spec,sp,sha(sp)))
  assert len(tasks)==24
  def one(item):
    spec,path,digest=item;pid=spec['physical_plan_id'];check_time(deadline,15)
    remaining=min(args.worker_seconds,deadline-time.time()-10.)
    if remaining<=0:return dict(id=pid,status='NOT_STARTED_DEADLINE')
    argv=[sys.executable,'-B',str(Path(__file__).resolve()),'--root',str(ROOT),'--cpu',str(args.cpu),
       '--worker','--spec',str(path),'--spec-sha',digest]
    with (out/'logs'/(pid+'.stdout')).open('x') as stdout,(out/'logs'/(pid+'.stderr')).open('x') as stderr:
      try:r=subprocess.run(argv,stdout=stdout,stderr=stderr,timeout=remaining);rc=r.returncode
      except subprocess.TimeoutExpired:rc=-999
    rp=Path(spec['out'])/'report.json'
    if rc or not rp.is_file():return dict(id=pid,status='WORKER_FAILED',exit_code=rc)
    report=json.loads(rp.read_text())
    if (report['input_bundle_sha256']!=spec['bundle_sha256'] or report['physical_plan_id']!=pid
        or report['source_sha256']!=sha(__file__)):raise ValueError('worker provenance')
    report['report_sha256']=sha(rp);return report
  canary_ids={'HashTime8_identity__BF_cache1_b8','HashTime8_identity__Generic_b128'}
  reports=[one(t) for t in tasks if t[0]['physical_plan_id'] in canary_ids]
  ok=all(r.get('status')=='MEASURED_PUBLIC_SERVICE' for r in reports) and len(reports)==2
  errors={}
  if ok:
    for name in ('outputs.npz','nonzero_outputs.npz'):
      errors[name]=compare_arrays(out/'workers'/'HashTime8_identity__Generic_b128'/name,
                   out/'workers'/'HashTime8_identity__BF_cache1_b8'/name)
    ok=all(e['pass_tolerance'] for values in errors.values() for e in values.values())
  write_json(out/'canary.json',dict(complete=ok,rows=reports,errors=errors))
  if ok:
    for task in tasks:
      if task[0]['physical_plan_id'] in canary_ids:continue
      reports.append(one(task));write_json(out/('progress_'+str(len(reports))+'.json'),dict(completed=len(reports),latest=reports[-1]))
  write_json(out/'measurements.json',dict(rows=reports,expected=24))
  complete=ok and len(reports)==24 and all(r.get('status')=='MEASURED_PUBLIC_SERVICE' and not r['inventory']['foreign_backing_types'] for r in reports)
  checks=[]
  if complete:
    for row in reports:
      check_time(deadline,5)
      pid=row['physical_plan_id'];ref=row['measurement_id']+'__BF_cache1_b8'
      if sha(out/'workers'/pid/'outputs.npz')!=row['outputs_sha256'] or sha(out/'workers'/pid/'nonzero_outputs.npz')!=row['nonzero_outputs_sha256']:raise ValueError('stored outputs changed')
      errors={name:compare_arrays(out/'workers'/pid/name,out/'workers'/ref/name) for name in ('outputs.npz','nonzero_outputs.npz')}
      checks.append(dict(id=pid,errors=errors))
      complete=complete and all(e['pass_tolerance'] for values in errors.values() for e in values.values())
    for m in measured:
      if len({r['nonzero_state_sha256'] for r in reports if r['measurement_id']==m['id']})!=1:raise ValueError('nonzero check input mismatch')
  write_json(out/'numerical_agreement.json',dict(complete=complete,checks=checks,reference='same-layout BF cache=True b8',gate_source_sha256=GATE_SHA))
  choices={};frontiers={};thresholds=[]
  if complete:
    thresholds=sorted({int(r['charged_peak_bytes'])+1 for r in reports})
    for name,backend in [('TunedBF','BF'),('TunedGeneric','Generic'),('Combined',None)]:
      rows=[r for r in reports if backend is None or r['backend']==backend]
      choices[name]=[pick(rows,b*2**20) for b in BUDGETS_MIB]
      frontiers[name]=[pick(rows,b) for b in thresholds]
  result=dict(status='COMPLETE_PUBLIC_SCALED_COVERAGE' if complete else 'INCOMPLETE_NO_PUBLIC_SELECTION',
    expected_cells=24,measured_cells=sum(r.get('status')=='MEASURED_PUBLIC_SERVICE' for r in reports),
    protocol_sha256=protocol_sha,source_sha256=sha(__file__),alpha=ALPHA,public_model_scores=measured,
    budget_choices=choices,all_charged_thresholds_plus_one=thresholds,full_policy_frontiers=frontiers,
    risk_semantics='public working-model expectation; not protected-data MSE',all24_plans_required_for_selection=True,
    source_gate_sha256=GATE_SHA,strict_charge_less_than_budget=True,latency_claim=False,
    interval_certificate_extended=False,protected_data_read=False,
    elapsed_seconds=time.time()-start,original_absolute_deadline=ABSOLUTE_DEADLINE)
  if sha(out/'protocol.json')!=protocol_sha:raise ValueError('public protocol changed')
  write_json(out/'result.json',result)
  signal.setitimer(signal.ITIMER_REAL,0)
  print(json.dumps(dict(status=result['status'],measured_cells=result['measured_cells'],budget_choices=choices)),flush=True)
  return 0 if complete else 2


def main():
  global ROOT
  ap=argparse.ArgumentParser(description=__doc__)
  ap.add_argument('--root',type=Path,required=True);ap.add_argument('--out',type=Path)
  ap.add_argument('--cpu',type=int,default=18);ap.add_argument('--max-seconds',type=int,default=2400)
  ap.add_argument('--worker-seconds',type=int,default=120);ap.add_argument('--worker',action='store_true')
  ap.add_argument('--spec',type=Path);ap.add_argument('--spec-sha')
  args=ap.parse_args();ROOT=args.root.resolve(strict=True)
  if ROOT.is_symlink() or not ROOT.is_dir():raise ValueError('native project root')
  if args.cpu not in os.sched_getaffinity(0):raise ValueError('requested CPU unavailable')
  os.sched_setaffinity(0,{args.cpu})
  if not 0<args.max_seconds<=2400 or not 1<=args.worker_seconds<=180:raise ValueError('bounded public work order')
  if time.time()>=ABSOLUTE_DEADLINE-10:raise TimeoutError('original experiment deadline')
  bind_helpers()
  if args.worker:
    if args.spec is None or args.spec_sha is None:raise ValueError('worker spec required')
    worker(args);return 0
  if args.out is None:raise ValueError('fresh output required')
  return supervisor(args)


if __name__=='__main__':raise SystemExit(main())
