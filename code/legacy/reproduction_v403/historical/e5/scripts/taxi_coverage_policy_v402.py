#!/usr/bin/env python3
"""Bounded reanalysis of frozen Taxi policy, coverage, and fresh-query results.

Web-side planning draft. Execute only through the authorized native runner.
No fitting, decoder execution, new noise, or protected-count access occurs.
All policy choices are sealed before reading any conditional-error summaries.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import signal
import statistics
import time

DEADLINE = 1795847389.9161437
MAX_SECONDS = 300
ALPHAS = (0.0, 0.01)
BUDGETS_MIB = (2, 3, 4, 8)
POLICIES = ("TunedBF", "TunedGeneric", "Combined")
COHORTS = ("design_keys_new_intervals", "unseen_uniform", "unseen_mixture")
SEEDS = (202611271, 202611272, 202611273)
BASE_IDS = tuple(k + "_" + s for k in ("Identity", "ExactTime", "HashTime8", "HashTime64")
                 for s in ("identity", "Sother"))
IDS = BASE_IDS + tuple("HDMM_" + k + "_" + s for k in ("gaussian", "laplace")
                       for s in ("identity", "Sother"))
PINS = {
    "results/physical_plan_v175/measurements.json": "1a62b64f7086ec3c39909b0f7c1793e76b9bf0e65f67ef45e816f89c4ffbc1fc",
    "results/joint_plan_latency_r234/timing.json": "08c520fa976488a6518b5d7c79ff81c697c44b82aa33c1e5f488b99acc2852ba",
    "results/fresh_batches_r221/selected_before_queries.json": "f79f4dd7a962c84a326ac0aa4300be63b32a79e58bf74a55176fb70b06e5a2c7",
    "results/fresh_batches_r221/public_design.json": "9fedee5d9985ca2ced87a82dd57df30895db68022bb36ebf68d442e515df7043",
    "results/fresh_batches_r221/fresh_service.json": "7537774e557aef3145aebc319b8dc76596dacacce985d9e56342c7b4057d6459",
    "results/fresh_batches_r221/fresh_queries.json": "f774cde7642f06705d15f4da5247ef85b19d3c846f9b2e8ffcaebd28dc0400ed",
    "results/fresh_batches_r221/protocol.json": "888841562791e0f620dbb1498a8060316321d8ccd4e86289d35f3fb00e3d6fcb",
    "results/fresh_batches_r221/result.json": "1f4ff2f531208ef04d0813830ab1dab9614910816a41e7a50b2edc2f033fc042",
}
GATE_SHA = "c27291723489339b96a8412b24dca208d110215a1950b8cbdc6f646baa90bd28"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check():
    if time.time() >= DEADLINE - 10:
        raise TimeoutError("original experiment deadline reached")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def read_json(root, relative):
    check()
    data = (root / relative).read_bytes()
    require(sha_bytes(data) == PINS[relative], "source hash changed: " + relative)
    return json.loads(data)


def finite(value, label):
    require(not isinstance(value, bool), "boolean quantity: " + label)
    value = float(value)
    require(math.isfinite(value) and value >= 0, "invalid quantity: " + label)
    return value


def close(left, right):
    return abs(left - right) <= 1e-10 * max(1.0, abs(left), abs(right))


def run(root, out):
    start = time.time()
    check()
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("bounded reanalysis")))
    signal.alarm(max(1, min(MAX_SECONDS, int(DEADLINE - start - 10))))
    require(root.is_dir() and not out.exists(), "root must exist and output must be fresh")

    # These three files contain public scores, public service charges and timing only.
    measured_doc = read_json(root, "results/physical_plan_v175/measurements.json")
    timing_doc = read_json(root, "results/joint_plan_latency_r234/timing.json")
    old_selection = read_json(root, "results/fresh_batches_r221/selected_before_queries.json")
    require(old_selection["public_only"] is True, "source scores are not public")
    scores = {r["id"]: r for r in old_selection["scores"]}
    require(len(old_selection["scores"]) == 12 and set(scores) == set(IDS), "twelve public score rows required")
    for mid, row in scores.items():
        require(set(row["J"]) == {"public128", "uniform512", "mixture512"}, "public cohorts changed")
        for name, value in row["J"].items():
            finite(value, mid + "/" + name)
    measured, timings = measured_doc["rows"], timing_doc["rows"]
    require(measured_doc["expected"] == 144 and len(measured) == 144, "144 cold plans required")
    require(timing_doc["status"] == "COMPLETE" and len(timings) == 144, "144 warm plans required")
    require(timing_doc["repetitions"] == 7 and timing_doc["warmup"] == 1 and timing_doc["BLAS_threads"] == 1,
            "original timing protocol changed")
    by_plan = {r["physical_plan_id"]: r for r in measured}
    by_time = {r["id"]: r for r in timings}
    require(len(by_plan) == 144 and set(by_plan) == set(by_time), "cold/warm plan identities differ")
    configurations = set()
    for pid, row in by_plan.items():
        mid, timing = row["measurement_id"], by_time[pid]
        require(mid in scores and row["status"] == "MEASURED_PUBLIC_SERVICE", "unmeasured layout/plan")
        require(row["q"] == 128 and row["r"] == 8 and row["native_reserve_bytes"] == 262144,
                "complete-service dimensions or allowance changed")
        require(row["strict_less"] and row["all_requested_outputs_resident_through_serialization"]
                and row["cold_loading_through_serialization_in_trace"]
                and not row["inventory"]["foreign_backing_types"], "different cold qualification contract")
        require(row["charged_peak_bytes"] > 0 and close(row["public_J"], scores[mid]["J"]["public128"]),
                "public objective/charge mismatch")
        require(timing["measurement"] == mid and all(timing[k] == row[k] for k in ("backend", "block_rows", "cache")),
                "warm/cold configuration mismatch")
        samples = [finite(v, pid + "/time") for v in timing["samples"]]
        require(len(samples) == 7 and close(statistics.median(samples), timing["median_seconds"]), "warm median mismatch")
        configurations.add((mid, row["backend"], row["cache"], row["block_rows"]))
    expected = {(mid, "Generic", None, b) for mid in IDS for b in (1, 8, 32, 128)}
    expected |= {(mid, "BF", cache, b) for mid in IDS for cache in (False, True) for b in (1, 8, 32, 128)}
    require(configurations == expected, "physical-plan family changed")

    choices = []
    for alpha in ALPHAS:
        for budget in BUDGETS_MIB:
            for policy in POLICIES:
                eligible = [r for r in measured if r["charged_peak_bytes"] < budget * 2**20
                            and (policy == "Combined" or r["backend"] == ("BF" if policy == "TunedBF" else "Generic"))]
                record = dict(alpha=alpha, budget_mib=budget, policy=policy, feasible_plan_count=len(eligible),
                              feasible_layouts=sorted({r["measurement_id"] for r in eligible}), selected=None)
                if eligible:
                    mids = {r["measurement_id"] for r in eligible}
                    objective = lambda mid: (1.0 - alpha) * scores[mid]["J"]["public128"] + alpha * scores[mid]["J"]["uniform512"]
                    mid = min(mids, key=lambda name: (objective(name), name))
                    # Time chooses execution only; it never substitutes for the statistical objective.
                    best = min((r for r in eligible if r["measurement_id"] == mid),
                               key=lambda r: (by_time[r["physical_plan_id"]]["median_seconds"],
                                              r["charged_peak_bytes"], r["physical_plan_id"]))
                    record["selected"] = dict(measurement_id=mid, physical_plan_id=best["physical_plan_id"],
                        backend=best["backend"], cache=best["cache"], block_rows=best["block_rows"],
                        charged_peak_bytes=best["charged_peak_bytes"], J_alpha=objective(mid),
                        J_public128=scores[mid]["J"]["public128"], J_uniform512=scores[mid]["J"]["uniform512"],
                        warm_seconds=by_time[best["physical_plan_id"]]["median_seconds"])
                choices.append(record)
    out.mkdir(parents=True, exist_ok=False)
    freeze = dict(status="PUBLIC_COVERAGE_POLICY_SELECTION_FROZEN", epsilon=0.5,
        gaussian_calibration="original sufficient-zCDP", laplace_calibration="unchanged pure epsilon-DP",
        alpha_grid=list(ALPHAS), budget_grid_mib=list(BUDGETS_MIB), policies=list(POLICIES),
        objective="(1-alpha)*mean Public128 J + alpha*mean Uniform512 J",
        layout_tie_rule="minimum (J_alpha, measurement_id)",
        execution_tie_rule="within selected feasible layout: warm median, charge, physical_plan_id",
        sources=PINS, source_gate_sha256=GATE_SHA, script_sha256=sha_bytes(Path(__file__).read_bytes()),
        original_deadline_epoch=DEADLINE, reanalysis_max_seconds=MAX_SECONDS,
        fresh_error_read=False, protected_counts_read=False, certificate_extended=False,
        reuse_disclosure="Reanalysis of existing public designs and previously evaluated frozen fresh batches; no new held-out cohort is claimed.",
        public_scores=list(scores.values()), choices=choices)
    write_json(out / "selection_freeze.json", freeze)
    freeze_sha = sha_bytes((out / "selection_freeze.json").read_bytes())
    print(json.dumps(dict(phase="PUBLIC_SELECTION_FROZEN", sha256=freeze_sha, choices=choices)), flush=True)

    # All accuracy access follows the immutable public selection above.
    public_design = read_json(root, "results/fresh_batches_r221/public_design.json")
    protocol = read_json(root, "results/fresh_batches_r221/protocol.json")
    queries = read_json(root, "results/fresh_batches_r221/fresh_queries.json")
    service = read_json(root, "results/fresh_batches_r221/fresh_service.json")
    result = read_json(root, "results/fresh_batches_r221/result.json")
    require(result["status"] == "COMPLETE_FRESH_BATCH_EVALUATION" and result["batches"] == 9
            and result["queries"] == 1152 and result["public_design_sha"] == PINS["results/fresh_batches_r221/public_design.json"],
            "fresh result incomplete or linked to another design")
    require(protocol["seeds"] == list(SEEDS) and protocol["cohorts"] == list(COHORTS), "fresh cohort protocol changed")
    expected_batches = {cohort + "_" + str(seed) for cohort in COHORTS for seed in SEEDS}
    require(set(queries) == expected_batches and public_design["fresh_queries_sha"] == PINS["results/fresh_batches_r221/fresh_queries.json"],
            "fresh batch inventory/hash mismatch")
    seen = set()
    for batch, rows in queries.items():
        require(len(rows) == 128 and all(len(q) == 3 for q in rows), "fresh batch dimensions")
        require(all(sum(q[2] - q[1] == length for q in rows) == 32 for length in (1, 7, 30, 90)), "fresh interval balance")
        for q in rows:
            require(all(type(x) is int for x in q) and 0 <= q[0] < 266 and 0 <= q[1] <= q[2] <= 365,
                    "fresh query outside public domain")
            require(tuple(q) not in seen, "duplicate fresh query")
            seen.add(tuple(q))
    require(public_design["scores"] == old_selection["scores"] and public_design["choices"] == old_selection["choices"],
            "old public selection changed after fresh queries")
    require(service == public_design["gates"] == result["gates"] and len(service) == 36, "original fresh qualification mismatch")
    old_plans = {c["id"]: c["physical_plan_id"] for c in old_selection["choices"]}
    old_gates = {r["id"]: r for r in service}
    summaries = result["summary"]
    indexed = {(r["id"], r["batch"]): r for r in summaries}
    require(len(summaries) == len(indexed) == 108 and set(indexed) == {(mid, batch) for mid in IDS for batch in expected_batches},
            "all twelve-by-nine fresh results must remain present")
    for (mid, batch), row in indexed.items():
        require(row["cohort"] == batch.rsplit("_", 1)[0], "fresh cohort mismatch")
        mse, bias, variance = [finite(row[k], mid + "/" + k) for k in ("mse", "bias2", "variance")]
        require(close(mse, bias + variance), "fresh MSE decomposition mismatch")

    rows, tasks = [], {}
    for choice in choices:
        row = {k: choice[k] for k in ("alpha", "budget_mib", "policy")}
        selected = choice["selected"]
        row.update(selected or dict(measurement_id=None, physical_plan_id=None, backend=None, cache=None,
                                   block_rows=None, charged_peak_bytes=None, J_alpha=None, J_public128=None,
                                   J_uniform512=None, warm_seconds=None))
        gate_rows = []
        for cohort in COHORTS:
            values = [] if selected is None else [indexed[(selected["measurement_id"], cohort + "_" + str(seed))] for seed in SEEDS]
            for field in ("mse", "bias2", "variance"):
                row[cohort + "_" + field] = math.fsum(v[field] for v in values) / 3 if values else None
            row[cohort + "_mse_seed_min"] = min(v["mse"] for v in values) if values else None
            row[cohort + "_mse_seed_max"] = max(v["mse"] for v in values) if values else None
        if selected is None:
            row["fresh_service_status"] = "NO_FEASIBLE_DESIGN_PLAN"
        else:
            mid, pid = selected["measurement_id"], selected["physical_plan_id"]
            for batch in sorted(expected_batches):
                old_gate = old_gates.get(mid + "__" + batch) if old_plans.get(mid) == pid else None
                if old_gate is not None:
                    require(old_gate["status"] == "MEASURED_PUBLIC_SERVICE", "old fresh gate incomplete")
                    gate_rows.append(old_gate)
                else:
                    tid = pid + "__" + batch
                    task = tasks.setdefault(tid, dict(id=tid, measurement_id=mid, physical_plan_id=pid, batch=batch,
                        backend=selected["backend"], cache=selected["cache"], block_rows=selected["block_rows"],
                        source_spec="results/physical_plan_v175/specs/" + pid + ".json",
                        source_bundle_sha256=by_plan[pid]["input_bundle_sha256"],
                        budgets_mib=[], public_J=selected["J_public128"]))
                    if choice["budget_mib"] not in task["budgets_mib"]:
                        task["budgets_mib"].append(choice["budget_mib"])
            row["fresh_service_status"] = ("NEW_PROBES_REQUIRED" if len(gate_rows) != 9 else
                "PASS_ALL_NINE" if all(g["charge"] < choice["budget_mib"] * 2**20 for g in gate_rows) else "FAIL_BUDGET")
        rows.append(row)
    with (out / "policy_table.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    write_json(out / "fresh_probe_requests.json", dict(status="PUBLIC_FRESH_PROBE_REQUESTS", selection_freeze_sha256=freeze_sha,
        source_query_path="results/fresh_batches_r221/fresh_queries.json", source_query_sha256=PINS["results/fresh_batches_r221/fresh_queries.json"],
        source_gate_sha256=GATE_SHA, tasks=list(tasks.values()), global_deadline_epoch=DEADLINE,
        probe_contract="Unchanged cold loading through serialization; q128 answers, full covariance, eight contrast variances/covariance; strict charge<budget."))
    write_json(out / "all_public_plan_rows.json", dict(measurements=measured, timings=timings, scores=list(scores.values())))
    final = dict(status="COMPLETE_REANALYSIS_FRESH_QUALIFICATION_PENDING" if tasks else "COMPLETE_REANALYSIS",
        selection_freeze_sha256=freeze_sha, policy_rows=rows, all_fresh_summaries=summaries,
        source_results_preserved=True, fresh_queries=1152, source_fresh_layouts=12, source_fresh_batch_rows=108,
        new_probe_count=len(tasks), scientific_refits=0, protected_count_reads=0, covariance_recomputations=0,
        elapsed_seconds=time.time() - start, global_deadline_epoch=DEADLINE)
    check(); write_json(out / "result.json", final)
    signal.alarm(0)
    print(json.dumps(dict(status=final["status"], new_probe_count=len(tasks), policy_rows=rows)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.out.resolve())
