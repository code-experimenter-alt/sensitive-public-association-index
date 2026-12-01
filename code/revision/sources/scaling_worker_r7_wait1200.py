#!/usr/bin/env python3
"""Isolated worker for the paired public scaling study."""
import hashlib, json, os, resource, signal, sys, time, traceback
from pathlib import Path

PRIOR_SHA = "040c7724076782816b3968f9846c49cde9157abe3e710798fd55dabd53d1ff7f"
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
     "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS")

def sha(path):
  h = hashlib.sha256()
  with Path(path).open("rb") as f:
    for chunk in iter(lambda: f.read(1048576), b""):
      h.update(chunk)
  return h.hexdigest()

def write(path, obj):
  path = Path(path)
  tmp = path.with_suffix(path.suffix + ".tmp")
  tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
  tmp.replace(path)

def rss():
  for line in Path("/proc/self/status").read_text().splitlines():
    if line.startswith("VmRSS:"):
      return int(line.split()[1]) * 1024
  raise RuntimeError("VmRSS unavailable")

def hwm():
  return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024

def emit(obj):
  print(json.dumps(obj, allow_nan=False), flush=True)

def array_sha(np, value):
  value = np.ascontiguousarray(value)
  h = hashlib.sha256()
  h.update(str(value.dtype).encode())
  h.update(json.dumps(list(value.shape), separators=(",", ":")).encode())
  h.update(memoryview(value).cast("B"))
  return h.hexdigest()

def array_payload(np, values):
  owners = {}
  for value in values:
    if isinstance(value, np.ndarray):
      base = value
      while isinstance(base.base, np.ndarray):
        base = base.base
      owners[id(base)] = int(base.nbytes)
  return sum(owners.values())

def residual(np, dec, q, backend):
  """Untimed residual and absolute mode sum."""
  out, scale = np.zeros(q["n"]), np.zeros(q["n"])
  if backend == "ImplicitPCG":
    for lo in range(0, q["n"], 128):
      hi = min(lo+128, q["n"])
      nu = (dec.prefix[:, q["r"][lo:hi]] -
         dec.prefix[:, q["l"][lo:hi]]).T
      terms = dec.state[q["x"][lo:hi]] * nu
      out[lo:hi], scale[lo:hi] = terms.sum(1), np.abs(terms).sum(1)
  else:
    for j in range(dec.k):
      t, u, _ = dec._rows(j, q)
      term = dec._nu(j, q) * (
        t * dec.Z[q["group"], j] + u @ dec.small[:, j])
      out += term
      scale += np.abs(term)
  assert np.isfinite(out).all() and np.isfinite(scale).all()
  return out, scale

def explicit_cov(np, dec, rows):
  """Explicit coefficient Gram ablation."""
  keys, inverse = np.unique(rows[:, 0], return_inverse=True)
  zero = np.zeros(len(keys), dtype=np.int64)
  uq = dec.queries(keys, zero, zero)
  output = np.zeros((len(rows), len(rows)), dtype=np.float64)
  for j, mu in enumerate(dec.mu):
    _, B = dec._ab(float(mu))
    G, _ = dec._constants(j)
    t, u, _ = dec._rows(j, uq)
    coefficients = (u @ G) @ B.T
    coefficients[np.arange(len(keys)), uq["group"]] += t
    gram = np.empty((len(keys), len(keys)), dtype=np.float64)
    for lo in range(0, len(keys), 128):
      hi = min(lo + 128, len(keys))
      gram[lo:hi] = coefficients[lo:hi] @ coefficients.T
    nu = dec.prefix[j, rows[:, 2]] - dec.prefix[j, rows[:, 1]]
    for lo in range(0, len(rows), 128):
      hi = min(lo + 128, len(rows))
      block = gram[np.ix_(inverse[lo:hi], inverse)]
      block *= nu[lo:hi, None]
      block *= nu[None, :]
      output[lo:hi] += block
    del block, nu, gram, coefficients, B
  return output

def worker():
  protocol_path = Path(sys.argv[1])
  protocol_sha, N, Q, backend, interface = sys.argv[2:]
  N, Q = int(N), int(Q)
  assert sha(protocol_path) == protocol_sha
  P = json.loads(protocol_path.read_text())
  root, out = Path(P["root"]), protocol_path.parent
  stem = f"n{N}_q{Q}_{backend}_{interface}"
  assert [N, Q] in P["pairs"] and interface in P["interfaces"]
  allowed = ["BF", "ImplicitPCG"]
  if (N, Q, interface) == (4096, 2048, "covariance"):
    allowed.append("Explicit")
  assert backend in allowed
  for key in THREADS:
    os.environ[key] = "1"
  assert P["cpu"] in os.sched_getaffinity(0)
  os.sched_setaffinity(0, {P["cpu"]})
  def expired(signum, frame):
    raise TimeoutError("worker deadline")
  signal.signal(signal.SIGALRM, expired)
  def arm(seconds):
    left = min(float(seconds), P["deadline_epoch"] - time.time())
    if left <= 0:
      raise TimeoutError("family deadline")
    signal.setitimer(signal.ITIMER_REAL, left)
  arm(600)
  start = time.time()
  phases = {}
  def stage(name, function):
    before, t0 = rss(), time.perf_counter()
    result = function()
    phases[name] = dict(seconds=time.perf_counter()-t0,
              rss_before_bytes=before, rss_after_bytes=rss())
    return result
  for rel, expected in P["source_sha256"].items():
    assert sha(root / rel) == expected, rel
  for name, expected in P["driver_sha256"].items():
    assert sha(root / "drivers" / name) == expected, name
  assert sha(P["prior"]) == PRIOR_SHA
  sys.path[:0] = [str(root / "src"), str(root / "drivers")]
  np, bf, core, old, pcg = stage("imports", lambda: [
    __import__(name) for name in ("numpy", "basis_free_ieee_v78",
    "core_experiment_v78", "legacy_private_index", "implicit_pcg")])
  assert (pcg.RTOL, pcg.MAX_ITERATIONS, pcg.BLOCK_ROWS) == (2e-13, 32, 128)
  def inputs():
    with np.load(P["prior"], allow_pickle=False) as z:
      g, totals = [np.array(z[k], copy=True) for k in
            ("g", "public_time_totals")]
    assert g.shape == totals.shape == (368,)
    p = np.power(np.arange(1, N+1, dtype=np.float64), -1.1)
    p /= p.sum(dtype=np.float64)
    w = np.sqrt(p)
    rng = np.random.Generator(np.random.PCG64(2026112803))
    rows = []
    for i in range(2048):
      key = int(rng.integers(N)) if (i//4)%2 == 0 else int(
        rng.choice(N, p=p/p.sum()))
      length = (1, 7, 30, 90)[i % 4]
      lo = int(rng.integers(0, 366-length))
      rows.append((key, lo, lo+length))
    rows = np.asarray(rows[:Q], dtype=np.int64)
    coef = np.random.Generator(np.random.PCG64(2026112804)).choice(
      np.asarray([-1., 1.]), size=(2048, 8))[:Q].copy()
    coef /= np.sqrt(np.sum(coef*coef, axis=0))[None, :]
    return p, w, g, totals, rows, coef
  p, w, g, totals, rows, coef = stage("public_inputs", inputs)
  V, layout = stage("time_operator", lambda: core.time_layout(
    "HashTime8", .5, old))
  tm = stage("time_preparation", lambda: bf.time_factors(V, g))
  tp = np.r_[0., np.cumsum(totals)]
  make = lambda: (pcg.ImplicitPCG(p, w, tm, tp, None)
          if backend == "ImplicitPCG"
          else bf.BFDecoder(p, w, tm, tp, selected=None, cache=True))
  dec = stage("decoder_constructor", make)
  Z = stage("projected_build", lambda: np.random.Generator(
    np.random.PCG64(1934)).standard_normal((N, tm["k"])))
  arrays = dict(p=p, w=w, g=g, totals=totals, V=V, prefix=tm["prefix"],
         projection=tm["Bproj"], mu=tm["mu"], rows=rows, coefficients=coef, Z=Z)
  fingerprints = {k: array_sha(np, v) for k, v in arrays.items()}
  stage("projected_load", lambda: dec.load_projected(Z))
  assert all(array_sha(np, v) == fingerprints[k] for k, v in arrays.items())
  del arrays, Z
  report = dict(status="READY", id=stem, N=N, Q=Q, backend=backend,
    interface=interface, pid=os.getpid(), host=os.uname().nodename,
    cpu=P["cpu"], threads=1, start_epoch=start, phases=phases,
    python=sys.version, numpy=np.__version__, architecture=os.uname().machine,
    input_sha256=fingerprints, protocol_sha256=protocol_sha,
    unique_fine_keys=int(np.unique(rows[:, 0]).size), m=dec.m, k=dec.k,
    prepared_rss_bytes=rss(), prepared_array_payload_bytes=array_payload(
      np, list(vars(dec).values()) + list(tm.values()) +
      [p, w, g, totals, V, tp, rows, coef]),
    array_payload_scope="reachable NumPy buffers, not total RSS")
  emit(report)
  def serve():
    q = dec.queries(*rows.T)
    result = dict(mean=dec.answers(q))
    if interface == "covariance":
      result["covariance"] = (explicit_cov(np, dec, rows)
        if backend == "Explicit" else dec.full_cov(q, block_rows=128))
    elif interface == "contrasts":
      result.update(dec.contrasts(q, coef))
      result["contrast_mean"] = coef.T @ result["mean"]
    return q, result
  expected = {"mean": (Q,)}
  if interface == "covariance":
    expected["covariance"] = (Q, Q)
  elif interface == "contrasts":
    expected.update(covariance=(8, 8), variance=(8,), contrast_mean=(8,))
  samples, value, next_round = [], None, -1
  arm(P["deadline_epoch"] - time.time())
  for line in sys.stdin:
    request = json.loads(line)
    if request["op"] == "serve":
      assert request["round"] == next_round and next_round < 5
      arm(1200)
      value = None
      before, t0 = rss(), time.perf_counter()
      value = serve()
      elapsed = time.perf_counter() - t0
      assert {k: v.shape for k, v in value[1].items()} == expected
      assert all(np.isfinite(v).all() for v in value[1].values())
      record = dict(round=next_round, seconds=elapsed,
        rss_before_bytes=before, rss_after_bytes=rss(),
        solver_service_cumulative=dict(dec.service_statistics)
          if backend == "ImplicitPCG" else None)
      samples.append(record)
      next_round += 1
      arm(P["deadline_epoch"] - time.time())
      emit(dict(status="SERVED", **record))
    elif request["op"] == "finish":
      assert next_round == 5 and value is not None
      q, result = value
      report["pre_diagnostic_lifetime_peak_rss_bytes"] = hwm()
      report["pre_diagnostic_rss_bytes"] = rss()
      shapes = {k: list(v.shape) for k, v in result.items()}
      residual_mean, mode_absolute_sum = stage("residual_diagnostic",
        lambda: residual(np, dec, q, backend))
      prior_mean = p[rows[:, 0]] * (tp[rows[:, 2]]-tp[rows[:, 1]])
      stage("serialization", lambda: np.savez(out / (stem+".npz"),
        **result, prior_mean=prior_mean, residual_mean=residual_mean,
        mode_absolute_sum=mode_absolute_sum,
        subtractive_residual=result["mean"]-prior_mean,
        coefficients=coef, rows=rows))
      timed = [x["seconds"] for x in samples if x["round"] >= 0]
      report.update(status="COMPLETE", warmups=1, repetitions=5,
        calls=samples, samples_seconds=timed,
        median_seconds=float(np.median(timed)),
        min_seconds=min(timed), max_seconds=max(timed),
        output_shapes=shapes, output_sha256=sha(out/(stem+".npz")),
        process_lifetime_peak_rss_bytes=hwm(),
        wall_seconds=time.time()-start,
        solver_statistics=dec.solver_statistics()
          if backend == "ImplicitPCG" else None,
        timing_scope="queries plus requested outputs; excludes I/O",
        rss_scope="individual snapshots (not phase peaks); pre_diagnostic "
             "lifetime peak includes preparation/service; final includes I/O")
      write(out/(stem+".json"), report)
      emit(dict(status="COMPLETE", file=stem+".json"))
      return
    else:
      raise ValueError("unknown supervisor request")
  raise RuntimeError("supervisor input closed before finish")

if __name__ == "__main__":
  try:
    worker()
  except BaseException:
    traceback.print_exc()
    sys.exit(1)
