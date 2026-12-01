"""Shared public preparation and unchanged BF snapshot helpers."""
import hashlib, json, math, os, sys
from pathlib import Path
from fractions import Fraction
import numpy as np
N, T, DAYS, IDS = 1048576, 733, 730, ("S8", "S64", "S256", "S1024", "identity")
S8 = np.array([1580,3132,5246,7015,23150,24922,48376,55749], dtype=np.intp)
P_SHA = "b3ccb607e635c378269e9bea6a61988f67b1a1df2d818ea22c5a9cb25a77507d"
W_SHA = "2babc1665f51a7ea3d83c3a8694a476b0977fbb335251d0a921dc9212fe70a75"
V_SHA = "3432d9925b896edc0ffc49e940a42c6393bb51c287368e94ff03d0442e7b5718"
def need(ok, why):
    if not ok: raise ValueError(why)
def sha(p):
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda: f.read(1048576), b""): h.update(b)
    return h.hexdigest()
def ash(a): return hashlib.sha256(np.asarray(a, dtype="<f8", order="C").tobytes()).hexdigest()
def read(p): return json.loads(Path(p).read_text())
def write(p, obj):
    p = Path(p); tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n"); os.replace(tmp, p)
def save(p, /, **a):
    p = Path(p); tmp = p.with_name(p.name + ".tmp")
    with tmp.open("wb") as f: np.savez(f, **a)
    os.replace(tmp, p)
def save_npy(p, a):
    p = Path(p); tmp = p.with_name(p.name + ".tmp")
    with tmp.open("wb") as f: np.save(f, a, allow_pickle=False)
    os.replace(tmp, p)
def arrays(p):
    with np.load(p, allow_pickle=False) as z: return {k:z[k] for k in z.files}
def close(a, b):
    err = float(np.max(np.abs(a-b))); ref = float(np.linalg.norm(np.asarray(b).ravel())); diff = float(np.linalg.norm((a-b).ravel()))
    rel = diff/ref if ref>0 else (0. if err==0 else None)
    need(all(math.isfinite(v) for v in (err,ref,diff)) and err<=1e-8 and rel is not None and rel<=1e-10, "fixed numerical reference threshold")
    return dict(max_abs=err,relative_fro=rel,reference_norm=ref,absolute_tolerance=1e-8,relative_tolerance=1e-10)
def initialize(cfg, phase):
    import basis_free_ieee_v78 as bf, legacy_private_index as old
    import strong_baseline_adapter as ad, e2_agm_v401 as agm
    import scipy, pyarrow, mpmath
    out = Path(cfg["out"]); inp = cfg["inputs"]
    if (out/"protocol.json").exists():
        prior = read(out/"protocol.json"); need(prior["run_sha256"] == cfg["run_sha256"], "resume run identity")
        for n,h in prior["artifact_sha256"].items(): need(sha(out/n) == h, "resume public artifact")
        return {"status":"PUBLIC_PROTOCOL_FROZEN"}, [out/n for n in ("protocol.json","primitives.npz","queries.npz","time.npz")]
    with phase("input_hashes"):
        for name,r in inp.items():
            if name!="counts": need(sha(r["path"]) == r["sha256"], "input SHA: "+r["path"])
    with phase("public_inputs"):
        p = np.asarray(np.load(inp["graph"]["path"], allow_pickle=False), dtype=np.float64)
        need(p.shape == (N,) and np.isfinite(p).all() and (p > 0).all(), "graph primitive")
        operation = "stored"
        if ash(p) != P_SHA: p = p/p.sum(); operation = "one normalization, accepted only by historical bit hash"
        w = np.sqrt(p); need(ash(p) == P_SHA and ash(w) == W_SHA, "historical p/w bits")
        t = np.asarray(np.load(inp["totals"]["path"], allow_pickle=False), dtype=np.float64)
        need(t.shape == (T,) and np.isfinite(t).all() and (t >= 0).all() and np.array_equal(t,np.floor(t)), "totals")
        oldq = [np.asarray(read(inp[k]["path"])["queries"],dtype=np.int64) for k in ("design","uniform","mixture")]
        for q,n in zip(oldq,(128,512,512)):
            need(q.shape == (n,3) and (q[:,0]>=0).all() and (q[:,0]<N).all() and (q[:,1]>=0).all() and (q[:,2]>=q[:,1]).all() and (q[:,2]<=T).all(), "frozen queries")
        need(np.array_equal(np.unique(oldq[0][:,0]),S8), "original Design128 S8")
        pair_distinct = [not np.array_equal(a,b) for a,b in zip(oldq[0][:16:2],oldq[0][1:16:2])]
        need((oldq[0][:,2]>oldq[0][:,1]).all() and all(pair_distinct), "unchanged nonempty Design128 pair contrasts")
        order = np.lexsort((np.arange(N),-p)); tail = order[~np.isin(order,S8)]
        sets = {f"S{k}":np.sort(np.r_[S8,tail[:k-8]]) for k in (8,64,256,1024)}
        outside = np.ones(N,dtype=bool); outside[sets["S1024"]] = False; supported = p > p.min()
        pools = [sets["S8"]] + [np.setdiff1d(sets[f"S{b}"],sets[f"S{a}"]) for a,b in ((8,64),(64,256),(256,1024))]
        pools += [np.flatnonzero(outside & supported),np.flatnonzero(outside & ~supported)]
        rng = np.random.default_rng(2026112801); seen = set(map(tuple,np.vstack(oldq))); extra, strata = [], []
        for s,(pool,n) in enumerate(zip(pools,(88,88,84,84,84,84))):
            need(len(pool)>0, "empty public stratum")
            for width in (1,7,30,90):
                for _ in range(n//4):
                    while True:
                        x = int(pool[rng.integers(len(pool))]); lo = int(rng.integers(DAYS-width+1)); row = (x,lo,lo+width)
                        if row not in seen: break
                    seen.add(row); extra.append(row); strata.append(s)
        rows = np.vstack(oldq + [np.asarray(extra,dtype=np.int64)])
        cohort = np.repeat(np.array(["Design128","Uniform512","Mixture512","Stratified512"]),[128,512,512,512])
        st = np.r_[np.full(1152,-1,dtype=np.int64),strata]
        save(out/"primitives.npz",p=p,w=w,t=t)
        save(out/"queries.npz",rows=rows,cohort=cohort,stratum=st,public_support=supported[rows[:,0]])
    with phase("public_time_prepare"):
        levels = T.bit_length(); rho = old.rho_from_eps(.5,1e-6); rl = np.full(levels,rho/levels)
        day = np.arange(T); rng = np.random.default_rng(101)
        seeds = [rng.integers(0,2**63,size=(3,4),dtype=np.uint64) for _ in range(levels)]
        raw = np.zeros((levels*3*8,T)); off = 0
        for level in range(levels):
            for seed in seeds[level]:
                bucket,sign = old.mapping(day>>level,8,seed[2],seed[3],False)
                raw[off+bucket,day] = sign/math.sqrt(3/float(rl[level])); off += 8
        need(ash(raw) == V_SHA, "historical HashTime8 bits")
        cal = agm.calibrations()[.5]; kh = float(np.nextafter(2*np.max(ad.squared_norm_bounds(raw)[1]),np.inf))
        scale = math.sqrt(cal["mu"]**2/kh); target = Fraction.from_float(cal["mu"])**2
        while Fraction.from_float(scale)**2*Fraction.from_float(kh) > target: scale = math.nextafter(scale,0.)
        for _ in range(64):
            V = raw*scale; actual = float(np.nextafter(2*np.max(ad.squared_norm_bounds(V)[1]),np.inf))
            if Fraction.from_float(actual) <= target: break
            scale = math.nextafter(scale,0.)
        else: raise ArithmeticError("analytic Gaussian outward calibration")
        tm = bf.time_factors(V,t); need(tm["k"] == 240, "all 240 thin modes")
        orth = float(np.max(np.abs(tm["U"].T@tm["U"]-np.eye(240))))
        need(orth < 1e-10, "time projection orthogonality"); save(out/"time.npz",Vbar=V,**tm)
    protocol = dict(status="PUBLIC_PROTOCOL_FROZEN",run_sha256=cfg["run_sha256"],N=N,T=T,beta=0.,epsilon=.5,delta=1e-6,
        keys={**{k:v.tolist() for k,v in sets.items()},"identity":None},candidates=list(IDS),public_objective="0.99 Design128 J + 0.01 Uniform512 J",
        budgets_mib=[64,128,256,4096],calibration=cal,global_scale=scale,raw_kappa2_upper=kh,scaled_kappa2_upper=actual,
        old_Vbar_sha256=V_SHA,Vbar_sha256=ash(V),p_sha256=P_SHA,w_sha256=W_SHA,p_operation=operation,
        map_seeds=[z.tolist() for z in seeds],rho_layers=rl.tolist(),U_orthogonality_max_abs=orth,all_thin_modes=240,
        mu_min=float(tm["mu"].min()),mu_max=float(tm["mu"].max()),reference_tolerances=dict(max_abs=1e-8,relative_fro=1e-10,zero_reference="exact"),
        cohort_roles=dict(Design128="0.99 selection weight",Uniform512="coverage-design; 0.01 selection weight",Mixture512="fixed evaluation; no selection weight",Stratified512="fixed public strata; no selection weight"),
        design128_nonempty=True,pair_contrast_distinct=pair_distinct,counts_hash_verified_after_design_freeze=True,
        query_counts=[128,512,512,512],stratum_counts=[88,88,84,84,84,84],stratum_widths=[1,7,30,90],
        stratum_seed=2026112801,stratum_support_rule="original smoothed p > min(p)",stratum_population_sizes=[len(v) for v in pools],
        sources=cfg["sources"],inputs=inp,versions=dict(numpy=np.__version__,scipy=scipy.__version__,pyarrow=pyarrow.__version__,mpmath=mpmath.__version__),
        privacy_unit="per-alternative fixed-public-time key replacement; alternatives are offline comparisons",
        artifact_sha256={n:sha(out/n) for n in ("primitives.npz","queries.npz","time.npz")})
    pp = out/"protocol.json"
    if pp.exists(): need(read(pp) == protocol, "resume changed frozen public protocol")
    else: write(pp,protocol)
    return {"status":"PUBLIC_PROTOCOL_FROZEN"}, [out/n for n in ("protocol.json","primitives.npz","queries.npz","time.npz")]
def load_time(p):
    tm = arrays(p)
    for n in ("T","s","t","k"): tm[n] = int(tm[n].item())
    for a in tm.values():
        if isinstance(a,np.ndarray): a.flags.writeable = False
    return tm
def load_bf(p):
    import basis_free_ieee_v78 as bf, bf_preparation_v403 as oldprep
    oldprep.NP,oldprep.N,oldprep.T = np,N,T
    with np.load(p,allow_pickle=False) as z:
        tm = dict(T=int(z["T"].item()),k=int(z["k"].item()),mu=z["mu"],prefix=z["prefix"])
        for a in (tm["mu"],tm["prefix"]): a.flags.writeable = False
        dec = oldprep.restore_bf(bf,z,z["p"],z["w"],z["totals"],tm,z["group"],True)
        return dec,tm,z["queries"],z["contrasts"]
def save_bf(p,dec,rows):
    import bf_preparation_v403 as oldprep
    names = ("p","w","totals","mu","prefix","group")
    a = {n:getattr(dec,n) for n in names}; a.update(T=np.int64(T),k=np.int64(dec.k),queries=rows[:128])
    coef = np.zeros((128,8)); j = np.arange(8); coef[2*j,j]=1.; coef[2*j+1,j]=-1.; a["contrasts"]=coef
    for n in oldprep.EXTRA_ARRAYS: a["bf_"+n] = getattr(dec,n)
    for n in oldprep.SCALAR_INT: a["bf_"+n] = np.int64(getattr(dec,n))
    for n in oldprep.SCALAR_FLOAT: a["bf_"+n] = np.float64(getattr(dec,n))
    a.update(bf_cached=np.bool_(True),bf_Gs=dec.Gs,bf_Qs=dec.Qs); save(p,**a)
    restored,_,_,_ = load_bf(p); return oldprep.exact_state(dec,restored)
def inventory(*roots):
    seen=set(); payload=metadata=0; foreign=[]
    def walk(x):
        nonlocal payload,metadata
        if id(x) in seen: return
        seen.add(id(x))
        if isinstance(x,np.ndarray):
            metadata += sys.getsizeof(x)-(int(x.nbytes) if x.flags.owndata else 0)
            if x.flags.owndata: payload += int(x.nbytes)
            elif isinstance(x.base,np.ndarray): walk(x.base)
            else: foreign.append(type(x.base).__name__)
        else:
            metadata += sys.getsizeof(x)
            if isinstance(x,dict):
                for k,v in x.items(): walk(k); walk(v)
            elif isinstance(x,(list,tuple,set,frozenset)):
                for v in x: walk(v)
            elif hasattr(x,"__dict__"): walk(vars(x))
    for x in roots: walk(x)
    return dict(array_payload_bytes=payload,python_metadata_bytes=metadata,foreign_backing_types=foreign)
