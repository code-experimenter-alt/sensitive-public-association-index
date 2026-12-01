#!/usr/bin/env python3
"""Attach original-cohort accuracy to already selected and qualified policies.

This reads immutable summaries only; it performs no new scientific experiment.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import signal
import time

DEADLINE = 1795847389.9161437
SOURCES = {
    "results/taxi_core_e05_v78/result.json": "541533fc2e716c9765ba3c0a2afaac5a9e9e771e5443854fef33c9731ee9d563",
    "results/hdmm_common_e0p5_v89/result.json": "bf3ebef7ba3f71a5e61c4833ca162d84f38e4f082d29d90c15d61a5ea51d81ea",
}
COHORTS = {"public128": 128, "uniform512": 512, "mixture512": 512}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path, expected):
    raw = Path(path).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "input SHA changed: " + str(path))
    return json.loads(raw)


def close(left, right):
    return abs(left - right) <= 1e-10 * max(1., abs(left), abs(right))


def main(args):
    started = time.time()
    require(started < DEADLINE - 10, "original experiment cutoff reached")
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("bounded summary join")))
    signal.alarm(max(1, min(120, int(DEADLINE - started - 10))))
    root, out = args.root.resolve(strict=True), args.out.resolve()
    qualified = read(args.qualified_result, args.qualified_sha)
    require(qualified["status"] == "COMPLETE_POLICY_AND_FRESH_QUALIFICATION"
            and qualified["global_deadline_epoch"] == DEADLINE, "fresh qualification not complete")
    source_rows = []
    for relative, digest in SOURCES.items():
        doc = read(root / relative, digest)
        require(doc["status"] == "COMPLETE_CONDITIONAL_EVALUATION" and doc["epsilon"] == .5, "original conditional source incomplete")
        source_rows.extend(doc["summary"])
    indexed = {(row["id"], row["cohort"]): row for row in source_rows}
    require(len(source_rows) == len(indexed) == 36, "all twelve layouts and three original cohorts required")
    ids = {row["id"] for row in source_rows}
    require(len(ids) == 12 and set(indexed) == {(mid, cohort) for mid in ids for cohort in COHORTS}, "original cohort inventory mismatch")
    for row in source_rows:
        require(row["queries"] == COHORTS[row["cohort"]] and row["epsilon"] == .5 and not row["numeric_negative"], "original cohort metadata mismatch")
        for key in ("conditional_mse", "squared_bias", "noise_variance", "public_J"):
            require(math.isfinite(row[key]) and row[key] >= 0, "invalid original metric")
        require(close(row["conditional_mse"], row["squared_bias"] + row["noise_variance"]), "original MSE decomposition mismatch")
    rows = []
    for source_row in qualified["policy_rows"]:
        row = dict(source_row); mid = row["measurement_id"]
        if mid is not None:
            require(close(row["J_public128"], indexed[(mid, "public128")]["public_J"])
                    and close(row["J_uniform512"], indexed[(mid, "uniform512")]["public_J"]), "selected public scores and original accuracy refer to different estimators")
        for cohort in COHORTS:
            for name in ("conditional_mse", "squared_bias", "noise_variance"):
                row["original_" + cohort + "_" + name] = None if mid is None else indexed[(mid, cohort)][name]
        rows.append(row)
    out.mkdir(parents=True, exist_ok=False)
    with (out / "policy_table_complete.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    result = dict(status="COMPLETE_COVERAGE_POLICY_SUMMARY", qualified_result_sha256=args.qualified_sha,
        selection_freeze_sha256=qualified["selection_freeze_sha256"], original_accuracy_sources=SOURCES,
        policy_rows=rows, all_original_cohort_summaries=source_rows, scientific_experiments_added=0,
        calibration="original sufficient-zCDP Gaussian and original pure-epsilon Laplace",
        original_vs_fresh_labels_preserved=True, old_results_modified=False, global_deadline_epoch=DEADLINE,
        elapsed_seconds=time.time() - started)
    with (out / "result.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False); stream.write("\n")
    signal.alarm(0)
    print(json.dumps(dict(status=result["status"], policy_rows=rows)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--qualified-result", type=Path, required=True)
    parser.add_argument("--qualified-sha", required=True)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
