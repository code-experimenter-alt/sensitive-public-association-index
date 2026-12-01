#!/usr/bin/env python3
"""Summarize all existing Gowalla rows by fixed-index key coverage.

Manifest: {"runs":[{"label":"uniform_keys"|"graph_weighted_keys",
"relative_directory":"results/...", "protocol_sha256":"...",
"public_design_sha256":"...", "result_sha256":"..."}, ...]}.
All sixteen old alternatives are preserved. No decoder or new experiment runs.
"""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import signal
import time

DEADLINE = 1795847389.9161437
MAX_SECONDS = 300
KINDS = ("Identity", "ExactTime", "HashTime8", "HashTime64")
REFERENCES = ("graph", "uniform")
COHORTS = {"public128": 128, "uniform512": 512, "mixture512": 512}
IDS = {reference + "_" + kind for reference in REFERENCES for kind in KINDS}
DESIGN_QUERY_PINS = {
    "uniform_keys": "1a77ae2215dbfc78e48f82fbb18e1323cbdb43bcede8669799cd3159fc33bd9b",
    "graph_weighted_keys": "fa1cbb2361c8b4fb66dbdd5ff9f9f80366052235ffad4e89a97a9f8c849979b4",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check():
    if time.time() >= DEADLINE - 10:
        raise TimeoutError("current original experiment cutoff")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def pinned_bytes(path, digest):
    check()
    data = Path(path).read_bytes()
    require(sha_bytes(data) == digest, "source SHA changed: " + str(path))
    return data


def pinned_json(path, digest):
    return json.loads(pinned_bytes(path, digest))


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False); stream.write("\n")


def average(values):
    return math.fsum(values) / len(values) if values else None


def close(left, right):
    return abs(left - right) <= 1e-10 * max(1., abs(left), abs(right))


def boolean(text):
    require(text in ("True", "False"), "invalid CSV boolean")
    return text == "True"


def summarize(rows, base):
    result = dict(base, queries=len(rows))
    for field in ("conditional_mse", "squared_bias", "noise_variance", "prior_squared_error", "public_J", "truth"):
        result[field] = average([row[field] for row in rows])
    result["nonzero_truth_fraction"] = average([float(row["truth"] != 0) for row in rows])
    prior, mse = result["prior_squared_error"], result["conditional_mse"]
    result["mse_over_prior"] = mse / prior if prior is not None and prior > 0 else None
    result["prior_relative_improvement"] = 1. - mse / prior if prior is not None and prior > 0 else None
    return result


def run(args):
    start = time.time(); check()
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("bounded Gowalla summary")))
    signal.alarm(max(1, min(MAX_SECONDS, int(DEADLINE - start - 10))))
    root, out = args.root.resolve(strict=True), args.out.resolve()
    manifest = pinned_json(args.manifest, args.manifest_sha)
    runs = manifest["runs"]
    require(len(runs) == 2 and {r["label"] for r in runs} == {"uniform_keys", "graph_weighted_keys"}, "both original workloads required")
    prepared = []
    for run_spec in runs:
        name = run_spec["relative_directory"]
        relative = PurePosixPath(name)
        require(not relative.is_absolute() and ".." not in relative.parts and str(relative) == name, "noncanonical run directory")
        directory = (root / name).resolve(strict=True)
        require(root in directory.parents, "source run outside native project")
        protocol = pinned_json(directory / "protocol.json", run_spec["protocol_sha256"])
        design = pinned_json(directory / "public_design.json", run_spec["public_design_sha256"])
        require(protocol["status"] == "FROZEN_PUBLIC_PROTOCOL" and design["status"] == "PUBLIC_DESIGN_FROZEN", "original public design not frozen")
        require(protocol["N"] == 1 << 20 and protocol["T"] == 733 and protocol["epsilon"] == .5
                and protocol["delta"] == 1e-6 and protocol["beta"] == 0., "original Gowalla model/calibration changed")
        require(protocol["cohorts"] == COHORTS and protocol["memory_budget_bytes"] == 16 * 2**20, "original workload/service budget changed")
        singletons = protocol["selected_keys"]
        require(len(singletons) == len(set(singletons)) == 8, "eight fixed singleton keys required")
        records = {row["id"]: row for row in design["records"]}
        choices = design["selected_by_reference"]
        require(len(design["records"]) == 8 and set(records) == IDS and set(choices) == set(REFERENCES), "eight original candidates required")
        require(all(choices[ref] in records and records[choices[ref]]["reference"] == ref for ref in REFERENCES), "reference selection mismatch")
        # The workload identity comes from frozen input metadata, never from errors.
        query_path = protocol["inputs"]["queries"]["public128"]["path"]
        require(protocol["inputs"]["queries"]["public128"]["sha256"] == DESIGN_QUERY_PINS[run_spec["label"]],
                "workload label does not match its frozen design query hash")
        prepared.append(dict(spec=run_spec, directory=directory, protocol=protocol, design=design,
                             records=records, choices=choices, singletons=set(singletons), public128_source=query_path))
    out.mkdir(parents=True, exist_ok=False)
    freeze = dict(status="ORIGINAL_GOWALLA_CHOICES_FROZEN", manifest_sha256=args.manifest_sha,
        script_sha256=sha_bytes(Path(__file__).read_bytes()), global_deadline_epoch=DEADLINE,
        new_model_selection=False, conditional_csv_read=False, protected_counts_read=False,
        stratification="For each fixed original index and cohort, all rows, key in the eight singleton keys, and key outside them.",
        prior_comparator="Same query and same reference, with no private release; prior_squared_error from the original CSV.",
        zero_truth_filtering=False, truth_support_statistics_are_descriptive=True,
        source_runs=[dict(**r["spec"], selected_by_reference=r["choices"], singleton_keys=sorted(r["singletons"]),
                         public128_query_source=r["public128_source"], candidate_ids=sorted(r["records"])) for r in prepared])
    write_json(out / "selection_freeze.json", freeze)
    freeze_sha = sha_bytes((out / "selection_freeze.json").read_bytes())

    summaries, source_index = [], []
    for prepared_run in prepared:
        spec, directory = prepared_run["spec"], prepared_run["directory"]
        result = pinned_json(directory / "result.json", spec["result_sha256"])
        require(result["status"] == "COMPLETE_FULLSCALE_CONDITIONAL_AND_COMPACT_SERVICE"
                and result["public_design_sha256"] == spec["public_design_sha256"]
                and result["selected_by_reference"] == prepared_run["choices"], "old result not complete or not linked to frozen choices")
        realized = {row["candidate"]: row for row in result["realized"]}
        old_summaries = {(row["candidate"], row["cohort"]): row for row in result["summaries"]}
        require(set(realized) == IDS and len(result["realized"]) == 8 and len(old_summaries) == 24, "old result inventory incomplete")
        query_signatures, prior_by_reference = {}, {}
        for candidate in sorted(IDS):
            reference = prepared_run["records"][candidate]["reference"]
            kind = prepared_run["records"][candidate]["kind"]
            path = directory / (candidate + "_conditional.csv")
            digest = realized[candidate]["conditional_csv_sha256"]
            raw = pinned_bytes(path, digest)
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8")))
            required = {"candidate", "reference", "kind", "cohort", "query_id", "key", "start", "stop", "truth",
                        "conditional_mse", "squared_bias", "noise_variance", "prior_squared_error", "public_J", "selected", "numeric_negative"}
            require(required <= set(reader.fieldnames or []), "conditional CSV schema incomplete")
            groups = {cohort: [] for cohort in COHORTS}
            for row in reader:
                if sum(map(len, groups.values())) % 128 == 0:
                    check()
                require(row["candidate"] == candidate and row["reference"] == reference and row["kind"] == kind, "CSV candidate identity mismatch")
                require(row["cohort"] in groups, "unknown query cohort")
                parsed = {field: int(row[field]) for field in ("query_id", "key", "start", "stop", "truth")}
                require(0 <= parsed["key"] < 1 << 20 and 0 <= parsed["start"] <= parsed["stop"] <= 733
                        and parsed["truth"] >= 0, "invalid source query/truth")
                for field in ("conditional_mse", "squared_bias", "noise_variance", "prior_squared_error", "public_J"):
                    value = float(row[field]); require(math.isfinite(value) and value >= 0, "invalid existing metric: " + field)
                    parsed[field] = value
                require(close(parsed["conditional_mse"], parsed["squared_bias"] + parsed["noise_variance"]), "row MSE decomposition mismatch")
                require(not boolean(row["numeric_negative"]), "source numeric issue requires explicit handling")
                require(boolean(row["selected"]) == (prepared_run["choices"][reference] == candidate), "CSV selection differs from frozen public choice")
                groups[row["cohort"]].append(parsed)
            require(sum(map(len, groups.values())) == 1152, "all original rows must be retained")
            for cohort, expected_count in COHORTS.items():
                values = groups[cohort]
                require(len(values) == expected_count and {v["query_id"] for v in values} == set(range(expected_count)), "query count/id mismatch")
                values.sort(key=lambda value: value["query_id"])
                signature = [(v["query_id"], v["key"], v["start"], v["stop"], v["truth"]) for v in values]
                if cohort in query_signatures:
                    require(signature == query_signatures[cohort], "comparators use different queries or truths")
                else:
                    query_signatures[cohort] = signature
                prior_key = (reference, cohort)
                prior_values = [v["prior_squared_error"] for v in values]
                if prior_key in prior_by_reference:
                    require(prior_values == prior_by_reference[prior_key], "same-reference prior changes across time layouts")
                else:
                    prior_by_reference[prior_key] = prior_values
                base = dict(workload=spec["label"], candidate=candidate, reference=reference, time_layout=kind,
                            cohort=cohort, selected=(prepared_run["choices"][reference] == candidate))
                overall = summarize(values, dict(base, key_coverage="all"))
                for field in ("conditional_mse", "squared_bias", "noise_variance", "prior_squared_error", "public_J"):
                    require(close(overall[field], old_summaries[(candidate, cohort)][field]), "aggregate differs from pinned original result")
                summaries.append(overall)
                for label, inside in (("singleton", True), ("other", False)):
                    subset = [v for v in values if (v["key"] in prepared_run["singletons"]) == inside]
                    summaries.append(summarize(subset, dict(base, key_coverage=label)))
            source_index.append(dict(workload=spec["label"], candidate=candidate, path=str(path), sha256=digest, rows=1152,
                public128_source=prepared_run["public128_source"], selected_keys=sorted(prepared_run["singletons"])))
    require(len(source_index) == 16 and len(summaries) == 144, "complete two-workload/16-candidate summary required")
    for name, rows in (("all_candidates_coverage.csv", summaries), ("selected_coverage.csv", [r for r in summaries if r["selected"]])):
        with (out / name).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(summaries[0])); writer.writeheader(); writer.writerows(rows)
    result = dict(status="COMPLETE_EXISTING_GOWALLA_COVERAGE_SUMMARY", selection_freeze_sha256=freeze_sha,
        source_rows=16 * 1152, source_index=source_index, all_candidate_summaries=summaries,
        selected_summaries=[r for r in summaries if r["selected"]], new_scientific_experiments=0,
        old_results_modified=False, new_private_data_access=False, filtered_queries=0,
        global_deadline_epoch=DEADLINE, elapsed_seconds=time.time() - start)
    check(); write_json(out / "result.json", result)
    signal.alarm(0)
    print(json.dumps(dict(status=result["status"], source_rows=result["source_rows"], selected_summaries=result["selected_summaries"])), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha", required=True)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())
