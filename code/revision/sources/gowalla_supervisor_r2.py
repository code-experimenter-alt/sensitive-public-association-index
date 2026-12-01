"""Native single-thread Gowalla family; fixed public choice before protected error."""
import argparse, fcntl, hashlib, json, os, signal, socket, subprocess, sys, time
from pathlib import Path
IDS=("S8","S64","S256","S1024","identity")
PINS={
 "src/basis_free_ieee_v78.py":"61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020",
 "src/core_experiment_v78.py":"12c149eefb49e0b5acc6dd34e601b6daab660c0fa9a2b1036280170c63d46dc1",
 "src/legacy_private_index.py":"183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f",
 "src/strong_baseline_adapter.py":"5254c87d182a76d58134069951263ed1dd6acd5da1e1af9f98213e1d0f221f24",
 "drivers/e2_agm_v401.py":"fe75b352028be9de527fd1d7c87367b30b159110faf565112d43907d58d8bd01",
 "drivers/bf_preparation_v403.py":"5bbb1560423ad0f8c4931acf491c2c4527bb8e4a116a178a0e9dcd030aa8b8a6"}
INPUTS={
 "counts":("data/processed/gowalla_counts.parquet","a3401ea6523b6d8138c233c39fa7c80fec90878b4576c45fc9a83841afd2a3b5"),
 "totals":("data/processed/gowalla_time_totals.npy","3a4da172c37e7558bb814f603a0226d54b79227aeea27903582e2232d7622f0a"),
 "graph":("data/processed/gowalla_graph_prior.npy","39cd620f972d808d296aa306040d5f608762407dddcf327f1c285f96441965fb"),
 "uniform_prior":("data/processed/gowalla_uniform_prior.npy","f71d9a3867d946fc04c5e9187e97badf84d29c5489bd664362bd77b61bc504f7"),
 "design":("metadata/gowalla_graph_design128_v84.json","fa1cbb2361c8b4fb66dbdd5ff9f9f80366052235ffad4e89a97a9f8c849979b4"),
 "uniform":("metadata/gowalla_uniform512.json","f8c193cfec7e3bc24ee6c747c132b9a28e3876058159647617c2b3edcff191da"),
 "mixture":("metadata/gowalla_mixture512.json","4cc1207d72a9ea20ffe24881724018d1e8cfd5bb3ab7f32eebe9e83e3f732489")}
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""): h.update(b)
    return h.hexdigest()
def read(p): return json.loads(Path(p).read_text())
def write(p,obj):
    p=Path(p); tmp=p.with_name(p.name+".tmp")
    tmp.write_text(json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n"); os.replace(tmp,p)
def stop(proc,sig):
    try: os.killpg(proc.pid,sig)
    except ProcessLookupError: pass
def alive(pid):
    try: os.kill(pid,0); return True
    except ProcessLookupError: return False
ap=argparse.ArgumentParser()
for n in ("root","base","out"): ap.add_argument("--"+n,type=Path,required=True)
ap.add_argument("--cpu",type=int,required=True); ap.add_argument("--global-start",type=float,required=True); ap.add_argument("--deadline",type=float,required=True)
ap.add_argument("--resume",action="store_true"); a=ap.parse_args()
root,base,out=[p.resolve() for p in (a.root,a.base,a.out)]; out.mkdir(parents=True,exist_ok=True)
lock=(out/".supervisor.lock").open("a"); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
run=out/"run.json"; status=out/"status.json"; available=sorted(os.sched_getaffinity(0))
need(a.cpu in available and 0<a.deadline-a.global_start<=43200.000001,"CPU / shared twelve-hour window")
if run.exists():
    need(a.resume,"existing run requires --resume"); cfg=read(run)
    need((cfg["root"],cfg["base"],cfg["out"],cfg["cpu"],cfg["global_start_epoch"],cfg["deadline_epoch"])==(str(root),str(base),str(out),a.cpu,a.global_start,a.deadline),"resume cannot change inputs or deadline")
else:
    need(not a.resume and all(p.name==".supervisor.lock" for p in out.iterdir()),"new output directory is not empty")
    source={str(root/n):h for n,h in PINS.items()}
    for n in ("gowalla_public_r2.py","gowalla_cell_r2.py","gowalla_supervisor_r2.py"): source[str(root/"drivers"/n)]=sha(root/"drivers"/n)
    now=time.time(); cfg=dict(root=str(root),base=str(base),out=str(out),cpu=a.cpu,available_cpus=available,host=socket.gethostname(),
        python=str(base/"runtime/venv/bin/python"),sources=source,inputs={k:dict(path=str(base/"work/repro"/p),sha256=h) for k,(p,h) in INPUTS.items()},
        global_start_epoch=a.global_start,deadline_epoch=a.deadline,family_start_epoch=1795844059.0088775,family_deadline_epoch=1795858459.0088775,
        candidate_cap_seconds=2700,threads=1,sample_interval_seconds=.05,candidates=list(IDS),budgets_mib=[64,128,256,4096])
    write(run,cfg)
for p,h in cfg["sources"].items(): need(sha(p)==h,"source changed: "+p)
need(cfg["host"]==socket.gethostname() and time.time()<cfg["family_deadline_epoch"],"host / original family deadline")
def expired(signum,frame): raise TimeoutError("original family/global deadline")
signal.signal(signal.SIGALRM,expired); signal.setitimer(signal.ITIMER_REAL,cfg["family_deadline_epoch"]-time.time())
for n in ("jobs","cells","prepared","public","private","runtime/tmp","runtime/cache"): (out/n).mkdir(parents=True,exist_ok=True)
child_env=dict(os.environ,TMPDIR=str(out/"runtime/tmp"),TMP=str(out/"runtime/tmp"),TEMP=str(out/"runtime/tmp"),XDG_CACHE_HOME=str(out/"runtime/cache"))
runsha=sha(run); state=read(status) if status.exists() else dict(run_sha256=runsha,status="RUNNING",attempts=[],completed={})
need(state["run_sha256"]==runsha,"status belongs to another run")
def checked_result(entry):
    p=Path(entry["result_file"])
    if not p.exists(): return None
    if entry.get("result_sha256"): need(sha(p)==entry["result_sha256"],"completed result changed")
    r=read(p)
    if r["status"]!="COMPLETE": return None
    need(r["job_sha256"]==entry["job_sha256"] and r["run_sha256"]==runsha,"completed cell identity")
    for name,v in r["artifacts"].items(): need(sha(out/name)==v["sha256"],"completed artifact changed: "+name)
    return r
def invoke(role,candidate,deps):
    label=role+("_"+candidate if candidate else "")
    for old in [v for v in state["attempts"] if v["label"]==label]:
        if not old.get("child_waited",False):
            old["status"]="UNKNOWN"; write(status,state); raise RuntimeError("previous cell has no proved wait/exit closure; do not replay: "+label)
        r=checked_result(old) if old.get("returncode")==0 else None
        if old.get("returncode")==0: need(r is not None,"closed zero-exit cell is missing its result; do not replay")
        if r is not None:
            old["result_sha256"]=sha(old["result_file"]); old["status"]="COMPLETE"; old["elapsed_seconds"]=max(old.get("elapsed_seconds",0.),r["ended_epoch"]-old["started_epoch"]); state["completed"][label]=old; write(status,state); return r
    spent=sum(v.get("elapsed_seconds",0.) for v in state["attempts"] if v["candidate"]==candidate)
    cap=900 if candidate is None else max(0,cfg["candidate_cap_seconds"]-spent); now=time.time()
    deadline=min(cfg["family_deadline_epoch"],now+cap); need(deadline>now+1,"remaining cell/family budget")
    number=sum(v["label"]==label for v in state["attempts"]); stem=f"{label}_{number:02d}"
    jobfile=out/"jobs"/(stem+".json"); result=out/"cells"/(stem+".json"); phasefile=out/"cells"/(stem+"_phase.json")
    job=dict(run=str(run),run_sha256=runsha,role=role,candidate=candidate,deadline_epoch=deadline,dependencies=deps,
        result_file=str(result),phase_file=str(phasefile))
    write(jobfile,job); jobsha=sha(jobfile)
    entry=dict(label=label,candidate=candidate,status="STARTING",started_epoch=now,deadline_epoch=deadline,
        job=str(jobfile),job_sha256=jobsha,result_file=str(result),sampled_phase_peak_rss_bytes={},samples=0)
    state["attempts"].append(entry); state["status"]="RUNNING"; write(status,state)
    proc=None
    try:
        with (out/"cells"/(stem+".log")).open("wb") as log:
            proc=subprocess.Popen([cfg["python"],"-I","-B",str(root/"drivers/gowalla_cell_r2.py"),str(jobfile),jobsha],cwd=root,env=child_env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            entry.update(pid=proc.pid,status="RUNNING"); write(status,state)
            while proc.poll() is None:
                if time.time()>=deadline: stop(proc,signal.SIGTERM); break
                try:
                    current=read(phasefile)["phase"] if phasefile.exists() else "startup"
                    val=int(next(v.split()[1] for v in Path(f"/proc/{proc.pid}/status").read_text().splitlines() if v.startswith("VmRSS:")))*1024
                    peaks=entry["sampled_phase_peak_rss_bytes"]; peaks[current]=max(peaks.get(current,0),val); entry["samples"]+=1
                except (FileNotFoundError,ProcessLookupError,StopIteration,json.JSONDecodeError): pass
                time.sleep(.05)
            try: rc=proc.wait(timeout=2)
            except subprocess.TimeoutExpired: stop(proc,signal.SIGKILL); rc=proc.wait()
        entry.update(returncode=rc,child_waited=True,elapsed_seconds=time.time()-now,status="FINISHED")
        r=checked_result(entry); need(rc==0 and r is not None,"cell failed; preserved exact log and all artifacts: "+stem)
        entry["result_sha256"]=sha(result); entry["status"]="COMPLETE"; state["completed"][label]=entry; write(status,state); return r
    finally:
        if proc is not None and proc.poll() is None:
            stop(proc,signal.SIGKILL); proc.wait()
        if proc is not None: entry.update(returncode=proc.wait(),child_waited=True)
        entry["elapsed_seconds"]=time.time()-now; write(status,state)
def pins(*results):
    return {name:v["sha256"] for r in results for name,v in r["artifacts"].items()}
try:
    init=invoke("initialize",None,{})
    pub,services={},{}
    for case in IDS:
        pub[case]=invoke("public",case,pins(init))
        services[case]=invoke("public_service",case,pins(init,pub[case]))
    candidates={c:dict(objective=pub[c]["data"]["objective"],charge_bytes=services[c]["data"]["charge_bytes"],
        public_artifacts=pub[c]["artifacts"],service_artifacts=services[c]["artifacts"]) for c in IDS}
    choices={}
    for mib in cfg["budgets_mib"]:
        feasible=[c for c in IDS if candidates[c]["charge_bytes"]<=mib*1048576]
        choices[str(mib)]=min(feasible,key=lambda c:(candidates[c]["objective"],IDS.index(c))) if feasible else None
    design=dict(status="PUBLIC_DESIGN_FROZEN",run_sha256=runsha,protocol_sha256=sha(out/"protocol.json"),candidates=candidates,
        choices_by_budget_mib=choices,selection="minimum fixed public 0.99 Design128 J + 0.01 Uniform512 J among public service feasible candidates",
        selection_uses_protected_error=False,budget_is_process_rss=False)
    dp=out/"design.json"
    if dp.exists(): need(read(dp)==design,"immutable public design changed")
    else: write(dp,design)
    actual={}
    for case in IDS:
        deps=pins(init,pub[case]); deps["design.json"]=sha(dp)
        built=invoke("build",case,deps)
        deps.update(pins(built)); served=invoke("private_service",case,deps); actual[case]=served["data"]["charge_bytes"]
    qualification={m:None if c is None else actual[c]<=int(m)*1048576 for m,c in choices.items()}
    final=dict(status="COMPLETE",denominator_candidates=5,candidates=list(IDS),public_choices=choices,private_service_charge_bytes=actual,
        frozen_choice_actual_budget_check=qualification,elapsed_family_seconds=time.time()-cfg["family_start_epoch"],design_sha256=sha(dp))
    if any(v is False for v in qualification.values()): final["status"]="COMPLETE_WITH_BUDGET_EXCEPTION"
    write(out/"summary.json",final); state["status"]=final["status"]; write(status,state)
except BaseException as exc:
    state["status"]="STOPPED"; state["reason"]=repr(exc); write(status,state); raise
