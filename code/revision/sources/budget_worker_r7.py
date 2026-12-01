#!/usr/bin/env python3
"""Cold complete-service measurement; diagnostics start only after charge freeze."""
import json, os, platform, signal, sys, time, traceback, tracemalloc
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import budget_common_r7 as c

def main():
 spec_path,spec_sha=sys.argv[1:]
 S=json.loads(c.checked(spec_path,spec_sha).read_text())
 P=json.loads(c.checked(S["protocol"],S["protocol_sha256"]).read_text())
 M=P["manifest"];L=S["layout"]
 out=Path(S["out"]);out.mkdir(exist_ok=False)
 def expired(*_):raise TimeoutError("fixed cell/family/global deadline")
 signal.signal(signal.SIGALRM,expired)
 end=min(c.DEADLINE,P["work_deadline"],S["deadline"])
 assert time.time()<end
 signal.setitimer(signal.ITIMER_REAL,end-time.time())
 for name,digest in P["driver_sha256"].items():
  assert c.sha(Path(__file__).parent/name)==digest,name
 assert os.uname().nodename==M["host"]
 assert S["cpu"] in os.sched_getaffinity(0)
 os.sched_setaffinity(0,{S["cpu"]})
 for name in c.THREADS:os.environ[name]="1"
 H=c.bind(M["root"])
 e2,bf,guard=H["load_modules"]()
 np=H["NP"]
 expected=M["runtime"]
 assert list(sys.version_info[:3])==expected["python"]
 assert np.__version__==expected["numpy"] and platform.machine()==expected["machine"]
 pcg,variant_sha=c.pcg_module(M["pcg"])
 Streamed=c.streamed_class(pcg,np)
 block=S["block_rows"];state=S["state"];backend=S["backend"]
 assert type(block) is int and block in c.BLOCKS and state in ("eager","streamed","bf")
 assert backend in ("BF","ImplicitPCG") and S["phase"] in ("zero","nonzero")
 assert backend!="BF" or type(S["cache"]) is bool
 assert (backend=="BF")== (state=="bf")
 bundle=H["native_path"](S["bundle"]["path"])
 Q,R=128,8
 before=H["rss"]()
 tracemalloc.start()
 H["checked"](bundle,S["bundle"]["sha256"])
 with np.load(bundle,allow_pickle=False) as z:
  p,w,totals=z["p"],z["w"],z["totals"]
  tm=dict(T=int(z["T"].item()),k=int(z["k"].item()),mu=z["mu"],prefix=z["prefix"])
  selected=None if bool(z["identity"].item()) else z["selected"]
  group=z["actual_group"];Z=z["Z"];rows=z["queries"];coef=z["contrasts"]
  if rows.shape!=(Q,3) or coef.shape!=(Q,R) or len(p)!=L["N"]:
   raise ValueError("fixed public complete-service shape")
  if (np.count_nonzero(Z)==0)!=(S["phase"]=="zero"):
   raise ValueError("wrong projected-state qualification")
  if backend=="BF":
   dec=bf.BFDecoder(p,w,tm,totals,selected=selected,cache=S["cache"])
  else:
   cls=pcg.ImplicitPCG if state=="eager" else Streamed
   dec=cls(p,w,tm,totals,selected=selected,block_rows=block)
  if not np.array_equal(dec.group,group):raise ValueError("group mismatch")
  dec.load_projected(Z)
  q=dec.queries(*rows.T)
 del z,p,w,totals,tm,selected,group,Z,rows
 outputs={"answers":dec.answers(q)}
 outputs["full_cov"]=dec.full_cov(q,block_rows=block)
 cc=dec.contrasts(q,coef)
 outputs["contrast_variance"]=cc["variance"]
 outputs["contrast_covariance"]=cc["covariance"]
 del cc
 shapes={"answers":(Q,),"full_cov":(Q,Q),"contrast_variance":(R,),"contrast_covariance":(R,R)}
 for key,value in outputs.items():
  if value.shape!=shapes[key] or not np.isfinite(value).all():
   raise ArithmeticError("nonfinite/wrong output: "+key)
 H["write_npz"](out/"outputs.npz",outputs)
 current,peak=tracemalloc.get_traced_memory()
 tracemalloc.stop()
 inv=H["inventory"](dec,q,coef,outputs)
 represented=inv["array_payload_bytes"]+inv["python_metadata_bytes"]
 charge=max(represented,peak)+c.RESERVE
 report=dict(status="CHARGE_FROZEN",dataset=L["dataset"],measurement_id=L["id"],
  physical_plan_id=S["id"],backend=backend,cache=S["cache"],state_plan=state,
  block_rows=block,phase=S["phase"],q=Q,r=R,N=dec.N,m=dec.m,k=dec.k,
  unique_fine_keys=int(np.unique(q["x"]).size),public_J=L["public_J"],
  public_J_components=L["public_J_components"],inventory=inv,
  represented_live_bytes=represented,allocator_traced_current_bytes=current,
  allocator_traced_peak_bytes=peak,native_reserve_bytes=c.RESERVE,
  charged_peak_bytes=charge,budget_metric=P["contract"]["budget_metric"],
  strict_less=True,budget_is_process_rss=False,native_allocator_bound_proved=False,
  cold_loading_through_serialization_in_trace=True,
  all_requested_outputs_resident_through_serialization=True,
  process_rss_after_imports_bytes=before,process_rss_end_bytes=H["rss"](),
  input_bundle_sha256=S["bundle"]["sha256"],outputs_sha256=c.sha(out/"outputs.npz"),
  protocol_sha256=S["protocol_sha256"],source_sha256=c.sha(__file__),
  common_sha256=c.sha(c.__file__),original_pcg_sha256=c.ORIGINAL_PCG_SHA,
  factor_source_sha256=c.PCG_SHA,pcg_source_version="R7 paired conserved factor",
  registered_block_variant_sha256=variant_sha,bf_sha256=c.BF_SHA,
  runtime_guard=guard,python=sys.version,python_version=list(sys.version_info[:3]),
  numpy=np.__version__,numpy_file=np.__file__,python_executable=sys.executable,
  machine=platform.machine(),host=os.uname().nodename,
  cpu=S["cpu"],threads=1,pid=os.getpid(),instrumented_timings_are_not_latency_results=True,
  protected_relation_read=False,original_global_deadline=c.DEADLINE,
  cold_solver_statistics=None if backend=="BF" else dec.solver_statistics(),
  held_projected_shape=list(dec.Z.shape) if backend=="BF" or state=="streamed" else None,
  solver_state_scope="eager fine N*k; streamed full projected m*k; no query-result cache")
 c.write(out/"cold_report.json",report)
 assert not inv["foreign_backing_types"]
 # All checks and BF reference construction below are outside the measured trace.
 with np.load(bundle,allow_pickle=False) as z:
  arrays={k:z[k] for k in z.files}
 tm=dict(T=int(arrays["T"].item()),k=int(arrays["k"].item()),
         mu=arrays["mu"],prefix=arrays["prefix"])
 selected=None if bool(arrays["identity"].item()) else arrays["selected"]
 ref=bf.BFDecoder(arrays["p"],arrays["w"],tm,arrays["totals"],selected=selected,cache=True)
 ref.load_projected(arrays["Z"])
 qr=ref.queries(*arrays["queries"].T)
 expected_zero={"answers":ref.answers(qr),"full_cov":ref.full_cov(qr,block_rows=8)}
 cc=ref.contrasts(qr,coef)
 expected_zero.update(contrast_variance=cc["variance"],contrast_covariance=cc["covariance"])
 checks=[];validation=dict(rows=arrays["queries"],coefficients=coef)
 r0,s0=c.residual(np,dec,q,backend,state)
 rr,sr=c.residual(np,ref,qr,"BF","bf")
 prior=ref.p[qr["x"]]*(ref.totals[qr["r"]]-ref.totals[qr["l"]])
 for key in outputs:
  bound=c.mean_bound(np,dec.k,prior,s0,sr) if key=="answers" else 1e-8
  c.compare(np,checks,outputs[key],expected_zero[key],"primary/"+key,bound)
  validation["reference_"+key]=expected_zero[key]
 c.compare(np,checks,r0,rr,"primary/raw_residual")
 C=outputs["full_cov"]
 c.compare(np,checks,C,C.T,"full_cov/symmetry")
 c.compare(np,checks,outputs["contrast_covariance"],coef.T@C@coef,"direct_vs_full")
 c.compare(np,checks,outputs["contrast_variance"],np.diag(outputs["contrast_covariance"]),"variance_diagonal")
 scale=float(np.max(np.abs(C)))
 assert np.min(np.diag(C))>=-1e-10*scale
 assert np.min(np.diag(outputs["contrast_covariance"]))>=-1e-10*scale
 synthetic=np.random.Generator(np.random.PCG64(1934)).standard_normal((dec.m,dec.k))
 if S["phase"]=="nonzero":assert np.array_equal(arrays["Z"],synthetic)
 dec.load_projected(synthetic);ref.load_projected(synthetic)
 a,ar=dec.answers(q),ref.answers(qr)
 r,s=c.residual(np,dec,q,backend,state)
 rref,sref=c.residual(np,ref,qr,"BF","bf")
 c.compare(np,checks,r,rref,"seed1934/raw_residual")
 c.compare(np,checks,a,ar,"seed1934/answers",c.mean_bound(np,dec.k,prior,s,sref))
 validation.update(nonzero_answers=a,reference_nonzero_answers=ar,
  nonzero_raw_residual=r,reference_nonzero_raw_residual=rref,
  primary_raw_residual=r0,reference_primary_raw_residual=rr,
  prior=prior,mode_absolute_sum=s,reference_mode_absolute_sum=sref)
 # Untimed checks include fine keys outside the selected Public128 singleton set.
 missing=np.setdiff1d(np.arange(dec.N,dtype=np.int64),q["x"])
 assert len(missing)>=2
 keys=np.unique(np.array([q["x"][0],missing[0],missing[-1]],dtype=np.int64))
 lo=np.full(len(keys),1,dtype=np.int64);hi=np.full(len(keys),8,dtype=np.int64)
 qe,qer=dec.queries(keys,lo,hi),ref.queries(keys,lo,hi)
 ae,aer=dec.answers(qe),ref.answers(qer)
 re,se=c.residual(np,dec,qe,backend,state)
 rer,ser=c.residual(np,ref,qer,"BF","bf")
 pe=ref.p[keys]*(ref.totals[hi]-ref.totals[lo])
 ce,cer=dec.full_cov(qe,block_rows=block),ref.full_cov(qer,block_rows=8)
 c.compare(np,checks,re,rer,"other_fine_keys/raw_residual")
 c.compare(np,checks,ae,aer,"other_fine_keys/answers",c.mean_bound(np,dec.k,pe,se,ser))
 c.compare(np,checks,ce,cer,"other_fine_keys/full_cov")
 validation.update(extra_keys=keys,extra_answers=ae,reference_extra_answers=aer,
  extra_raw_residual=re,reference_extra_raw_residual=rer,
  extra_covariance=ce,reference_extra_covariance=cer)
 H["write_npz"](out/"validation.npz",validation)
 report.update(status="VERIFIED",numerical_checks=checks,
  validation_sha256=c.sha(out/"validation.npz"),nonzero_public_seed=1934,
  nonzero_state_sha256=__import__("hashlib").sha256(synthetic.tobytes()).hexdigest(),
  nonzero_state_shape=list(synthetic.shape),checks_after_charge_freeze=True,
  finished_epoch=time.time())
 c.write(out/"report.json",report)
 signal.setitimer(signal.ITIMER_REAL,0)
 print(json.dumps(dict(status="VERIFIED",id=S["id"],charged_peak_bytes=charge)),flush=True)

if __name__=="__main__":
 try:main()
 except BaseException:
  traceback.print_exc()
  sys.exit(1)
