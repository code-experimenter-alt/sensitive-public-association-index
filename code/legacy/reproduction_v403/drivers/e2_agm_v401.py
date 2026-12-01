#!/usr/bin/env python3
"""Fixed-strategy analytic Gaussian calibration; planned by web Pro."""
import argparse,csv,hashlib,json,math,os,pathlib,resource,signal,sys,time
from fractions import Fraction
DEADLINE=1795847389.9161437
EPS=(.1,.25,.5,1.,2.)
PRIOR='040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f'
QUERY='2ddaf91c8fc630476dd833bbcf12eb234da31c56a2e5c03663ac7f242eb9bedb'
COUNTS='e64eda6234fe204a8558f72f099a5ac2be9fbf95fefc1cdc804c021fb412e43a'
SOURCES={'basis_free_ieee_v78.py':'61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020','core_experiment_v78.py':'12c149eefb49e0b5acc6dd34e601b6daab660c0fa9a2b1036280170c63d46dc1','legacy_private_index.py':'183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f','strong_baseline_adapter.py':'5254c87d182a76d58134069951263ed1dd6acd5da1e1af9f98213e1d0f221f24'}
EXPORTS={'qs':'95d66379546b12096c9ea3aa83d3373cba25aeb7bd0e8c6b3d59a74bbf2616df','rpp':'937eb8e16f41363a5d56ca87ac7799232269b18831df0960afef48b9d0fe5d1d'}
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def write(p,d):
 with pathlib.Path(p).open('x') as f:json.dump(d,f,indent=2,allow_nan=False);f.write('\n')
def check():
 if time.time()>DEADLINE-20:raise TimeoutError('global twelve-hour experiment limit')
def calibrations():
 import mpmath as mp
 from scipy.special import log_ndtr
 mp.mp.dps=90;out={}
 for e in EPS:
  def value(mu):
   if mu<=0:return 0.
   x=mu/2-e/mu;y=-mu/2-e/mu
   la=float(log_ndtr(x));lb=e+float(log_ndtr(y))
   return math.exp(la)*(-math.expm1(min(0.,lb-la)))
  lo,hi=0.,1.
  while value(hi)<1e-6:hi*=2
  for _ in range(100):
   mid=(lo+hi)/2
   if value(mid)<=1e-6:lo=mid
   else:hi=mid
  mu=math.nextafter(lo*(1-1e-10),0.)
  m=mp.mpf(mu);em=mp.mpf(e)
  profile=mp.erfc(-(m/2-em/m)/mp.sqrt(2))/2-mp.exp(em)*mp.erfc(-(-m/2-em/m)/mp.sqrt(2))/2
  assert 0<profile<mp.mpf('0.000001')
  out[e]=dict(epsilon=e,delta=1e-6,mu=mu,rho_intrinsic=mu*mu/2,profile_mpmath_90digits=str(profile),bisection_lower=lo,bisection_upper=hi,relative_safety_margin=1e-10)
 return out
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True);ap.add_argument('--mode',choices=['core','qs','rpp'],required=True);ap.add_argument('--cpu',type=int,required=True);a=ap.parse_args()
 check();signal.alarm(min(5400,max(1,int(DEADLINE-time.time()-20))))
 for k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS','BLIS_NUM_THREADS']:os.environ[k]='1'
 assert a.cpu in os.sched_getaffinity(0);os.sched_setaffinity(0,{a.cpu})
 src=a.root/'work/repro/src'
 for n,h in SOURCES.items():assert sha(src/n)==h,n
 sys.path.insert(0,str(src))
 import numpy as np
 import pyarrow.parquet as pq
 import basis_free_ieee_v78 as bf
 import core_experiment_v78 as core
 import legacy_private_index as old
 import strong_baseline_adapter as adapter
 start=time.time();a.out.mkdir(parents=True,exist_ok=False)
 pub=a.root/'results/taxi_core_e05_v78';assert sha(pub/'public_prior.npz')==PRIOR and sha(pub/'queries_1152.json')==QUERY
 with np.load(pub/'public_prior.npz',allow_pickle=False) as z:prior={n:np.array(z[n],copy=True) for n in ['p','w','g','mean_fine','public_time_totals']}
 cohorts=json.loads((pub/'queries_1152.json').read_text());assert {k:len(v) for k,v in cohorts.items()}=={'public128':128,'uniform512':512,'mixture512':512}
 rows=np.concatenate([np.asarray(v,dtype=np.int64) for v in cohorts.values()]);labels=np.concatenate([np.repeat(k,len(v)) for k,v in cohorts.items()]);selected=np.unique(np.asarray(cohorts['public128'])[:,0]);assert len(selected)==8
 p,w,g,t=[prior[n] for n in ['p','w','g','public_time_totals']];tp=np.r_[0.,np.cumsum(t)];cal=calibrations()
 protocol=dict(status='PUBLIC_PROTOCOL_FROZEN',mode=a.mode,calibration='Analytic Gaussian privacy profile for the entire whitened release',calibrations=list(cal.values()),source_sha256=SOURCES,driver_sha256=sha(__file__),prior_sha256=PRIOR,query_sha256=QUERY,counts_sha256=COUNTS,epsilon_grid=EPS,query_counts={k:len(v) for k,v in cohorts.items()},selection='Fixed previously public strategies; no protected-error selection or strategy reoptimization',deadline_epoch=DEADLINE,host=os.uname().nodename,cpu=a.cpu,threads=1)
 write(a.out/'protocol.json',protocol);prepared=[];records=[]
 def scalar_scale(kh,e):
  mu=cal[e]['mu'];s=math.sqrt(mu*mu/kh)
  while Fraction.from_float(s)**2*Fraction.from_float(kh)>Fraction.from_float(mu)**2:s=math.nextafter(s,0.)
  return s
 def new_v(raw,e):
  kh=float(np.nextafter(2*np.max(adapter.squared_norm_bounds(raw)[1]),np.inf));s=scalar_scale(kh,e);v=raw*s
  for _ in range(64):
   actual=float(np.nextafter(2*np.max(adapter.squared_norm_bounds(v)[1]),np.inf))
   if Fraction.from_float(actual)<=Fraction.from_float(cal[e]['mu'])**2:break
   s=math.nextafter(s,0.);v=raw*s
  else:raise ArithmeticError('scaled strategy sensitivity bound')
  return v,dict(global_scale=s,raw_kappa_squared_upper=kh,scaled_kappa_squared_upper=actual,mu=cal[e]['mu'])
 if a.mode=='core':
  def load_hd(e,name):
   matches=[]
   for hd in sorted((a.root/'results').glob('hdmm_common*_v89')):
    if not (hd/'public_design.json').is_file():continue
    design=json.loads((hd/'public_design.json').read_text())
    for r in design['candidates']:
     if r.get('epsilon')==e and r.get('time_state_file')==name+'_public_time.npz':matches.append((hd,r));break
   assert len(matches)==1,(e,name,len(matches))
   hd,rec=matches[0];f=hd/rec['time_state_file'];assert sha(f)==rec['time_state_sha256']
   with np.load(f,allow_pickle=False) as z:return np.array(z['Vbar'],copy=True)
  hdraw=load_hd(.5,'gaussian')
  for e in EPS:
   for kind in ['Identity','ExactTime','HashTime8','HashTime64','HDMM_Gaussian','HDMM_Laplace']:
    check()
    if kind=='HDMM_Laplace':v=load_hd(e,'laplace');c=dict(privacy='pure_epsilon_DP',calibration='unchanged pure-DP Laplace strategy',delta=0.)
    else:
     raw=hdraw if kind=='HDMM_Gaussian' else core.time_layout(kind,.5,old)[0]
     v,c=new_v(raw,e);c.update(privacy='epsilon_delta_DP',calibration='analytic_Gaussian',delta=1e-6)
    tm=bf.time_factors(v,g)
    for partition,S in [('identity',None),('Sother',selected)]:
     dec=bf.BFDecoder(p,w,tm,tp,selected=S,cache=True);q=dec.queries(*rows.T);J=np.asarray(dec.public_J(q,tm)['per_query']);var=np.empty(len(rows))
     for k in range(0,len(rows),128):var[k:k+128]=np.diag(dec.full_cov(dec.queries(*rows[k:k+128].T),block_rows=128))
     rid=kind+'_'+partition+'_e'+str(e);r=dict(id=rid,kind=kind,partition=partition,epsilon=e,**c,public_J_mean={name:float(J[labels==name].mean()) for name in cohorts})
     with (a.out/(rid+'_public.npz')).open('xb') as f:np.savez(f,rows=rows,cohort=labels,J=J,noise_variance=var,Vbar=v)
     r['public_state_sha256']=sha(a.out/(rid+'_public.npz'));records.append(r);prepared.append((r,dec,tm,q,J,var))
    print(json.dumps(dict(phase='public',kind=kind,epsilon=e)),flush=True)
 else:
  original=adapter.calibrated_scale
  def agm_scale(epsilon,delta,kappa_upper):
   assert delta==1e-6 and epsilon in EPS
   return scalar_scale(kappa_upper,epsilon),cal[epsilon]['rho_intrinsic'],original(epsilon,delta,kappa_upper)[2]
  adapter.calibrated_scale=agm_scale
  for e in EPS:
   check();obj=adapter.prepare_public(export_dir=a.root/'results/qs_rpp_public_v47'/a.mode,export_json_sha256=EXPORTS[a.mode],**prior,cohorts=cohorts,epsilon=e,delta=1e-6,out_dir=a.out/('public_e'+str(e)),batch=24,public_provenance=protocol)
   obj.metadata.update(calibration='analytic Gaussian privacy profile; globally scaled stacked operator',rho_interpretation='intrinsic zCDP parameter only; no sufficient-conversion claim',analytic_gaussian=cal[e])
   meta=a.out/('public_e'+str(e))/'public_decoder.json';meta.write_text(json.dumps(obj.metadata,indent=2)+'\n')
   r=dict(id=a.mode+'_Sother_e'+str(e),kind=a.mode,partition='Sother',epsilon=e,delta=1e-6,calibration='analytic_Gaussian',public_state_sha256=obj.metadata['state_sha256'],public_metadata_sha256=sha(meta),global_scale=obj.operator.scale,kappa_squared_upper=obj.metadata['kappa_squared_upper'])
   records.append(r);prepared.append((r,obj));print(json.dumps(dict(phase='public',method=a.mode,epsilon=e)),flush=True)
 write(a.out/'public_design.json',dict(status='PUBLIC_DESIGN_FROZEN',candidates=records,protocol_sha256=sha(a.out/'protocol.json'),all_decoders_frozen_before_protected_read=True));seal=sha(a.out/'public_design.json');check()
 countpath=a.root/'work/repro/data/processed/taxi_2023_counts.parquet';assert sha(countpath)==COUNTS
 H=np.zeros((266,368),dtype=np.int64);n=0
 for b in pq.ParquetFile(countpath).iter_batches(batch_size=32768,columns=['x','y','count'],use_threads=False):
  x,y,c=[b.column(i).to_numpy(zero_copy_only=False) for i in range(3)];np.add.at(H,(x,y),c);n+=len(c)
 assert n==80838 and np.count_nonzero(H)==80838 and int(H.sum())==38310226 and np.array_equal(H.sum(axis=0),t)
 hp=np.pad(np.cumsum(H,axis=1),((0,0),(1,0)));truth=hp[rows[:,0],rows[:,2]]-hp[rows[:,0],rows[:,1]];summary=[]
 for item in prepared:
  check();r=item[0]
  if a.mode=='core':
   _,dec,tm,q,J,var=item;ph=np.zeros((dec.m,368));np.add.at(ph,dec.group,H);pp=np.bincount(dec.group,weights=p,minlength=dec.m);dec.load_projected((ph-pp[:,None]*t)@tm['Bproj']);mean=dec.answers(q);bias=mean-truth
  else:
   obj=item[1];s=obj.fixed_truth_statistics(H);assert np.array_equal(s['truth'],truth);mean=s['expectation'];bias=s['bias'];var=s['noise_variance'];J=obj.a['model_J']
  sq=bias*bias;mse=sq+var;vals=dict(truth=truth,conditional_mean=mean,bias=bias,squared_bias=sq,noise_variance=var,conditional_mse=mse,public_J=J)
  assert all(np.isfinite(v).all() for v in vals.values())
  with (a.out/(r['id']+'_conditional.csv')).open('x') as f:
   writer=csv.writer(f);writer.writerow(['query_id','cohort','key','start','stop',*vals]);writer.writerows([[i,labels[i],*rows[i],*[v[i] for v in vals.values()]] for i in range(len(rows))])
  for name in cohorts:
   ix=labels==name;summary.append(dict(id=r['id'],kind=r['kind'],partition=r['partition'],epsilon=r['epsilon'],calibration=r['calibration'],cohort=name,queries=int(ix.sum()),**{k:float(v[ix].mean()) for k,v in vals.items() if k not in ['truth','conditional_mean']},numeric_negative=bool(np.any(var[ix]<0)|np.any(J[ix]<0))))
  print(json.dumps(dict(phase='conditional',id=r['id'],public128=summary[-3])),flush=True)
 assert sha(a.out/'public_design.json')==seal
 write(a.out/'result.json',dict(status='NUMERIC_REFINEMENT_REQUIRED' if any(r['numeric_negative'] for r in summary) else 'COMPLETE',summary=summary,public_design_sha256=seal,elapsed_seconds=time.time()-start,peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,calibrations=list(cal.values())))
 signal.alarm(0)
if __name__=='__main__':main()
