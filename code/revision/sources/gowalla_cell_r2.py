import contextlib,hashlib,json,os,resource,signal,socket,sys,time,traceback,tracemalloc
from pathlib import Path
def digest(p):
  h=hashlib.sha256()
  with Path(p).open("rb") as f:
    for b in iter(lambda:f.read(1048576),b""): h.update(b)
  return h.hexdigest()
def write(p,obj):
  p=Path(p); tmp=p.with_name(p.name+".tmp")
  tmp.write_text(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n"); os.replace(tmp,p)
def rss():
  return int(next(v.split()[1] for v in Path("/proc/self/status").read_text().splitlines() if v.startswith("VmRSS:")))*1024
jobpath=Path(sys.argv[1])
if digest(jobpath)!=sys.argv[2]: raise ValueError("job SHA")
job=json.loads(jobpath.read_text()); runpath=Path(job["run"])
if digest(runpath)!=job["run_sha256"]: raise ValueError("run SHA")
cfg=json.loads(runpath.read_text()); cfg["run_sha256"]=job["run_sha256"]
deadline=min(job["deadline_epoch"],cfg["family_deadline_epoch"],cfg["deadline_epoch"])
if time.time()>=deadline: raise TimeoutError("frozen deadline")
signal.signal(signal.SIGALRM,signal.SIG_DFL); signal.setitimer(signal.ITIMER_REAL,deadline-time.time())
if cfg["cpu"] not in os.sched_getaffinity(0): raise ValueError("requested CPU unavailable")
os.sched_setaffinity(0,{cfg["cpu"]})
for name in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS","VECLIB_MAXIMUM_THREADS","BLIS_NUM_THREADS"): os.environ[name]="1"
phases=[]; started=time.time(); out=Path(cfg["out"]); case=job["candidate"]; role=job["role"]
@contextlib.contextmanager
def phase(name):
  write(job["phase_file"],dict(phase=name,epoch=time.time(),pid=os.getpid()))
  before=rss(); t0=time.perf_counter()
  try: yield
  finally: phases.append(dict(phase=name,seconds=time.perf_counter()-t0,rss_before_bytes=before,rss_after_bytes=rss()))
def public():
  with phase("public_read"):
    a=C.arrays(out/"primitives.npz"); tm=C.load_time(out/"time.npz"); qq=C.arrays(out/"queries.npz"); rows=qq["rows"]
    selected=C.read(out/"protocol.json")["keys"][case]
  with phase("construct"):
    dec=bf.BFDecoder(a["p"],a["w"],tm,np.r_[0.,np.cumsum(a["t"])],selected=selected,cache=True)
  with phase("public_objective_variance"):
    J=dec.public_J(dec.queries(*rows.T),tm)["per_query"]; var=np.empty(len(rows))
    for lo in range(0,len(rows),32): var[lo:lo+32]=np.diag(dec.full_cov(dec.queries(*rows[lo:lo+32].T),block_rows=32))
    C.need(np.isfinite(J).all() and np.isfinite(var).all() and (J>=0).all() and (var>=0).all(),"public numeric validity")
  bundle=out/"prepared"/(case+".npz"); metrics=out/"public"/(case+"_metrics.npz"); zp=out/"public"/(case+"_Z.npy")
  with phase("serialize_preparation"):
    roundtrip=C.save_bf(bundle,dec,rows); C.save(metrics,J=J,noise_variance=var)
  with phase("synthetic_release"):
    rng=np.random.default_rng(1934); Z=np.empty((dec.m,dec.k))
    for lo in range(0,dec.m,4096): Z[lo:lo+4096]=rng.standard_normal(Z[lo:lo+4096].shape)
    C.save_npy(zp,Z)
  return dict(objective=float(.99*J[:128].mean()+.01*J[128:640].mean()),m=dec.m,k=dec.k,
    J_cohort={k:float(J[qq["cohort"]==k].mean()) for k in ("Design128","Uniform512","Mixture512")},
    public_state=C.inventory(dec),roundtrip=roundtrip,numerical_range=dict(mu_min_positive=float(tm["mu"][tm["mu"]>0].min()),mu_max=float(tm["mu"].max()),
    dg_min=float(dec.dg.min()),dg_max=float(dec.dg.max()),mu_max_times_dg_min=float(tm["mu"].max()*dec.dg.min()),mu_max_times_dg_max=float(tm["mu"].max()*dec.dg.max()),
    delta_d=dec.delta_d,delta_v=dec.delta_v,interpretation="scale products, not condition numbers")),[bundle,metrics,zp]
def build():
  import pyarrow.parquet as pq
  from scipy import sparse
  with phase("public_read"):
    seal=C.read(out/"design.json"); C.need(seal["status"]=="PUBLIC_DESIGN_FROZEN" and case in seal["candidates"],"sealed public design")
    dec,_,_,_=C.load_bf(out/"prepared"/(case+".npz")); qq=C.arrays(out/"queries.npz"); rows=qq["rows"]
    stats=C.arrays(out/"public"/(case+"_metrics.npz"))
    with np.load(out/"time.npz",allow_pickle=False) as z: Bproj=z["Bproj"]
    t=np.diff(dec.totals); qkeys=np.unique(rows[:,0]); Hq=np.zeros((len(qkeys),C.T),dtype=np.int64)
  with phase("read_all_counts"):
    source=cfg["inputs"]["counts"]; C.need(C.sha(source["path"])==source["sha256"],"counts SHA")
    pieces=[[],[],[]]; totals=np.zeros(C.T,dtype=np.int64); nrows=events=0
    for batch in pq.ParquetFile(source["path"]).iter_batches(batch_size=32768,columns=["x","y","count"],use_threads=False):
      x,y,v=[batch.column(j).to_numpy(zero_copy_only=False) for j in range(3)]
      C.need(all(np.issubdtype(z.dtype,np.integer) for z in (x,y,v)) and (x>=0).all() and (x<C.N).all() and (y>=0).all() and (y<C.T).all() and (v>0).all(),"count domain")
      pieces[0].append(dec.group[x]); pieces[1].append(y.copy()); pieces[2].append(v.copy())
      np.add.at(totals,y,v); nrows+=len(v); events+=int(v.sum(dtype=np.int64))
      ii=np.searchsorted(qkeys,x); mask=(ii<len(qkeys)) & (qkeys[np.minimum(ii,len(qkeys)-1)]==x)
      np.add.at(Hq,(ii[mask],y[mask]),v[mask])
    C.need(nrows==2710119 and events==6442892 and np.array_equal(totals,t),"all records / public totals")
    rr,cc,vv=[np.concatenate(z) for z in pieces]
    H=sparse.csr_matrix((vv,(rr,cc)),shape=(dec.m,C.T),dtype=np.float64); del pieces,rr,cc,vv
    C.need(np.array_equal(np.asarray(H.sum(axis=0)).ravel(),t),"grouped totals")
  with phase("construct_projected_state"):
    Z=H@Bproj; pp=np.bincount(dec.group,weights=dec.p,minlength=dec.m); pt=t@Bproj
    for lo in range(0,dec.m,4096): Z[lo:lo+4096]-=pp[lo:lo+4096,None]*pt[None,:]
    centering=C.close(Z,(H.toarray()-pp[:,None]*t[None,:])@Bproj) if case=="S8" else None
    dec.load_projected(Z)
  with phase("conditional_mean"):
    mean=dec.answers(dec.queries(*rows.T)); hp=np.pad(np.cumsum(Hq,axis=1),((0,0),(1,0)))
    qi=np.searchsorted(qkeys,rows[:,0]); truth=hp[qi,rows[:,2]]-hp[qi,rows[:,1]]
    volume=dec.totals[rows[:,2]]-dec.totals[rows[:,1]]; prior=dec.p[rows[:,0]]*volume; uniform=volume/C.N
    sq=(mean-truth)**2; var=stats["noise_variance"]; mse=sq+var
    C.need(all(np.isfinite(z).all() for z in (mean,sq,var,mse)) and (var>=0).all(),"conditional metrics")
    data=dict(**qq,truth=truth,conditional_mean=mean,squared_bias=sq,noise_variance=var,conditional_mse=mse,J=stats["J"],
      graph_prior_mean=prior,graph_prior_mse=(prior-truth)**2,uniform_prior_mean=uniform,uniform_prior_mse=(uniform-truth)**2)
    masks={k:qq["cohort"]==k for k in ("Design128","Uniform512","Mixture512")}
    masks.update({f"Stratum{s}":qq["stratum"]==s for s in range(6)})
    fields=("squared_bias","noise_variance","conditional_mse","J","graph_prior_mse","uniform_prior_mse")
    summary={k:dict(n=int(mask.sum()),**{f:float(data[f][mask].mean()) for f in fields}) for k,mask in masks.items()}
  metrics=out/"private"/(case+"_metrics.npz"); sp=out/"private"/(case+"_summary.json"); zp=out/"private"/(case+"_Z.npy")
  with phase("serialize_metrics"): C.save(metrics,**data); C.write(sp,summary)
  with phase("private_release"):
    dec.Z=dec.small=None; Z.flags.writeable=True; rng=np.random.default_rng()
    for lo in range(0,dec.m,4096): Z[lo:lo+4096]+=rng.standard_normal(Z[lo:lo+4096].shape)
  with phase("serialize_release"): C.save_npy(zp,Z)
  return dict(rows=nrows,events=events,counts_file_bytes=Path(source["path"]).stat().st_size,Z_payload_bytes=int(Z.nbytes),grouped_nnz=int(H.nnz),centering_reference=centering,
    centering_order="sparse PH@Bproj - Pp*(t@Bproj)",accuracy="conditional squared bias + analytic noise variance",
    noise_seed="OS entropy; saved Z reused exactly"),[metrics,sp,zp]
def complete(dec,rows,coef):
  q=dec.queries(*rows.T); result=dict(answers=dec.answers(q),full_cov=dec.full_cov(q,block_rows=128))
  contrasts=dec.contrasts(q,coef); result.update(contrast_variance=contrasts["variance"],contrast_covariance=contrasts["covariance"])
  C.need({k:v.shape for k,v in result.items()}==dict(answers=(128,),full_cov=(128,128),contrast_variance=(8,),contrast_covariance=(8,8)) and all(np.isfinite(z).all() for z in result.values()),"complete finite outputs")
  return q,result
def service(private):
  area="private" if private else "public"; zp=out/area/(case+"_Z.npy"); dest=out/area/(case+"_service.npz")
  traced_start=time.perf_counter(); tracemalloc.start()
  with phase("load_service_state"):
    dec,tm,rows,coef=C.load_bf(out/"prepared"/(case+".npz")); Z=np.load(zp,allow_pickle=False)
    C.need(rows.shape==(128,3) and coef.shape==(128,8) and Z.shape==(dec.m,dec.k) and np.any(Z),"complete nonzero service inputs"); dec.load_projected(Z)
  with phase("budget_service"):
    q,result=complete(dec,rows,coef)
    contrast=C.close(result["contrast_covariance"],coef.T@result["full_cov"]@coef)
    contrast_diagonal=C.close(result["contrast_variance"],np.diag(result["contrast_covariance"]))
  with phase("serialize_service"): C.save(dest,**result)
  inv=C.inventory(dec,tm,rows,coef,q,result); current,peak=tracemalloc.get_traced_memory(); tracemalloc.stop()
  C.need(not inv["foreign_backing_types"],"unaccounted non-NumPy array backing")
  charge=max(inv["array_payload_bytes"]+inv["python_metadata_bytes"],peak)+262144; scope_seconds=time.perf_counter()-traced_start
  times=[]
  with phase("native_service_latency"):
    for repetition in range(4):
      q=result=None; t0=time.perf_counter(); q,result=complete(dec,rows,coef); elapsed=time.perf_counter()-t0
      if repetition: times.append(elapsed)
  with phase("reference_check"):
    with np.load(out/"public"/(case+"_metrics.npz"),allow_pickle=False) as z: var=z["noise_variance"][:128]
    diagonal=C.close(np.diag(result["full_cov"]),var)
    stored=C.arrays(dest); C.need(all(np.array_equal(stored[k],v) for k,v in result.items()),"same Z / serialized complete outputs")
  with phase("serialize_native_outputs"): C.save(dest,**result)
  named={k:dict(shape=list(v.shape),dtype=str(v.dtype),logical_bytes=int(v.nbytes)) for k,v in vars(dec).items() if isinstance(v,np.ndarray)}
  return dict(charge_bytes=charge,inventory=inv,named_decoder_arrays=named,traced_current_bytes=current,traced_peak_bytes=peak,
    native_reserve_bytes=262144,budget_is_rss=False,native_reserve_is_proved_bound=False,timing_tracemalloc_enabled=False,
    budget_metric="max(array+metadata, service trace peak)+native reserve",
    trace_scope="state+Z load, Q128 full outputs, validation, serialization",
    primary_q=128,contrasts=8,outputs_retained_through_serialization=True,service_seconds=times,native_warmups=1,native_repetitions=3,
    service_median_seconds=float(np.median(times)),budget_scope_seconds=scope_seconds,contrast_check=contrast,contrast_diagonal_check=contrast_diagonal,variance_check=diagonal,
    output_array_bytes=sum(int(v.nbytes) for v in result.values())),[dest]
try:
  with phase("source_and_dependency_hashes"):
    for p,h in cfg["sources"].items():
      if digest(p)!=h: raise ValueError("source SHA: "+p)
    for p,h in job["dependencies"].items():
      if digest(out/p)!=h: raise ValueError("dependency SHA: "+p)
  with phase("imports"):
    sys.path[:0]=[str(Path(cfg["root"])/"src"),str(Path(cfg["root"])/"drivers")]
    import gowalla_public_r2 as C
    import basis_free_ieee_v78 as bf, bf_preparation_v403
    np=C.np
    if role=="build": import pyarrow.parquet, scipy.sparse
    if role=="initialize": import legacy_private_index, strong_baseline_adapter, e2_agm_v401, scipy, pyarrow, mpmath
  if role!="initialize":
    p=C.read(out/"protocol.json"); C.need(p["run_sha256"]==cfg["run_sha256"] and p["versions"]["numpy"]==np.__version__,"frozen runtime"); del p
  if role=="initialize": data,files=C.initialize(cfg,phase)
  elif role=="public": data,files=public()
  elif role=="build": data,files=build()
  elif role in ("public_service","private_service"): data,files=service(role=="private_service")
  else: raise ValueError("unknown worker role")
  with phase("artifact_hashes"): artifacts={str(p.relative_to(out)):dict(sha256=C.sha(p),bytes=p.stat().st_size) for p in files}
  write(job["result_file"],dict(status="COMPLETE",data=data,artifacts=artifacts,phases=phases,run_sha256=cfg["run_sha256"],
    job_sha256=sys.argv[2],pid=os.getpid(),host=socket.gethostname(),cpu=cfg["cpu"],started_epoch=started,ended_epoch=time.time(),
    lifetime_peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024))
except Exception as exc:
  traceback.print_exc(); write(job["result_file"],dict(status="ERROR",error=repr(exc),phases=phases,pid=os.getpid(),started_epoch=started,ended_epoch=time.time())); sys.exit(1)
