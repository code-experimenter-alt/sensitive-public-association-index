#!/usr/bin/env python3
"""Draft only: public-zero complete-service physical-plan comparison.

This file has not been executed by its author. It reads public prepared states
only, never the protected relation, per-query truth, private seeds, or releases.
The original absolute science deadline is immutable. No strategy is fitted.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import resource
import signal
import socket
import subprocess
import sys
import time
import tracemalloc

ABSOLUTE_DEADLINE = 1795801352.024766
ROOT = Path('/home/fuyue_spark2/association_vldb_20261127')
HOST = 'aitopatom-0372'
BF_SHA = '61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020'
E2_SHA = 'a20f0f96bd43459e2e71b0255a32bb3fdc7d18598705ad15ebe881fa48e12baf'
GUARD_SHA = 'bdda04ac16b70e8becb1ff40c35a44ec8722f8d5687963204932fc763054513e'
BASE_SHA = '57f5601ae07ed57ca854a34f95507259a344be767aad62f8dc31ac95821c8eef'
HDMM_SHA = '20424cbe6c347c75e5497d9f5edf43ab287265c59f195851708450b186db6cbf'
PRIOR_SHA = '040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f'
QUERIES_SHA = '2ddaf91c8fc630476dd833bbcf12eb234da31c56a2e5c03663ac7f242eb9bedb'
BASE_IDS = tuple(k+'_'+s for k in ('Identity','ExactTime','HashTime8','HashTime64')
                 for s in ('identity','Sother'))
HDMM_IDS = tuple('HDMM_'+k+'_'+s for k in ('gaussian','laplace')
                 for s in ('identity','Sother'))
BLOCKS = (1, 8, 32, 128)
BUDGETS_MIB = (2, 3, 4, 8)
N, T, Q, C = 266, 368, 128, 8
RESERVE = 262144
NP = None


def check_time(deadline, reserve=0.0):
    if time.time() >= min(deadline, ABSOLUTE_DEADLINE)-reserve:
        raise TimeoutError('original science deadline / bounded work order')


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def native_path(path):
    p=Path(path)
    if not p.is_absolute(): p=ROOT/p
    p.relative_to(ROOT)
    for a in (p, *p.parents):
        if a.is_symlink(): raise ValueError('symlink in native path')
        if a==ROOT: break
    return p


def checked(path, digest):
    p=native_path(path)
    if not p.is_file() or sha(p)!=digest: raise ValueError('input SHA: '+str(p))
    return p


def pinned_json(path, digest):
    return json.loads(checked(path,digest).read_text(encoding='utf-8'))


def write_json(path, obj):
    with Path(path).open('x',encoding='utf-8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')


def write_npz(path, arrays):
    with Path(path).open('xb') as f: NP.savez(f,**arrays)


def module(path, digest, name):
    p=checked(path,digest)
    spec=importlib.util.spec_from_file_location(name,p)
    obj=importlib.util.module_from_spec(spec);sys.modules[name]=obj
    spec.loader.exec_module(obj)
    return obj


def load_modules():
    # E2 must be imported FIRST: it rejects a prior NumPy import.
    global NP
    if 'numpy' in sys.modules: raise RuntimeError('fresh interpreter required')
    for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS',
                'NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS','BLIS_NUM_THREADS'):
        os.environ[key]='1'
    src=ROOT/'work/repro/src'
    e2=module(src/'e2e5_taxi_v85.py',E2_SHA,'physical_plan_e2')
    import numpy as np
    NP=np
    bf=module(src/'basis_free_ieee_v78.py',BF_SHA,'physical_plan_bf')
    guard=module(src/'public_interval_runtime_guard_draft.py',GUARD_SHA,'physical_plan_guard')
    report=guard.runtime_guard()
    return e2,bf,report


def inventory(*roots):
    seen=set();payload=metadata=0;foreign=[]
    def walk(x):
        nonlocal payload,metadata
        if id(x) in seen:return
        seen.add(id(x))
        if isinstance(x,NP.ndarray):
            metadata+=sys.getsizeof(x)-(int(x.nbytes) if x.flags.owndata else 0)
            if x.flags.owndata:payload+=int(x.nbytes)
            elif isinstance(x.base,NP.ndarray):walk(x.base)
            else:foreign.append(type(x.base).__name__)
        else:
            metadata+=sys.getsizeof(x)
            if isinstance(x,dict):
                for k,v in x.items():walk(k);walk(v)
            elif isinstance(x,(list,tuple,set,frozenset)):
                for v in x:walk(v)
            elif hasattr(x,'__dict__'):walk(vars(x))
    for root in roots:walk(root)
    return dict(array_payload_bytes=payload,python_metadata_bytes=metadata,
                foreign_backing_types=foreign)


def rss():
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith('VmRSS:'):return int(line.split()[1])*1024
    raise RuntimeError('Linux RSS unavailable')


def blocked_generic_class(e2):
    class BlockedGeneric(e2.GenericSpectral):
        # Same complete spectral estimator. Only query-row scheduling changes.
        def answers(self,q):
            out=self.p[q['x']]*(self.totals[q['r']]-self.totals[q['l']])
            for lo in range(0,q['n'],self.block_rows):
                hi=min(q['n'],lo+self.block_rows)
                value=q['cross'][lo:hi]@self.state
                nu=(self.prefix[:,q['r'][lo:hi]]-self.prefix[:,q['l'][lo:hi]]).T
                out[lo:hi]+=NP.sum(value*nu,axis=1)
            return out
        def full_cov(self,q):
            out=NP.zeros((q['n'],q['n']))
            for j in range(self.k):
                gain=self._gain(j,q)
                gain*=self._nu(j,q)[:,None]
                for lo in range(0,q['n'],self.block_rows):
                    hi=min(q['n'],lo+self.block_rows)
                    out[lo:hi]+=gain[lo:hi]@gain.T
            return out
        def contrasts(self,q,coef):
            out=NP.zeros((coef.shape[1],coef.shape[1]))
            for j in range(self.k):
                weights=NP.zeros((self.m,coef.shape[1]))
                denominator=1.+self.mu[j]*self.alpha
                nu=self._nu(j,q)
                for lo in range(0,q['n'],self.block_rows):
                    hi=min(q['n'],lo+self.block_rows)
                    gain=q['cross'][lo:hi]/denominator[None,:]
                    weights+=gain.T@(nu[lo:hi,None]*coef[lo:hi])
                out+=weights.T@weights
            return dict(variance=NP.diag(out).copy(),covariance=out)
    return BlockedGeneric


def worker(args):
    spec=pinned_json(args.spec,args.spec_sha)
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
      block_rows=block,q=Q,r=C,public_J=spec['public_J'],state='public_zero',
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
    write_json(out/'report.json',report)
    print(json.dumps(dict(status=report['status'],id=spec['physical_plan_id'],charged_peak_bytes=charge)),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)


def common_arrays(p,w,tm,totals,selected,group,rows,coef,Z):
    return dict(p=p,w=w,totals=totals,T=NP.int64(T),k=NP.int64(len(tm['mu'])),
                mu=tm['mu'],prefix=tm['prefix'],identity=NP.bool_(selected is None),
                selected=NP.asarray([] if selected is None else selected,dtype=NP.int64),
                actual_group=group,Z=Z,queries=rows,contrasts=coef)


def prepare(args,out,e2,bf,deadline):
    base_path=ROOT/'results/taxi_core_e05_v78/public_design.json'
    hd_path=ROOT/'results/hdmm_common_e0p5_v89/public_design.json'
    base=pinned_json(base_path,BASE_SHA);hd=pinned_json(hd_path,HDMM_SHA)
    if {r['id'] for r in base['candidates']}!=set(BASE_IDS):raise ValueError('eight base candidates required')
    if {r['id'] for r in hd['candidates']}!=set(HDMM_IDS):raise ValueError('four HDMM candidates required')
    raw=pinned_json(ROOT/'results/taxi_core_e05_v63/queries_1152.json',QUERIES_SHA)
    rows=NP.asarray(raw['public128'],dtype=NP.int64)
    if rows.shape!=(Q,3):raise ValueError('frozen Public128')
    coef=NP.zeros((Q,C));j=NP.arange(C);coef[2*j,j]=1.;coef[2*j+1,j]=-1.
    selected=NP.unique(rows[:,0]);assert len(selected)==8
    contracts=[r['gate']['contract'] for r in base['candidates']]
    for c in contracts:
        if (c['q']!=Q or c['r']!=C or c['native_reserve_bytes']!=RESERVE or
            not c['all_outputs_resident'] or c['block_rows']!=8):raise ValueError('original contract changed')
    reserve_basis=contracts[0]['native_reserve_basis']
    if any(c['native_reserve_basis']!=reserve_basis for c in contracts):raise ValueError('reserve mismatch')
    public_prior=checked(ROOT/'results/taxi_core_e05_v63/public_prior.npz',PRIOR_SHA)
    with NP.load(public_prior,allow_pickle=False) as z:p,w,t=[z[k].copy() for k in ('p','w','public_time_totals')]
    if p.shape!=(N,) or w.shape!=(N,) or t.shape!=(T,):raise ValueError('public prior dimensions')
    totals=NP.r_[0.,NP.cumsum(t)]
    prepared=[];generic_factors={};preparation=[]
    for rec in sorted(base['candidates']+hd['candidates'],key=lambda r:r['id']):
        check_time(deadline,60)
        mid=rec['id'];selected_keys=None if rec['partition']=='identity' else selected
        source_refs={}
        if mid in BASE_IDS:
            src=base_path.parent/'memory'/mid/'public_service_bundle.npz'
            digest=rec['gate']['public_bundle_sha256'];checked(src,digest)
            with NP.load(src,allow_pickle=False) as z:
                a={k:z[k].copy() for k in ('p','w','totals','mu','prefix','actual_group','Z','queries','contrasts')}
                if int(z['T'].item())!=T or len(a['mu'])!=int(z['k'].item()):raise ValueError('base time dimensions')
                if bool(z['identity'].item())!=(selected_keys is None):raise ValueError('base partition')
            if not all(NP.array_equal(a[k],v) for k,v in [('p',p),('w',w),('totals',totals),('queries',rows),('contrasts',coef)]):
                raise ValueError('base frozen public arrays changed')
            if NP.count_nonzero(a['Z']):raise ValueError('source is not public zero')
            tm=dict(T=T,k=len(a['mu']),mu=a['mu'],prefix=a['prefix'])
            common=common_arrays(p,w,tm,totals,selected_keys,a['actual_group'],rows,coef,a['Z'])
            J=float(rec['J']['public128']['value']);source_refs[str(src.relative_to(ROOT))]=digest
            del a
        else:
            tp=checked(hd_path.parent/rec['time_state_file'],rec['time_state_sha256'])
            sp=checked(hd_path.parent/rec['public_state_file'],rec['public_state_sha256'])
            with NP.load(tp,allow_pickle=False) as z:mu,prefix=z['mu'].copy(),z['prefix'].copy()
            tm=dict(T=T,k=len(mu),mu=mu,prefix=prefix)
            with NP.load(sp,allow_pickle=False) as z:
                if not NP.array_equal(z['p'],p) or not NP.array_equal(z['w'],w) or not NP.array_equal(z['public_time_totals'],t):raise ValueError('HDMM prior changed')
                mask=z['cohort']=='public128'
                if int(mask.sum())!=Q or not NP.array_equal(z['rows'][mask],rows):raise ValueError('HDMM frozen rows')
                public_j=z['public_J'][mask];J=float(NP.mean(public_j));group=z['group'].copy()
            common=common_arrays(p,w,tm,totals,selected_keys,group,rows,coef,NP.zeros((int(rec['actual_groups']),len(mu))))
            source_refs={str(tp.relative_to(ROOT)):rec['time_state_sha256'],str(sp.relative_to(ROOT)):rec['public_state_sha256']}
        if not math.isfinite(J) or J<0 or common['prefix'].shape!=(len(common['mu']),T+1):raise ValueError('invalid public model')
        d=out/'bundles'/mid;d.mkdir()
        write_npz(d/'BF_public_zero.npz',common)
        partition='identity' if selected_keys is None else 'Sother'
        if partition not in generic_factors:
            started=time.perf_counter();gen=e2.GenericSpectral(p,w,tm,totals,selected_keys)
            if not NP.array_equal(gen.group,common['actual_group']):raise ValueError('Generic/BF partition')
            generic_factors[partition]=dict(generic_basis=gen.basis.copy(),generic_alpha=gen.alpha.copy(),
                generic_cross=NP.empty((0,0)) if gen.cross is None else gen.cross.copy())
            preparation.append(dict(partition=partition,public_key_factor_seconds=time.perf_counter()-started,
                key_basis_shape=list(gen.basis.shape),retained_all_key_modes=True))
            del gen
        write_npz(d/'Generic_public_zero.npz',dict(common,**generic_factors[partition]))
        prepared.append(dict(id=mid,public_J=J,partition=partition,time_modes=len(common['mu']),
            sources=source_refs,bundles={name:dict(path=str(d/(name+'_public_zero.npz')),
            sha256=sha(d/(name+'_public_zero.npz'))) for name in ('BF','Generic')}))
        del common,tm
    return prepared,reserve_basis,preparation


def compare_arrays(path,reference):
    rows={}
    with NP.load(path,allow_pickle=False) as got,NP.load(reference,allow_pickle=False) as ref:
        for key in ('answers','full_cov','contrast_variance','contrast_covariance'):
            a,b=got[key],ref[key]
            if a.shape!=b.shape or not NP.isfinite(a).all():raise ArithmeticError('output shape/nonfinite')
            diff=a-b;scale=max(1.,float(NP.max(NP.abs(b))))
            maximum=float(NP.max(NP.abs(diff)));relative=float(NP.linalg.norm(diff.ravel())/max(1.,NP.linalg.norm(b.ravel())))
            rows[key]=dict(max_abs=maximum,max_abs_scaled=maximum/scale,frobenius_relative_with_unit_floor=relative,
                           pass_tolerance=maximum<=1e-8*scale and relative<=1e-8)
        coef=NP.zeros((Q,C));j=NP.arange(C);coef[2*j,j]=1.;coef[2*j+1,j]=-1.
        projected=coef.T@got['full_cov']@coef
        d=projected-got['contrast_covariance'];scale=max(1.,float(NP.max(NP.abs(projected))))
        rows['direct_vs_full_contrast']=dict(max_abs=float(NP.max(NP.abs(d))),pass_tolerance=bool(NP.max(NP.abs(d))<=1e-8*scale))
    return rows


def supervisor(args):
    start=time.time();deadline=min(start+min(args.max_seconds,3600.),ABSOLUTE_DEADLINE-10.)
    check_time(deadline,120)
    # Hard native wall bound covers preparation and blocking numerical calls too.
    # Every child also receives this same absolute deadline before it imports NumPy.
    signal.signal(signal.SIGALRM,signal.SIG_DFL)
    signal.setitimer(signal.ITIMER_REAL,max(.001,deadline-time.time()))
    clock=json.loads((ROOT/'setup/SCIENCE_CLOCK.json').read_text())
    if clock['deadline_epoch']!=ABSOLUTE_DEADLINE:raise ValueError('science clock changed')
    e2,bf,guard=load_modules()
    out=native_path(args.out);out.mkdir(exist_ok=False)
    for name in ('bundles','specs','workers','logs'): (out/name).mkdir()
    measured,reserve_basis,preparation=prepare(args,out,e2,bf,deadline)
    configurations=[dict(backend='Generic',cache=None,block_rows=b) for b in BLOCKS]
    configurations += [dict(backend='BF',cache=c,block_rows=b) for c in (False,True) for b in BLOCKS]
    assert len(measured)==12 and len(configurations)==12
    protocol=dict(status='PUBLIC_PHYSICAL_PLAN_PROTOCOL_FROZEN',epsilon=.5,
      original_science_deadline=ABSOLUTE_DEADLINE,work_order_started_epoch=start,deadline_epoch=deadline,
      worker_seconds=args.worker_seconds,jobs=args.jobs,measurement_ids=[m['id'] for m in measured],
      configurations=configurations,expected_cells=144,budgets_mib=BUDGETS_MIB,public_states=measured,
      contract=dict(q=Q,r=C,outputs=['answers','full_cov','contrast_variance','contrast_covariance'],
      contrasts='column j=e_(2j)-e_(2j+1), j=0..7; original Public128 order',
      all_outputs_resident_through_serialization=True,cold_loading_through_serialization=True,
      native_reserve_bytes=RESERVE,native_reserve_basis=reserve_basis,
      budget_metric='max(reachable_array_plus_metadata,scoped_tracemalloc_peak)+native_reserve',strict_less=True),
      generic_preparation='public complete key factors serialized before cold service; no serving-time key SVD',
      generic_blocking='row-blocked answers and covariance writes; streamed contrast weights; complete modes',
      bf_blocking='full covariance row blocks; original answers and contrast kernels',
      bf_cache_preparation='small G/Q cache constructed during cold loading and charged; Generic key-SVD prepared offline',
      pools=['base8','full12'],
      breakpoint_rule='all distinct measured charges plus one byte, with strict charged<budget; retain every change of publicly selected measurement',
      cache_scope='BF G/Q 2x2 mode constants only; time prefixes and full output retained for all plans',
      public_factor_preparation=preparation,runtime_guard=guard,
      source_sha256=sha(__file__),bf_sha256=BF_SHA,e2_sha256=E2_SHA,
      base_design_sha256=BASE_SHA,hdmm_design_sha256=HDMM_SHA,
      selection='minimum public_J among measured feasible cells; ties by charged_peak_bytes then measurement/physical id',
      conditional_mse_join='not performed here; seal public choices first, then join existing immutable aggregate result by measurement id',
      precision='binary64, no truncation/ridge/clipping/PSD repair',
      private_data_read=False,private_release_read=False,noise_generated=False,
      latency_claim=False,finite_family_interval_certificate_extended=False)
    write_json(out/'protocol.json',protocol)
    tasks=[]
    for m in measured:
        for c in configurations:
            suffix=c['backend']+('_cache'+str(int(c['cache'])) if c['backend']=='BF' else '')+'_b'+str(c['block_rows'])
            pid=m['id']+'__'+suffix;bundle=m['bundles'][c['backend']]
            spec=dict(measurement_id=m['id'],physical_plan_id=pid,public_J=m['public_J'],**c,
                bundle=bundle['path'],bundle_sha256=bundle['sha256'],out=str(out/'workers'/pid),
                native_reserve_basis=reserve_basis,deadline_epoch=deadline)
            sp=out/'specs'/(pid+'.json');write_json(sp,spec);tasks.append((spec,sp,sha(sp)))
    def one(item):
        spec,path,digest=item;pid=spec['physical_plan_id']
        remaining=min(float(args.worker_seconds),deadline-time.time()-5.)
        if remaining<=0:return dict(id=pid,status='NOT_STARTED_DEADLINE')
        argv=[sys.executable,'-B',str(Path(__file__).resolve()),'worker','--spec',str(path),'--spec-sha',digest]
        try:
            p=subprocess.run(argv,capture_output=True,text=True,timeout=remaining)
            (out/'logs'/(pid+'.stdout')).write_text(p.stdout)
            (out/'logs'/(pid+'.stderr')).write_text(p.stderr)
            rp=Path(spec['out'])/'report.json'
            if p.returncode or not rp.is_file():return dict(id=pid,status='WORKER_FAILED',exit_code=p.returncode)
            r=json.loads(rp.read_text())
            if (r['input_bundle_sha256']!=spec['bundle_sha256'] or r['physical_plan_id']!=pid
                or r['source_sha256']!=sha(__file__)):raise ValueError('worker provenance')
            r['report_sha256']=sha(rp);r['report_path']=str(rp.relative_to(out));return r
        except subprocess.TimeoutExpired as ex:
            (out/'logs'/(pid+'.timeout')).write_text(str(ex))
            return dict(id=pid,status='WORKER_TIMEOUT')
    canary_ids={'ExactTime_identity__BF_cache1_b8','ExactTime_identity__Generic_b128'}
    canaries=[one(t) for t in tasks if t[0]['physical_plan_id'] in canary_ids]
    canary_ok=len(canaries)==2 and all(r.get('status')=='MEASURED_PUBLIC_SERVICE' for r in canaries)
    if canary_ok:
        a=out/'workers'/'ExactTime_identity__Generic_b128'/'outputs.npz'
        b=out/'workers'/'ExactTime_identity__BF_cache1_b8'/'outputs.npz'
        canary_errors=compare_arrays(a,b);canary_ok=all(x['pass_tolerance'] for x in canary_errors.values())
    else:canary_errors={}
    write_json(out/'canary.json',dict(complete=canary_ok,cases=[r.get('physical_plan_id',r.get('id')) for r in canaries],errors=canary_errors))
    if not canary_ok:
        write_json(out/'public_choices.json',dict(status='CANARY_FAILED_NO_EXPANSION',expected_cells=144,rows=canaries))
        print(json.dumps(dict(status='CANARY_FAILED_NO_EXPANSION',out=str(out))),flush=True)
        return 2
    remaining_tasks=[t for t in tasks if t[0]['physical_plan_id'] not in canary_ids]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rest=list(pool.map(one,remaining_tasks))
    report_map={r.get('physical_plan_id',r.get('id')):r for r in canaries+rest}
    reports=[report_map[t[0]['physical_plan_id']] for t in tasks]
    write_json(out/'measurements.json',dict(rows=reports,expected=144,elapsed_seconds=time.time()-start))
    complete=all(r.get('status')=='MEASURED_PUBLIC_SERVICE' and not r['inventory']['foreign_backing_types'] for r in reports)
    checks=[]
    if complete:
        for r in reports:
            check_time(deadline)
            reference=out/'workers'/(r['measurement_id']+'__BF_cache1_b8')/'outputs.npz'
            actual=out/'workers'/r['physical_plan_id']/'outputs.npz'
            if sha(actual)!=r['outputs_sha256']:raise ValueError('saved output identity')
            errors=compare_arrays(actual,reference)
            checks.append(dict(id=r['physical_plan_id'],errors=errors))
            complete=complete and all(e['pass_tolerance'] for e in errors.values())
    write_json(out/'numerical_agreement.json',dict(reference='same measurement BF cache=True block_rows=8',checks=checks,complete=complete))
    policies={
      'BF_fixed_cache1_b8':lambda r:r['backend']=='BF' and r['cache'] is True and r['block_rows']==8,
      'Generic_best_block':lambda r:r['backend']=='Generic',
      'BF_best_cache_block':lambda r:r['backend']=='BF',
      'joint_exact_backends':lambda r:True}
    choices={};frontiers={}
    if complete:
        pools={'base8':lambda r:r['measurement_id'] in BASE_IDS,'full12':lambda r:True}
        for pool,pool_predicate in pools.items():
            choices[pool]={};frontiers[pool]={}
            for name,predicate in policies.items():
                rows=[r for r in reports if pool_predicate(r) and predicate(r)]
                choices[pool][name]={};frontiers[pool][name]=[]
                def pick(budget_bytes):
                    feasible=[r for r in rows if r['charged_peak_bytes']<budget_bytes]
                    best=min(feasible,key=lambda r:(r['public_J'],r['charged_peak_bytes'],r['measurement_id'],r['physical_plan_id'])) if feasible else None
                    return dict(budget_bytes=budget_bytes,feasible_cells=len(feasible),feasible_measurements=len({r['measurement_id'] for r in feasible}),
                        selected=None if best is None else {k:best[k] for k in ('measurement_id','physical_plan_id','public_J','charged_peak_bytes')})
                for budget in BUDGETS_MIB:choices[pool][name][str(budget)]=pick(budget*2**20)
                previous=None
                for threshold in sorted({int(r['charged_peak_bytes'])+1 for r in rows}):
                    point=pick(threshold);selected=point['selected']
                    key=None if selected is None else (selected['measurement_id'],selected['physical_plan_id'])
                    if key!=previous:frontiers[pool][name].append(point);previous=key
    result=dict(status='COMPLETE_PUBLIC_PHYSICAL_PLAN_MEASUREMENT' if complete else 'INCOMPLETE_NO_PUBLIC_SELECTION',
      expected_cells=144,measured_cells=sum(r.get('status')=='MEASURED_PUBLIC_SERVICE' for r in reports),
      protocol_sha256=sha(out/'protocol.json'),measurements_sha256=sha(out/'measurements.json'),
      numerical_agreement_sha256=sha(out/'numerical_agreement.json'),public_choices=choices,all_public_memory_breakpoints=frontiers,
      conditional_mse_not_read=True,protected_relation_not_read=True,release_not_generated=True,
      elapsed_seconds=time.time()-start,original_science_deadline=ABSOLUTE_DEADLINE,
      process_lifetime_rss_peak_includes_public_preparation=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024)
    write_json(out/'public_choices.json',result)
    print(json.dumps(result,ensure_ascii=False),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
    return 0 if complete else 2


def main():
    if socket.gethostname()!=HOST:raise RuntimeError('authorized native S2 host required')
    if ROOT.is_symlink() or not ROOT.is_dir():raise ValueError('native root')
    ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='action',required=True)
    p=sub.add_parser('run');p.add_argument('--out',type=Path,required=True)
    p.add_argument('--max-seconds',type=float,default=3600.)
    p.add_argument('--worker-seconds',type=int,default=25)
    p.add_argument('--jobs',type=int,default=4)
    p=sub.add_parser('worker');p.add_argument('--spec',type=Path,required=True);p.add_argument('--spec-sha',required=True)
    args=ap.parse_args()
    if args.action=='worker':worker(args);return 0
    if not 0<args.max_seconds<=3600 or not 1<=args.worker_seconds<=30 or not 1<=args.jobs<=4:raise ValueError('bounded public job')
    return supervisor(args)


if __name__=='__main__':raise SystemExit(main())
