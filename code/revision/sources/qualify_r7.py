#!/usr/bin/env python3
"""Frozen R7 factor qualification; not a budget or latency experiment."""
import hashlib,importlib.util,json,math,os,platform,signal,sys,time,traceback
from pathlib import Path
from itertools import chain
R=Path("/home/fuyuespark/association_vldb_20261127/work/revision_web_r2_20261128")
BASE=R.parents[1]
CAND=R/"drivers/pcg_budget_r7/implicit_pcg_r7.py"
ORIG=R/"drivers/implicit_pcg.py"
BF=BASE/"work/repro/src/basis_free_ieee_v78.py"
BUNDLE=R/"inputs/pcg_budget_r5/Zipf_identity_public_zero.npz"
OUT=R/"results/pcg_qualification_r7"
GLOBAL_END=1795884169.1739998
PINS={str(CAND):"bccded1083730991ea8378cf7f0e82f559694b3d1dd36491130ab039f91c4e97",
 str(ORIG):"15ce1f7f819cb291f6c43feff6ac7874f32a7399c2ba81e52bd13d6b5a725cac",
 str(BF):"61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020",
 str(BUNDLE):"7e825d3eb18b91ccaaaee1ebcb15855829784433cbaa20dfe6649c4cad0593a8"}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path)
 m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m)
 return m
def expire(*_):raise TimeoutError("120-second qualification/global deadline")
t0=time.time()
assert os.uname().nodename=="aitopatom-ff7e" and 18 in os.sched_getaffinity(0)
os.sched_setaffinity(0,{18})
for k in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS","VECLIB_MAXIMUM_THREADS","BLIS_NUM_THREADS"):os.environ[k]="1"
assert t0<GLOBAL_END-1
signal.signal(signal.SIGALRM,expire)
signal.setitimer(signal.ITIMER_REAL,min(120.,GLOBAL_END-time.time()-1))
for p,d in PINS.items():assert sha(p)==d,p
OUT.mkdir(exist_ok=False)
protocol=dict(source_pins=PINS,qualification_source_sha256=sha(__file__),
 component_only_cases=4,expected_checks=29,component_constructor_acceptance=False,mp_decimal_digits=90,
 nonzero_component_gates=dict(max_abs=1e-13,true_relative_fro=1e-13),
 analytic_zero_gate="exact zero array; no relative floor",
 component_objects=["F(I)","FT(I)","C(I)","adjoint","symmetry","FT(ones)","C(ones)"],
 actual_bundle_constructor_acceptance=True,actual_keys=[0,3366,4095],actual_interval=[1,8],
 actual_complete_covariance_gates=dict(max_abs=1e-8,true_relative_fro=1e-10),
 original_solver=dict(rtol=2e-13,max_iterations=32,block_rows=128),
 tail_bound_scope="half ulp conditional on correctly-rounded fsum; actual MP90 error recorded",
 cap_seconds=120,global_deadline=GLOBAL_END,no_budget_or_latency_claim=True)
(OUT/"protocol.json").write_text(json.dumps(protocol,indent=2,allow_nan=False))
result=dict(status="RUNNING",protocol=protocol,component_cases=[],checks=[])
try:
 import numpy as np
 import mpmath as mp
 assert sys.version_info[:3]==(3,12,3) and np.__version__=="2.3.5" and platform.machine()=="aarch64"
 mp.mp.dps=90
 candidate=load("pcg_r7_qualification",CAND)
 assert (candidate.RTOL,candidate.MAX_ITERATIONS,candidate.BLOCK_ROWS)==(2e-13,32,128)
 def matrix(a):
  return mp.matrix([[mp.mpf(float(x)) for x in row] for row in np.asarray(a)])
 def check(label,x,y,abstol,reltol):
  x=np.asarray(x);assert x.ndim==2 and np.isfinite(x).all(),label
  xm=matrix(x);assert xm.rows==y.rows and xm.cols==y.cols,label
  delta=xm-y
  err=max(abs(delta[i,j]) for i in range(delta.rows) for j in range(delta.cols))
  en=mp.sqrt(mp.fsum(delta[i,j]**2 for i in range(delta.rows) for j in range(delta.cols)))
  norm=mp.sqrt(mp.fsum(y[i,j]**2 for i in range(y.rows) for j in range(y.cols)))
  rel=en/norm if norm else (mp.mpf(0) if en==0 else None)
  ok=bool(np.all(x==0)) if norm==0 else bool(err<=mp.mpf(abstol) and rel<=mp.mpf(reltol))
  r=dict(label=label,max_abs=float(err),relative_fro=None if rel is None else float(rel),
   reference_norm=float(norm),reference_zero=bool(norm==0),passed=ok,
   absolute_limit=abstol,relative_limit=reltol)
  result["checks"].append(r)
  if not ok:raise ArithmeticError("qualification failed: "+label)
 def tail_metrics(p,tail):
  epsilon=mp.mpf(float(tail))-(1-mp.fsum(mp.mpf(float(x)) for x in p[:-1]))
  ulp=math.ulp(float(tail))
  return dict(error_90=mp.nstr(epsilon,95),absolute_error_in_ulp_90=mp.nstr(abs(epsilon)/mp.mpf(ulp),95),ulp=ulp)
 def saved_mp(a):
  return [[mp.nstr(a[i,j],95) for j in range(a.cols)] for i in range(a.rows)]
 p7=np.array([.31,.23,.17,.13,.10,.06,0.])
 w7=np.sqrt(p7)
 p3=np.array([.1,.2,.7])
 cases=[("n7_proportional",p7,w7),
  ("n7_nonproportional",p7,w7*np.array([.7,1.3,.9,1.1,.8,1.5,1.])),
  ("n7_zero_weights",p7,np.zeros(7)),
  ("n3_nonproportional",p3,np.sqrt(p3)*np.array([.7,1.3,.9]))]
 for name,p,w in cases:
  n=len(p)
  f=candidate.ImplicitPCG.__new__(candidate.ImplicitPCG)
  f.p=p.copy();f.w=w.copy();f.N=n
  f.v=f.p.copy()
  f.v[-1]=math.fsum(chain((1.,),(-float(v) for v in f.p[:-1])))
  f.h=int(np.argmax(f.v));f.v.flags.writeable=False
  pp=[mp.mpf(float(v)) for v in p];ww=[mp.mpf(float(v)) for v in w]
  RR=mp.matrix(n,n-1);GG=mp.matrix(n-1,n)
  for i in range(n):
   for j in range(n-1):RR[i,j]=(-1 if i==n-1 else int(i==j))
  for i in range(n-1):
   for j in range(n):GG[i,j]=(ww[j] if i==j else 0)-pp[i]*ww[j]
  reference=RR*GG
  refs=dict(F=reference,FT=reference.T,C=reference*reference.T)
  actual=dict(F=f._f(np.eye(n)),FT=f._ft(np.eye(n)),C=f._cov_fine(np.eye(n)),
   FT_constant=f._ft(np.ones((n,1))),C_constant=f._cov_fine(np.ones((n,1))))
  record=dict(name=name,component_only=True,constructor_tested=False,p=p.tolist(),w=w.tolist(),
   p_tail=float(f.v[-1]),pivot=f.h,stored_center=f.v.tolist(),
   tail_rounding=tail_metrics(f.p,f.v[-1]),actual={k:v.tolist() for k,v in actual.items()},
   reference_90digits={k:saved_mp(v) for k,v in refs.items()})
  result["component_cases"].append(record)
  for key in ("F","FT","C"):check(name+"/"+key,actual[key],refs[key],"1e-13","1e-13")
  check(name+"/adjoint",actual["F"],matrix(actual["FT"].T),"1e-13","1e-13")
  check(name+"/symmetry",actual["C"],matrix(actual["C"].T),"1e-13","1e-13")
  for key in ("FT_constant","C_constant"):check(name+"/"+key,actual[key],mp.zeros(n,1),"1e-13","1e-13")
 with np.load(BUNDLE,allow_pickle=False) as z:a={k:z[k] for k in z.files}
 assert bool(a["identity"].item())
 tm=dict(T=int(a["T"].item()),k=int(a["k"].item()),mu=a["mu"],prefix=a["prefix"])
 dec=candidate.ImplicitPCG(a["p"],a["w"],tm,a["totals"],selected=None)
 q=dec.queries(*a["queries"].T);missing=np.setdiff1d(np.arange(dec.N,dtype=np.int64),q["x"])
 keys=np.unique(np.array([q["x"][0],missing[0],missing[-1]],dtype=np.int64))
 assert keys.tolist()==[0,3366,4095]
 lo=np.ones(3,dtype=np.int64);hi=np.full(3,8,dtype=np.int64)
 qe=dec.queries(keys,lo,hi)
 result["actual_bundle"]=dict(component_only=False,constructor_tested=True,constructor_accepted=True,
  N=dec.N,m=dec.m,k=dec.k,p_tail=float(dec.v[-1]),pivot=dec.h,center_shape=list(dec.v.shape),
  center_readonly=not dec.v.flags.writeable,keys=keys.tolist(),interval=[1,8],
  tail_rounding=tail_metrics(dec.p,dec.v[-1]))
 covariance=dec.full_cov(qe,block_rows=128)
 bf=load("bf_r7_reference",BF)
 ref=bf.BFDecoder(a["p"],a["w"],tm,a["totals"],selected=None,cache=True)
 reference_covariance=ref.full_cov(ref.queries(keys,lo,hi),block_rows=8)
 result["actual_bundle"].update(covariance=covariance.tolist(),
  bf_reference=reference_covariance.tolist(),solver_statistics=dec.solver_statistics())
 check("actual_bundle/full_cov",covariance,matrix(reference_covariance),"1e-8","1e-10")
 assert len(result["checks"])==29 and len(result["component_cases"])==4
 result.update(status="QUALIFIED",python=sys.version,numpy=np.__version__,mpmath=mp.__version__)
except BaseException as e:
 result.update(status="FAILED",error=repr(e),traceback=traceback.format_exc())
 tb=e.__traceback__
 while tb is not None:
  frame=tb.tb_frame
  if frame.f_code.co_name=="_solve" and frame.f_code.co_filename==str(CAND):
   v=frame.f_locals
   def values(name):
    x=v.get(name)
    return None if x is None else x.tolist()
   result["solver_failure"]=dict(mu=v.get("mu"),iteration=v.get("iteration"),
    rhs_norms=values("norms"),final_ratios=values("final_ratios"),
    recursive_ratios=values("recursive_ratios"),active=values("active"))
  if frame.f_code.co_name=="full_cov" and frame.f_code.co_filename==str(CAND):
   v=frame.f_locals
   result["failed_covariance_block"]=dict(j=v.get("j"),lo=v.get("lo"),hi=v.get("hi"),
    keys=v["unique"][v["lo"]:v["hi"]].tolist())
  tb=tb.tb_next
finally:
 signal.setitimer(signal.ITIMER_REAL,0)
 result["elapsed_seconds"]=time.time()-t0
 p=OUT/"result.json";p.write_text(json.dumps(result,indent=2,allow_nan=False))
 summary={k:result.get(k) for k in ("status","error","traceback","elapsed_seconds","actual_bundle","solver_failure","failed_covariance_block")}
 summary.update(check_count=len(result["checks"]),all_checks_passed=all(x["passed"] for x in result["checks"]),
  component_cases=len(result["component_cases"]),checks=result["checks"],path=str(p),sha256=sha(p),
  protocol_sha256=sha(OUT/"protocol.json"))
 print(json.dumps(summary,allow_nan=False),flush=True)
if result["status"]!="QUALIFIED":raise SystemExit(1)
