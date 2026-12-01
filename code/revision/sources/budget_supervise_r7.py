#!/usr/bin/env python3
"""Two-core finite PCG budget supplement, including nine input qualifications."""
import argparse, hashlib, json, os, platform, selectors, signal, subprocess
import sys, time, traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import budget_common_r7 as c

def identity(p,argv):
 d=Path(f"/proc/{p.pid}")
 f=(d/"stat").read_text().rsplit(") ",1)[1].split()
 actual=[os.fsdecode(v) for v in (d/"cmdline").read_bytes().split(b"\0") if v]
 assert int(f[1])==os.getpid() and int(f[2])==int(f[3])==p.pid
 assert actual==argv,dict(expected_argv=argv,last_argv=actual)
 return dict(pid=p.pid,startticks=int(f[19]),argv=actual,session=p.pid)
def await_identity(p,argv,deadline,ledger):
 started=time.monotonic();cap=max(0.,min(2.,deadline-time.time()));limit=started+cap
 obs=dict(cap_seconds=cap,attempts=0,first=None,last=None,last_error=None)
 ledger["identity_handshake"]=obs
 birth=None;previous=None
 while True:
  obs["elapsed_seconds"]=time.monotonic()-started
  code=p.poll()
  if code is not None:
   obs["early_returncode"]=code
   raise RuntimeError(dict(reason="child exited before identity",observed=obs))
  try:
   d=Path(f"/proc/{p.pid}")
   f=(d/"stat").read_text().rsplit(") ",1)[1].split()
   tick=int(f[19])
   if birth is None:birth=tick;obs["bound_startticks"]=tick
   assert tick==birth and int(f[1])==os.getpid(),dict(reason="owned child identity changed",observed=obs)
   actual=[os.fsdecode(v) for v in (d/"cmdline").read_bytes().split(bytes([0])) if v]
  except OSError as e:
   obs["last_error"]=repr(e);previous=None
  else:
   seen=dict(startticks=tick,ppid=int(f[1]),pgrp=int(f[2]),session=int(f[3]),argv=actual)
   obs["attempts"]+=1;obs["last"]=seen
   if obs["first"] is None:obs["first"]=seen
   try:
    token=identity(p,argv)
   except (OSError,AssertionError) as e:
    obs["last_error"]=repr(e);previous=None
   else:
    assert token["startticks"]==birth
    if previous==token and time.monotonic()<limit:
     obs["elapsed_seconds"]=time.monotonic()-started
     return token
    previous=token
  left=limit-time.monotonic()
  if left<=0:
   raise TimeoutError(dict(reason="owned child identity did not stabilize",expected_argv=argv,observed=obs))
  time.sleep(min(.01,left))
def stop(info):
 p=info["p"];actions=[]
 for sig in (signal.SIGTERM,signal.SIGKILL):
  if p.poll() is None:
   action=dict(signal=int(sig),mode="group")
   try:assert info.get("identity")==identity(p,info["argv"])
   except (OSError,AssertionError) as e:
    action.update(mode="leader_only",identity_error=repr(e))
   actions.append(action)
   try:
    if action["mode"]=="group":os.killpg(p.pid,sig)
    else:p.send_signal(sig)
   except ProcessLookupError:pass
  try:return dict(returncode=p.wait(timeout=2),wait_completed=True,actions=actions)
  except subprocess.TimeoutExpired:pass
 raise TimeoutError("owned worker not reaped")

def main():
 t0=time.time()
 ap=argparse.ArgumentParser()
 ap.add_argument("--manifest",required=True,type=Path)
 ap.add_argument("--manifest-sha",required=True)
 a=ap.parse_args()
 M=json.loads(c.checked(a.manifest,a.manifest_sha).read_text())
 out=Path(M["out"]);out.mkdir(parents=True,exist_ok=False)
 for name in ("specs","workers","logs","inputs"):(out/name).mkdir()
 end=min(c.DEADLINE,t0+1800);work_end=end-10
 reports=[];ledger=[];live={};result=dict(status="RUNNING",start_epoch=t0,
  global_deadline=c.DEADLINE,family_deadline=end,work_deadline=work_end)
 def expired(*_):raise TimeoutError("family/global deadline or termination")
 def status():
  c.write(out/"status.json",dict(status=result["status"],error=result.get("error"),
   traceback=result.get("traceback"),cleanup_error=result.get("cleanup_error"),
   start_epoch=t0,family_deadline=end,
   completed=len(reports),workers=ledger,elapsed_seconds=time.time()-t0,
   active=[i["spec"]["id"] for i in live.values()]))
 def retire(info):
  if info.get("pidfd") is not None:
   os.close(info["pidfd"]);info["pidfd"]=None
  for f in info.get("handles",[]):f.close()
 try:
  assert time.time()<work_end and len(M["cpus"])==len(set(M["cpus"]))==2
  assert set(M["cpus"])<=set(os.sched_getaffinity(0))
  assert M["host"]==os.uname().nodename
  assert list(sys.version_info[:3])==M["runtime"]["python"]
  assert platform.machine()==M["runtime"]["machine"]
  signal.signal(signal.SIGALRM,expired);signal.signal(signal.SIGTERM,expired)
  signal.setitimer(signal.ITIMER_REAL,work_end-time.time())
  for key in c.THREADS:os.environ[key]="1"
  c.checked(M["pcg"],c.PCG_SHA)
  QF=M["factor_qualification"]
  qr=json.loads(c.pinned(QF["result"]).read_text())
  qp=json.loads(c.pinned(QF["protocol"]).read_text())
  assert qr["status"]=="QUALIFIED" and qr["protocol"]==qp
  assert len(qr["checks"])==29 and all(x["passed"] for x in qr["checks"])
  assert qp["source_pins"][M["pcg"]]==c.PCG_SHA
  assert qp["source_pins"][M["original_pcg"]]==c.ORIGINAL_PCG_SHA
  assert qp["original_solver"]==dict(rtol=2e-13,max_iterations=32,block_rows=128)
  c.checked(M["original_pcg"],c.ORIGINAL_PCG_SHA)
  for path,digest in M["source_pins"].items():c.checked(path,digest)
  names=("budget_common_r7.py","budget_worker_r7.py","budget_supervise_r7.py")
  driver_sha={n:c.sha(Path(__file__).parent/n) for n in names}
  baseline={}
  for dataset,record in M["historical_measurements"].items():
   raw=json.loads(c.pinned(record).read_text())
   rows=raw["rows"]
   assert len(rows)==({"zipf":24,"taxi":144}[dataset])
   assert all(r["status"]=="MEASURED_PUBLIC_SERVICE" for r in rows)
   for r in rows:
    assert not r["inventory"]["foreign_backing_types"]
    assert r["runtime_guard"]["numpy"]==M["runtime"]["numpy"]
    r.setdefault("public_J_components",{"public128":r["public_J"]})
   baseline[dataset]=rows
  layouts=[];bf_choice={}
  assert {(x["dataset"],x["id"]) for x in M["layouts"]}=={
   ("zipf","HashTime8_identity"),("zipf","HashTime8_Sother"),
   ("taxi","HDMM_laplace_identity")}
  for original in M["layouts"]:
   L=dict(original);c.pinned(L["bundle"])
   rows=[r for r in baseline[L["dataset"]] if r["measurement_id"]==L["id"]]
   assert len(rows)==12 and len({r["public_J"] for r in rows})==1
   L.update(public_J=rows[0]["public_J"],public_J_components=rows[0]["public_J_components"])
   assert L["N"]==(4096 if L["dataset"]=="zipf" else 266)
   layouts.append(L)
   bfrows=[r for r in rows if r["backend"]=="BF"]
   assert len(bfrows)==8
   assert {r["input_bundle_sha256"] for r in bfrows}=={L["bundle"]["sha256"]}
   bf_choice[(L["dataset"],L["id"])]=min(bfrows,
    key=lambda r:(r["charged_peak_bytes"],r["block_rows"],bool(r["cache"])))
  P=dict(manifest=M,manifest_sha256=a.manifest_sha,layouts=layouts,
   start_epoch=t0,global_deadline=c.DEADLINE,family_deadline=end,work_deadline=work_end,
   family_cap_seconds=1800,cell_cap_seconds=120,cleanup_reserve_seconds=10,
   parallel_workers=2,threads_per_worker=1,driver_sha256=driver_sha,
   cells=dict(public_zero=24,nonzero_pcg=6,nonzero_bf=3,total=33),
   states=["eager","streamed"],blocks=list(c.BLOCKS),
   canaries="two registered zero cells: Zipf identity, eager/streamed, b128",
   qualification_selection="lowest zero charge per layout/state; tie smaller block; BF lowest original v175-family charge",
   qualification_scope="nine selected plans only; max of the two tested inputs, not an arbitrary-input upper bound",
   bf_reference_scope="original two cache settings by four blocks; excludes later prepared-plan additions",
   pcg_family="R7 paired conserved factor; original preconditioner, tolerance and iteration cap; state scheduling and blocks",
   factor_qualification=QF,original_pcg_sha256=c.ORIGINAL_PCG_SHA,factor_source_sha256=c.PCG_SHA,
   version_scope="new R7 family; prior failed R5/R5b/R6 outputs retained separately",
   tolerance=dict(covariance="abs<=1e-8 and true relFro<=1e-10; exact if reference zero",
    residual="same strict gate; computed from zero, not mean minus prior",
    mean="abs_i<=1e-8+gamma*(2abs(prior_i)+s_this_i+s_ref_i); true relFro<=1e-10",
    gamma="(2k+2)u/(1-(2k+2)u), u=binary64 eps/2"),
   contract=dict(q=128,r=8,reserve_bytes=c.RESERVE,
    outputs=["answers","full_cov","contrast_variance","contrast_covariance"],
    cold_loading_through_serialization=True,all_outputs_resident=True,
    budget_metric="max(reachable_array_plus_metadata,scoped_tracemalloc_peak)+native_reserve",
    strict_less=True,not_process_rss=True,no_instrumented_latency_claim=True),
   risk="reuse original full-time-basis public working-model scores; no refit or private input",
   historical_runtime_evidence=M["historical_runtime_evidence"])
  pp=out/"protocol.json";c.write(pp,P);ph=c.sha(pp)
  result["protocol_sha256"]=ph
  def task(L,phase,state,block,cache=None,bundle=None,zero=None):
   tag="BF_cache"+str(int(cache)) if state=="bf" else "PCG_"+state
   name=f'{L["dataset"]}__{L["id"]}__{tag}_b{block}_{phase}'
   return dict(id=name,layout=L,phase=phase,state=state,block_rows=block,cache=cache,
    backend="BF" if state=="bf" else "ImplicitPCG",bundle=bundle or L["bundle"],
    protocol=str(pp),protocol_sha256=ph,out=str(out/"workers"/name),
    zero_reference_id=None if zero is None else zero["physical_plan_id"])
  def run(tasks):
   pending=list(tasks);done=[]
   with selectors.DefaultSelector() as sel:
    while pending or live:
     for cpu in M["cpus"]:
      if not pending:break
      if any(i["spec"]["cpu"]==cpu for i in live.values()):continue
      S=pending.pop(0);S.update(cpu=cpu,deadline=min(work_end,time.time()+120))
      assert time.time()<S["deadline"]
      sp=out/"specs"/(S["id"]+".json");c.write(sp,S)
      argv=[sys.executable,"-I","-B",str(Path(__file__).parent/"budget_worker_r7.py"),
            str(sp),c.sha(sp)]
      handles=[(out/"logs"/(S["id"]+"."+name)).open("xb") for name in ("stdout","stderr")]
      try:p=subprocess.Popen(argv,stdout=handles[0],stderr=handles[1],start_new_session=True)
      except BaseException:
       for f in handles:f.close()
       raise
      entry=dict(id=S["id"],pid=p.pid,cpu=cpu,status="STARTING")
      ledger.append(entry)
      info=dict(p=p,argv=argv,spec=S,handles=handles,pidfd=None,ledger=entry)
      live[p.pid]=info
      info["identity"]=await_identity(p,argv,S["deadline"],entry)
      info["pidfd"]=os.pidfd_open(p.pid)
      sel.register(info["pidfd"],selectors.EVENT_READ,p.pid)
      entry.update(identity=info["identity"],status="RUNNING");status()
     limit=min(i["spec"]["deadline"] for i in live.values())
     events=sel.select(max(0.,limit-time.time()))
     if not events:raise TimeoutError("worker exceeded 120 seconds")
     for key,_ in events:
      info=live[key.data];p=info["p"];S=info["spec"]
      rc=p.wait(timeout=2)
      info["ledger"].update(wait_completed=True,returncode=rc,status="EXITED")
      sel.unregister(info["pidfd"])
      retire(info);del live[p.pid]
      assert rc==0,(S["id"],rc)
      rp=Path(S["out"])/"report.json"
      r=json.loads(rp.read_text())
      assert r["status"]=="VERIFIED" and r["pid"]==p.pid and r["cpu"]==S["cpu"]
      assert r["protocol_sha256"]==ph and r["input_bundle_sha256"]==S["bundle"]["sha256"]
      assert r["physical_plan_id"]==S["id"] and r["source_sha256"]==driver_sha["budget_worker_r7.py"]
      assert r["common_sha256"]==driver_sha["budget_common_r7.py"]
      assert r["original_pcg_sha256"]==c.ORIGINAL_PCG_SHA and r["factor_source_sha256"]==c.PCG_SHA
      assert r["unique_fine_keys"]==8 and all(v["passed"] for v in r["numerical_checks"])
      assert c.sha(Path(S["out"])/"outputs.npz")==r["outputs_sha256"]
      assert c.sha(Path(S["out"])/"validation.npz")==r["validation_sha256"]
      r["report_sha256"]=c.sha(rp)
      reports.append(r);done.append(r);info["ledger"]["status"]="VERIFIED";status()
   return done
  zero_tasks=[task(L,"zero",s,b) for L in layouts for s in ("eager","streamed") for b in c.BLOCKS]
  canaries=[t for t in zero_tasks if t["layout"]["dataset"]=="zipf" and t["layout"]["id"]=="HashTime8_identity" and t["block_rows"]==128]
  assert len(canaries)==2
  zero=run(canaries)
  zero.extend(run([t for t in zero_tasks if t not in canaries]))
  assert len(zero)==24
  # Prepared nonzero bundles are shared by all methods and generated outside every worker trace.
  import numpy as np
  assert np.__version__==M["runtime"]["numpy"]
  pairing_checks=[]
  def pair_check(a,b,label):
   assert a["dataset"]==b["dataset"] and a["measurement_id"]==b["measurement_id"]
   assert a["phase"]==b["phase"] and a["input_bundle_sha256"]==b["input_bundle_sha256"]
   assert a["nonzero_state_sha256"]==b["nonzero_state_sha256"]
   loaded=[]
   for r in (a,b):
    d=out/"workers"/r["physical_plan_id"]
    assert c.sha(d/"outputs.npz")==r["outputs_sha256"]
    assert c.sha(d/"validation.npz")==r["validation_sha256"]
    with np.load(d/"outputs.npz",allow_pickle=False) as z:
     o={k:z[k] for k in z.files}
    with np.load(d/"validation.npz",allow_pickle=False) as z:
     v={k:z[k] for k in z.files}
    loaded.append((o,v))
   (x,vx),(y,vy)=loaded
   for key in ("rows","coefficients","prior"):
    assert np.array_equal(vx[key],vy[key]),label+"/"+key
   mb=c.mean_bound(np,a["k"],vy["prior"],vx["mode_absolute_sum"],vy["mode_absolute_sum"])
   for key in ("answers","full_cov","contrast_variance","contrast_covariance"):
    bound=mb if key=="answers" and a["phase"]=="nonzero" else 1e-8
    c.compare(np,pairing_checks,x[key],y[key],label+"/"+key,bound)
   c.compare(np,pairing_checks,vx["nonzero_answers"],vy["nonzero_answers"],label+"/seed1934/answers",mb)
   for key in ("primary_raw_residual","nonzero_raw_residual"):
    c.compare(np,pairing_checks,vx[key],vy[key],label+"/"+key)
   if a["phase"]=="nonzero":
    for o,v in loaded:
     c.compare(np,pairing_checks,v["primary_raw_residual"],v["nonzero_raw_residual"],label+"/same_input/residual")
     repeat_bound=c.mean_bound(np,a["k"],v["prior"],v["mode_absolute_sum"],v["mode_absolute_sum"])
     c.compare(np,pairing_checks,o["answers"],v["nonzero_answers"],label+"/same_input/answers",repeat_bound)
  for L in layouts:
   for b in c.BLOCKS:
    rows=[r for r in zero if r["dataset"]==L["dataset"] and r["measurement_id"]==L["id"] and r["block_rows"]==b]
    assert len(rows)==2 and {r["state_plan"] for r in rows}=={"eager","streamed"}
    pair_check(rows[0],rows[1],L["dataset"]+"/"+L["id"]+"/zero_b"+str(b))
  c.write(out/"zero_pairing.json",dict(checks=pairing_checks,passed=True))
  qualified_tasks=[];chosen={};bundle_log=[]
  for L in layouts:
   with np.load(c.pinned(L["bundle"]),allow_pickle=False) as z:
    data={k:z[k] for k in z.files}
   assert not np.count_nonzero(data["Z"])
   data["Z"]=np.random.Generator(np.random.PCG64(1934)).standard_normal(data["Z"].shape)
   bp=out/"inputs"/(L["dataset"]+"__"+L["id"]+"_seed1934.npz")
   with bp.open("xb") as f:np.savez(f,**data)
   b=dict(path=str(bp),sha256=c.sha(bp))
   with np.load(bp,allow_pickle=False) as z,np.load(c.pinned(L["bundle"]),allow_pickle=False) as old:
    assert z.files==old.files
    for key in z.files:
     left,right=z[key],old[key]
     assert left.dtype==right.dtype and left.shape==right.shape
     if key!="Z":assert np.array_equal(left,right)
    assert np.array_equal(z["Z"],data["Z"])
   bundle_log.append(dict(dataset=L["dataset"],id=L["id"],bundle=b,
    original=L["bundle"],seed=1934,shape=list(data["Z"].shape),
    projected_sha256=hashlib.sha256(data["Z"].tobytes()).hexdigest(),
    all_non_Z_arrays_identical=True))
   for s in ("eager","streamed"):
    r=min([r for r in zero if r["dataset"]==L["dataset"] and r["measurement_id"]==L["id"] and r["state_plan"]==s],
      key=lambda r:(r["charged_peak_bytes"],r["block_rows"]))
    t=task(L,"nonzero",s,r["block_rows"],bundle=b,zero=r)
    qualified_tasks.append(t);chosen[t["id"]]=r
   r=bf_choice[(L["dataset"],L["id"])]
   t=task(L,"nonzero","bf",r["block_rows"],r["cache"],b,r)
   qualified_tasks.append(t);chosen[t["id"]]=r
   del data
  c.write(out/"nonzero_bundles.json",bundle_log)
  c.write(out/"qualification_selection.json",dict(tasks=qualified_tasks,
   zero_references=chosen,rule=P["qualification_selection"]))
  nz=run(qualified_tasks)
  assert len(nz)==9 and len(reports)==33
  for L in layouts:
   rows=[r for r in nz if r["dataset"]==L["dataset"] and r["measurement_id"]==L["id"]]
   assert len(rows)==3
   for i in range(3):
    for j in range(i+1,3):pair_check(rows[i],rows[j],L["dataset"]+"/"+L["id"]+"/nonzero_pair"+str(i)+str(j))
  c.write(out/"all_pairing.json",dict(checks=pairing_checks,passed=True))
  qualified=[]
  for r in nz:
   old=chosen[r["physical_plan_id"]]
   q=dict(r,zero_reference_id=old["physical_plan_id"],
    zero_charge_bytes=old["charged_peak_bytes"],nonzero_charge_bytes=r["charged_peak_bytes"],
    zero_runtime_scope="historical Python unrecorded" if r["backend"]=="BF" else "current pinned runtime",
    charged_peak_bytes=max(old["charged_peak_bytes"],r["charged_peak_bytes"]))
   qualified.append(q)
  choices={};frontiers={};qualified_choices={};paired_nonzero_choices={}
  for dataset in ("zipf","taxi"):
   fresh=[r for r in zero if r["dataset"]==dataset]
   budgets=[16,32,64,128,256] if dataset=="zipf" else [3]
   policies=dict(HistoricalBF=[r for r in baseline[dataset] if r["backend"]=="BF"],
    HistoricalGeneric=[r for r in baseline[dataset] if r["backend"]=="Generic"],
    CurrentPCG=fresh)
   choices[dataset]={name:[c.pick(rows,b*2**20) for b in budgets] for name,rows in policies.items()}
   frontiers[dataset]={name:[c.pick(rows,b) for b in sorted({r["charged_peak_bytes"]+1 for r in rows})]
     for name,rows in policies.items()}
   pn=[r for r in nz if r["dataset"]==dataset]
   paired_nonzero_choices[dataset]={name:[c.pick(rows,b*2**20) for b in budgets]
     for name,rows in dict(SelectedPCG=[r for r in pn if r["backend"]=="ImplicitPCG"],
      SelectedBF=[r for r in pn if r["backend"]=="BF"],SelectedCombined=pn).items()}
   qs=[r for r in qualified if r["dataset"]==dataset]
   qualified_choices[dataset]={name:[c.pick(rows,b*2**20) for b in budgets]
     for name,rows in dict(SelectedPCG=[r for r in qs if r["backend"]=="ImplicitPCG"],
      SelectedBF=[r for r in qs if r["backend"]=="BF"],SelectedCombined=qs).items()}
  c.write(out/"measurements.json",dict(rows=reports,expected=33))
  result.update(status="COMPLETE",reports=reports,qualified_selected_plans=qualified,
   budget_choices=choices,full_policy_frontiers=frontiers,
   qualified_subset_choices=qualified_choices,paired_nonzero_choices=paired_nonzero_choices,
   mixed_runtime_joint_frontier=None,historical_python="unknown; no joint optimality claim",
   historical_measurements=M["historical_measurements"],
   historical_runtime_evidence=M["historical_runtime_evidence"],
   all33_required=True,pairing_checks=pairing_checks,latency_claim=False,elapsed_seconds=time.time()-t0)
  c.write(out/"result.json",result);status()
 except BaseException as e:
  result.update(status="FAILED_NO_SELECTION",error=repr(e),traceback=traceback.format_exc())
  raise
 finally:
  signal.setitimer(signal.ITIMER_REAL,0)
  for info in list(live.values()):
   try:info["ledger"]["cleanup"]=stop(info)
   except BaseException as e:result.update(status="FAILED_NO_SELECTION",cleanup_error=repr(e))
   retire(info)
  live.clear()
  result["elapsed_seconds"]=time.time()-t0
  c.write(out/"partial_measurements.json",dict(rows=reports,expected=33))
  status()

if __name__=="__main__":main()
