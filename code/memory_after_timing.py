#!/usr/bin/env python3
"""Run memory qualification only after this artifact's fresh timing run.

Uses the completed run's real protocol and its original shared deadline.
This is a separately identified replay helper, not an original measurement source.
"""
import argparse,hashlib,json,math,os,sys,time
from pathlib import Path

ARCHIVED_MEMORY_ORIGIN="d9b99b80daaf24a93711144b6e18f37680db74cbaf5730cd9036663fbc9a7166"
MEMORY_REPLAY_BASE="d3057f1e3532c5d952e594ab0ea75f07e79a32c592469ffdfd81a845400557bf"
CASES={"timing-r7-pair2":(2,0,16384,2048,9000,1200),
       "timing-r7-pair3":(3,1,65536,128,5400,480)}
PCG="bccded1083730991ea8378cf7f0e82f559694b3d1dd36491130ab039f91c4e97"
def sha(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for block in iter(lambda:f.read(65536),b""):h.update(block)
 return h.hexdigest()
def read(path):return json.loads(path.read_text())
def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument("--run",required=True,type=Path)
 ap.add_argument("--check-only",action="store_true",help="validate a fresh staged source chain without running science")
 a=ap.parse_args();run=a.run.resolve()
 plan=read(run/"plan.json");checks=read(run/"template_checks.json")
 assert plan["profile"] in CASES and plan["future_run_is_new_measurement"]
 catalog,memory_pair,N,Q,cap,call_cap=CASES[plan["profile"]]
 assert checks["status"]=="STATIC_TEMPLATE_CHECKED"
 p=plan["parameters"];base=run/"runtime";root=Path(p["root"]).resolve()
 assert root==base and Path(p["base"]).resolve()==base
 assert sys.version_info[:3]==(3,12,3) and os.path.abspath(sys.executable)==p["python"]
 start,end=p["start"],p["deadline"]
 assert all(math.isfinite(x) for x in (start,end)) and 0<end-start<=cap
 assert p["family_cap_seconds"]==cap and p["call_cap_seconds"]==call_cap
 assert p["family_end"]==end and start<=time.time()<end-10
 assert p["cpus"]==[p["cpu"]] and p["cpu"] in os.sched_getaffinity(0)
 pins=checks["staged_python_sha256"]
 for name,digest in pins.items():
  f=Path(name).resolve();assert f.is_relative_to(base) and sha(f)==digest
 memory=root/"drivers/memory_qualify_r3.py"
 matches=[d for d in plan["derivations"] if Path(d["target"]).resolve()==memory]
 assert len(matches)==1 and matches[0]["original_sha256"]==MEMORY_REPLAY_BASE
 assert matches[0]["ast_outside_registered_constants_unchanged"]
 assert sha(memory)==matches[0]["derived_sha256"]==pins[str(memory)]
 folder=root/"results/scaling_r3";pp=folder/"protocol.json"
 if a.check_only:
  assert not pp.exists() and not (root/"results/scaling_memory_r3").exists()
  print(json.dumps(dict(status="STAGED_MEMORY_SOURCE_CHECKED",actual_timing_protocol="PENDING_TRUE_TIMING",shared_start_epoch=start,shared_deadline_epoch=end,clock_reset=False,science_executed=False)))
  return
 ph=sha(pp);P=read(pp)
 result=read(folder/"result.json");status=read(folder/"status.json")
 assert result["status"]==status["status"]=="COMPLETE" and status["workers"]==6
 assert result["protocol_sha256"]==ph and all(c["ok"] for c in result["checks"])
 assert len(result["reports"])==6 and all(r["status"]=="COMPLETE" and r["protocol_sha256"]==ph for r in result["reports"])
 assert P["root"]==str(root) and P["pairs"]==[[N,Q]] and P["catalog_pair_index"]==catalog
 assert P["campaign_start_epoch"]==P["global_start_epoch"]==start
 assert P["deadline_epoch"]==P["global_deadline_epoch"]==end
 assert P["family_cap_seconds"]==cap and P["call_cap_seconds"]==call_cap
 assert P["source_sha256"]["drivers/implicit_pcg.py"]==PCG
 assert P["cpu"]==p["cpu"] and P["threads"]==1
 for name,digest in P["driver_sha256"].items():assert sha(root/"drivers"/name)==digest
 for name,digest in P["source_sha256"].items():assert sha(root/name)==digest
 assert not (root/"results/scaling_memory_r3").exists()
 argv=[p["python"],"-I","-B",str(memory),"--root",str(root),"--pair-index",str(memory_pair),
       "--campaign-start",str(start),"--reference-protocol",str(pp),"--reference-sha",ph]
 record=dict(status="LAUNCH_ONLY",argv=argv,reference_protocol_sha256=ph,
  shared_start_epoch=start,shared_deadline_epoch=end,clock_reset=False,
  memory_archived_origin_sha256=ARCHIVED_MEMORY_ORIGIN,memory_replay_base_sha256=MEMORY_REPLAY_BASE,memory_source_derived_sha256=sha(memory),
  helper_sha256=sha(Path(__file__)),numerical_algorithm_modified=False)
 with (run/"memory_replay_execution.json").open("x") as f:
  json.dump(record,f,indent=2,allow_nan=False);f.write(chr(10))
 os.chdir(run);os.execve(argv[0],argv,os.environ.copy())
if __name__=="__main__":main()
