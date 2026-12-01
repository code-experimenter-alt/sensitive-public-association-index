#!/usr/bin/env python3
"""Web-authored budget helpers; no science is run by importing this file."""
import ast, hashlib, importlib.util, json, os, sys, types
from pathlib import Path
DEADLINE=1795884169.1739998
GATE_SHA="c27291723489339b96a8412b24dca208d110215a1950b8cbdc6f646baa90bd28"
ORIGINAL_PCG_SHA="15ce1f7f819cb291f6c43feff6ac7874f32a7399c2ba81e52bd13d6b5a725cac"
PCG_SHA="bccded1083730991ea8378cf7f0e82f559694b3d1dd36491130ab039f91c4e97"
BF_SHA="61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020"
E2_SHA="a20f0f96bd43459e2e71b0255a32bb3fdc7d18598705ad15ebe881fa48e12baf"
GUARD_SHA="bdda04ac16b70e8becb1ff40c35a44ec8722f8d5687963204932fc763054513e"
BLOCKS=(1,8,32,128)
RESERVE=262144
THREADS=("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS",
 "NUMEXPR_NUM_THREADS","VECLIB_MAXIMUM_THREADS","BLIS_NUM_THREADS")
def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for b in iter(lambda:f.read(65536),b""):h.update(b)
 return h.hexdigest()
def checked(path,digest):
 p=Path(path)
 assert p.is_absolute() and p.is_file() and sha(p)==digest,str(p)
 return p
def write(path,obj):
 path=Path(path)
 tmp=path.with_suffix(path.suffix+".tmp")
 tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n")
 tmp.replace(path)
def pinned(record):
 return checked(record["path"],record["sha256"])
def bind(root):
 path=Path(root)/"work/repro/src/public_physical_plan_gate_v175.py"
 tree=ast.parse(checked(path,GATE_SHA).read_text())
 names={"sha","native_path","checked","write_json","write_npz","module",
        "load_modules","inventory","rss"}
 body=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name in names]
 assert {x.name for x in body}==names
 ns=dict(ROOT=Path(root),NP=None,BF_SHA=BF_SHA,E2_SHA=E2_SHA,GUARD_SHA=GUARD_SHA,
         hashlib=hashlib,importlib=importlib,json=json,os=os,sys=sys,Path=Path)
 exec(compile(ast.Module(body=body,type_ignores=[]),str(path),"exec"),ns)
 return ns
def pcg_module(path):
 raw=checked(path,PCG_SHA).read_text()
 old="if rtol != RTOL or max_iterations != MAX_ITERATIONS or block_rows != BLOCK_ROWS:"
 new="if rtol != RTOL or max_iterations != MAX_ITERATIONS or block_rows not in (1, 8, 32, 128):"
 assert raw.count(old)==1
 revised=raw.replace(old,new)
 assert revised.replace(new,old)==raw
 mod=types.ModuleType("implicit_pcg_budget_r7")
 sys.modules[mod.__name__]=mod
 exec(compile(revised,str(path)+"[registered-blocks-r7]","exec"),mod.__dict__)
 assert (mod.RTOL,mod.MAX_ITERATIONS,mod.BLOCK_ROWS)==(2e-13,32,128)
 return mod,hashlib.sha256(revised.encode()).hexdigest()
def streamed_class(pcg,np):
 class StreamedPCG(pcg.ImplicitPCG):
  def load_projected(self,Z):
   Z=np.asarray(Z,dtype=np.float64)
   if Z.shape!=(self.m,self.k) or not np.isfinite(Z).all():
    raise ValueError("invalid projected release")
   self.Z=Z
   self.Z.flags.writeable=False
  def _responses(self,q):
   self._check(q)
   if not hasattr(self,"Z"):raise ValueError("projected release not loaded")
   values=np.empty((len(q["unique"]),self.k))
   for j,mu in enumerate(self.mu):
    column=self.Z[:,j:j+1]
    if self.identity:
     rhs=self._cov_fine(column)
     response=self._solve(rhs,float(mu),phase="service")[:,0]
     del rhs
    else:
     solution=self._solve(column,float(mu),phase="service")
     response=self._cov_fine(self._lift(solution))[:,0]
     del solution
    values[:,j]=response[q["unique"]]
    del response,column
   if not np.isfinite(values).all():raise FloatingPointError("nonfinite responses")
   return values
  def answers(self,q):
   values=self._responses(q)
   answer=self.p[q["x"]]*(self.totals[q["r"]]-self.totals[q["l"]])
   for lo in range(0,q["n"],self.block_rows):
    hi=min(q["n"],lo+self.block_rows)
    nu=(self.prefix[:,q["r"][lo:hi]]-self.prefix[:,q["l"][lo:hi]]).T
    answer[lo:hi]+=np.sum(values[q["inverse"][lo:hi]]*nu,axis=1)
   return answer
 return StreamedPCG
def residual(np,dec,q,backend,state):
 out=np.zeros(q["n"]);scale=np.zeros(q["n"])
 if backend=="BF":
  for j in range(dec.k):
   t,u,_=dec._rows(j,q)
   term=dec._nu(j,q)*(t*dec.Z[q["group"],j]+u@dec.small[:,j])
   out+=term;scale+=np.abs(term)
 else:
  values=dec._responses(q) if state=="streamed" else dec.state
  index=q["inverse"] if state=="streamed" else q["x"]
  for lo in range(0,q["n"],dec.block_rows):
   hi=min(q["n"],lo+dec.block_rows)
   nu=(dec.prefix[:,q["r"][lo:hi]]-dec.prefix[:,q["l"][lo:hi]]).T
   terms=values[index[lo:hi]]*nu
   out[lo:hi]=terms.sum(1);scale[lo:hi]=np.abs(terms).sum(1)
 assert np.isfinite(out).all() and np.isfinite(scale).all()
 return out,scale
def compare(np,records,x,y,label,bound=1e-8):
 assert x.shape==y.shape and np.isfinite(x).all() and np.isfinite(y).all(),label
 delta=x-y;norm=float(np.linalg.norm(y));error=float(np.linalg.norm(delta))
 rel=error/norm if norm else (0. if error==0 else None)
 ok=bool(np.all(np.abs(delta)<=bound)) and rel is not None and rel<=1e-10
 records.append(dict(label=label,max_abs=float(np.max(np.abs(delta))),
  relative_fro=rel,reference_norm=norm,absolute_limit_min=float(np.min(bound)),
  absolute_limit_max=float(np.max(bound)),passed=ok))
 if not ok:raise ArithmeticError("numerical disagreement: "+label)
def mean_bound(np,k,prior,s1,s2):
 u=np.finfo(np.float64).eps/2
 gamma=(2*k+2)*u/(1-(2*k+2)*u)
 return 1e-8+gamma*(2*np.abs(prior)+s1+s2)
def pick(rows,budget):
 feasible=[r for r in rows if r["charged_peak_bytes"]<budget]
 best=min(feasible,key=lambda r:(r["public_J"],r["charged_peak_bytes"],
       r["measurement_id"],r["physical_plan_id"])) if feasible else None
 keys=("measurement_id","physical_plan_id","backend","cache","block_rows",
       "public_J","public_J_components","charged_peak_bytes")
 selected=None if best is None else {k:best[k] for k in keys}
 if selected is not None:
  for key in ("state_plan","phase","zero_runtime_scope","zero_charge_bytes","nonzero_charge_bytes","input_bundle_sha256"):
   selected[key]=best.get(key)
 return dict(budget_bytes=budget,feasible_cells=len(feasible),selected=selected)
