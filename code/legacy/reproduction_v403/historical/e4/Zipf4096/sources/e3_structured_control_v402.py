#!/usr/bin/env python3
"""Bounded structured execution control: BF versus implicit PCG; public only."""
import argparse,hashlib,importlib.util,json,os,pathlib,resource,signal,statistics,subprocess,sys,time,traceback
DEADLINE=1795847389.9161437
PRIOR_SHA="040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f"
HASHES={"e2e5_taxi_v85.py":"a20f0f96bd43459e2e71b0255a32bb3fdc7d18598705ad15ebe881fa48e12baf","basis_free_ieee_v78.py":"61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020","core_experiment_v78.py":"12c149eefb49e0b5acc6dd34e601b6daab660c0fa9a2b1036280170c63d46dc1","legacy_private_index.py":"183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f"}
PUBLIC128_SHA="7b9bccbdff21812081547d121bb66f2173b354dafa237b58393e4d19ba90e92c"
BLOCK_ROWS=128
CONTROL_SHA="15ce1f7f819cb291f6c43feff6ac7874f32a7399c2ba81e52bd13d6b5a725cac"
PARENT_E3_SHA="6addd9bea9cced6be5b1a3d7c2fd4672f1218fa9f48720163c17a33b7b47b39b"
PCG_RTOL=2e-13
PCG_MAX_ITERATIONS=32
VALIDATION_RESERVE_SECONDS=90
THREAD_ENV=["OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS","VECLIB_MAXIMUM_THREADS","BLIS_NUM_THREADS"]
def single_thread():
 for k in THREAD_ENV:os.environ[k]="1"
def pin_cpu():
 cpu=max(os.sched_getaffinity(0));os.sched_setaffinity(0,{cpu});return cpu
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def array_sha(a):
 h=hashlib.sha256();h.update(str(a.dtype).encode());h.update(json.dumps(list(a.shape),separators=(",",":")).encode());h.update(a.tobytes(order="C"));return h.hexdigest()
def write(p,d):
 p=pathlib.Path(p);t=p.with_suffix(p.suffix+".tmp");t.write_text(json.dumps(d,indent=2,allow_nan=False)+"\n");t.replace(p)
def write_once(p,d):
 with pathlib.Path(p).open("x",encoding="utf-8") as f:
  f.write(json.dumps(d,indent=2,allow_nan=False)+"\n");f.flush();os.fsync(f.fileno())
def new_output(out):
 out.mkdir(parents=True,exist_ok=True)
 for name in ["protocol.json","status.json","result.json"]:
  if (out/name).exists():raise FileExistsError("refusing to reuse run directory: "+str(out/name))
 for name in ["logs","results"]:
  p=out/name;p.mkdir(exist_ok=True)
  if any(p.iterdir()):raise FileExistsError("refusing nonempty run subdirectory: "+str(p))
def rss():
 for l in pathlib.Path("/proc/self/status").read_text().splitlines():
  if l.startswith("VmRSS:"):return int(l.split()[1])*1024
 raise RuntimeError("Linux VmRSS missing")
def hwm():return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024
def check(deadline=None):
 limit=DEADLINE if deadline is None else min(DEADLINE,float(deadline))
 if time.time()>=limit-10:raise TimeoutError("new experiment window or node allocation ended")
def alarm_expired(signum,frame):raise TimeoutError("bounded worker runtime ended")
def locate(root):
 found=[]
 for branch in [root/"results",root/"work/repro/data",root/"inputs"]:
  if branch.is_dir():
   for p in branch.rglob("public_prior.npz"):
    if p.stat().st_size<2000000 and sha(p)==PRIOR_SHA:found.append(p)
 if not found:raise FileNotFoundError("exact frozen public_prior.npz absent on this node")
 prior=sorted(found)[0]
 qp=prior.parent/"queries_1152.json"
 def valid_queries(p):
  d=json.loads(p.read_text());q=d.get("public128",[])
  return len(q)==128 and hashlib.sha256(json.dumps(q,separators=(",",":")).encode()).hexdigest()==PUBLIC128_SHA
 if not qp.is_file() or not valid_queries(qp):
  qps=[]
  for branch in [root/"results",root/"work/repro/data",root/"inputs"]:
   if branch.is_dir():qps.extend(branch.rglob("queries_1152.json"))
  valid=[]
  for p in qps:
   if valid_queries(p):valid.append(p)
  if not valid:raise FileNotFoundError("frozen public128 export absent")
  qp=sorted(valid)[0]
 assert valid_queries(qp)
 return prior,qp
def worker(a):
 check();start=time.time();single_thread();cpu=pin_cpu()
 protocol_path=a.out/"protocol.json";protocol_sha=sha(protocol_path)
 assert a.protocol_sha256==protocol_sha,"protocol changed before worker launch"
 protocol=json.loads(protocol_path.read_text())
 assert protocol["case"]==a.case and protocol["driver_sha256"]==sha(__file__)
 assert protocol["global_deadline_epoch"]==DEADLINE
 assert a.q in protocol["all_q"] and a.backend in protocol["backends"] and a.interface in protocol["interfaces"]
 assert 0<a.cap<=protocol["max_cell_seconds"]
 cap=min(a.cap,int(min(DEADLINE,protocol["node_deadline_epoch"])-time.time()-10))
 if cap<1:raise TimeoutError("no remaining worker time")
 signal.signal(signal.SIGALRM,alarm_expired);signal.alarm(cap)
 src=a.root/"work/repro/src"
 actual_sources={n:sha(src/n) for n in HASHES}
 assert actual_sources==HASHES,"frozen execution source changed"
 sys.path.insert(0,str(src))
 import e2e5_taxi_v85 as e2
 import basis_free_ieee_v78 as bf
 import core_experiment_v78 as core
 import legacy_private_index as old
 control_path=pathlib.Path(__file__).resolve().with_name("implicit_pcg.py")
 assert sha(control_path)==CONTROL_SHA,"implicit PCG source changed"
 spec=importlib.util.spec_from_file_location("frozen_implicit_pcg",control_path);control=importlib.util.module_from_spec(spec);spec.loader.exec_module(control)
 assert control.RTOL==PCG_RTOL and control.MAX_ITERATIONS==PCG_MAX_ITERATIONS and control.BLOCK_ROWS==BLOCK_ROWS
 np=e2.np;baseline_rss=rss();baseline_hwm=hwm()
 prior=pathlib.Path(protocol["prior"]);qp=pathlib.Path(protocol["query_export"])
 assert sha(prior)==PRIOR_SHA and sha(qp)==protocol["query_export_sha256"]
 prep_start=time.perf_counter()
 with np.load(prior,allow_pickle=False) as z:p,w,g,t=[np.array(z[k],copy=True) for k in ["p","w","g","public_time_totals"]]
 qexport=json.loads(qp.read_text())["public128"]
 assert hashlib.sha256(json.dumps(qexport,separators=(",",":")).encode()).hexdigest()==PUBLIC128_SHA
 qold=np.asarray(qexport,dtype=np.int64)
 selected=np.unique(qold[:,0]);assert selected.size==8
 N=4096 if a.case=="Zipf4096" else 266
 if N==4096:
  p=np.power(np.arange(1,N+1,dtype=np.float64),-1.1);p/=p.sum(dtype=np.float64);w=np.sqrt(p)
 assert p.size==N
 e2.N=N
 V,layout=core.time_layout("HashTime8",.5,old);tm=bf.time_factors(V,g);tp=np.r_[0.,np.cumsum(t)]
 rng=np.random.Generator(np.random.PCG64(2026112803));rows=[]
 for i in range(2048):
  key=int(rng.integers(N)) if (i//4)%2==0 else int(rng.choice(N,p=p/p.sum()))
  length=[1,7,30,90][i%4];lo=int(rng.integers(0,366-length));rows.append((key,lo,lo+length))
 rows=np.asarray(rows[:a.q],dtype=np.int64)
 coef=np.random.Generator(np.random.PCG64(2026112804)).choice(np.asarray([-1.,1.]),size=(2048,8))[:a.q].copy()
 coef/=np.sqrt(np.sum(coef*coef,axis=0))[None,:]
 grouped=a.case=="TaxiGroup";S=selected if grouped else None
 input_arrays=dict(p=p,w=w,g=g,time_totals=t,time_operator=V,time_prefix=tm["prefix"],time_projection=tm["Bproj"],selected_keys=selected,queries=rows,coefficients=coef)
 input_fingerprints={k:array_sha(v) for k,v in input_arrays.items()}
 constructor_start=time.perf_counter()
 dec=bf.BFDecoder(p,w,tm,tp,selected=S,cache=True) if a.backend=="BF" else control.ImplicitPCG(p,w,tm,tp,S)
 constructor_s=time.perf_counter()-constructor_start
 Z=np.random.Generator(np.random.PCG64(1934)).standard_normal((dec.m,tm["k"]))
 projected_shape=list(Z.shape);input_fingerprints["projected_state"]=array_sha(Z)
 load_start=time.perf_counter();dec.load_projected(Z);projected_load_s=time.perf_counter()-load_start
 assert all(array_sha(v)==input_fingerprints[k] for k,v in input_arrays.items()),"decoder modified frozen public inputs"
 del Z,input_arrays
 prep_s=time.perf_counter()-prep_start;prepared_rss=rss();prepared_hwm=hwm()
 def serve():
  q=dec.queries(*rows.T);o={"mean":dec.answers(q)}
  if a.interface=="covariance":o["covariance"]=dec.full_cov(q,block_rows=BLOCK_ROWS) if a.backend=="BF" else dec.full_cov(q)
  elif a.interface=="contrasts":
   co=dec.contrasts(q,coef);o.update(co);o["contrast_mean"]=coef.T@o["mean"]
  return q,o
 cold_start=time.perf_counter();value=serve();cold_service_s=time.perf_counter()-cold_start;cold_hwm=hwm();samples=[]
 for rep in range(5):
  del value;check(protocol["node_deadline_epoch"]);z=time.perf_counter();value=serve();samples.append(time.perf_counter()-z)
 service_hwm=hwm();service_rss=rss();q,o=value
 assert all(np.isfinite(x).all() for x in o.values())
 key=a.case+"__"+a.backend+"__q"+str(a.q)+"__"+a.interface
 report=dict(status="COMPLETE",id=key,case=a.case,N=N,Q=a.q,interface=a.interface,backend=a.backend,
  block_rows=BLOCK_ROWS,cache=True if a.backend=="BF" else None,
  host=os.uname().nodename,cpu=cpu,threads=1,repetitions=5,warmups=1,samples_seconds=samples,
  median_seconds=statistics.median(samples),min_seconds=min(samples),max_seconds=max(samples),
  constructor_seconds=constructor_s,projected_load_seconds=projected_load_s,preparation_seconds=prep_s,
  cold_service_seconds=cold_service_s,cold_service_highwater_bytes=cold_hwm,
  solver_statistics=dec.solver_statistics() if a.backend=="ImplicitPCG" else None,
  unique_fine_keys=int(np.unique(rows[:,0]).size),baseline_rss_bytes=baseline_rss,
  baseline_hwm_bytes=baseline_hwm,prepared_rss_bytes=prepared_rss,prepared_hwm_bytes=prepared_hwm,
  service_highwater_bytes=service_hwm,service_rss_bytes=service_rss,
  full_cov_output_floor_bytes=a.q*a.q*8 if a.interface=="covariance" else 0,
  state_payload=e2.profile_payload(dec),query_sha256=input_fingerprints["queries"],
  coefficient_sha256=input_fingerprints["coefficients"],projected_state_sha256=input_fingerprints["projected_state"],
  p_sha256=input_fingerprints["p"],input_fingerprints=input_fingerprints,projected_state_shape=projected_shape,
  source_sha256=actual_sources,control_source_sha256=CONTROL_SHA,parent_e3_source_sha256=PARENT_E3_SHA,driver_sha256=sha(__file__),protocol_sha256=protocol_sha,
  output_shapes={k:list(v.shape) for k,v in o.items()},cell_cap_seconds=cap,
  timing_scope="query preparation and retained requested outputs; no serialization",
  rss_scope="Linux process high-water mark, including imports and construction; service_highwater is cumulative before serialization")
 z=time.perf_counter();np.savez(a.out/"results"/(key+".npz"),**o,coefficients=coef);report["serialization_seconds"]=time.perf_counter()-z
 check(protocol["node_deadline_epoch"])
 report["process_lifetime_peak_rss_bytes"]=hwm();report["wall_seconds"]=time.time()-start
 write(a.out/"results"/(key+".json"),report);print(json.dumps(dict(id=key,status="COMPLETE",seconds=report["median_seconds"],peak=report["process_lifetime_peak_rss_bytes"])),flush=True)
 signal.alarm(0)
def verify_q(np,a,q,outcomes,protocol,protocol_sha):
 deadline=protocol["node_deadline_epoch"];check(deadline)
 records={r["id"]:r for r in outcomes if r["Q"]==q}
 assert len(records)==6,"incomplete batch verification set"
 agreement=[]
 def key(backend,interface):return a.case+"__"+backend+"__q"+str(q)+"__"+interface
 def expected(interface):
  shapes={"mean":(q,)}
  if interface=="covariance":shapes["covariance"]=(q,q)
  if interface=="contrasts":shapes.update(variance=(8,),covariance=(8,8),contrast_mean=(8,))
  return shapes
 def load(backend,interface):
  check(deadline);r=records[key(backend,interface)];shapes=expected(interface)
  assert r["status"]=="COMPLETE" and r["case"]==a.case and r["Q"]==q
  assert r["backend"]==backend and r["interface"]==interface and r["block_rows"]==BLOCK_ROWS
  assert r["source_sha256"]==HASHES and r["control_source_sha256"]==CONTROL_SHA and r["driver_sha256"]==protocol["driver_sha256"]
  assert r["protocol_sha256"]==protocol_sha
  assert r["output_shapes"]=={k:list(v) for k,v in shapes.items()}
  with np.load(a.out/"results"/(key(backend,interface)+".npz"),allow_pickle=False) as z:
   assert set(z.files)==set(shapes)|{"coefficients"},"unexpected output fields"
   data={k:z[k] for k in z.files}
  for k,shape in dict(shapes,coefficients=(q,8)).items():
   assert data[k].shape==shape and np.isfinite(data[k]).all(),"invalid output shape or value: "+k
  assert array_sha(data["coefficients"])==r["input_fingerprints"]["coefficients"]
  check(deadline);return data
 def compare(x,y,label):
  check(deadline);assert x.shape==y.shape,label+" shape mismatch"
  ab=float(np.max(np.abs(x-y)));re=float(np.linalg.norm(x-y)/max(1.,np.linalg.norm(y)))
  ok=ab<=1e-8 and re<=1e-10
  agreement.append(dict(label=label,max_abs=ab,relative_fro=re,ok=ok));check(deadline)
 for interface in protocol["interfaces"]:
  left,right=records[key("BF",interface)],records[key("ImplicitPCG",interface)]
  for name in ["N","Q","case","input_fingerprints","projected_state_shape","source_sha256","control_source_sha256","driver_sha256","protocol_sha256"]:
   assert left[name]==right[name],"paired input/code mismatch: "+name
  x,y=load("BF",interface),load("ImplicitPCG",interface)
  assert np.array_equal(x["coefficients"],y["coefficients"])
  for name in expected(interface):compare(x[name],y[name],str(q)+"/"+interface+"/"+name)
  del x,y
 for backend in protocol["backends"]:
  reference=records[key(backend,"answers")]["input_fingerprints"]
  for interface in protocol["interfaces"]:
   assert records[key(backend,interface)]["input_fingerprints"]==reference,"interfaces used different inputs"
  full,direct=load(backend,"covariance"),load(backend,"contrasts")
  coef=direct["coefficients"];check(deadline)
  contracted=coef.T@full["covariance"]@coef;check(deadline)
  compare(direct["covariance"],contracted,key(backend,"direct_vs_full"))
  compare(direct["variance"],np.diag(direct["covariance"]),key(backend,"variance_diagonal"))
  compare(direct["contrast_mean"],coef.T@full["mean"],key(backend,"contrast_mean"))
  del full,direct,contracted
 check(deadline);return agreement
def supervise(a):
 start=time.time();check();signal.signal(signal.SIGALRM,alarm_expired);signal.alarm(min(3600,max(1,int(DEADLINE-time.time()-15))));single_thread();cpu=pin_cpu();new_output(a.out);prior,qp=locate(a.root)
 protocol=dict(case=a.case,prior=str(prior),prior_sha256=PRIOR_SHA,query_export=str(qp),query_export_sha256=sha(qp),
  all_q=[128,512,2048],interfaces=["answers","contrasts","covariance"],backends=["BF","ImplicitPCG"],
  source_sha256=HASHES,control_source_sha256=CONTROL_SHA,parent_e3_source_sha256=PARENT_E3_SHA,driver_sha256=sha(__file__),public_only=True,query_seed=2026112803,
  structured_control="original fine F/F.T operator; diagonal-part PCG; per-mode coefficient Gram with unique-key reuse",
  pcg_rtol=PCG_RTOL,pcg_max_iterations=PCG_MAX_ITERATIONS,pcg_true_residual_required=True,
  pcg_fine_answer_state="N by k; all projected solves and expansion charged to preparation and RSS",
  projected_state_seed=1934,contrast_seed=2026112804,contrast_count=8,contrast_l2_normalized=True,
  query_generation="nested 2048 public triples: four-query groups alternate uniform/reference keys; each group cycles 1/7/30/90-day intervals",
  warmups=1,repetitions=5,service_includes_query_preparation=True,threads=1,workers=1,
  block_rows={"BF":BLOCK_ROWS,"ImplicitPCG":BLOCK_ROWS},supervisor_cpu=cpu,supervisor_blas_threads=1,
  start_epoch=start,global_deadline_epoch=DEADLINE,node_deadline_epoch=min(DEADLINE-30,start+3500),
  max_cell_seconds=900,ordinary_cell_seconds=240,validation_reserve_seconds=VALIDATION_RESERVE_SECONDS,study_hard_cap_seconds=3600,
  q128_canary="all six cells, same-input and complete-output comparisons, and direct/full contrast checks must pass before q512/q2048",
  process_rss="Linux ru_maxrss bytes; process and cumulative service highwater explicitly separated; no script-level hard RSS cap",
  grouped_selected_keys="the eight keys in the original public128 workload",
  calibration="unchanged HashTime8 epsilon0.5 sufficient-zCDP, public execution benchmark only")
 write_once(a.out/"protocol.json",protocol);a._owns_output=True;protocol_sha=sha(a.out/"protocol.json")
 import numpy as np
 outcomes=[];agreement=[];c=0
 for q in [128,512,2048]:
  check(protocol["node_deadline_epoch"])
  for interface in ["answers","contrasts","covariance"]:
   order=["BF","ImplicitPCG"] if c%2==0 else ["ImplicitPCG","BF"];c+=1
   for backend in order:
    cap=900 if q>=512 and interface=="covariance" else 240
    check(protocol["node_deadline_epoch"])
    remaining=int(protocol["node_deadline_epoch"]-time.time());cap=min(cap,remaining-VALIDATION_RESERVE_SECONDS)
    if cap<10:raise TimeoutError("node allocation exhausted")
    key=a.case+"__"+backend+"__q"+str(q)+"__"+interface
    cmd=[sys.executable,"-B",__file__,"--worker","--root",str(a.root),"--out",str(a.out),"--case",a.case,"--backend",backend,"--q",str(q),"--interface",interface,"--cap",str(cap),"--protocol-sha256",protocol_sha]
    with (a.out/"logs"/(key+".out")).open("x") as so,(a.out/"logs"/(key+".err")).open("x") as se:
     try:r=subprocess.run(cmd,stdout=so,stderr=se,timeout=cap+5);rc=r.returncode
     except subprocess.TimeoutExpired:rc=-999
    rp=a.out/"results"/(key+".json")
    rec=json.loads(rp.read_text()) if rc==0 and rp.exists() else dict(status="FAILED",id=key,exit=rc,stderr=(a.out/"logs"/(key+".err")).read_text()[-2000:])
    outcomes.append(rec);write(a.out/"status.json",dict(status="RUNNING",completed=len(outcomes),rows=outcomes,elapsed_seconds=time.time()-start))
    if rec["status"]!="COMPLETE":raise RuntimeError("cell failed: "+key)
  batch_agreement=verify_q(np,a,q,outcomes,protocol,protocol_sha);agreement.extend(batch_agreement)
  batch_ok=all(x["ok"] for x in batch_agreement)
  write(a.out/("agreement_q"+str(q)+".json"),dict(status="COMPLETE" if batch_ok else "NUMERIC_FAILURE",Q=q,agreement=batch_agreement,protocol_sha256=protocol_sha))
  if not batch_ok:
   write(a.out/"result.json",dict(status="NUMERIC_FAILURE",failed_batch_q=q,rows=outcomes,agreement=agreement,protocol_sha256=protocol_sha))
   raise RuntimeError("batch verification failed before any larger batch: q="+str(q))
  write(a.out/"status.json",dict(status="RUNNING",phase="BATCH_VERIFIED",verified_q=q,completed=len(outcomes),elapsed_seconds=time.time()-start))
 check(protocol["node_deadline_epoch"])
 result=dict(status="COMPLETE" if all(x["ok"] for x in agreement) else "NUMERIC_FAILURE",rows=outcomes,agreement=agreement,elapsed_seconds=time.time()-start,protocol_sha256=sha(a.out/"protocol.json"),driver_sha256=sha(__file__))
 write(a.out/"result.json",result);write(a.out/"status.json",dict(status=result["status"],cells=len(outcomes),elapsed_seconds=result["elapsed_seconds"]));print(json.dumps(dict(status=result["status"],cells=len(outcomes),elapsed=result["elapsed_seconds"])),flush=True)
 signal.alarm(0)
 if result["status"]!="COMPLETE":raise RuntimeError("numeric disagreement")
if __name__=="__main__":
 ap=argparse.ArgumentParser();ap.add_argument("--root",type=pathlib.Path,required=True);ap.add_argument("--out",type=pathlib.Path,required=True)
 ap.add_argument("--case",choices=["TaxiIdentity","TaxiGroup","Zipf4096"],required=True);ap.add_argument("--worker",action="store_true")
 ap.add_argument("--backend",choices=["BF","ImplicitPCG"]);ap.add_argument("--q",type=int);ap.add_argument("--interface");ap.add_argument("--cap",type=int,default=240);ap.add_argument("--protocol-sha256")
 a=ap.parse_args()
 a._owns_output=False
 try:worker(a) if a.worker else supervise(a)
 except BaseException as e:
  if not a.worker and a._owns_output:write(a.out/"status.json",dict(status="FAILED",error=repr(e),traceback=traceback.format_exc(),epoch=time.time()))
  raise

