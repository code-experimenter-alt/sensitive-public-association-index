#!/usr/bin/env python3
"""E2/E5 Taxi planning draft. Run only through the authorized native wrapper."""
import os,sys
if "numpy" in sys.modules:
 raise RuntimeError("Use a fresh interpreter; CPU1 must be set before NumPy imports")
for _name in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS","VECLIB_MAXIMUM_THREADS"):
 os.environ[_name]="1"
import argparse,csv,hashlib,importlib.util,json,math,platform,resource,signal,time
from pathlib import Path
import numpy as np
N,T=266,368
ABSOLUTE_DEADLINE=1795801352.024766
CORE_SHA="3331c790bba3ebe3ad84babf928d3b42019ec558f06807f4ca69b227443571ec"
LEGACY_SHA="183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f"
DEADLINE=0.;TIMINGS=[];OUT_OWNED=False

def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for b in iter(lambda:f.read(65536),b""):h.update(b)
 return h.hexdigest()
def ah(a):
 a=np.asarray(a);return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
def write_json(path,obj):
 text=json.dumps(obj,indent=2,allow_nan=False)+"\n"
 with Path(path).open("x",encoding="utf-8") as f:f.write(text)
def save_arrays(path,**arrays):
 with Path(path).open("xb") as f:np.savez(f,**arrays)
def check_time():
 if time.time()>=DEADLINE:raise TimeoutError("shared absolute deadline reached")
def module(name,path,expected):
 if sha(path)!=expected:raise ValueError("module SHA mismatch: "+str(path))
 sys.path.insert(0,str(Path(path).resolve().parent))
 s=importlib.util.spec_from_file_location(name,path)
 m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
def profile_payload(*roots):
 seen=set();payload=metadata=0;foreign=[]
 def walk(x):
  nonlocal payload,metadata
  if id(x) in seen:return
  seen.add(id(x))
  if isinstance(x,np.ndarray):
   metadata+=sys.getsizeof(x)-(int(x.nbytes) if x.flags.owndata else 0)
   if x.flags.owndata:payload+=int(x.nbytes)
   elif isinstance(x.base,np.ndarray):walk(x.base)
   else:foreign.append(type(x.base).__name__)
   return
  metadata+=sys.getsizeof(x)
  if isinstance(x,dict):
   for k,v in x.items():walk(k);walk(v)
  elif isinstance(x,(tuple,list)):
   for v in x:walk(v)
  elif hasattr(x,"__dict__"):walk(vars(x))
 for x in roots:walk(x)
 return dict(array_payload_bytes=payload,python_metadata_bytes=metadata,foreign_backing=foreign,
  scope="reachable endpoint state, not a transient allocator peak or a process-RSS bound")
def paired(case,phase,functions,repeats=5):
 names=list(functions);last={}
 for name in names:
  check_time();value=functions[name]();del value
 for rep in range(repeats):
  order=names if rep%2==0 else names[::-1]
  for position,name in enumerate(order):
   check_time();last.pop(name,None)
   start=time.perf_counter();value=functions[name]();seconds=time.perf_counter()-start
   last[name]=value
   TIMINGS.append(dict(case=case,phase=phase,backend=name,repeat=rep,position=position,seconds=seconds))
 return last
def errors(a,b):
 a,b=np.asarray(a),np.asarray(b)
 if a.shape!=b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():raise ArithmeticError("invalid comparison")
 d=a-b;norm=float(np.linalg.norm(b.ravel()))
 return dict(max_abs=float(np.max(np.abs(d))),frobenius_relative=None if norm==0 else float(np.linalg.norm(d.ravel())/norm),
  max_entry_relative_with_unit_floor=float(np.max(np.abs(d)/np.maximum(1.,np.abs(b)))),
  reference_max_abs=float(np.max(np.abs(b))))
def fine_factor(p,w):
 head=-p[:-1,None]*w[None,:]
 head[np.arange(N-1),np.arange(N-1)]+=w[:-1]
 tail=-np.array([math.fsum(float(x) for x in head[:,j]) for j in range(N)])
 return np.vstack((head,tail))

class GenericSpectral:
 """Complete grouped key SVD, original fine p,w; all m key modes retained."""
 def __init__(self,p,w,tm,totals_prefix,selected):
  self.p=np.array(p,copy=True);self.w=np.array(w,copy=True)
  self.T,self.k=tm["T"],tm["k"];self.mu,self.prefix=tm["mu"],tm["prefix"]
  self.totals=np.array(totals_prefix,copy=True);self.identity=selected is None
  self.group=np.arange(N,dtype=np.intp)
  F=fine_factor(self.p,self.w)
  if self.identity:Fg=F
  else:
   S=np.asarray(selected,dtype=np.intp);other=np.ones(N,dtype=bool);other[S]=False
   self.group=np.full(N,len(S),dtype=np.intp);self.group[S]=np.arange(len(S))
   Fg=np.vstack((F[S],F[other].sum(axis=0,keepdims=True)))
  self.m=Fg.shape[0]
  self.basis,singular,_=np.linalg.svd(Fg,full_matrices=False)
  self.alpha=singular*singular
  self.cross=None if self.identity else (F@Fg.T)@self.basis
  self.state=None
 def load_projected(self,Z):
  Z=np.asarray(Z,dtype=np.float64)
  if Z.shape!=(self.m,self.k) or not np.isfinite(Z).all():raise ValueError("generic projected-state shape/values")
  self.state=(self.basis.T@Z)/(1.+self.alpha[:,None]*self.mu[None,:])
 def queries(self,keys,starts,stops):
  x,l,r=[np.array(v,dtype=np.intp,copy=True) for v in (keys,starts,stops)]
  if (x.ndim!=1 or l.shape!=x.shape or r.shape!=x.shape or not len(x)
      or np.any(x<0) or np.any(x>=N) or np.any(l<0) or np.any(r<l) or np.any(r>T)):
   raise ValueError("generic query contract")
  cross=self.basis[x]*self.alpha[None,:] if self.identity else self.cross[x]
  return dict(x=x,l=l,r=r,cross=cross,n=len(x))
 def _nu(self,j,q):return self.prefix[j,q["r"]]-self.prefix[j,q["l"]]
 def _gain(self,j,q):
  # Work in the orthonormal key coordinates; no redundant rotation back.
  return q["cross"]/(1.+self.mu[j]*self.alpha)[None,:]
 def answers(self,q):
  values=q["cross"]@self.state
  nu=(self.prefix[:,q["r"]]-self.prefix[:,q["l"]]).T
  return self.p[q["x"]]*(self.totals[q["r"]]-self.totals[q["l"]])+np.sum(values*nu,axis=1)
 def full_cov(self,q):
  out=np.zeros((q["n"],q["n"]))
  for j in range(self.k):
   gain=self._gain(j,q)*self._nu(j,q)[:,None]
   out+=gain@gain.T
  return out
 def contrasts(self,q,coef):
  out=np.zeros((coef.shape[1],coef.shape[1]))
  for j in range(self.k):
   gain=self._gain(j,q)
   weights=gain.T@(self._nu(j,q)[:,None]*coef)
   out+=weights.T@weights
  return dict(variance=np.diag(out).copy(),covariance=out)

def service(dec,rows,coef,interface):
 q=dec.queries(*rows.T);out={"mean":dec.answers(q)}
 if interface=="full_cov":out["covariance"]=dec.full_cov(q)
 elif interface=="contrasts8":out.update(dec.contrasts(q,coef))
 return dict(query=q,outputs=out)
def centered_grouped(H,p,t,group,m):
 PH=np.zeros((m,T));np.add.at(PH,group,H)
 Pp=np.bincount(group,weights=p,minlength=m)
 return PH-Pp[:,None]*t[None,:]
def raw_release(R,V,seed):
 return R@V.T+np.random.default_rng(seed).standard_normal((R.shape[0],V.shape[0]))

def run(a):
 global DEADLINE,OUT_OWNED
 DEADLINE=min(ABSOLUTE_DEADLINE,a.absolute_deadline,time.time()+a.max_seconds)
 check_time()
 signal.signal(signal.SIGALRM,lambda *_:(_ for _ in ()).throw(TimeoutError("benchmark wall-time cap")))
 signal.setitimer(signal.ITIMER_REAL,DEADLINE-time.time())
 out=Path(a.out);out.mkdir(parents=True,exist_ok=False);OUT_OWNED=True
 core=module("e2_core",a.core,a.core_sha);old=module("e2_old",a.legacy,LEGACY_SHA);bf=module("e2_bf",a.bf,a.bf_sha)
 guard=module("e2_guard",a.runtime_guard,a.runtime_guard_sha);guard_report=guard.runtime_guard()
 if sha(a.public_model)!=a.public_model_sha:raise ValueError("public model SHA")
 with np.load(a.public_model,allow_pickle=False) as z:
  p,w,g,t,mean=[np.array(z[n],dtype=np.float64,copy=True) for n in ("p","w","g","public_time_totals","mean_fine")]
 if (p.shape!=(N,) or w.shape!=(N,) or g.shape!=(T,) or t.shape!=(T,) or mean.shape!=(N,T)
     or not all(np.isfinite(x).all() for x in (p,w,g,t,mean)) or np.any(p<=0) or np.any(w<=0)
     or np.any(g<0) or not np.any(g>0) or np.any(t<0) or not np.equal(t,np.floor(t)).all()):
  raise ValueError("frozen public-model contract")
 if not np.array_equal(mean,p[:,None]*t[None,:]):raise ValueError("public mean must be frozen p*t")
 qs,qhash=core.frozen_queries(a.root,a.public_freeze_sha);rows=qs["public128"]
 S=np.unique(rows[:,0])
 if len(S)!=8:raise ValueError("original eight design keys required")
 coef=np.zeros((128,8));j=np.arange(8);left=16*j+3;right=16*j+7
 if (not np.array_equal(rows[left,0],rows[right,0]) or np.any(rows[left,2]-rows[left,1]!=90)
     or np.any(rows[right,2]-rows[right,1]!=90) or np.any(np.minimum(rows[left,2],rows[right,2])<=np.maximum(rows[left,1],rows[right,1]))):
  raise ValueError("fixed overlap90 contrast contract")
 coef[left,j]=1.;coef[right,j]=-1.
 cases=[(kind,partition,None if partition=="identity" else S) for kind in ("HashTime8","ExactTime") for partition in ("identity","S+other")]
 protocol=dict(status="PUBLIC_DESIGN_FROZEN",purpose="E2/E5 fixed same-release comparisons",N=N,T=T,epsilon=.5,delta=1e-6,
  cases=[dict(kind=k,partition=q,noise_seed=62001+i) for i,(k,q,_) in enumerate(cases)],
  selected_keys=S.tolist(),public_model_sha256=a.public_model_sha,public_freeze_sha256=a.public_freeze_sha,
  public128_sha256=qhash["public128"],coefficients_sha256=ah(coef),counts_sha256=a.counts_sha,
  code_sha256=sha(__file__),core_sha256=a.core_sha,bf_sha256=a.bf_sha,legacy_sha256=LEGACY_SHA,
  runtime_guard=guard_report,runtime_guard_sha256=a.runtime_guard_sha,
  timing=dict(warmups=1,paired_repeats=5,order="alternate backend order by repeat",threads=1,
   service_interfaces=["mean_only","mean+full_cov","mean+8contrasts"],tracemalloc=False,serialization_timed_separately=True),
  contrasts=dict(definition="column j=e_(16j+3)-e_(16j+7), j=0..7; overlapping 90-day ranges within each original key block",
   differs_from_main_memory_contract="E5 overlap90; main memory contract uses its separately frozen adjacent pairs",monte_carlo_draws=0),
  model="original fine p,w; complete time and key modes; no ridge, eigenvalue clipping or rank truncation",
  backends=dict(generic="complete grouped key SVD",basis_free="BFv2 standard arrays; compact wrapper not used"),
  covariance_model="unit-noise projected Gaussian release; same saved raw Y and actual Z=Y@Utime used by both decoders; generic covariance uses orthonormal key coordinates, with basis defects reported separately",
  sampler_scope="fixed public benchmark seeds; not a machine-level operational privacy claim",
  max_seconds=a.max_seconds,absolute_deadline=DEADLINE)
 write_json(out/"protocol.json",protocol);save_arrays(out/"e5_queries.npz",rows=rows,coefficients=coef)
 start=time.perf_counter();H,_=core.load_taxi_counts(a.counts,a.counts_sha,out/"protocol.json",sha(out/"protocol.json"))
 ingestion=time.perf_counter()-start
 if not np.array_equal(H.sum(axis=0),t):raise ValueError("frozen public totals mismatch")
 completed=[];tp=np.r_[0.,np.cumsum(t)]
 for number,(kind,partition,selected) in enumerate(cases):
  check_time();case_id=kind+"_"+("identity" if selected is None else "sother");dest=out/case_id;dest.mkdir()
  start=time.perf_counter();V,cfg=core.time_layout(kind,.5,old);layout_seconds=time.perf_counter()-start
  tm=paired(case_id,"shared_time_factor_preparation",{"shared":lambda:bf.time_factors(V,g)})["shared"]
  decoders=paired(case_id,"public_key_and_cache_preparation",{
   "generic":lambda:GenericSpectral(p,w,tm,tp,selected),
   "basis_free":lambda:bf.BFDecoder(p,w,tm,tp,selected=selected)})
  gen,base=decoders["generic"],decoders["basis_free"]
  if not np.array_equal(gen.group,base.group):raise ValueError("backend grouping mismatch")
  R=paired(case_id,"shared_group_center",{"shared":lambda:centered_grouped(H,p,t,base.group,base.m)})["shared"]
  seed=62001+number
  Y=paired(case_id,"shared_raw_release_build",{"shared":lambda:raw_release(R,V,seed)})["shared"]
  Z=paired(case_id,"shared_time_projection",{"shared":lambda:Y@tm["U"]})["shared"]
  paired(case_id,"decoder_state_build",{"generic":lambda:gen.load_projected(Z.copy()),
   "basis_free":lambda:base.load_projected(Z.copy())})
  results={}
  for interface in ("mean_only","full_cov","contrasts8"):
   results[interface]=paired(case_id,"service_"+interface,{
    "generic":lambda i=interface:service(gen,rows,coef,i),
    "basis_free":lambda i=interface:service(base,rows,coef,i)})
  go={k:v["generic"]["outputs"] for k,v in results.items()}
  bo={k:v["basis_free"]["outputs"] for k,v in results.items()}
  comparison={"mean":errors(go["mean_only"]["mean"],bo["mean_only"]["mean"])}
  comparison["full_cov"]=errors(go["full_cov"]["covariance"],bo["full_cov"]["covariance"])
  comparison["direct_contrast_cov"]=errors(go["contrasts8"]["covariance"],bo["contrasts8"]["covariance"])
  comparison["direct_contrast_variance"]=errors(go["contrasts8"]["variance"],bo["contrasts8"]["variance"])
  projected=coef.T@bo["full_cov"]["covariance"]@coef
  diagonal_only=(coef.T*np.diag(bo["full_cov"]["covariance"])[None,:])@coef
  comparison["bf_direct_vs_full_contrast"]=errors(bo["contrasts8"]["covariance"],projected)
  comparison["generic_direct_vs_full_contrast"]=errors(go["contrasts8"]["covariance"],coef.T@go["full_cov"]["covariance"]@coef)
  e5=dict(full_variance=np.diag(projected).tolist(),diagonal_only_variance=np.diag(diagonal_only).tolist(),
   omitted_cross_terms=(np.diag(projected)-np.diag(diagonal_only)).tolist(),
   diagonal_only_error=errors(diagonal_only,projected),negative_raw_variance=bool(np.any(np.diag(projected)<0)))
  states={name:profile_payload(dec) for name,dec in decoders.items()}
  endpoints={interface:{name:profile_payload(decoders[name],value,coef if interface=="contrasts8" else None)
   for name,value in vals.items()} for interface,vals in results.items()}
  release_io=time.perf_counter()
  save_arrays(dest/"same_release.npz",Y=Y,Z=Z,time_U=tm["U"],Vbar=V)
  save_arrays(dest/"comparison_arrays.npz",generic_mean=go["mean_only"]["mean"],bf_mean=bo["mean_only"]["mean"],
   generic_cov=go["full_cov"]["covariance"],bf_cov=bo["full_cov"]["covariance"],
   generic_contrast=go["contrasts8"]["covariance"],bf_contrast=bo["contrasts8"]["covariance"],
   contrast_from_full=projected,contrast_diagonal_only=diagonal_only)
  io_seconds=time.perf_counter()-release_io
  timing_summary={}
  for phase in sorted({r["phase"] for r in TIMINGS if r["case"]==case_id}):
   timing_summary[phase]={}
   for name in sorted({r["backend"] for r in TIMINGS if r["case"]==case_id and r["phase"]==phase}):
    samples=[r["seconds"] for r in TIMINGS if r["case"]==case_id and r["phase"]==phase and r["backend"]==name]
    timing_summary[phase][name]=dict(samples_seconds=samples,median_seconds=float(np.median(samples)),min_seconds=min(samples),max_seconds=max(samples))
  report=dict(case=case_id,kind=kind,partition=partition,layout=cfg,layout_build_seconds=layout_seconds,m=base.m,k=base.k,group_modes_retained=gen.m,
   comparisons=comparison,e5=e5,timings=timing_summary,serialization_seconds=io_seconds,
   decoder_state_inventory=states,service_endpoint_inventory=endpoints,
   same_release=dict(raw_Y_sha256=ah(Y),projected_Z_sha256=ah(Z),saved_sha256=sha(dest/"same_release.npz")),
   time_basis_orthogonality_max_abs=float(np.max(np.abs(tm["U"].T@tm["U"]-np.eye(tm["k"])))),
   key_basis_orthogonality_max_abs=float(np.max(np.abs(gen.basis.T@gen.basis-np.eye(gen.m)))),
   memory_scope="Endpoint inventories deduplicate reachable NumPy backings and include Python metadata; no claim of transient allocator or isolated-service RSS peak.",
   process_rss_lifetime_peak_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024,
   rss_scope="Whole combined worker, including H, public factorization, both backends, workspaces and saved outputs; not a serving-budget metric.")
  write_json(dest/"report.json",report);completed.append(dict(case=case_id,report_sha256=sha(dest/"report.json")))
  print(json.dumps({"case":case_id,"status":"COMPLETED","comparisons":comparison}),flush=True)
  del results,go,bo,decoders,gen,base,R,Y,Z,tm,V
 with (out/"timings.csv").open("x",encoding="utf-8",newline="") as f:
  writer=csv.DictWriter(f,fieldnames=["case","phase","backend","repeat","position","seconds"]);writer.writeheader();writer.writerows(TIMINGS)
 write_json(out/"summary.json",dict(status="COMPLETED",cases=completed,counts_ingestion_seconds=ingestion,
  protocol_sha256=sha(out/"protocol.json"),host=platform.node(),python=sys.version,numpy=np.__version__,
  complete_case_count=len(completed),public_only_plan_before_counts=True,monte_carlo_draws=0))
 signal.setitimer(signal.ITIMER_REAL,0.)

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 for n in ("root","public-model","counts","core","legacy","bf","out","runtime-guard"):ap.add_argument("--"+n,type=Path,required=True)
 for n in ("public-model-sha","public-freeze-sha","counts-sha","runtime-guard-sha"):ap.add_argument("--"+n,required=True)
 ap.add_argument("--core-sha",default=CORE_SHA)
 ap.add_argument("--bf-sha",required=True,help="actual reviewed BF/BF_ieee source SHA; never inferred from a filename")
 ap.add_argument("--absolute-deadline",type=float,default=ABSOLUTE_DEADLINE)
 ap.add_argument("--max-seconds",type=int,default=900)
 a=ap.parse_args()
 if not 1<=a.max_seconds<=900:ap.error("max-seconds must be 1..900")
 try:run(a)
 except BaseException as e:
  signal.setitimer(signal.ITIMER_REAL,0.)
  if OUT_OWNED and not (Path(a.out)/"failure.json").exists():
   write_json(Path(a.out)/"failure.json",dict(status="INCOMPLETE",error=type(e).__name__,message=str(e),completed_timing_rows=len(TIMINGS)))
  raise
if __name__=="__main__":main()
