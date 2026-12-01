#!/usr/bin/env python3
import argparse,hashlib,json,os,selectors,signal,subprocess,sys,time,traceback
from pathlib import Path
START=1795840969.1739998
DEADLINE=1795884169.1739998
PAIRS=((16384,2048),(65536,128))
PCG_SHA="bccded1083730991ea8378cf7f0e82f559694b3d1dd36491130ab039f91c4e97"
def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):
   h.update(b)
 return h.hexdigest()
def write(path,obj):
 tmp=path.with_suffix(path.suffix+".tmp")
 tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n")
 tmp.replace(path)
def kb(path,keys):
 values={}
 for line in path.read_text().splitlines():
  v=line.split()
  if v and v[0].rstrip(":") in keys:
   assert len(v)==3 and v[2]=="kB",line
   values[v[0][:-1]]=int(v[1])*1024
 assert set(values)==set(keys),str(path)
 return values
def ident(p,cmd):
 d=Path(f"/proc/{p.pid}")
 fields=(d/"stat").read_text().rsplit(") ",1)[1].split()
 argv=[os.fsdecode(x) for x in (d/"cmdline").read_bytes().split(b"\0") if x]
 assert int(fields[1])==os.getpid() and int(fields[2])==int(fields[3])==p.pid
 assert argv==cmd,argv
 return dict(pid=p.pid,startticks=int(fields[19]),session=p.pid,argv=argv)
def snap(p,token):
 assert ident(p,token["argv"])==token
 d=Path(f"/proc/{p.pid}")
 m=dict(epoch=time.time(),status_bytes=kb(d/"status",("VmHWM","VmRSS")),
     smaps_bytes=kb(d/"smaps_rollup",("Rss","Pss")))
 assert ident(p,token["argv"])==token
 return m
def retire(p,token,cmd):
 actions=[]
 for sig in (signal.SIGTERM,signal.SIGKILL):
  if p.poll() is None:
   action=dict(signal=int(sig),mode="group")
   try:
    assert token is not None and ident(p,cmd)==token
   except (OSError,AssertionError) as e:
    action.update(mode="leader_only",identity_error=repr(e))
   actions.append(action)
   try:
    if action["mode"]=="group":
     os.killpg(p.pid,sig)
    else:
     p.send_signal(sig)
   except ProcessLookupError:
    pass
  try:
   return dict(wait_completed=True,returncode=p.wait(timeout=2),actions=actions)
  except subprocess.TimeoutExpired:
   pass
 raise TimeoutError("child wait timeout")
def recv(p,cap,end):
 until=time.monotonic()+min(cap,end-time.time())
 data=bytearray()
 with selectors.DefaultSelector() as sel:
  sel.register(p.stdout,selectors.EVENT_READ)
  while not data.endswith(b"\n"):
   left=until-time.monotonic()
   if left<=0 or not sel.select(left):
    raise TimeoutError("worker response deadline")
   b=os.read(p.stdout.fileno(),65536)
   if not b:
    raise RuntimeError("worker EOF")
   data.extend(b)
   assert len(data)<=1048576
 return json.loads(data)
def main():
 t0=time.time()
 ap=argparse.ArgumentParser()
 ap.add_argument("--root",required=True,type=Path)
 ap.add_argument("--pair-index",required=True,type=int,choices=range(len(PAIRS)))
 ap.add_argument("--campaign-start",required=True,type=float)
 ap.add_argument("--reference-protocol",required=True,type=Path)
 ap.add_argument("--reference-sha",required=True)
 a=ap.parse_args()
 root=a.root.resolve()
 assert START<=a.campaign_start<=t0
 out=root/"results/scaling_memory_r3"
 out.mkdir(parents=True,exist_ok=False)
 end=min(DEADLINE,a.campaign_start+5400)
 work_end=end-10
 result=dict(status="RUNNING",start_epoch=t0,global_start_epoch=START,
  global_deadline_epoch=DEADLINE,family_deadline_epoch=end,reserve_seconds=5400,
  campaign_start_epoch=a.campaign_start,memory_pair_index=a.pair_index,
  selected_pair=list(PAIRS[a.pair_index]),
  cleanup_reserve_seconds=10,controller_pid=os.getpid(),python=sys.version,
  kernel=dict(zip(("sysname","nodename","release","version","machine"),os.uname())),
  workers=[])
 p,token,cmd,err,rec=None,None,None,None,None
 log=(out/"events.jsonl").open("x")
 def event(kind,value):
  log.write(json.dumps(dict(epoch=time.time(),kind=kind,value=value),allow_nan=False)+"\n")
  log.flush()
  write(out/"partial.json",result)
 def expired(*_):
  raise TimeoutError("deadline or termination")
 def get(cap,command=None):
  if command is not None:
   p.stdin.write((json.dumps(command)+"\n").encode())
   p.stdin.flush()
  r=recv(p,cap,work_end)
  event("response",r)
  return r
 try:
  for key in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS","VECLIB_MAXIMUM_THREADS","BLIS_NUM_THREADS"):
   os.environ[key]="1"
  assert 5 in os.sched_getaffinity(0)
  os.sched_setaffinity(0,{5})
  assert time.time()<work_end and "numpy" not in sys.modules
  signal.signal(signal.SIGALRM,expired)
  signal.signal(signal.SIGTERM,expired)
  signal.setitimer(signal.ITIMER_REAL,work_end-time.time())
  src=a.reference_protocol.resolve()
  assert src.is_relative_to(root) and sha(src)==a.reference_sha
  raw=src.read_bytes()
  P=json.loads(raw)
  assert P["global_deadline_epoch"]==DEADLINE and P["global_start_epoch"]==START
  assert P["campaign_start_epoch"]==a.campaign_start and P["deadline_epoch"]==end
  assert P["root"]==str(root)
  assert P["source_sha256"]["drivers/implicit_pcg.py"]==PCG_SHA
  for rel,digest in P["source_sha256"].items():
   assert sha(root/rel)==digest,rel
  for name,digest in P["driver_sha256"].items():
   assert sha(root/"drivers"/name)==digest,name
  assert sha(root/"inputs/public_prior.npz")==P["prior_sha256"]
  P.update(root=str(root),prior=str(root/"inputs/public_prior.npz"),cpu=5,
   pairs=[list(PAIRS[a.pair_index])],catalog_pair_index=(2,3)[a.pair_index],
   interfaces=["covariance"],start_epoch=t0,
   deadline_epoch=work_end,family_cap_seconds=5400)
  P["memory_only"]=dict(reference_protocol_sha256=a.reference_sha,
   controller_sha256=sha(Path(__file__)),
   serving_order="one worker; 1 warmup+5 calls",
   timing_scope="diagnostic; use separate paired timing-shard results",
   metric_scope="VmHWM: approximate kernel current-mm high-water; "
         "VmRSS/smaps RSS/PSS: boundary snapshots,not peaks")
  (out/"reference_protocol.json").write_bytes(raw)
  pp=out/"protocol.json"
  write(pp,P)
  ph=sha(pp)
  result["protocol_sha256"]=ph
  for N,Q in (PAIRS[a.pair_index],):
   fp=None
   for backend in ("BF","ImplicitPCG"):
    stem=f"n{N}_q{Q}_{backend}_covariance"
    parent=kb(Path("/proc/self/status"),("VmHWM","VmRSS"))
    assert "numpy" not in sys.modules and max(parent.values())<64*1024*1024
    rec=dict(id=stem,N=N,Q=Q,backend=backend,status="STARTING",
           parent_bytes=parent,snapshots=[])
    result["workers"].append(rec)
    event("launch_parent",rec)
    err=(out/(stem+".stderr.log")).open("x")
    cmd=[sys.executable,"-I","-B",str(root/"drivers/scaling_worker_r3.py"),
       str(pp),ph,str(N),str(Q),backend,"covariance"]
    p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
              stderr=err,bufsize=0,start_new_session=True)
    rec.update(pid=p.pid,argv=cmd)
    ready=get(600)
    assert ready["status"]=="READY" and ready["id"]==stem and ready["pid"]==p.pid
    token=ident(p,cmd)
    rec["identity"]=token
    rec["ready"]=ready
    if fp is None:
     fp=ready["input_sha256"]
    assert ready["input_sha256"]==fp
    for rep in range(-2,5):
     if rep!=-2:
      r=get(480,dict(op="serve",round=rep))
      assert r["status"]=="SERVED" and r["round"]==rep
     m=snap(p,token)
     m["boundary"]="READY" if rep==-2 else f"SERVED:{rep}"
     rec["snapshots"].append(m)
     event("memory",m)
    frozen=out/(stem+".memory_frozen.json")
    write(frozen,dict(identity=token,protocol_sha256=ph,
     snapshots=rec["snapshots"],ready=ready,parent_bytes=parent,
     metric_scope=P["memory_only"]["metric_scope"]))
    rec.update(status="MEMORY_FROZEN",frozen_file=frozen.name,frozen_sha256=sha(frozen))
    event("memory_frozen",dict(file=frozen.name,sha256=rec["frozen_sha256"]))
    r=get(120,dict(op="finish"))
    assert r["status"]=="COMPLETE" and r["file"]==stem+".json"
    code=p.wait(timeout=5)
    rec.update(wait_completed=True,returncode=code)
    assert code==0
    assert (out/(stem+".json")).is_file() and (out/(stem+".npz")).stat().st_size>0
    rec.update(status="COMPLETE",worker_report=stem+".json")
    p.stdin.close()
    p.stdout.close()
    p,token=None,None
    err.close()
    err=None
    event("wait_completed",dict(id=stem,returncode=code))
  result["status"]="COMPLETE"
 except BaseException as e:
  result.update(status="FAILED",error=repr(e),traceback=traceback.format_exc())
  if rec is not None:
   rec["status"]="FAILED"
 finally:
  signal.setitimer(signal.ITIMER_REAL,0)
  if p is not None:
   try:
    cleanup=retire(p,token,cmd)
    if rec is not None:
     rec["cleanup"]=cleanup
   except BaseException as e:
    result.update(status="FAILED",cleanup_error=repr(e),
           cleanup_traceback=traceback.format_exc())
   p.stdin.close()
   p.stdout.close()
  if err is not None:
   err.close()
  result["elapsed_seconds"]=time.time()-t0
  write(out/"partial.json",result)
  write(out/"status.json",result)
  log.close()
 if result["status"]!="COMPLETE":
  raise SystemExit(1)
if __name__=="__main__":
 main()
