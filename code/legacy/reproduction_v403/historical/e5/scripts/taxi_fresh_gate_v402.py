#!/usr/bin/env python3
"""Qualify only missing selected Taxi plans on existing fresh public batches.

The immutable v175 module supplies only its inventory and blocked Generic
helpers. Its old worker, supervisor and historical clock are never called or
modified. This new bounded task retains the current original experiment cutoff.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import resource
import signal
import socket
import subprocess
import sys
import time
import tracemalloc
import traceback

DEADLINE = 1795847389.9161437
MAX_SECONDS = 900
WORKER_SECONDS = 30
HOST = "aitopatom-0372"
RESERVE = 262144
SOURCE_PINS = {
    "public_physical_plan_gate_v175.py": "c27291723489339b96a8412b24dca208d110215a1950b8cbdc6f646baa90bd28",
    "e2e5_taxi_v85.py": "a20f0f96bd43459e2e71b0255a32bb3fdc7d18598705ad15ebe881fa48e12baf",
    "basis_free_ieee_v78.py": "61b7a5ec5a4134b0da44470325e0b1121e75fc0e5604cc13496e920f72447020",
    "public_interval_runtime_guard_draft.py": "bdda04ac16b70e8becb1ff40c35a44ec8722f8d5687963204932fc763054513e",
    "core_experiment_v78.py": "12c149eefb49e0b5acc6dd34e601b6daab660c0fa9a2b1036280170c63d46dc1",
    "legacy_private_index.py": "183894443938b4ae15cbb909167bf0bbfd0c15623808b20f64cd1bd96a899d0f",
}
MEASUREMENTS_SHA = "1a62b64f7086ec3c39909b0f7c1793e76b9bf0e65f67ef45e816f89c4ffbc1fc"
QUERIES_SHA = "f774cde7642f06705d15f4da5247ef85b19d3c846f9b2e8ffcaebd28dc0400ed"
RESULT_SHA = "1f4ff2f531208ef04d0813830ab1dab9614910816a41e7a50b2edc2f033fc042"
OLD_SELECTION_SHA = "f79f4dd7a962c84a326ac0aa4300be63b32a79e58bf74a55176fb70b06e5a2c7"
OLD_SERVICE_SHA = "7537774e557aef3145aebc319b8dc76596dacacce985d9e56342c7b4057d6459"
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
           "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(limit=DEADLINE, reserve=10):
    if time.time() >= min(DEADLINE, limit) - reserve:
        raise TimeoutError("current original experiment cutoff or local task cap")


def alarm(*_):
    raise TimeoutError("bounded fresh qualification")


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        # Match v175's 64 KiB hash buffer inside the measured cold trace.
        for data in iter(lambda: stream.read(65536), b""):
            check(); h.update(data)
    return h.hexdigest()


def pinned_json(path, digest):
    data = Path(path).read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, "hash changed: " + str(path))
    return json.loads(data)


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False); stream.write("\n")


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def setup(root, cpu):
    require(socket.gethostname() == HOST, "new charges must use the same native host as the original qualification")
    require(cpu in os.sched_getaffinity(0), "requested CPU unavailable")
    os.sched_setaffinity(0, {cpu})
    for name in THREADS:
        os.environ[name] = "1"
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    src = root / "work/repro/src"
    for name, digest in SOURCE_PINS.items():
        require(sha(src / name) == digest, "execution source changed: " + name)
    return src


def worker(args):
    spec = pinned_json(args.spec, args.spec_sha)
    limit = min(float(spec["deadline_epoch"]), DEADLINE)
    check(limit)
    signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, max(.001, limit - time.time()))
    root, cpu = Path(spec["root"]), int(spec["cpu"])
    src = setup(root, cpu)
    require("numpy" not in sys.modules, "E2 must import before NumPy")
    sys.path.insert(0, str(src))
    e2 = load_module(src / "e2e5_taxi_v85.py", "coverage_gate_e2")
    import numpy as np
    bf = load_module(src / "basis_free_ieee_v78.py", "coverage_gate_bf")
    gate = load_module(src / "public_physical_plan_gate_v175.py", "coverage_gate_helpers")
    guard = load_module(src / "public_interval_runtime_guard_draft.py", "coverage_gate_guard")
    gate.NP = np
    runtime = guard.runtime_guard()
    require(np.__version__ == "2.3.5", "same NumPy runtime required")
    out = Path(spec["out"]); out.mkdir(exist_ok=False)
    block = int(spec["block_rows"])
    require(block in (1, 8, 32, 128), "unfrozen block")
    before = gate.rss()
    tracemalloc.start()
    require(sha(spec["bundle"]) == spec["bundle_sha256"], "fresh public bundle changed")
    with np.load(spec["bundle"], allow_pickle=False) as z:
        p, w, totals = z["p"], z["w"], z["totals"]
        tm = dict(T=int(z["T"].item()), k=int(z["k"].item()), mu=z["mu"], prefix=z["prefix"])
        selected = None if bool(z["identity"].item()) else z["selected"]
        group, Z, rows, coef = z["actual_group"], z["Z"], z["queries"], z["contrasts"]
        require(rows.shape == (128, 3) and coef.shape == (128, 8) and not np.count_nonzero(Z),
                "original public-zero complete-service contract required")
        if spec["backend"] == "BF":
            dec = bf.BFDecoder(p, w, tm, totals, selected=selected, cache=bool(spec["cache"]))
        else:
            require(spec["backend"] == "Generic", "unknown backend")
            cls = gate.blocked_generic_class(e2); dec = cls.__new__(cls)
            dec.p, dec.w, dec.totals = p, w, totals
            dec.T, dec.k, dec.mu, dec.prefix = tm["T"], tm["k"], tm["mu"], tm["prefix"]
            dec.identity, dec.group, dec.m = selected is None, group, int(Z.shape[0])
            dec.basis, dec.alpha = z["generic_basis"], z["generic_alpha"]
            dec.cross = None if dec.identity else z["generic_cross"]
            dec.state, dec.block_rows = None, block
            require(dec.basis.shape == (dec.m, dec.m) and dec.alpha.shape == (dec.m,), "complete Generic key basis required")
        require(np.array_equal(dec.group, group), "group map changed")
        dec.load_projected(Z)
        q = dec.queries(*rows.T)
    del z, p, w, totals, tm, selected, group, Z, rows
    outputs = {"answers": dec.answers(q)}
    outputs["full_cov"] = dec.full_cov(q, block_rows=block) if spec["backend"] == "BF" else dec.full_cov(q)
    contrasts = dec.contrasts(q, coef)
    outputs["contrast_variance"], outputs["contrast_covariance"] = contrasts["variance"], contrasts["covariance"]
    del contrasts
    shapes = dict(answers=(128,), full_cov=(128, 128), contrast_variance=(8,), contrast_covariance=(8, 8))
    require(all(outputs[k].shape == shape and np.isfinite(outputs[k]).all() for k, shape in shapes.items()), "invalid complete outputs")
    with (out / "outputs.npz").open("xb") as stream:
        np.savez(stream, **outputs)
    current, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    inv = gate.inventory(dec, q, coef, outputs)
    represented = inv["array_payload_bytes"] + inv["python_metadata_bytes"]
    require(not inv["foreign_backing_types"], "unaccounted foreign array backing")
    charge = max(represented, peak) + RESERVE
    # Numerical checks occur after the original cold-service measurement boundary.
    contracted = coef.T @ outputs["full_cov"] @ coef
    direct = outputs["contrast_covariance"]
    abs_error = float(np.max(np.abs(contracted - direct)))
    rel_error = float(np.linalg.norm(contracted - direct) / max(1., np.linalg.norm(contracted)))
    require(abs_error <= 1e-8 and rel_error <= 1e-10, "direct/full contrast mismatch")
    require(np.allclose(outputs["contrast_variance"], np.diag(direct), rtol=1e-10, atol=1e-8), "contrast diagonal mismatch")
    variance_mean = float(np.mean(np.diag(outputs["full_cov"])))
    report = dict(status="MEASURED_PUBLIC_SERVICE", id=spec["id"], measurement_id=spec["measurement_id"],
        physical_plan_id=spec["physical_plan_id"], batch=spec["batch"], backend=spec["backend"],
        cache=spec["cache"], block_rows=block, q=128, r=8, public_state="zero",
        charged_peak_bytes=charge, inventory=inv, represented_live_bytes=represented,
        allocator_traced_current_bytes=current, allocator_traced_peak_bytes=peak, native_reserve_bytes=RESERVE,
        budget_metric="max(reachable_array_plus_metadata,scoped_tracemalloc_peak)+native_reserve", strict_less=True,
        all_requested_outputs_resident_through_serialization=True, cold_loading_through_serialization_in_trace=True,
        generic_key_svd_preparation_is_separate=True, bf_mode_cache_construction_in_cold_trace=True,
        process_rss_after_imports_bytes=before, process_rss_end_bytes=gate.rss(),
        process_lifetime_rss_peak_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        process_peak_includes_post_measurement_numeric_checks=True,
        direct_full_max_abs=abs_error, direct_full_relative_frobenius=rel_error, noise_variance_mean=variance_mean,
        input_bundle_sha256=spec["bundle_sha256"], outputs_sha256=sha(out / "outputs.npz"),
        selection_freeze_sha256=spec["selection_freeze_sha256"], source_sha256=SOURCE_PINS,
        driver_sha256=sha(__file__), host=socket.gethostname(), cpu=cpu, threads=1, runtime_guard=runtime,
        global_deadline_epoch=DEADLINE, instrumented_timings_are_not_latency_results=True,
        protected_counts_read=False, new_accuracy_computation=False)
    check(limit); write_json(out / "report.json", report)
    signal.setitimer(signal.ITIMER_REAL, 0.)


def supervise(args):
    start = time.time()
    limit = min(DEADLINE - 20, start + args.max_seconds)
    check(limit, 30)
    signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, max(.001, limit - time.time()))
    root, analysis, out = args.root.resolve(strict=True), args.reanalysis.resolve(strict=True), args.out.resolve()
    setup(root, args.cpu)
    requests = json.loads((analysis / "fresh_probe_requests.json").read_bytes())
    freeze_sha = sha(analysis / "selection_freeze.json")
    freeze = pinned_json(analysis / "selection_freeze.json", requests["selection_freeze_sha256"])
    require(requests["global_deadline_epoch"] == freeze["original_deadline_epoch"] == DEADLINE, "different current deadline")
    require(requests["source_gate_sha256"] == SOURCE_PINS["public_physical_plan_gate_v175.py"], "different gate source")
    queries = pinned_json(root / "results/fresh_batches_r221/fresh_queries.json", QUERIES_SHA)
    measured = pinned_json(root / "results/physical_plan_v175/measurements.json", MEASUREMENTS_SHA)["rows"]
    by_plan = {r["physical_plan_id"]: r for r in measured}
    tasks = requests["tasks"]
    require(len(tasks) <= 216 and len({r["id"] for r in tasks}) == len(tasks), "unbounded or duplicate probe requests")
    selected = {r["selected"]["physical_plan_id"] for r in freeze["choices"] if r["selected"] is not None}
    for task in tasks:
        require(task["physical_plan_id"] in selected and task["physical_plan_id"] in by_plan, "probe was not selected publicly")
        require(task["batch"] in queries and task["id"] == task["physical_plan_id"] + "__" + task["batch"], "invalid task id/batch")
        original = by_plan[task["physical_plan_id"]]
        require(all(task[k] == original[k] for k in ("measurement_id", "backend", "block_rows", "cache")), "probe configuration changed")
        require(task["source_bundle_sha256"] == original["input_bundle_sha256"], "original bundle pin mismatch")
        require(task["source_spec"] == "results/physical_plan_v175/specs/" + task["physical_plan_id"] + ".json", "unexpected source spec")
    out.mkdir(parents=True, exist_ok=False)
    for name in ("bundles", "specs", "workers", "logs"):
        (out / name).mkdir()
    protocol = dict(status="SELECTED_FRESH_SERVICE_PROTOCOL_FROZEN", tasks=tasks, selection_freeze_sha256=freeze_sha,
        requests_sha256=sha(analysis / "fresh_probe_requests.json"), fresh_query_sha256=QUERIES_SHA,
        source_sha256=SOURCE_PINS, driver_sha256=sha(__file__), max_seconds=args.max_seconds,
        worker_seconds=WORKER_SECONDS, global_deadline_epoch=DEADLINE, node_deadline_epoch=limit,
        generic_key_svd_preparation_is_separate=True, cold_bf_cache_construction_charged=True,
        warm_timings_reused_unchanged=True, new_fits=0, new_private_releases=0, protected_counts_read=False,
        old_source_files_modified=False, cpu=args.cpu, host=socket.gethostname(), threads=1)
    write_json(out / "protocol.json", protocol)
    import numpy as np
    bundle_cache, reports = {}, []
    try:
        for task in tasks:
            check(limit, 40)
            pid, tid = task["physical_plan_id"], task["id"]
            if pid not in bundle_cache:
                old_spec = json.loads((root / task["source_spec"]).read_bytes())
                old_bundle = Path(old_spec["bundle"]).resolve(strict=True)
                require(root in old_bundle.parents, "original bundle outside project")
                require(old_spec["bundle_sha256"] == task["source_bundle_sha256"] and sha(old_bundle) == task["source_bundle_sha256"], "original bundle changed")
                require(all(old_spec[k] == task[k] for k in ("measurement_id", "physical_plan_id", "backend", "block_rows", "cache")), "original spec changed")
                with np.load(old_bundle, allow_pickle=False) as z:
                    arrays = {k: z[k] for k in z.files}
                bundle_cache[pid] = arrays
            arrays = dict(bundle_cache[pid]); arrays["queries"] = np.asarray(queries[task["batch"]], dtype=np.int64)
            bundle = out / "bundles" / (tid + ".npz")
            with bundle.open("xb") as stream:
                np.savez(stream, **arrays)
            cap = min(WORKER_SECONDS, int(limit - time.time() - 20))
            require(cap >= 5, "insufficient remaining worker time")
            spec = dict(task, root=str(root), cpu=args.cpu, out=str(out / "workers" / tid),
                bundle=str(bundle), bundle_sha256=sha(bundle), deadline_epoch=min(limit - 10, time.time() + cap),
                selection_freeze_sha256=freeze_sha)
            spec_path = out / "specs" / (tid + ".json"); write_json(spec_path, spec)
            command = [sys.executable, "-B", str(Path(__file__).resolve()), "worker", "--spec", str(spec_path), "--spec-sha", sha(spec_path)]
            with (out / "logs" / (tid + ".stdout")).open("xb") as stdout, (out / "logs" / (tid + ".stderr")).open("xb") as stderr:
                run = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=cap + 5)
            report_path = out / "workers" / tid / "report.json"
            require(run.returncode == 0 and report_path.is_file(), "fresh worker failed: " + tid)
            report = json.loads(report_path.read_bytes())
            require(report["status"] == "MEASURED_PUBLIC_SERVICE" and report["id"] == tid
                    and report["input_bundle_sha256"] == spec["bundle_sha256"], "fresh worker result mismatch")
            report["report_sha256"] = sha(report_path); reports.append(report)
            print(json.dumps(dict(phase="FRESH_QUALIFIED", id=tid, charged_peak_bytes=report["charged_peak_bytes"], completed=len(reports))), flush=True)
        # Accuracy remains the immutable old result; only service eligibility is new.
        old_result = pinned_json(root / "results/fresh_batches_r221/result.json", RESULT_SHA)
        original_variance = {(r["id"], r["batch"]): r["variance"] for r in old_result["summary"]}
        for report in reports:
            expected = original_variance[(report["measurement_id"], report["batch"])]
            error = abs(report["noise_variance_mean"] - expected)
            require(error <= 1e-8 and error / max(1., abs(expected)) <= 1e-10, "fresh covariance differs from original estimator")
        old_selection = pinned_json(root / "results/fresh_batches_r221/selected_before_queries.json", OLD_SELECTION_SHA)
        old_service = pinned_json(root / "results/fresh_batches_r221/fresh_service.json", OLD_SERVICE_SHA)
        old_plans = {c["id"]: c["physical_plan_id"] for c in old_selection["choices"]}
        old_gates = {r["id"]: r for r in old_service}
        new_gates = {(r["physical_plan_id"], r["batch"]): r for r in reports}
        reanalysis = json.loads((analysis / "result.json").read_bytes())
        require(reanalysis["selection_freeze_sha256"] == freeze_sha, "reanalysis refers to another public selection")
        rows = []
        for original in reanalysis["policy_rows"]:
            row = dict(original)
            if row["physical_plan_id"] is None:
                row.update(fresh_service_status="NO_FEASIBLE_DESIGN_PLAN", fresh_max_charge_bytes=None, fresh_verified_batches=0)
            else:
                charges = []
                for batch in queries:
                    new = new_gates.get((row["physical_plan_id"], batch))
                    if new is not None:
                        charges.append(new["charged_peak_bytes"])
                    else:
                        require(old_plans.get(row["measurement_id"]) == row["physical_plan_id"], "missing exact-plan fresh qualification")
                        old = old_gates[row["measurement_id"] + "__" + batch]
                        require(old["status"] == "MEASURED_PUBLIC_SERVICE", "old qualification incomplete")
                        charges.append(old["charge"])
                require(len(charges) == 9, "nine separate q128 qualifications required")
                row.update(fresh_service_status="PASS_ALL_NINE" if max(charges) < row["budget_mib"] * 2**20 else "FAIL_BUDGET",
                           fresh_max_charge_bytes=max(charges), fresh_verified_batches=9)
            rows.append(row)
        with (out / "policy_table_qualified.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
        result = dict(status="COMPLETE_POLICY_AND_FRESH_QUALIFICATION", selection_freeze_sha256=freeze_sha,
            policy_rows=rows, fresh_reports=reports, reused_old_fresh_service_sha256=OLD_SERVICE_SHA,
            accuracy_result_sha256=RESULT_SHA, accuracy_recomputed=False, fresh_batch_queries=128,
            fresh_batches=9, old_sources_modified=False, global_deadline_epoch=DEADLINE, elapsed_seconds=time.time() - start)
        check(limit); write_json(out / "result.json", result)
        print(json.dumps(dict(status=result["status"], new_probes=len(reports), policy_rows=rows)), flush=True)
    except BaseException as exc:
        if not (out / "result.json").exists():
            write_json(out / "result.json", dict(status="INCOMPLETE_FRESH_QUALIFICATION", error=repr(exc),
                traceback=traceback.format_exc(), fresh_reports=reports, expected_tasks=len(tasks),
                global_deadline_epoch=DEADLINE, elapsed_seconds=time.time() - start))
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0.)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--root", type=Path, required=True)
    run_parser.add_argument("--reanalysis", type=Path, required=True)
    run_parser.add_argument("--out", type=Path, required=True)
    run_parser.add_argument("--cpu", type=int, required=True)
    run_parser.add_argument("--max-seconds", type=int, default=600)
    worker_parser = sub.add_parser("worker")
    worker_parser.add_argument("--spec", type=Path, required=True)
    worker_parser.add_argument("--spec-sha", required=True)
    args = parser.parse_args()
    if args.action == "worker":
        worker(args)
    else:
        require(0 < args.max_seconds <= MAX_SECONDS, "max-seconds must be in 1..900")
        supervise(args)
