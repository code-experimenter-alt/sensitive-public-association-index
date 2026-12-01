# Package inventory and retained native artifacts

The three added logical prefixes `historical/bf_preparation/`, `historical/bf_policy_fresh/`, and `historical/final_revision_sources/` are stored losslessly in `historical_v403_records.zip`, with their complete original paths, sizes, hashes, and sources in `historical_v403_records_manifest.json`. Paths under these prefixes in the inventory below identify archive members. `extract-history` verifies the complete package and restores them at the same logical paths below fresh `OUT/history/`. All base v401 historical files remain ordinary, byte-identical files.

This is the assembly specification for a delivery whose complete file inventory is recorded in `PACKAGE_MANIFEST.json`. A specification is not a manifest: final file bytes, SHA-256 values, node locations, and result status must be read from the actual native files. `package_spec.json` records known source/input pins and required inventory fields without inventing hashes for files not yet copied.

## Main delivery layout

| Location | Required contents |
|---|---|
| `reproduction/` | `reproduce.py`, `requirements.txt`, `README.md`, this document, and `package_spec.json` |
| `drivers/` | The six exact original drivers listed in the README, plus unchanged `implicit_pcg.py` |
| `inputs/` | The complete frozen execution input tree described below, with its own `input_manifest.json` |
| `historical_v403_records.zip` | Every added BF preparation/policy record and the five final plotting source records; no controls, negative outcomes, logs, or original bytes are omitted |
| `historical_v403_records_manifest.json` | Exact logical member inventory, uncompressed sizes, SHA-256 values, native sources, and required result anchors |
| `historical/e2/{core,qs,rpp}/` | Original `protocol.json`, `public_design.json`, `result.json`, and relevant public decoder JSON metadata; retain all configurations and cohorts, with the collected launch record under `historical/e2/` |
| `historical/e3/{TaxiIdentity,TaxiGroup,Zipf4096}/` | Original protocol/result, all three `agreement_q*.json`, the executed source, and the original artifact index; retain per-cell JSON, status, logs, and receipts already collected |
| `historical/e4/Zipf4096/` | The actual executed source and module, protocol/result/status, all three agreement files, all 18 collected per-cell JSON reports, and the raw-output hash index |
| `historical/scaled/` | Protocol, runtime guard, public queries, public model scores, offline preparation, measurements, numerical agreement, canary, result, all 24 worker reports, the executed source, and the raw-output hash index; retain specs/logs/receipts already collected |
| `historical/public_covariance/` | The original raw result JSON linked to its exact driver pin; any collected execution receipt |
| `historical/e5/` | The original summary scripts, dependency/source records, selection freezes, qualified result records, all-row and selected-policy summaries/tables described below, and collected receipts |
| `historical/bf_preparation/` | Every explicitly supplied BF-preparation run's original protocol, preparation record, complete measurements, numerical agreement, result, per-cell reports, and diagnostic records; raw NPZ files are individually indexed |
| `historical/bf_policy_fresh/BF_policy_fresh_v403/` | The actual orchestrator source, all 240 candidates and 24 policy rows, 36/108 existing accuracy summaries, all 27 fixed-batch worker reports, complete protocol/specs/logs/CSV/certificate-scope record, and original-source hash links; all 135 raw NPZ files are individually indexed |
| `historical/public_coverage_v103/` | The complete original five-epsilon by five-alpha selection freeze and its verbatim 25-policy JSON/CSV summary |
| `historical/provenance/` | Original Taxi/Gowalla count metadata, both original public-freeze records, download and preprocessing receipts, full line-count/parse record, and source snapshot containing upstream repository origins/full commits |
| `historical/final_revision_sources/` | Explicitly supplied final text/figure scripts and source manifests, when added through `extra_native_files`; figure images and PDFs are not required |
| `AUGMENTATION_REPORT.json` | Base-package manifest identity, actual added/replaced files, BF run identities, input closure, node-artifact additions, and final byte accounting |
| `node_artifacts.json` | Actual host/path/size/SHA-256 records for every retained artifact omitted from this main package, plus its source/protocol link and regeneration recipe or explicit read-only historical scope |
| `PACKAGE_MANIFEST.json` | Every delivered payload file with canonical relative path, byte count, and SHA-256; excludes itself and the post-extraction delivery receipt |
| `DELIVERY_RECEIPT.json` | Receipt produced by the native delivery mechanism after extraction |

Keep copied historical records byte-for-byte intact. Do not replace raw records with a wrapper containing them while retaining the raw file's hash. For example, the native covariance result has SHA-256 `c32602d98de843422a1cc3609bcd8963ef0d9b1b7064c4a8308d3ea7367dbf04`; the separate planning receipt that embeds this result is a different file.

The delivered manifest states the actual collected scope. Complete aggregate results preserve every measured cell even when a duplicate per-cell report or diagnostic log was not collected. Missing stdout/stderr logs or launch specs do not prevent numerical-result verification when the fixed sources, inputs, complete results, protocols, and original-output hash links are present. This package does not claim that every historical diagnostic log is included.

## Complete execution input tree

All paths in this table are below `inputs/`. The complete input manifest is authoritative for exact directory names and file hashes; the wildcard notation below describes a family, not an executable path.

| Relative path | Inventory and purpose |
|---|---|
| `work/repro/src/basis_free_ieee_v78.py` | BF execution implementation |
| `work/repro/src/core_experiment_v78.py` | Original time strategies; use the actual `12c149…d46dc1` version |
| `work/repro/src/legacy_private_index.py` | Original calibration/strategy utilities |
| `work/repro/src/strong_baseline_adapter.py` | Frozen QS/RP+ adapter |
| `work/repro/src/e2e5_taxi_v85.py` | Generic factor-SVD implementation and shared helpers |
| `work/repro/src/public_interval_runtime_guard_draft.py` | Original public runtime guard required by scaled and BF preparation |
| `work/repro/src/public_physical_plan_gate_v175.py` | Original cold-service contract and helper definitions; scaled and BF preparation bind specified definitions without running its old supervisor |
| `work/repro/src/preprocess_public_freeze.py` | Original public128/uniform512 query generation |
| `results/taxi_core_e05_v78/public_prior.npz` | Frozen public Taxi prior and time inputs |
| `results/taxi_core_e05_v78/queries_1152.json` | Original three query cohorts |
| `results/taxi_core_e05_v78/public_design.json` | Original native memory-reserve/contract basis used by scaled |
| `work/repro/data/processed/taxi_2023_counts.parquet` | E2 conditional evaluation input |
| `results/hdmm_common*_v89/public_design.json` | Original HDMM candidate metadata for epsilon 0.1, 0.25, 0.5, 1, and 2 |
| `results/hdmm_common*_v89/gaussian_public_time.npz` | Five original Gaussian time states referenced by that metadata |
| `results/hdmm_common*_v89/laplace_public_time.npz` | Five original pure-epsilon Laplace time states referenced by that metadata |
| `results/qs_rpp_public_v47/qs/public_strategy.{json,npz}` | Exact frozen QS export, with metadata-to-NPZ hash link |
| `results/qs_rpp_public_v47/rpp/public_strategy.{json,npz}` | Exact frozen RP+ export, with metadata-to-NPZ hash link |
| `results/physical_plan_v175/measurements.json` | Original 144-plan record binding all 24 original BF/Generic input hashes |
| `results/physical_plan_v175/original_public_bundles.zip` | Lossless ZIP_DEFLATED archive containing all 24 original public NPZ files |
| `results/physical_plan_v175/original_public_bundles_manifest.json` | Exact member names, expanded sizes, original hashes, and native source locations; total expanded bytes limited to 40 MiB |

All eight Python source hashes and six fixed data/metadata hashes are in `package_spec.json` and enforced by `check`. The ten HDMM state hashes and two exported strategy-array hashes are resolved from their frozen metadata. BF's original 144-plan record is separately pinned; all 24 archive members must match its original bundle hashes. `check` streams the complete archive to verify every expanded file without importing numerical arrays. No author strategy is refitted by this package.

The scaled wrapper copies only its seven required source files and two public data/contract files into a fresh runtime tree. It does not duplicate the large HDMM or QS/RP+ input states for that command.

## E5 historical records and boundaries

The historical Taxi coverage policy summary reads the original 144-plan measurements and timing records and the nine fresh batches. Include the following original files, preserving the native relative paths in the source index:

- `results/physical_plan_v175/measurements.json`.
- `results/joint_plan_latency_r234/timing.json`.
- `results/fresh_batches_r221/selected_before_queries.json`, `public_design.json`, `fresh_service.json`, `fresh_queries.json`, `protocol.json`, and `result.json`.
- `results/taxi_core_e05_v78/result.json` and `results/hdmm_common_e0p5_v89/result.json`, used to attach all twelve layouts' original three-cohort conditional summaries after public selection.
- The new historical `selection_freeze.json`, `all_public_plan_rows.json`, `fresh_probe_requests.json`, qualified-service protocol and result, `policy_table_qualified.csv`, final `policy_table_complete.csv`, and final coverage result. Preserve their status and hash links.
- The unchanged `taxi_coverage_policy_v402.py`, `taxi_fresh_gate_v402.py`, and `taxi_design_accuracy_join_v402.py` that produced those records.

The selected fresh-service qualification was a bounded historical measurement, not merely a CSV calculation. Its original serialized bundles, per-cell reports, and output arrays must be retained and indexed if excluded from the main package; collected specs and diagnostic logs are also preserved. The future wrapper does not replay this path: a blind deadline replacement would conflict with its checks linking existing freezes and requests to the historical deadline.

The Gowalla summaries use two original runs: `results/collected_v97/fy-compute/results/gowalla_full_v71` and `gowalla_full_v84`. Include their pinned protocol, public design, and result files, `gowalla_runs_manifest_v402.json`, the unchanged summary script, and the produced all-row/selected summaries. All **16 original conditional CSVs** (eight alternatives per run, each containing 1,152 rows) must be included if space permits or individually indexed with their actual node hashes if retained remotely. No zero-truth or unfavorable rows are dropped. The existing summary script and records disclose the exact grouping; this delivery does not claim a standalone future E5 command.

## Large artifacts and regeneration

Exclude dense scaled bundles and large E3/E4 NPZ output arrays from the main delivery. Retain all such originals on their actual native nodes and enumerate them individually in `node_artifacts.json`. Large E2 decoder/public-state NPZ files and conditional CSVs can be treated the same way if needed for the size cap. Do not remove immutable raw inputs required by supported wrapper commands to make room for redundant outputs.

Each retained-artifact record must provide:

1. Experiment, case/mode, run identifier, and artifact role.
2. Actual registered host, absolute native path, byte count, and lowercase SHA-256 computed on that file.
3. The original driver SHA-256 and original protocol/receipt SHA-256 linking the artifact to a completed or explicitly incomplete historical run.
4. The packaged small report containing the corresponding output hash or record, when one exists.
5. A regeneration command using the supported wrapper and original frozen inputs, or `historical_record_only` for an unsupported historical replay. Do not provide a pretend runnable recipe.
6. The comparison rule: historical bytes are identified by their exact hashes; new numerical outputs are compared by the native driver's declared tolerances and query/state fingerprints. Do not promise cross-machine byte-identical NPZ archives or identical timings.

E3/E4 public queries and synthetic states are generated deterministically from their pinned seeds and inputs; a future command regenerates complete output arrays rather than downloading a historical private state. Scaled similarly regenerates public queries, synthetic states, offline bundles, and all 24 service outputs. The source/protocol fixes generation, whereas process timing and memory remain measured properties of the chosen host.

The validated v401 base contained 505 files and **79,963,270 bytes**. The augmentation retains all 24 original public BF/Generic input bundles in the existing lossless ZIP_DEFLATED input archive with exact original paths, sizes and hashes. A second lossless archive retains every added BF preparation/policy record and exactly five final plotting source records. The pinned 144-plan input, all scientific driver/input paths, and base historical files are unchanged. The **actual final manifest total** decides compliance. The native delivery stage and `check` enforce at most **104,857,600 bytes for the extracted delivery**, including both archives, both member manifests, node indices, the package manifest, and delivery receipt. Expanding either archive uses additional disk outside the package. Derived prepared-state copies and output arrays remain on their recorded nodes with individual hashes. Every archive member is round-trip verified before the final size calculation and before output-directory creation. The augmenter reports an exact overage and stops if the complete inventory does not fit; no required input, control, unfavorable outcome, policy, or raw record is removed.
