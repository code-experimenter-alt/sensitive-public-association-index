#!/usr/bin/env python3
"""Bounded, non-fail-fast oracle for the unchanged signed r219 kernel."""
import os
for name in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS","BLIS_NUM_THREADS"):
    os.environ[name]="1"
import sys,time,json,math,hashlib,signal,socket,getpass,importlib.util
from pathlib import Path
ROOT=Path("/home/theta/association_vldb_20261127/work/revision_web_r2_20261128")
KERNEL=ROOT.parent/"revision_r226/signed_basis_r219.py"
BF=ROOT/"src/basis_free_ieee_v78.py"
GLOBAL_START=1795840969.1739998
GLOBAL_DEADLINE=1795884169.1739998
assert socket.gethostname()=="spark-ebaf" and getpass.getuser()=="theta"
assert 18 in os.sched_getaffinity(0)
os.sched_setaffinity(0,{18})
start=time.time()
deadline=min(start+300,GLOBAL_DEADLINE)
assert deadline>start
signal.signal(signal.SIGALRM,signal.SIG_DFL)
signal.setitimer(signal.ITIMER_REAL,deadline-start)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
assert sha(KERNEL)=="875138e6af3641d72b4df0aee401f1cc8bf271c3950414e15aefd2b4eaaa2717"
assert sha(BF)=="61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020"
OUT=ROOT/"results/signed_oracle_r5"
assert not OUT.exists()
OUT.mkdir()
sys.path.insert(0,str(ROOT/"src"))
import numpy as np
import mpmath as mp
import basis_free_ieee_v78 as bf
assert Path(bf.__file__).resolve()==BF.resolve()
spec=importlib.util.spec_from_file_location("signed_r219_frozen",KERNEL)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
mp.mp.dps=90
M=lambda x:mp.mpf(float(x))
N=7
p=np.array([.31,.23,.17,.13,.10,.06,0.],dtype=float)
maps=[
 ("signed_identity",[0,1,2,3,4,5,6],[1,-1,1,-1,1,-1,1]),
 ("hybrid_three",[0,2,1,2,2,2,2],[1,-1,1,1,-1,1,-1]),
 ("mixed_one_group",[0,0,0,0,0,0,0],[1,-1,1,-1,1,-1,1]),
 ("mixed_zero_mass_group",[0,0,1,1,2,2,3],[1,-1,1,-1,1,-1,1])]
mus=[0.,1e-12,1.,1e8,1e12]
A=np.array([[1,1,1],[-1,0,-1],[0,1,1],[0,0,-1],[0,-2,1],[0,0,-1],[0,0,0]],dtype=float)
protocol=dict(schema=1,scope="Single-mode component oracle, not a protected-data or latency benchmark",
 kernel=dict(path=str(KERNEL),sha256=sha(KERNEL)),bf=dict(path=str(BF),sha256=sha(BF)),
 driver_sha256=sha(__file__),p=p.tolist(),maps=maps,mu=mus,contrasts=A.tolist(),
 weight_cases=["nonproportional_weights","all_zero_weights"],weight_multipliers=[.7,1.3,.9,1.1,.8,1.5,1.],
 rank_two_coverage="nonproportional d and p fixed before execution",precision_digits=90,cache=True,
 criterion=dict(max_abs=1e-8,relative_fro=1e-9,nonzero="both required; no norm floor",
                structural_zero="only the analytically zero all_zero_weights factor; absolute criterion"),
 comparison="original p,w primitives promoted before squaring; full original factor, not stored aggregates",
 time_feature="one mode with query multiplier one to isolate the coefficient operator",
 construction_timing="one total constructor call per case after imports, including applicable constant refinement; not incremental refinement time",
 start_epoch=start,deadline_epoch=deadline,global_start_epoch=GLOBAL_START,global_deadline_epoch=GLOBAL_DEADLINE,
 runtime=dict(python=list(sys.version_info[:3]),numpy=np.__version__,mpmath=mp.__version__,
              machine=os.uname().machine,kernel=os.uname().release,cpu=18))
(OUT/"protocol.json").write_text(json.dumps(protocol,indent=2))
def mpmat(a):return mp.matrix(np.asarray(a,dtype=float).tolist())
def encmat(a):return [[mp.nstr(a[i,j],95) for j in range(a.cols)] for i in range(a.rows)]
def metric(actual,reference,zero):
    aa=mpmat(actual);err=aa-reference
    maxabs=max((abs(x) for x in err),default=mp.mpf(0))
    refnorm=mp.norm(reference);enorm=mp.norm(err)
    if zero:
        assert refnorm==0
        rel=None
        ok=maxabs<=mp.mpf("1e-8")
    else:
        assert refnorm>0
        rel=enorm/refnorm
        ok=maxabs<=mp.mpf("1e-8") and rel<=mp.mpf("1e-9")
    return dict(max_abs=float(maxabs),relative_fro=None if rel is None else float(rel),
                reference_norm=float(refnorm),error_norm=float(enorm),structural_zero=zero,ok=bool(ok))
records=[];errors=[]
for weight_case in ("nonproportional_weights","all_zero_weights"):
    w=np.sqrt(p)*np.array([.7,1.3,.9,1.1,.8,1.5,1.]) if weight_case=="nonproportional_weights" else np.zeros(N)
    wm=list(map(M,w));pm=list(map(M,p))
    R=mp.matrix(N,N-1);G0=mp.matrix(N-1,N)
    for i in range(N-1):
        R[i,i]=1;R[N-1,i]=-1
        for j in range(N):G0[i,j]=(wm[j] if i==j else 0)-pm[i]*wm[j]
    F=R*G0;C=F*F.T
    structural_zero=weight_case=="all_zero_weights"
    if structural_zero:assert mp.norm(C)==0
    for map_name,group_values,sign_values in maps:
        group=np.array(group_values,dtype=np.intp)
        signs=np.array(sign_values,dtype=np.int8);m=int(group.max())+1
        P=mp.matrix(m,N)
        for i in range(N):P[int(group[i]),i]=int(signs[i])
        cross=C*P.T;Cg=P*C*P.T
        for mu in mus:
            assert time.time()<deadline
            label=weight_case+"/"+map_name+"/mu"+format(mu,".0e")
            tm=dict(T=1,k=1,mu=np.array([mu]),prefix=np.array([[0.,1.]]))
            t0=time.perf_counter()
            dec=module.SignedBFDecoder(p,w,tm,np.zeros(2),group,signs,cache=True)
            prep=time.perf_counter()-t0
            q=dec.queries(np.arange(N),np.zeros(N,dtype=np.intp),np.ones(N,dtype=np.intp))
            actual_T=np.empty((N,m))
            for z in range(m):
                release=np.zeros((m,1));release[z,0]=1
                dec.load_projected(release)
                actual_T[:,z]=dec.answers(q)
            actual_cov=dec.full_cov(q,block_rows=3)
            actual_contrasts=dec.contrasts(q,A)
            refT=cross*(mp.eye(m)+M(mu)*Cg)**-1
            refC=refT*refT.T
            refA=mpmat(A).T*refC*mpmat(A)
            refvar=mp.matrix([refA[i,i] for i in range(A.shape[1])])
            vals=dict(coefficients=(actual_T,refT),covariance=(actual_cov,refC),
                      contrast_covariance=(actual_contrasts["covariance"],refA),
                      contrast_variances=(actual_contrasts["variance"].reshape(-1,1),refvar))
            checks={key:metric(a,r,structural_zero) for key,(a,r) in vals.items()}
            row=dict(case=label,weight_case=weight_case,map=map_name,mu=mu,m=m,
                     mu_max_dg=float(mu*dec.dg.max()),refinement_triggered=bool(mu*dec.dg.max()>1e10),
                     constructor_seconds=prep,checks=checks,
                     actual={key:np.asarray(a).tolist() for key,(a,r) in vals.items()},
                     reference_90digits={key:encmat(r) for key,(a,r) in vals.items()})
            records.append(row)
            for key,c in checks.items():
                if not c["ok"]:errors.append(dict(case=label,metric=key,**c))
assert len(records)==40
(OUT/"cases.json").write_text(json.dumps(records,indent=2,allow_nan=False))
for path,pin in ((KERNEL,protocol["kernel"]["sha256"]),(BF,protocol["bf"]["sha256"])):
    assert sha(path)==pin
summary=dict(status="COMPLETE" if not errors else "COMPLETE_WITH_FAILED_CHECKS",
 cases=len(records),checks=sum(len(r["checks"]) for r in records),
 passed=sum(c["ok"] for r in records for c in r["checks"].values()),failures=errors,
 protocol_sha256=sha(OUT/"protocol.json"),cases_sha256=sha(OUT/"cases.json"),driver_sha256=sha(__file__),
 kernel_sha256=sha(KERNEL),bf_sha256=sha(BF),wall_seconds=time.time()-start,
 refinement_cases=sum(r["refinement_triggered"] for r in records),constructor_timing=[],
 maxima={})
for trigger in (False,True):
    xs=[r["constructor_seconds"] for r in records if r["refinement_triggered"]==trigger]
    summary["constructor_timing"].append(dict(refinement_triggered=trigger,cases=len(xs),
        min_seconds=min(xs),max_seconds=max(xs),median_seconds=float(np.median(xs))))
for key in ("coefficients","covariance","contrast_covariance","contrast_variances"):
    rows=[(r["case"],r["checks"][key]) for r in records]
    nonzero=[x for x in rows if not x[1]["structural_zero"]]
    ma=max(rows,key=lambda x:x[1]["max_abs"]);mr=max(nonzero,key=lambda x:x[1]["relative_fro"])
    summary["maxima"][key]=dict(max_abs=ma[1]["max_abs"],max_abs_case=ma[0],
        max_relative_fro=mr[1]["relative_fro"],max_relative_case=mr[0])
(OUT/"result.json").write_text(json.dumps(summary,indent=2,allow_nan=False))
print(json.dumps(summary,allow_nan=False),flush=True)
