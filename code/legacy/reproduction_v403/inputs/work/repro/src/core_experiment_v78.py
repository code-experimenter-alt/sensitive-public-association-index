import hashlib,json,math
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
N,T,DELTA=266,368,1e-6
LEGACY="183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f"
BFSHA="61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020"
def sha(p):
 h=hashlib.sha256()
 with open(p,"rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def pinned_json(p,h):
 b=Path(p).read_bytes()
 if hashlib.sha256(b).hexdigest()!=h:raise ValueError("SHA mismatch: "+str(p))
 return json.loads(b)
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def array_sha(a):return hashlib.sha256(np.asarray(a,dtype="<f8",order="C").tobytes()).hexdigest()
def beta_from_selection(path,h):
 s=pinned_json(path,h)
 if s["status"]!="PUBLIC_NUMERICAL_SELECTION" or s["selected_beta"] is None:raise ValueError("calibration unresolved")
 beta=float(s["selected_beta"])
 if not math.isfinite(beta) or not 0<=beta<=1:raise ValueError("invalid calibrated beta")
 return beta
def time_layout(kind,eps,old):
 if sha(old.__file__)!=LEGACY:raise ValueError("legacy source changed")
 if eps not in (.1,.25,.5,1.,2.):raise ValueError("undeclared epsilon")
 rho=old.rho_from_eps(eps,DELTA);rl=np.full(9,rho/9);day=np.arange(T);off=0
 cfg=dict(kind=kind,epsilon=eps,delta=DELTA,calibration="sufficient_zCDP",rho=rho,map_seed=101)
 if kind=="Identity":V=np.eye(T)*math.sqrt(rho);cfg.update(levels=1,rho_layers=[rho])
 elif kind=="ExactTime":
  V=np.zeros((736,T))
  for l in range(9):
   n=(T+(1<<l)-1)>>l;V[off+(day>>l),day]=math.sqrt(float(rl[l]));off+=n
  assert off==736
  cfg.update(levels=9,rho_layers=rl.tolist(),representation="3 repeats coalesced; variance=1/rho_l")
 else:
  width={"HashTime8":8,"HashTime64":64}[kind]
  sk=old.AssociationSketch(N,T,[old.Layer(l,N,width,3,True,False) for l in range(9)],101)
  seeds=sk.seeds;del sk
  if len(seeds)!=9 or any(len(z)!=3 for z in seeds):raise ValueError("repetition contract")
  V=np.zeros((9*3*width,T))
  for l in range(9):
   for seed in seeds[l]:
    bucket,sign=old.mapping(day>>l,width,seed[2],seed[3],False)
    V[off+bucket,day]=sign/math.sqrt(3/float(rl[l]));off+=width
  if off!=9*3*width:raise ValueError("time rows")
  cfg.update(levels=9,repeats=3,width=width,rho_layers=rl.tolist(),seeds=[s.tolist() for s in seeds])
 cfg.update(Vbar_sha256=array_sha(V),Vbar_shape=list(V.shape));return V,cfg
def frozen_queries(root,freeze_sha):
 root=Path(root);f=pinned_json(root/"metadata/public_freeze.json",freeze_sha);qs={};hashes={}
 for name,n,seed in (("public128",128,931),("uniform512",512,1931),("mixture512",512,1932)):
  rel="metadata/taxi_"+name+".json";d=pinned_json(root/rel,f["files"][rel]);q=np.asarray(d["queries"],dtype=np.int64)
  if d["seed"]!=seed or q.shape!=(n,3):raise ValueError("query contract")
  if name=="public128" and d["status"]!="MATCHED_PUBLIC128_TRIPLES":raise ValueError("original triples unverified")
  if np.any(q[:,0]<0) or np.any(q[:,0]>=N) or np.any(q[:,1]<0) or np.any(q[:,2]>T) or np.any(q[:,2]<q[:,1]):raise ValueError("query domain")
  q.setflags(write=False);qs[name]=q;hashes[name]=f["files"][rel]
 return qs,hashes
def prepare_public(plan_id,kind,eps,selected,p,w,t,beta,qs,qhash,old,bf,budget,gate):
 if sha(bf.__file__)!=BFSHA:raise ValueError("BF source changed")
 p,w,t=[np.array(z,dtype=np.float64,copy=True) for z in (p,w,t)]
 if p.shape!=(N,) or w.shape!=(N,) or t.shape!=(T,) or not math.isfinite(beta) or not 0<=beta<=1:raise ValueError("model contract")
 for z in (p,w,t):z.setflags(write=False)
 S=None if selected is None else tuple(map(int,selected))
 V,cfg=time_layout(kind,eps,old);g=t*(1+beta*(t-1));tm=bf.time_factors(V,g);tp=np.r_[0.,np.cumsum(t)]
 make=lambda:bf.BFDecoder(p,w,tm,tp,selected=S)
 dec=make();J={name:dec.public_J(dec.queries(*q.T),tm) for name,q in qs.items()}
 proof=gate(make,qs,selected=S)
 if proof["contract"]["budget_bytes"]!=budget or proof["budget_status"] not in ("PASS","FAIL","UNASSESSED") or budget<=0:raise ValueError("budget gate contract")
 rec=dict(id=plan_id,**cfg,selected_keys=S,partition="identity" if S is None else "S+other",beta=beta,
          p_sha=array_sha(p),w_sha=array_sha(w),t_sha=array_sha(t),query_sha=qhash,budget_bytes=budget,
          gate=proof,feasible=proof["status"]=="MEASURED_PUBLIC_SERVICE" and proof["budget_status"]=="PASS",
          J={k:dict(value=float(v["value"]),per_query=np.asarray(v["per_query"]).tolist()) for k,v in J.items()})
 return dict(make=make,time=tm,p=p,t=t,record=rec)
def seal_public(path,records,chosen_ids,selection_policy):
 if len({r["id"] for r in records})!=len(records):raise ValueError("duplicate plan id")
 if len({r["gate"]["contract_id"] for r in records})!=1:raise ValueError("unequal service contracts")
 eligible={r["id"] for r in records if r["feasible"]}
 if not set(chosen_ids)<=eligible:raise ValueError("infeasible or unknown selection")
 doc=dict(status="PUBLIC_DESIGN_FROZEN",candidates=records,selected_ids=list(chosen_ids),selection_policy=selection_policy)
 payload=json.dumps(doc,allow_nan=False,indent=2)+chr(10)
 with Path(path).open("x",encoding="utf-8") as f:f.write(payload)
 return sha(path)
def load_taxi_counts(path,counts_sha,seal,seal_sha):
 frozen=pinned_json(seal,seal_sha)
 if frozen["status"]!="PUBLIC_DESIGN_FROZEN":raise ValueError("design not sealed")
 if sha(path)!=counts_sha:raise ValueError("private counts SHA")
 H=np.zeros((N,T),dtype=np.int64);rows=0
 for b in pq.ParquetFile(path).iter_batches(batch_size=32768,columns=["x","y","count"],use_threads=False):
  x,y,c=[b.column(i).to_numpy(zero_copy_only=False) for i in range(3)]
  if np.any(x<0) or np.any(x>=N) or np.any(y<0) or np.any(y>=T) or np.any(c<=0):raise ValueError("count domain")
  np.add.at(H,(x,y),c);rows+=len(c)
 if rows!=80838 or np.count_nonzero(H)!=80838 or int(H.sum())!=38310226:raise ValueError("full Taxi mismatch")
 return H,frozen
def conditional_rows(prepared,H,qs,frozen):
 make,tm,p,t,r=(prepared[k] for k in ("make","time","p","t","record"))
 sealed={v["id"]:v for v in frozen["candidates"]}
 if r["id"] not in sealed or canon(r)!=canon(sealed[r["id"]]):raise ValueError("unfrozen plan")
 if not np.array_equal(H.sum(axis=0),t):raise ValueError("public time totals mismatch")
 dec=make();PH=np.zeros((dec.m,T));np.add.at(PH,dec.group,H)
 Pp=np.bincount(dec.group,weights=p,minlength=dec.m)
 dec.load_projected((PH-Pp[:,None]*t[None,:])@tm["Bproj"])
 hp=np.pad(np.cumsum(H,axis=1),((0,0),(1,0)))
 for name,q in qs.items():
  query=dec.queries(*q.T);mean=dec.answers(query);var=np.diag(dec.full_cov(query)).copy()
  truth=hp[q[:,0],q[:,2]]-hp[q[:,0],q[:,1]];bias=mean-truth;J=np.asarray(r["J"][name]["per_query"])
  sq=bias*bias;mse=sq+var
  if not all(np.isfinite(a).all() for a in (mean,var,bias,J,sq,mse)):raise ArithmeticError("nonfinite result")
  for i,(x,a,b) in enumerate(q):
   yield dict(plan_id=r["id"],kind=r["kind"],partition=r["partition"],epsilon=r["epsilon"],delta=DELTA,
              calibration=r["calibration"],beta=r["beta"],cohort=name,query_id=i,key=int(x),start=int(a),stop=int(b),
              width=int(b-a),truth=int(truth[i]),conditional_mean=float(mean[i]),bias=float(bias[i]),
              squared_bias=float(sq[i]),noise_variance=float(var[i]),conditional_mse=float(mse[i]),
              public_J=float(J[i]),numeric_negative=bool(var[i]<0 or J[i]<0),selected=r["id"] in frozen["selected_ids"],feasible=r["feasible"],
              memory_status=r["gate"]["status"],budget_status=r["gate"]["budget_status"],budget_bytes=r["budget_bytes"],charged_peak_bytes=r["gate"]["charged_peak_bytes"],query_sha=r["query_sha"][name])
