#!/usr/bin/env python3
"""Bounded public BF preparation fairness control; native execution only.

No original module, clock, bundle or result is modified.  Cold service retains
v175's uninterrupted trace, output scope and reserve.  Diagnostic phase resets
run in separate fresh processes and never determine budget eligibility.
"""
from __future__ import annotations
import argparse, ast, hashlib, importlib.util, json, math, os, resource
import signal, socket, subprocess, sys, time, tracemalloc
from pathlib import Path

ABSOLUTE_DEADLINE = 1795847389.9161437
ROOT = None
NP = None
BF_SHA = '61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020'
E2_SHA = 'a20f0f96bd43459e2e71b0255a32bb3fdc7d18598705ad15ebe881fa48e12baf'
GUARD_SHA = 'bdda04ac16b70e8becb1ff40c35a44ec8722f8d5687963204932fc763054513e'
GATE_SHA = 'c27291723489339b96a8412b24dca208d110215a1950b8cbdc6f646baa90bd28'
MEASUREMENTS_SHA = '1a62b64f7086ec3c39909b0f7c1793e76b9bf0e65f67ef45e816f89c4ffbc1fc'
NUMPY_PINS = {
    '__init__.py': '93924ac4b793328947dfd9eb9355e54eccdfd26a92c8dd52188aed2e52c7eb38',
    'lib/_arraysetops_impl.py': '545760a456497322616053dc4e4fcb403fd2aea5faa68cbfb21b0b2af662832d'}
SOURCE_PINS = {'basis_free_ieee_v78.py': BF_SHA, 'e2e5_taxi_v85.py': E2_SHA,
    'public_interval_runtime_guard_draft.py': GUARD_SHA,
    'public_physical_plan_gate_v175.py': GATE_SHA}
BASE_IDS = tuple(k+'_'+s for k in ('Identity','ExactTime','HashTime8','HashTime64')
                 for s in ('identity','Sother'))
HDMM_IDS = tuple('HDMM_'+k+'_'+s for k in ('gaussian','laplace') for s in ('identity','Sother'))
ALL_IDS = BASE_IDS + HDMM_IDS
TARGET_IDS = ('HDMM_laplace_identity', 'HDMM_laplace_Sother')
BLOCKS, BUDGETS_MIB = (1,8,32,128), (2,3,4,8)
N, T, Q, C, RESERVE = 266, 368, 128, 8, 262144
COMMON = ('p','w','totals','T','k','mu','prefix','identity','selected',
          'actual_group','Z','queries','contrasts')
PUBLIC_ARRAYS = ('p','w','d','v','K','group','dg','vg','mu','prefix','totals','Gs','Qs')
PUBLIC_SCALARS = ('N','T','k','m','s0','delta_d','delta_v','cached')
EXTRA_ARRAYS = ('d','v','K','dg','vg')
SCALAR_INT = ('N','m')
SCALAR_FLOAT = ('s0','delta_d','delta_v')
EXPECTED_OUTPUTS = {'answers':(Q,), 'full_cov':(Q,Q),
                    'contrast_variance':(C,), 'contrast_covariance':(C,C)}


def bind_helpers():
    # Bind only pinned helper definitions, not v175 constants, main or supervisor.
    path = ROOT/'work/repro/src/public_physical_plan_gate_v175.py'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != GATE_SHA: raise ValueError('v175 source pin')
    wanted = {'check_time','sha','native_path','checked','pinned_json','write_json',
              'write_npz','module','load_modules','inventory','rss',
              'blocked_generic_class','compare_arrays'}
    definitions = [n for n in ast.parse(raw,filename=str(path)).body
                   if isinstance(n,ast.FunctionDef) and n.name in wanted]
    if {n.name for n in definitions} != wanted: raise ValueError('v175 helper inventory')
    for node in definitions:
        if node.name == 'load_modules': node.name = '_v175_load_modules'
    tree = ast.fix_missing_locations(ast.Module(body=definitions,type_ignores=[]))
    exec(compile(tree,str(path),'exec'),globals())


def load_modules():
    e2,bf,guard = _v175_load_modules()
    if NP.__version__ != '2.3.5': raise ValueError('NumPy version changed')
    base = Path(NP.__file__).parent
    for relative,digest in NUMPY_PINS.items():
        path=base/relative
        if not path.is_file() or sha(path)!=digest: raise ValueError('installed NumPy source pin: '+str(path))
    return e2,bf,guard


def read_common(z):
    return {name:z[name] for name in COMMON}


def time_dict(a):
    return dict(T=int(a['T'].item()), k=int(a['k'].item()), mu=a['mu'], prefix=a['prefix'])


def validate_common(a):
    k=int(a['k'].item()); identity=bool(a['identity'].item()); m=N if identity else 9
    shapes={'p':(N,), 'w':(N,), 'totals':(T+1,), 'mu':(k,), 'prefix':(k,T+1),
            'selected':(0,) if identity else (8,), 'actual_group':(N,),
            'Z':(m,k), 'queries':(Q,3), 'contrasts':(Q,C)}
    if int(a['T'].item())!=T or k<=0: raise ValueError('frozen dimensions')
    for name,shape in shapes.items():
        if a[name].shape!=shape or not NP.isfinite(a[name]).all(): raise ValueError('public input '+name)
    if NP.count_nonzero(a['Z']): raise ValueError('original public-zero state changed')
    if not NP.issubdtype(a['queries'].dtype,NP.integer): raise ValueError('query dtype')
    coef=NP.zeros((Q,C));j=NP.arange(C);coef[2*j,j]=1.;coef[2*j+1,j]=-1.
    if not NP.array_equal(a['contrasts'],coef): raise ValueError('fixed eight contrasts')


def restore_bf(bf,z,p,w,totals,tm,group,cache):
    dec=bf.BFDecoder.__new__(bf.BFDecoder)
    dec.p,dec.w,dec.totals=p,w,totals
    dec.T,dec.k=tm['T'],tm['k'];dec.mu,dec.prefix=tm['mu'],tm['prefix']
    dec.group=group
    for name in EXTRA_ARRAYS: setattr(dec,name,z['bf_'+name])
    for name in SCALAR_INT: setattr(dec,name,int(z['bf_'+name].item()))
    for name in SCALAR_FLOAT: setattr(dec,name,float(z['bf_'+name].item()))
    dec.cached=bool(z['bf_cached'].item())
    if dec.cached!=bool(cache) or dec.N!=N or dec.T!=T: raise ValueError('prepared metadata')
    dec.Gs=z['bf_Gs'] if dec.cached else None
    dec.Qs=z['bf_Qs'] if dec.cached else None
    shapes={'p':(N,),'w':(N,),'d':(N,),'v':(N,),'K':(2,2),'group':(N,),
            'dg':(dec.m,),'vg':(dec.m,),'totals':(T+1,),
            'mu':(dec.k,),'prefix':(dec.k,T+1)}
    if dec.cached: shapes.update(Gs=(dec.k,2,2),Qs=(dec.k,2,2))
    for name,shape in shapes.items():
        a=getattr(dec,name)
        dtype=NP.dtype(NP.intp) if name=='group' else NP.dtype(NP.float64)
        if a.shape!=shape or a.dtype!=dtype or not a.flags.owndata:
            raise ValueError('prepared array shape/dtype/ownership: '+name)
    for name in ('p','w','d','v','K','group','dg','vg','totals'):
        getattr(dec,name).flags.writeable=False
    if dec.cached:
        dec.Gs.flags.writeable=False;dec.Qs.flags.writeable=False
    dec.time_id=id(tm);dec.Z=dec.small=None
    return dec


def restore_generic(e2,z,a,block=8):
    cls=blocked_generic_class(e2);dec=cls.__new__(cls);tm=time_dict(a)
    dec.p,dec.w,dec.totals=a['p'],a['w'],a['totals']
    dec.T,dec.k=tm['T'],tm['k'];dec.mu,dec.prefix=tm['mu'],tm['prefix']
    dec.identity=bool(a['identity'].item());dec.group=a['actual_group'];dec.m=int(a['Z'].shape[0])
    dec.basis,dec.alpha=z['generic_basis'],z['generic_alpha']
    dec.cross=None if dec.identity else z['generic_cross']
    dec.state=None;dec.block_rows=block
    if dec.basis.shape!=(dec.m,dec.m) or dec.alpha.shape!=(dec.m,): raise ValueError('complete Generic factors')
    return dec


def exact_state(donor,restored):
    records={}
    if donor.Z is not None or donor.small is not None or restored.Z is not None or restored.small is not None:
        raise ValueError('public constructor state must precede any release loading')
    for name in PUBLIC_ARRAYS:
        a,b=getattr(donor,name),getattr(restored,name)
        equal=(a is None and b is None) if a is None or b is None else (
            a.dtype==b.dtype and a.shape==b.shape and a.tobytes(order='C')==b.tobytes(order='C'))
        if not equal: raise ValueError('public array round trip: '+name)
        records[name]=dict(equal_bytes=True,shape=None if a is None else list(a.shape),
            dtype=None if a is None else str(a.dtype),sha256=None if a is None else hashlib.sha256(a.tobytes(order='C')).hexdigest())
    for name in PUBLIC_SCALARS:
        a,b=getattr(donor,name),getattr(restored,name)
        if type(a) is not type(b) or a!=b: raise ValueError('public scalar round trip: '+name)
        if isinstance(a,float) and a.hex()!=b.hex(): raise ValueError('scalar float bits: '+name)
        records[name]=dict(equal_value=True,value=a,hex=a.hex() if isinstance(a,float) else None)
    return records


def complete_outputs(dec,q,coef,block,is_bf=True):
    outputs={'answers':dec.answers(q)}
    outputs['full_cov']=dec.full_cov(q,block_rows=block) if is_bf else dec.full_cov(q)
    c=dec.contrasts(q,coef)
    outputs['contrast_variance'],outputs['contrast_covariance']=c['variance'],c['covariance']
    validate_outputs(outputs)
    return outputs


def validate_outputs(outputs):
    if set(outputs)!=set(EXPECTED_OUTPUTS): raise ValueError('complete output inventory')
    for name,shape in EXPECTED_OUTPUTS.items():
        if outputs[name].shape!=shape or not NP.isfinite(outputs[name]).all(): raise ArithmeticError('output '+name)


def old_records():
    path=checked(ROOT/'results/physical_plan_v175/measurements.json',MEASUREMENTS_SHA)
    obj=json.loads(path.read_text());rows=obj['rows']
    expected={mid+'__'+suffix for mid in ALL_IDS for suffix in
        ([f'Generic_b{b}' for b in BLOCKS]+[f'BF_cache{int(c)}_b{b}' for c in (False,True) for b in BLOCKS])}
    if len(rows)!=144 or {r['physical_plan_id'] for r in rows}!=expected: raise ValueError('historical 144-cell inventory')
    reserve={r['native_reserve_basis'] for r in rows}
    if len(reserve)!=1: raise ValueError('historical reserve basis')
    for r in rows:
        if (r['status']!='MEASURED_PUBLIC_SERVICE' or r['source_sha256']!=GATE_SHA
            or r['bf_sha256']!=BF_SHA or r['e2_sha256']!=E2_SHA or r['native_reserve_bytes']!=RESERVE
            or r['q']!=Q or r['r']!=C or r['inventory']['foreign_backing_types']
            or not math.isfinite(r['public_J']) or r['public_J']<0): raise ValueError('historical contract')
    return rows,reserve.pop()


def prepared_inputs(out,ids,history,e2,bf,deadline):
    records=[];allcost=[];started=time.perf_counter()
    for mid in ids:
        check_time(deadline,15)
        old=[r for r in history if r['measurement_id']==mid]
        if len({r['public_J'] for r in old})!=1: raise ValueError('fixed public risk')
        paths={};digests={}
        for backend in ('BF','Generic'):
            pins={r['input_bundle_sha256'] for r in old if r['backend']==backend}
            if len(pins)!=1: raise ValueError('historical bundle identity')
            digest=pins.pop();p=checked(ROOT/'results/physical_plan_v175/bundles'/mid/(backend+'_public_zero.npz'),digest)
            paths[backend]=p;digests[backend]=digest
        stage=out/'bundles'/mid;stage.mkdir()
        load_started=time.perf_counter()
        with NP.load(paths['BF'],allow_pickle=False) as z: a=read_common(z)
        validate_common(a);tm=time_dict(a);selected=None if bool(a['identity'].item()) else a['selected']
        costs=dict(measurement_id=mid,source_bundle_load_seconds=time.perf_counter()-load_started,
                   rss_before_constructor_bytes=rss(),public_preparations=[])
        bundles={}
        for cache in (False,True):
            t0=time.perf_counter();tracemalloc.start()
            donor=bf.BFDecoder(a['p'],a['w'],tm,a['totals'],selected=selected,cache=cache)
            construction=time.perf_counter()-t0
            if not NP.array_equal(donor.group,a['actual_group']): raise ValueError('original group agreement')
            arrays=dict(a)
            for name in EXTRA_ARRAYS: arrays['bf_'+name]=getattr(donor,name)
            for name in SCALAR_INT: arrays['bf_'+name]=NP.int64(getattr(donor,name))
            for name in SCALAR_FLOAT: arrays['bf_'+name]=NP.float64(getattr(donor,name))
            arrays['bf_cached']=NP.bool_(donor.cached)
            if cache: arrays.update(bf_Gs=donor.Gs,bf_Qs=donor.Qs)
            dest=stage/f'BF_prepared_cache{int(cache)}.npz'
            t1=time.perf_counter();write_npz(dest,arrays);serialization=time.perf_counter()-t1
            current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
            with NP.load(dest,allow_pickle=False) as z:
                restored=restore_bf(bf,z,z['p'],z['w'],z['totals'],
                    dict(T=int(z['T'].item()),k=int(z['k'].item()),mu=z['mu'],prefix=z['prefix']),z['actual_group'],cache)
                roundtrip=exact_state(donor,restored)
                for name in COMMON:
                    if z[name].dtype!=a[name].dtype or z[name].shape!=a[name].shape or z[name].tobytes()!=a[name].tobytes():
                        raise ValueError('original common input changed: '+name)
            bundles[str(int(cache))]=dict(path=str(dest),sha256=sha(dest))
            costs['public_preparations'].append(dict(cache=cache,constructor_seconds=construction,
                serialization_seconds=serialization,serialized_bytes=dest.stat().st_size,
                constructor_and_serialization_traced_current_bytes=current,
                constructor_and_serialization_traced_peak_bytes=peak,
                traced_preparation_excludes_preloaded_common_inputs=True,roundtrip=roundtrip))
            del donor,restored,arrays
        ref_started=time.perf_counter()
        synthetic=NP.random.Generator(NP.random.PCG64(1934)).standard_normal(a['Z'].shape)
        synthetic_sha=hashlib.sha256(synthetic.tobytes(order='C')).hexdigest()
        references={}
        for backend in ('BF','Generic'):
            if backend=='BF': dec=bf.BFDecoder(a['p'],a['w'],tm,a['totals'],selected=selected,cache=True)
            else:
                with NP.load(paths['Generic'],allow_pickle=False) as z:
                    ga=read_common(z)
                    if any(ga[n].dtype!=a[n].dtype or ga[n].shape!=a[n].shape or ga[n].tobytes()!=a[n].tobytes() for n in COMMON):
                        raise ValueError('Generic common frozen inputs')
                    dec=restore_generic(e2,z,ga)
                del ga
            dec.load_projected(synthetic);q=dec.queries(*a['queries'].T)
            values=complete_outputs(dec,q,a['contrasts'],8,backend=='BF')
            rp=stage/(backend+'_nonzero_reference.npz');write_npz(rp,values)
            references[backend]=dict(path=str(rp),sha256=sha(rp))
            del dec,q,values
        errors=compare_arrays(references['BF']['path'],references['Generic']['path'])
        if not all(v['pass_tolerance'] for v in errors.values()): raise ArithmeticError('independent reference agreement')
        costs.update(reference_build_and_check_seconds=time.perf_counter()-ref_started,
                     rss_after_preparation_bytes=rss(),reference_errors=errors)
        records.append(dict(id=mid,public_J=old[0]['public_J'],original_bundle=str(paths['BF']),
            original_bundle_sha256=digests['BF'],generic_bundle_sha256=digests['Generic'],prepared=bundles,
            references=references,nonzero_state_sha256=synthetic_sha,nonzero_state_shape=list(synthetic.shape)))
        allcost.append(costs)
        del a,tm,synthetic
    write_json(out/'preparation.json',dict(records=records,costs=allcost,elapsed_seconds=time.perf_counter()-started,
        process_lifetime_rss_peak_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024,
        includes_separate_reference_validation=True,refit=False,private_data_read=False))
    return records


def phase_record(log,seen,phase,dec=None,q=None,coef=None,outputs=None,loaded=None):
    current,peak=tracemalloc.get_traced_memory()
    new=sorted(set(sys.modules)-seen);seen.update(sys.modules)
    named={};owners={}
    roots={}
    if dec is not None: roots.update({'decoder.'+k:v for k,v in vars(dec).items()})
    if q is not None: roots.update({'query.'+k:v for k,v in q.items()})
    if coef is not None: roots['contrasts']=coef
    if outputs is not None: roots.update({'outputs.'+k:v for k,v in outputs.items()})
    if loaded is not None: roots.update({'loaded.'+k:v for k,v in loaded.items()})
    for name,a in roots.items():
        if not isinstance(a,NP.ndarray): continue
        base=a
        while isinstance(base.base,NP.ndarray): base=base.base
        label=owners.setdefault(id(base),len(owners))
        named[name]=dict(shape=list(a.shape),dtype=str(a.dtype),logical_bytes=int(a.nbytes),
            backing_owner=label,backing_bytes=int(base.nbytes),owning=bool(a.flags.owndata))
    log.append(dict(phase=phase,traced_current_before_observer_bytes=current,
        traced_peak_before_observer_bytes=peak,new_modules=new,process_rss_bytes=rss(),named_arrays=named))
    # Phase records remain live and can affect later diagnostic baselines.
    # No diagnostic memory number is used for budget feasibility.
    tracemalloc.reset_peak()


def worker(args):
    spec=pinned_json(args.spec,args.spec_sha)
    if spec['driver_sha256']!=sha(__file__) or spec['cpu']!=args.cpu or spec['host']!=socket.gethostname():
        raise ValueError('worker identity')
    checked(spec['protocol'],spec['protocol_sha256'])
    deadline=min(float(spec['deadline_epoch']),ABSOLUTE_DEADLINE);check_time(deadline)
    signal.signal(signal.SIGALRM,signal.SIG_DFL);signal.setitimer(signal.ITIMER_REAL,max(.001,deadline-time.time()))
    e2,bf,guard=load_modules()
    out=native_path(spec['out']);out.mkdir(exist_ok=False)
    bundle=native_path(spec['bundle']);block=int(spec['block_rows']);cache=bool(spec['cache'])
    if block not in BLOCKS or spec['loader'] not in ('original','prepared'): raise ValueError('unfrozen worker plan')
    diagnostic=bool(spec['diagnostic']);phases=[];seen=set(sys.modules) if diagnostic else None
    before=rss();cold_start=time.perf_counter()
    tracemalloc.start()
    checked(bundle,spec['bundle_sha256'])
    with NP.load(bundle,allow_pickle=False) as z:
        p,w,totals=z['p'],z['w'],z['totals']
        tm=dict(T=int(z['T'].item()),k=int(z['k'].item()),mu=z['mu'],prefix=z['prefix'])
        selected=None if bool(z['identity'].item()) else z['selected']
        group=z['actual_group'];Z=z['Z'];rows=z['queries'];coef=z['contrasts']
        if rows.shape!=(Q,3) or coef.shape!=(Q,C) or NP.count_nonzero(Z):
            raise ValueError('original public-zero complete-service contract')
        if diagnostic: phase_record(phases,seen,'bundle_loaded',coef=coef,
            loaded=dict(p=p,w=w,totals=totals,mu=tm['mu'],prefix=tm['prefix'],selected=selected,group=group,Z=Z,queries=rows))
        if spec['loader']=='original': dec=bf.BFDecoder(p,w,tm,totals,selected=selected,cache=cache)
        else: dec=restore_bf(bf,z,p,w,totals,tm,group,cache)
        if not NP.array_equal(dec.group,group): raise ValueError('group mismatch')
        if diagnostic: phase_record(phases,seen,'constructor_or_restore_complete',dec=dec,coef=coef,
            loaded=dict(p=p,w=w,totals=totals,mu=tm['mu'],prefix=tm['prefix'],selected=selected,group=group,Z=Z,queries=rows))
        dec.load_projected(Z)
        if diagnostic: phase_record(phases,seen,'projected_state_loaded',dec=dec,coef=coef,
            loaded=dict(p=p,w=w,totals=totals,mu=tm['mu'],prefix=tm['prefix'],selected=selected,group=group,Z=Z,queries=rows))
        q=dec.queries(*rows.T)
    del z,p,w,totals,tm,selected,group,Z,rows
    if diagnostic: phase_record(phases,seen,'queries_ready_loaded_temporaries_released',dec=dec,q=q,coef=coef)
    outputs={'answers':dec.answers(q)}
    if diagnostic: phase_record(phases,seen,'answers',dec,q,coef,outputs)
    outputs['full_cov']=dec.full_cov(q,block_rows=block)
    if diagnostic: phase_record(phases,seen,'full_covariance',dec,q,coef,outputs)
    c=dec.contrasts(q,coef)
    outputs['contrast_variance']=c['variance'];outputs['contrast_covariance']=c['covariance'];del c
    if diagnostic: phase_record(phases,seen,'eight_contrasts',dec,q,coef,outputs)
    validate_outputs(outputs)
    write_npz(out/'outputs.npz',outputs)
    if diagnostic: phase_record(phases,seen,'serialized_all_outputs_resident',dec,q,coef,outputs)
    current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    cold_elapsed=time.perf_counter()-cold_start
    inv=inventory(dec,q,coef,outputs);represented=inv['array_payload_bytes']+inv['python_metadata_bytes']
    charge=None if diagnostic else max(represented,peak)+RESERVE
    report=dict(status='DIAGNOSTIC_PUBLIC_SERVICE' if diagnostic else 'MEASURED_PUBLIC_SERVICE',
        measurement_id=spec['measurement_id'],physical_plan_id=spec['physical_plan_id'],
        backend='BF',loader=spec['loader'],cache=cache,block_rows=block,diagnostic=diagnostic,
        q=Q,r=C,public_J=spec['public_J'],state='public_zero',
        outputs={k:list(v.shape) for k,v in outputs.items()},inventory=inv,
        represented_live_bytes=represented,allocator_traced_current_bytes=current,
        allocator_traced_peak_bytes=None if diagnostic else peak,charged_peak_bytes=charge,
        native_reserve_bytes=RESERVE,native_reserve_basis=spec['native_reserve_basis'],
        budget_pass={} if diagnostic else {str(b):not inv['foreign_backing_types'] and charge<b*2**20 for b in BUDGETS_MIB},
        budget_metric='max(reachable_array_plus_metadata,scoped_tracemalloc_peak)+native_reserve',
        strict_less=True,budget_is_process_rss=False,native_allocator_bound_proved=False,
        all_requested_outputs_resident_through_serialization=True,
        uninterrupted_cold_trace=not diagnostic,diagnostic_phase_resets=diagnostic,
        diagnostic_observer_allocations_not_subtracted=True,
        bf_public_constructor_prepared_offline=spec['loader']=='prepared',
        projected_state_loading_inside_cold_trace=True,
        bf_mode_cache_construction_in_cold_trace=cache and spec['loader']=='original',
        cold_trace_seconds=cold_elapsed,instrumented_timings_are_not_latency_results=True,
        process_rss_after_imports_bytes=before,process_rss_end_bytes=rss(),
        process_lifetime_rss_peak_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024,
        input_bundle_sha256=spec['bundle_sha256'],outputs_sha256=sha(out/'outputs.npz'),
        source_sha256=sha(__file__),bf_sha256=BF_SHA,e2_sha256=E2_SHA,runtime_guard=guard,
        protocol_sha256=spec['protocol_sha256'],original_science_deadline=ABSOLUTE_DEADLINE,
        protected_relation_read=False,private_release_read=False,phases=phases)
    # Independent synthetic-state correctness happens only AFTER the charge/RSS snapshot.
    synthetic=NP.random.Generator(NP.random.PCG64(1934)).standard_normal((dec.m,dec.k))
    digest=hashlib.sha256(synthetic.tobytes(order='C')).hexdigest()
    if digest!=spec['nonzero_state_sha256']: raise ValueError('shared nonzero state identity')
    dec.load_projected(synthetic)
    nonzero=complete_outputs(dec,q,coef,block)
    npz=out/'nonzero_outputs.npz';write_npz(npz,nonzero)
    checks={}
    for backend,reference in spec['references'].items():
        checked(reference['path'],reference['sha256'])
        checks[backend]=compare_arrays(npz,reference['path'])
    passed=all(v['pass_tolerance'] for check in checks.values() for v in check.values())
    report.update(nonzero_public_seed=1934,nonzero_state_sha256=digest,
        nonzero_state_shape=list(synthetic.shape),nonzero_outputs_sha256=sha(npz),
        complete_nonzero_outputs_recomputed=True,nonzero_check_after_trace=True,
        nonzero_checks=checks,nonzero_check_pass=passed,elapsed_end_epoch=time.time())
    write_json(out/'report.json',report)
    print(json.dumps(dict(id=spec['physical_plan_id'],status=report['status'],
                          charged_peak_bytes=charge,nonzero_pass=passed)),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
    return 0 if passed and not inv['foreign_backing_types'] else 2


def configuration_table(scope):
    ids=TARGET_IDS if scope=='hdmm_laplace' else ALL_IDS
    rows=[]
    for mi,mid in enumerate(ids):
        for ci,cache in enumerate((False,True)):
            for bi,block in enumerate(BLOCKS):
                loaders=['original','prepared'] if mid in TARGET_IDS else ['prepared']
                if (mi+ci+bi)%2: loaders.reverse()
                for loader in loaders:
                    rows.append(dict(measurement_id=mid,loader=loader,cache=cache,block_rows=block,diagnostic=False))
    for mi,mid in enumerate(TARGET_IDS):
        for ci,cache in enumerate((False,True)):
            loaders=['original','prepared'] if (mi+ci)%2==0 else ['prepared','original']
            for loader in loaders:
                rows.append(dict(measurement_id=mid,loader=loader,cache=cache,block_rows=8,diagnostic=True))
    for r in rows:
        r['physical_plan_id']=r['measurement_id']+'__BF_'+r['loader']+'_cache'+str(int(r['cache']))+'_b'+str(r['block_rows'])+('_diagnostic' if r['diagnostic'] else '')
    if len(rows)!=(40 if scope=='hdmm_laplace' else 120): raise AssertionError('frozen case count')
    return ids,rows


def choose(rows):
    def pick(budget):
        feasible=[r for r in rows if r['charged_peak_bytes']<budget and not r['inventory']['foreign_backing_types']]
        best=min(feasible,key=lambda r:(r['public_J'],r['charged_peak_bytes'],r['measurement_id'],r['physical_plan_id'])) if feasible else None
        return dict(budget_bytes=budget,feasible_cells=len(feasible),
            feasible_measurements=len({r['measurement_id'] for r in feasible}),
            selected=None if best is None else {k:best[k] for k in ('measurement_id','physical_plan_id','public_J','charged_peak_bytes')})
    fixed={str(b):pick(b*2**20) for b in BUDGETS_MIB}
    allthresholds=[pick(b) for b in sorted({int(r['charged_peak_bytes'])+1 for r in rows})]
    return dict(fixed_budgets_mib=fixed,all_charged_thresholds_plus_one=allthresholds)


def supervisor(args):
    start=time.time();deadline=min(start+570.,ABSOLUTE_DEADLINE)
    check_time(deadline,20)
    signal.signal(signal.SIGALRM,signal.SIG_DFL);signal.setitimer(signal.ITIMER_REAL,max(.001,deadline-time.time()))
    out=native_path(args.out or ROOT/'results/BF_preparation_v403');out.mkdir(exist_ok=False)
    for name in ('bundles','specs','workers','logs'): (out/name).mkdir()
    ids,configurations=configuration_table(args.scope)
    protocol=dict(status='PUBLIC_BF_PREPARATION_PROTOCOL_FROZEN',scope=args.scope,
        start_epoch=start,deadline_epoch=deadline,original_science_deadline=ABSOLUTE_DEADLINE,
        local_hard_cap_seconds=570,host=socket.gethostname(),cpu=args.cpu,threads=1,gpu=False,
        configurations=configurations,expected_main_cells=len(configurations)-8,expected_diagnostic_cells=8,
        measurement_ids=list(ids),source_sha256=sha(__file__),source_pins=SOURCE_PINS,
        original_measurements_sha256=MEASUREMENTS_SHA,numpy_source_pins=NUMPY_PINS,
        cold_contract='v175 public-zero load/hash through serialization; all four outputs resident; unchanged reserve',
        q=Q,r=C,blocks=list(BLOCKS),budgets_mib=list(BUDGETS_MIB),native_reserve_bytes=RESERVE,
        bf_public_preparation='original constructor state before load_projected, exact byte round trip; no serving kernels changed',
        generic_reference='original fully prepared complete key-factor bundle; no new factorization/refit',
        nonzero_check='all new cells recompute all four outputs after charge on PCG64(1934) standard normal public Z; BF and Generic references',
        tolerance=dict(max_abs_scaled=1e-8,frobenius_relative_with_unit_floor=1e-8,direct_vs_full_contrast_scaled=1e-8),
        diagnostics='8 separate b8 fresh workers; phase resets and named arrays/new modules; never used for eligibility',
        preparation_timing='constructor and serialization reported separately; reference validation separately reported',
        private_data_read=False,private_release_read=False,calibration_changed=False,
        future_clock_reset=False,old_gate_supervisor_executed=False,automatic_retry=False,
        full_family_prepared_claim_requires_scope_all12=True,conditional_error_join_performed=False)
    write_json(out/'protocol.json',protocol)
    history,reserve=old_records()
    (out/'historical_measurements.json').write_bytes(checked(ROOT/'results/physical_plan_v175/measurements.json',MEASUREMENTS_SHA).read_bytes())
    e2,bf,guard=load_modules()
    prepared=prepared_inputs(out,ids,history,e2,bf,deadline);byid={r['id']:r for r in prepared}
    tasks=[]
    for cfg in configurations:
        m=byid[cfg['measurement_id']]
        bundle=dict(path=m['original_bundle'],sha256=m['original_bundle_sha256']) if cfg['loader']=='original' else m['prepared'][str(int(cfg['cache']))]
        spec=dict(cfg,public_J=m['public_J'],bundle=bundle['path'],bundle_sha256=bundle['sha256'],
            references=m['references'],nonzero_state_sha256=m['nonzero_state_sha256'],
            out=str(out/'workers'/cfg['physical_plan_id']),native_reserve_basis=reserve,
            protocol=str(out/'protocol.json'),protocol_sha256=sha(out/'protocol.json'),
            driver_sha256=sha(__file__),host=socket.gethostname(),cpu=args.cpu,
            deadline_epoch=deadline-5.)
        sp=out/'specs'/(cfg['physical_plan_id']+'.json');write_json(sp,spec)
        tasks.append((spec,sp,sha(sp)))
    reports=[]
    for spec,sp,digest in tasks:
        pid=spec['physical_plan_id'];remaining=min(45.,deadline-time.time()-5.)
        if remaining<=0:
            reports.append(dict(id=pid,status='NOT_STARTED_DEADLINE'));continue
        command=[sys.executable,'-B',str(Path(__file__).resolve()),'--root',str(ROOT),'--cpu',str(args.cpu),
                 'worker','--spec',str(sp),'--spec-sha',digest]
        try:
            p=subprocess.run(command,capture_output=True,text=True,timeout=remaining)
            (out/'logs'/(pid+'.stdout')).write_text(p.stdout)
            (out/'logs'/(pid+'.stderr')).write_text(p.stderr)
            rp=Path(spec['out'])/'report.json'
            if p.returncode or not rp.is_file():
                reports.append(dict(id=pid,status='WORKER_FAILED',exit_code=p.returncode));continue
            row=json.loads(rp.read_text())
            if (row['physical_plan_id']!=pid or row['input_bundle_sha256']!=spec['bundle_sha256']
                or row['source_sha256']!=protocol['source_sha256'] or not row['nonzero_check_pass']):
                raise ValueError('worker provenance or correctness')
            for name,key in [('outputs.npz','outputs_sha256'),('nonzero_outputs.npz','nonzero_outputs_sha256')]:
                checked(Path(spec['out'])/name,row[key])
            row['report_sha256']=sha(rp);row['report_path']=str(rp.relative_to(out));reports.append(row)
        except subprocess.TimeoutExpired as exc:
            (out/'logs'/(pid+'.timeout')).write_text(str(exc))
            reports.append(dict(id=pid,status='WORKER_TIMEOUT'))
    main=[r for r in reports if r.get('status')=='MEASURED_PUBLIC_SERVICE']
    diagnostics=[r for r in reports if r.get('status')=='DIAGNOSTIC_PUBLIC_SERVICE']
    complete=(len(main)==len(configurations)-8 and len(diagnostics)==8
              and all(r['nonzero_check_pass'] and not r['inventory']['foreign_backing_types'] for r in main+diagnostics))
    zero_checks=[]
    if complete:
        for mid in ids:
            rows=[r for r in main if r['measurement_id']==mid]
            ref=next(r for r in rows if r['loader']==('original' if mid in TARGET_IDS else 'prepared')
                     and r['cache'] is True and r['block_rows']==8)
            reference=out/'workers'/ref['physical_plan_id']/'outputs.npz'
            for r in rows:
                check_time(deadline)
                errors=compare_arrays(out/'workers'/r['physical_plan_id']/'outputs.npz',reference)
                zero_checks.append(dict(id=r['physical_plan_id'],reference=ref['physical_plan_id'],errors=errors))
                complete=complete and all(v['pass_tolerance'] for v in errors.values())
    write_json(out/'measurements.json',dict(rows=reports,expected_main=len(configurations)-8,expected_diagnostic=8))
    write_json(out/'numerical_agreement.json',dict(complete=complete,zero_checks=zero_checks,
        nonzero_checks_in_all_worker_reports=True,public_state_roundtrip_in_preparation=True))
    policies={};crossings=[]
    if complete:
        # Target scope is explicitly partial; no strengthened full12 claim from 16 prepared cells.
        oldscope=[r for r in history if r['measurement_id'] in ids]
        groups={'historical_Generic':[r for r in oldscope if r['backend']=='Generic'],
                'historical_BF':[r for r in oldscope if r['backend']=='BF'],
                'prepared_BF':[r for r in main if r['loader']=='prepared'],
                'remeasured_original_BF':[r for r in main if r['loader']=='original']}
        groups['strengthened_BF']=groups['historical_BF']+groups['prepared_BF']
        groups['combined']=groups['strengthened_BF']+groups['historical_Generic']
        policies={name:choose(rows) for name,rows in groups.items()}
        for r in groups['prepared_BF']:
            old=next(x for x in oldscope if x['backend']=='BF' and x['measurement_id']==r['measurement_id']
                     and x['cache']==r['cache'] and x['block_rows']==r['block_rows'])
            crossings.append(dict(physical_plan_id=r['physical_plan_id'],measurement_id=r['measurement_id'],
                historical_original_charge=old['charged_peak_bytes'],prepared_charge=r['charged_peak_bytes'],
                historical_pass_3_mib=old['charged_peak_bytes']<3*2**20,prepared_pass_3_mib=r['charged_peak_bytes']<3*2**20,
                crossed_into_3_mib=old['charged_peak_bytes']>=3*2**20 and r['charged_peak_bytes']<3*2**20))
    result=dict(status='COMPLETE_PUBLIC_BF_PREPARATION_COMPARISON' if complete else 'INCOMPLETE_NO_SELECTION',
        scope=args.scope,measured_main_cells=len(main),measured_diagnostic_cells=len(diagnostics),
        expected_main_cells=len(configurations)-8,expected_diagnostic_cells=8,all12_prepared_complete=complete and args.scope=='all12',
        protocol_sha256=sha(out/'protocol.json'),measurements_sha256=sha(out/'measurements.json'),
        preparation_sha256=sha(out/'preparation.json'),numerical_agreement_sha256=sha(out/'numerical_agreement.json'),
        historical_measurements_sha256=MEASUREMENTS_SHA,policies=policies,threshold_3_mib_by_plan=crossings,
        policy_measurement_scope=list(ids),historical_rows_are_pinned_references_not_new_measurements=True,
        remeasured_original_controls_not_extra_plan_candidates=True,
        changed_headline_requires_updated_complete_public_selection_and_existing_error_join=True,
        runtime_guard=guard,elapsed_seconds=time.time()-start,original_science_deadline=ABSOLUTE_DEADLINE,
        deadline_epoch=deadline,private_data_read=False,conditional_mse_read=False,
        finite_family_interval_certificate_extended=False,instrumented_timings_are_not_latency_results=True)
    write_json(out/'result.json',result)
    print(json.dumps(dict(status=result['status'],scope=args.scope,out=str(out),elapsed_seconds=result['elapsed_seconds'],
        crossed_3_mib=sum(r['crossed_into_3_mib'] for r in crossings))),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
    return 0 if complete else 2


def main():
    global ROOT
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=Path('/home/fuyue_spark2/association_vldb_20261127'))
    ap.add_argument('--cpu',type=int,required=True)
    sub=ap.add_subparsers(dest='action',required=True)
    p=sub.add_parser('run');p.add_argument('--scope',choices=('hdmm_laplace','all12'),required=True);p.add_argument('--out',type=Path)
    p=sub.add_parser('worker');p.add_argument('--spec',type=Path,required=True);p.add_argument('--spec-sha',required=True)
    args=ap.parse_args();ROOT=args.root
    if not ROOT.is_absolute() or not ROOT.is_dir() or ROOT.is_symlink() or '..' in ROOT.parts: raise ValueError('native root')
    if args.cpu not in os.sched_getaffinity(0): raise ValueError('CPU outside authorized affinity')
    os.sched_setaffinity(0,{args.cpu})
    bind_helpers()
    if args.action=='worker': return worker(args)
    return supervisor(args)


if __name__=='__main__': raise SystemExit(main())
