#!/usr/bin/env python3
"""Bounded paired scaling; fresh workers and one active call at a time."""
import argparse, hashlib, json, os, selectors, signal, subprocess
import sys, time, traceback
from pathlib import Path

SOURCE = {
"src/basis_free_ieee_v78.py":
"61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020",
"src/core_experiment_v78.py":
"12c149eefb49e0b5acc6dd34e601b6daab660c0fa9a2b1036280170c63d46dc1",
"src/legacy_private_index.py":
"183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f",
"drivers/implicit_pcg.py":
"bccded1083730991ea8378cf7f0e82f559694b3d1dd36491130ab039f91c4e97"}
PRIOR = "040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f"
PAIRS = [[4096,128], [4096,2048], [16384,2048], [65536,128]]
INTERFACES = ["answers", "contrasts", "covariance"]

def sha(path):
  h = hashlib.sha256()
  with Path(path).open("rb") as f:
    for chunk in iter(lambda: f.read(1048576), b""):
      h.update(chunk)
  return h.hexdigest()

def write(path, obj):
  path = Path(path)
  tmp = path.with_suffix(path.suffix+".tmp")
  tmp.write_text(json.dumps(obj, indent=2, allow_nan=False)+"\n")
  tmp.replace(path)

def stop(p):
  if p.poll() is not None:
    return
  for sig in (signal.SIGTERM, signal.SIGKILL):
    try:
      os.killpg(p.pid, sig)
    except ProcessLookupError:
      return
    try:
      p.wait(timeout=2)
      return
    except subprocess.TimeoutExpired:
      pass

def receive(p, seconds, deadline):
  end = time.monotonic()+min(seconds, deadline-time.time())
  data = bytearray()
  with selectors.DefaultSelector() as sel:
    sel.register(p.stdout, selectors.EVENT_READ)
    while not data.endswith(b"\n"):
      left = end-time.monotonic()
      if left <= 0 or not sel.select(left):
        raise TimeoutError("worker response deadline")
      chunk = os.read(p.stdout.fileno(), 65536)
      if not chunk:
        raise RuntimeError("worker stdout closed; inspect stderr")
      data.extend(chunk)
      if len(data) > 1048576:
        raise ValueError("oversized worker response")
  return json.loads(data)

def main():
  ap = argparse.ArgumentParser()
  for name in ("root", "prior", "out"):
    ap.add_argument("--"+name, required=True, type=Path)
  ap.add_argument("--deadline", required=True, type=float)
  ap.add_argument("--cpu", required=True, type=int)
  ap.add_argument("--pair-index", required=True, type=int, choices=range(len(PAIRS)))
  ap.add_argument("--campaign-start", required=True, type=float)
  a = ap.parse_args()
  assert a.pair_index == 2
  assert a.deadline == 1795884169.1739998
  assert 1795840969.1739998 <= a.campaign_start <= time.time()
  for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[key] = "1"
  assert a.cpu in os.sched_getaffinity(0)
  os.sched_setaffinity(0, {a.cpu})
  for rel, expected in SOURCE.items():
    assert sha(a.root/rel) == expected, rel
  assert sha(a.prior) == PRIOR and time.time() < min(a.deadline, a.campaign_start+9000)
  a.out.mkdir(parents=True, exist_ok=False)
  start = time.time()
  names = ("scaling_worker_r3.py", "scaling_supervise_r3.py")
  P = dict(root=str(a.root.resolve()), prior=str(a.prior.resolve()),
    prior_sha256=PRIOR, source_sha256=SOURCE,
    driver_sha256={n: sha(a.root/"drivers"/n) for n in names},
    pairs=[PAIRS[a.pair_index]], catalog_pairs=PAIRS, catalog_pair_index=a.pair_index,
    interfaces=INTERFACES, cpu=a.cpu, threads=1,
    start_epoch=start, global_start_epoch=1795840969.1739998,
    global_deadline_epoch=a.deadline, campaign_start_epoch=a.campaign_start,
    family_kind="response_wait_follow_on_pair2",
    parent_campaign_start_epoch=1795859810.1158576,
    parent_campaign_deadline_epoch=1795865210.1158576,
    deadline_epoch=min(a.deadline, a.campaign_start+9000), family_cap_seconds=9000,
    call_cap_seconds=1200, ablation_case_cap_seconds=3600,
    warmups=1, repetitions=5, query_seed=2026112803,
    contrast_seed=2026112804, projected_state_seed=1934, block_rows=128,
    calibration="original epsilon=.5 sufficient-zCDP HashTime8",
    data_scope="Zipf(1.1), identity keys, synthetic projected public state",
    order="two backends alternate; ablation uses all six permutations",
    tolerance={"strict":"max_abs<=1e-8 AND true relative Frobenius<=1e-10",
      "mean":"abs_i<=1e-8+gamma*(2*abs(prior_i)+s_this_i+s_ref_i); "
         "true relative<=1e-10; gamma=(2k+2)u/(1-(2k+2)u); u=eps/2",
      "s":"sum_j abs(time_weight_j * mode_response_j)",
      "diagnostic_only":"mean-prior; cross-backend contrast_mean",
      "unit_floor":False},
    rss_scope="each worker separately; pre-diagnostic lifetime peak includes setup/service")
  pp = a.out/"protocol.json"
  write(pp, P)
  ph = sha(pp)
  checks, diagnostics, reports, live, active = [], [], [], {}, {}
  journal = (a.out/"events.jsonl").open("x")
  def expired(*_):
    raise TimeoutError("study deadline")
  def get(p, seconds, deadline, command=None):
    write(a.out/"status.json", dict(status="RUNNING", **active,
      completed_workers=len(reports), deadline_epoch=P["deadline_epoch"]))
    if command is not None:
      p.stdin.write((json.dumps(command)+"\n").encode())
      p.stdin.flush()
    r = receive(p, seconds, deadline)
    journal.write(json.dumps(dict(epoch=time.time(), active=active, response=r),
                allow_nan=False)+"\n")
    journal.flush()
    return r
  def compare(x, y, label, bound=1e-8, required=True):
    assert x.shape == y.shape and np.isfinite(x).all() and np.isfinite(y).all()
    delta = x-y
    absolute = float(np.max(np.abs(delta)))
    norm, error = float(np.linalg.norm(y)), float(np.linalg.norm(delta))
    relative = error/norm if norm else (0. if error == 0 else None)
    ok = bool(np.all(np.abs(delta) <= bound)) and relative is not None and relative <= 1e-10
    (checks if required else diagnostics).append(dict(label=label,
      max_abs=absolute, relative_fro=relative, reference_norm=norm, ok=ok,
      absolute_limit_min=float(np.min(bound)), absolute_limit_max=float(np.max(bound))))
    if required and not ok:
      raise ArithmeticError("numerical disagreement: "+label)
  def mean_bound(x, y, k):
    u = np.finfo(np.float64).eps/2
    gamma = (2*k+2)*u/(1-(2*k+2)*u)
    return 1e-8+gamma*(2*np.abs(y["prior_mean"])+
             x["mode_absolute_sum"]+y["mode_absolute_sum"])
  def load(stem):
    r = json.loads((a.out/(stem+".json")).read_text())
    assert r["status"] == "COMPLETE" and r["protocol_sha256"] == ph
    assert sha(a.out/(stem+".npz")) == r["output_sha256"]
    with np.load(a.out/(stem+".npz"), allow_pickle=False) as z:
      return r, {k: np.array(z[k], copy=True) for k in z.files}
  try:
    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, max(1e-6, P["deadline_epoch"]-time.time()))
    import numpy as np
    for pair_index, (N, Q) in enumerate(PAIRS):
      if pair_index != a.pair_index:
        continue
      cases, fingerprint = {}, None
      for interface_index, interface in enumerate(INTERFACES):
        backends = ["BF", "ImplicitPCG"]
        ablation = (N,Q,interface) == (4096,2048,"covariance")
        if ablation:
          backends.append("Explicit")
        deadline = min(P["deadline_epoch"],
               time.time()+3600 if ablation else P["deadline_epoch"])
        live, handles, ready = {}, {}, {}
        try:
          for backend in backends:
            stem = f"n{N}_q{Q}_{backend}_{interface}"
            active = dict(N=N,Q=Q,interface=interface,backend=backend,phase="prepare")
            handles[backend] = (a.out/(stem+".stderr.log")).open("x")
            cmd = [sys.executable, "-I", "-B",
              str(a.root/"drivers/scaling_worker_r3.py"),
              str(pp), ph, str(N), str(Q), backend, interface]
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE,
              stdout=subprocess.PIPE, stderr=handles[backend],
              bufsize=0, start_new_session=True)
            live[backend] = p
            ready[backend] = get(p, 600, deadline)
            assert ready[backend]["status"] == "READY" and ready[backend]["id"] == stem
          ref = ready["BF"]["input_sha256"]
          assert all(r["input_sha256"] == ref for r in ready.values())
          if fingerprint is None:
            fingerprint = ref
          assert ref == fingerprint
          k = ready["BF"]["k"]
          assert all(r["k"] == k and r["m"] == N for r in ready.values())
          orders = []
          for rep in range(-1, 5):
            if len(backends) == 2:
              order = backends[::-1] if (rep+pair_index+interface_index)%2 else backends[:]
            else:
              permutations = ((0,1,2),(1,2,0),(2,0,1),(2,1,0),(1,0,2),(0,2,1))
              order = [backends[i] for i in permutations[rep+1]]
            orders.append(dict(round=rep, backends=order))
            for backend in order:
              active = dict(N=N,Q=Q,interface=interface,backend=backend,phase="serve",round=rep)
              r = get(live[backend],1200,deadline,dict(op="serve",round=rep))
              assert r["status"] == "SERVED" and r["round"] == rep
          for backend in backends:
            active = dict(N=N,Q=Q,interface=interface,backend=backend,phase="finish")
            r = get(live[backend],120,deadline,dict(op="finish"))
            assert r["status"] == "COMPLETE"
            live[backend].wait(timeout=5)
            assert live[backend].returncode == 0
            stem = f"n{N}_q{Q}_{backend}_{interface}"
            record, arrays = load(stem)
            record["execution_orders"] = orders
            reports.append(record)
            cases[(backend,interface)] = arrays
          ref = cases[("BF",interface)]
          for backend in backends[1:]:
            other = cases[(backend,interface)]
            for key in ref:
              label = f"n{N}_q{Q}/{backend}/{interface}/{key}"
              if key in ("rows","coefficients","prior_mean"):
                assert np.array_equal(ref[key],other[key]), label
              elif key == "mode_absolute_sum":
                continue
              elif key == "mean":
                compare(other[key],ref[key],label,mean_bound(other,ref,k))
              else:
                compare(other[key],ref[key],label,
                  required=key not in ("subtractive_residual","contrast_mean"))
        finally:
          for p in live.values():
            stop(p)
            p.stdin.close()
            p.stdout.close()
          for f in handles.values():
            f.close()
          live = {}
      for backend in ("BF","ImplicitPCG"):
        answer, full, direct = [cases[(backend,i)] for i in ("answers","covariance","contrasts")]
        for other in (full,direct):
          for key in ("rows","coefficients","prior_mean"):
            assert np.array_equal(answer[key],other[key])
          compare(other["mean"],answer["mean"],f"{N}/{Q}/{backend}/means",
              mean_bound(other,answer,k))
          compare(other["residual_mean"],answer["residual_mean"],
              f"{N}/{Q}/{backend}/residuals")
        C, A = full["covariance"], direct["coefficients"]
        compare(C,C.T,f"{N}/{Q}/{backend}/symmetry")
        compare(direct["covariance"],A.T@C@A,f"{N}/{Q}/{backend}/direct_vs_full")
        compare(direct["variance"],np.diag(direct["covariance"]),f"{N}/{Q}/{backend}/diagonal")
        compare(direct["contrast_mean"],A.T@full["mean"],f"{N}/{Q}/{backend}/contrast_mean")
        scale = float(np.max(np.abs(C)))
        assert np.min(np.diag(C)) >= -1e-10*scale
        assert np.min(np.diag(A.T@C@A)) >= -1e-10*scale
      if ("Explicit","covariance") in cases:
        e = cases[("Explicit","covariance")]
        A = e["coefficients"]
        compare(A.T@e["covariance"]@A,cases[("BF","contrasts")]["covariance"],
            "explicit/full_to_direct")
      write(a.out/f"verified_n{N}_q{Q}.json",
        dict(status="VERIFIED",N=N,Q=Q,checks=checks,protocol_sha256=ph))
      del cases
    result = dict(status="COMPLETE",protocol_sha256=ph,reports=reports,
      checks=checks,diagnostics=diagnostics,elapsed_seconds=time.time()-start)
    write(a.out/"result.json",result)
    write(a.out/"status.json",dict(status="COMPLETE",workers=len(reports),
                   elapsed_seconds=result["elapsed_seconds"]))
  except BaseException as e:
    signal.setitimer(signal.ITIMER_REAL,0)
    write(a.out/"status.json",dict(status="FAILED",error=repr(e),active=active,
      traceback=traceback.format_exc(),completed_workers=len(reports),
      checks=checks,diagnostics=diagnostics,protocol_sha256=ph,epoch=time.time()))
    raise
  finally:
    signal.setitimer(signal.ITIMER_REAL,0)
    for p in live.values():
      stop(p)
    journal.close()

if __name__ == "__main__":
  main()
