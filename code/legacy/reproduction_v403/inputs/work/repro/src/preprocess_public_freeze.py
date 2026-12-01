#!/usr/bin/env python3
import argparse,collections,gzip,hashlib,json
from datetime import date
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
E128="7b9bccbdff21812081547d121bb66f2173b354dafa237b58393e4d19ba90e92c"
W=[1,7,30,90]
LAM=[0.,.25,.5,1.,2.,4.]
CREATED=[]
def sha(p):
 h=hashlib.sha256()
 with open(p,"rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def new(rel):
 p=ROOT/rel;p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():raise FileExistsError(p)
 CREATED.append(p);return p
def js(rel,obj):
 with new(rel).open("x",encoding="utf-8") as f:
  json.dump(obj,f,indent=2,allow_nan=False);f.write("\n")
def arr(rel,a):
 with new(rel).open("xb") as f:np.save(f,a,allow_pickle=False)
def counts(name,C,N,T,source):
 sparse=isinstance(C,dict)
 keys=np.fromiter(C,dtype=np.int64) if sparse else np.flatnonzero(C.ravel())
 keys.sort();h=hashlib.sha256();total=0;t=np.zeros(T,dtype=np.int64)
 path=new("data/processed/"+name+"_counts.parquet")
 schema=pa.schema([(k,pa.int64()) for k in ("x","y","count")])
 with path.open("xb") as sink, pq.ParquetWriter(sink,schema) as out:
  for start in range(0,len(keys),32768):
   k=keys[start:start+32768]
   c=(np.fromiter((C[int(i)] for i in k),dtype=np.int64,count=len(k))
      if sparse else C.ravel()[k])
   a=np.empty((len(k),3),dtype="<i8")
   a[:,0]=k//T;a[:,1]=k%T;a[:,2]=c
   h.update(a.tobytes(order="C"));total+=int(c.sum(dtype=np.int64))
   np.add.at(t,a[:,1],c)
   out.write_table(pa.Table.from_arrays([pa.array(a[:,j],type=pa.int64()) for j in range(3)],schema=schema))
 arr("data/processed/"+name+"_time_totals.npy",t)
 js("metadata/"+name+"_counts.json",
    dict(N=N,T=T,records=total,nonzero_rows=len(keys),logical_sha256=h.hexdigest(),
         logical_encoding="<i8 C-order x,y,count rows; sorted(x,y); no header",
         parquet_sha256=sha(path),source=source))
 return total
def taxi(year):
 H=np.zeros((266,368),dtype=np.int64);rows=0;an=collections.Counter()
 for month in (range(1,13) if year==2023 else [1]):
  p=ROOT/("data/raw/taxi/yellow_tripdata_%d-%02d.parquet"%(year,month))
  pf=pq.ParquetFile(p);n=0
  for b in pf.iter_batches(batch_size=32768,use_threads=False,
                           columns=["PULocationID","tpep_pickup_datetime"]):
   x=pc.fill_null(b.column(0),0).to_numpy(zero_copy_only=False).astype(np.int64)
   bad=(x<1)|(x>265);an["invalid_zone"]+=int(bad.sum());x[bad]=0
   d=b.column(1).to_numpy(zero_copy_only=False).astype("datetime64[D]");null=np.isnat(d)
   y=(d-np.datetime64("%d-01-01"%year,"D")).astype(np.int64)
   before=(y<0)&~null;after=(y>=365)&~null
   for k,m in [("null_time",null),("before_year",before),("after_year",after)]:an[k]+=int(m.sum())
   y[null]=365;y[before]=366;y[after]=367
   np.add.at(H,(x,y),1);n+=b.num_rows
  assert n==pf.metadata.num_rows;rows+=n
 assert int(H.sum())==rows
 return H,dict(year=year,input_records=rows,anomalies=dict(an),
               policy="all rows; local dates; x0 invalid; y365/366/367 null/before/after")
def smooth(c):
 p=(c.astype(np.float64)+1./len(c))/(float(c.sum(dtype=np.int64))+1.)
 p/=p.sum(dtype=np.float64);return p
def public128(N,T):
 r=np.random.default_rng(931);q=[]
 for k in r.integers(N,size=8):
  a=int(r.integers(T-104))
  for j in range(16):q.append([int(k),a+j%15,a+j%15+W[j%4]])
 return q
def cover512(N,normal,seed,p):
 r=np.random.default_rng(seed);q=[]
 pm=None if p is None else .5*p+.5/N
 if pm is not None:pm/=pm.sum(dtype=np.float64)
 for i in range(512):
  k=int(r.integers(N) if pm is None else r.choice(N,p=pm));w=W[i%4]
  a=int(r.integers(normal-w+1));q.append([k,a,a+w])
 return q
def queries(name,N,T,p):
 q=public128(N,T);hs={}
 for style,kw in [("compact",dict(separators=(",",":"))),("default",{}),("indent2",dict(indent=2))]:
  b=json.dumps(q,ensure_ascii=True,**kw).encode("utf-8")
  for tag,end in [("noLF",b""),("LF",b"\n")]:hs[style+"_"+tag]=hashlib.sha256(b+end).hexdigest()
 expected=E128 if name=="taxi" else None
 matches=[k for k,v in hs.items() if v==expected]
 js("metadata/"+name+"_public128.json",
    dict(N=N,T=T,seed=931,queries=q,serialization_sha256=hs,expected_taxi_sha256=expected,
         matched_serializations=matches,
         status="MATCHED_PUBLIC128_TRIPLES" if matches else "HISTORICAL_HASH_UNVERIFIED",
         scope="public128 only; no truth diagnostics"))
 for cohort,seed,prior in [("uniform512",1931,None),("mixture512",1932,p)]:
  js("metadata/"+name+"_"+cohort+".json",
     dict(seed=seed,N=N,normal_days=T-3,queries=cover512(N,T-3,seed,prior),
          widths=W,per_width=128,order="cyclic width; key then valid start; duplicates retained",
          key_law="uniform" if prior is None else "0.5*p+0.5/N"))
def public():
 H,src=taxi(2022);counts("taxi_2022",H,266,368,src)
 tr=H[:,:20].sum(axis=1,dtype=np.int64);p=smooth(tr);A=B=D=0.
 for d in range(20):
  hd=H[:,d].astype(np.float64);t=float(hd.sum())
  pm=smooth(tr-H[:,d]);s=1.-float(pm@pm);e=hd-t*pm
  A+=float(e@e);B+=t*s;D+=t*(t-1.)*s
 beta=float(np.clip((A-B)/D,0.,1.)) if D else 0.
 arr("data/processed/taxi_prior.npy",p)
 val=np.zeros_like(H);val[:,20:31]=H[:,20:31]
 counts("taxi_2022_validation",val,266,368,dict(parent="taxi_2022",days=[20,31],zero_outside=True))
 queries("taxi",266,368,p)
 N=1<<20;deg=np.zeros(N,dtype=np.int64);edges=loops=0
 with gzip.open(ROOT/"data/raw/gowalla/loc-gowalla_edges.txt.gz","rb") as f:
  for line in f:
   if not line.strip() or line.startswith(b"#"):continue
   u,v=map(int,line.split())
   if not(0<=u<N and 0<=v<N):raise ValueError("graph key outside domain")
   deg[u]+=1;deg[v]+=1;edges+=1;loops+=(u==v)
 assert int(deg.sum())==2*edges
 gp=smooth(deg)
 arr("data/processed/gowalla_graph_prior.npy",gp)
 arr("data/processed/gowalla_uniform_prior.npy",np.full(N,1./N))
 queries("gowalla",N,733,gp)
 js("metadata/public_freeze.json",
    dict(script_sha256=sha(__file__),numpy=np.__version__,
         taxi=dict(train_days=[0,20],validation_days=[20,31],A0=A,B0=B,D0=D,beta0=beta,
                   lambda_candidates=LAM,beta_candidates=[min(1.,x*beta) for x in LAM],
                   selected_lambda=None,validation_selection="PENDING"),
         graph=dict(rows=edges,selfloops=loops,beta=0,
                    degree_rule="both endpoints per row; retain duplicates; self-loops twice",
                    smoothing="total pseudocount=1; normalize((deg+1/N)/(sumdeg+1))"),
         files={str(p.relative_to(ROOT)):sha(p) for p in CREATED}))
def protected():
 if not a.freeze_sha256:raise ValueError("--freeze-sha256 required for protected stage")
 payload=(ROOT/"metadata/public_freeze.json").read_bytes()
 if hashlib.sha256(payload).hexdigest()!=a.freeze_sha256:raise ValueError("public freeze SHA mismatch")
 frozen=json.loads(payload)
 if frozen["script_sha256"]!=sha(__file__):raise ValueError("script changed after public freeze")
 for rel,h in frozen["files"].items():
  if sha(ROOT/rel)!=h:raise ValueError("public freeze changed: "+rel)
 H,src=taxi(2023);counts("taxi_2023",H,266,368,src)
 C=collections.Counter();cache={};rows=blank=0;an=collections.Counter()
 start=date(2009,1,1);end=date(2011,1,1)
 with gzip.open(ROOT/"data/raw/gowalla/loc-gowalla_totalCheckins.txt.gz","rb") as f:
  for line in f:
   if not line.strip():blank+=1;continue
   v=line.split()
   if len(v)!=5:raise ValueError("malformed check-in")
   x=int(v[0])
   if not 0<=x<(1<<20):raise ValueError("check-in key outside domain")
   day=v[1][:10]
   if day not in cache:
    try:
     d=date.fromisoformat(day.decode())
     cache[day]=731 if d<start else 732 if d>=end else (d-start).days
    except ValueError:cache[day]=730
   y=cache[day];C[x*733+y]+=1;rows+=1
   if y>=730:an[str(y)]+=1
 n=counts("gowalla",C,1<<20,733,
          dict(input_records=rows,blank_lines=blank,anomalies=dict(an),
               policy="all rows; first10 date bytes; y730/731/732 invalid/before/after"))
 assert n==rows
if __name__=="__main__":
 ap=argparse.ArgumentParser()
 ap.add_argument("--root",type=Path,required=True)
 ap.add_argument("--stage",choices=["public","protected"],required=True)
 ap.add_argument("--freeze-sha256")
 a=ap.parse_args();ROOT=a.root.resolve(strict=True)
 if not(ROOT/"data/raw").is_dir():raise FileNotFoundError(ROOT/"data/raw")
 (public if a.stage=="public" else protected)()
