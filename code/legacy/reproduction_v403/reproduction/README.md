# Reproducing the frozen experiments

`reproduce.py` implements **`check`, `extract-history`, `e2`, `e3`, `e4`, `scaled`, `covariance`, and `bf-preparation`**. The first two commands verify or recover packaged records without executing scientific code. Each scientific invocation creates a fresh run from frozen inputs, copies a hash-pinned historical driver, changes only its single deadline numeric literal, and records that exact difference. It does not refit strategies, modify historical sources/results, or retry failures.

The Taxi and Gowalla portions of **E5 are historical-record reanalyses**. Their original records, summary scripts, and generated tables are package contents; this wrapper provides no `e5` command and does not replay the historical fresh-service qualification. `scaled` is a separate public synthetic coverage experiment. See `PACKAGE_CONTENTS.md` for input, result, and retained-artifact inventories.

## Environment and resources

Use Linux, Python **3.12.x**, and the exact dependencies in `requirements.txt`: NumPy **2.3.5**, SciPy **1.16.3**, PyArrow **22.0.0**, and mpmath **1.3.0**. Prepare the environment before starting a timed invocation. The wrapper checks versions and installs nothing. `check` and `extract-history` use the standard library and require no scientific packages.

Every scientific invocation and its descendants use **one CPU and one thread**. The wrapper sets six thread variables to `1`, disables visible CUDA devices and Python bytecode writes, and pins affinity. E2 requires `--cpu`; other commands default to the largest CPU in the current allowed affinity. No GPU is required. Assign different CPUs and sufficient memory to concurrent runs. Paired backend comparisons belong to the same case and host; do not combine separate-host timings into a paired speed comparison.

The main extracted delivery, including manifests and receipt, must be **at most 100 MiB**. This constrains delivery size, not experiment RAM or output disk use. Large historical E3/E4 NPZ arrays and scaled dense bundles remain on their recorded native nodes. Their actual hashes and deterministic regeneration recipes belong in `node_artifacts.json`.

## Check the package

Replace example paths and CPU numbers with local values. Every `--out` must be fresh, outside the input tree, and outside earlier runs. Check output must also be outside the delivered package.

```bash
python3.12 /path/to/package/reproduction/reproduce.py check \
  --package-root /path/to/package \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/package-check
```

This verifies the full `PACKAGE_MANIFEST.json` inventory, sizes and hashes, the 100 MiB limit, all six driver pins and the E4 module, eight execution sources, and the input manifest. It resolves the ten HDMM time states and QS/RP+ exports through frozen JSON metadata, and all 24 original BF/Generic public bundles through the pinned 144-plan measurement record. It streams and hashes every decompressed member of both the original-bundle archive and the added-history archive, validates the exact member inventories, and checks retained-node report locators. It loads no numerical arrays and imports no experiment code. `check_report.json` records the verified scope. Integrity success is not a scientific acceptance decision or a runtime guarantee.

`inputs/input_manifest.json` lists every input file except itself. It accepts a `files` mapping or list of `{path, sha256, size_bytes}` entries. Native delivery's `bytes` field is an accepted alias; conflicting sizes are rejected. Paths must be canonical relative POSIX paths. Symlinks, unlisted files, and bytecode caches are rejected. Use the complete supplied manifest.

## Recover the added historical records

The original v401 historical files remain ordinary files with their original bytes. All added records under `historical/bf_preparation/`, `historical/bf_policy_fresh/`, and `historical/final_revision_sources/` are stored losslessly in `historical_v403_records.zip`. Its member names are the complete original package-relative logical paths. `historical_v403_records_manifest.json` enumerates every member's original size, SHA-256, and native source or generated-index origin. All reports, controls, unfavorable outcomes, logs (including empty logs), and the five supplied final plotting source records are retained.

```bash
python3.12 /path/to/package/reproduction/reproduce.py extract-history \
  --package-root /path/to/package \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/history-recovery
```

This first performs the complete package and input check, then restores every exact logical member path below the fresh `OUT/history/` directory. For example, the policy result becomes `OUT/history/historical/bf_policy_fresh/BF_policy_fresh_v403/result.json`. `historical_extraction.json` records the completed recovery. The command rejects traversal, symlinks, directories, encrypted entries, duplicate or additional members, and overwrites. It streams every member, checks expanded sizes and hashes, and limits the expanded history to 64 MiB. It executes no experiment and requires no scientific dependencies.

In `node_artifacts.json`, an archived `packaged_report` or `packaged_source_index` remains the original logical path and has an explicit adjacent `*_location` object identifying its archive and member. Generated source indices provide equivalent `packaged_copy_locations`; absolute native node paths and their hashes are unchanged. Use these locators or the member manifest to find a record before recovery. The 100 MiB delivery limit includes both archives and their manifests; restored historical bytes use additional disk space outside the delivered package. Scientific input paths are unchanged, and no scientific command requires history extraction.

## Commands and interpretation

### E2: analytic Gaussian calibration and conditional error

```bash
python3.12 /path/to/package/reproduction/reproduce.py e2 \
  --driver /path/to/package/drivers/e2_agm_v401.py \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/e2-core \
  --mode core --cpu 0
```

Repeat with `--mode qs` and `--mode rpp` in distinct output directories. Across these modes, E2 evaluates **70 configurations**: 60 core/HDMM, five QS, and five RP+. Each uses all **1,152 frozen queries** in the public128, uniform512, and mixture512 cohorts. Conditional MSE is the analytic bias-squared-plus-noise-variance formula evaluated numerically:

\[
\operatorname{MSE}(q\mid H)
=\bigl(\mathbb E[\widehat q\mid H]-q(H)\bigr)^2
+\operatorname{Var}(\widehat q\mid H).
\]

Gaussian releases use the analytic Gaussian privacy profile of the complete whitened release at epsilon `0.1, 0.25, 0.5, 1, 2` and delta `1e-6`. Pure-epsilon Laplace controls retain their stored per-epsilon states. Public preparation precedes protected-count evaluation. Strategies remain frozen rather than reoptimized for the calibration. These are conditional analytic evaluations, not Monte Carlo estimates.

### E3: BF and Generic execution

```bash
python3.12 /path/to/package/reproduction/reproduce.py e3 \
  --driver /path/to/package/drivers/e3_batch_v401.py \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/e3-taxi-identity \
  --case TaxiIdentity --cpu 0
```

Repeat for `TaxiGroup` and `Zipf4096`, each in a fresh directory. Each case compares BF and Generic at **128, 512, and 2048** queries for answers, eight contrasts, and full covariance. Inputs and synthetic projected state are public. Preparation, service, output agreement, and process memory are reported, with the smallest batch required to pass before larger batches.

E3 measures public execution and numerical equivalence, **not real protected-data accuracy**. Three cases took approximately **20 minutes wall time when run concurrently on independent resources in one recorded author run**; another host may differ.

### E4: BF and implicit PCG control

```bash
python3.12 /path/to/package/reproduction/reproduce.py e4 \
  --driver /path/to/package/drivers/e3_structured_control_v402.py \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/e4-zipf4096 \
  --case Zipf4096 --cpu 0
```

Place `implicit_pcg.py` beside the original driver. The wrapper validates both and copies the module unchanged beside the derived driver. Only the **actually executed `7a0563…4a4cdd` driver** is accepted. The later `33facd…c1eb1` variant added report labels but was not the executed experiment.

The recorded control uses Zipf4096 and all **nine batch/interface combinations**, for 18 backend cells. It preserves the same release, public covariance model, and requested outputs. Implicit PCG uses factor-based actions and diagonal preconditioning, checks true residuals, and does not use BF's rank-four covariance formula. It reuses repeated keys within a call and contracts solved coefficient rows through their Gram matrix. The fine answer state is charged in preparation and memory. Retain preparation, cold service, five warm repetitions, all output comparisons, and both favorable and unfavorable backend comparisons.

The driver also accepts TaxiIdentity/TaxiGroup for optional future runs; those are not additional historical E4 measurements claimed here. E3/E4 workers use the **derived driver's absolute `__file__` path**, so every worker inherits its new deadline and source provenance.

### Scaled public coverage and budget frontiers

```bash
python3.12 /path/to/package/reproduction/reproduce.py scaled \
  --driver /path/to/package/drivers/scaled_coverage_v402.py \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/scaled-coverage \
  --cpu 0
```

This freezes `N=4096`, `T=368`, Zipf exponent `1.1`, the original public time factors, HashTime8 at epsilon `0.5`, identity and eight-singletons-plus-other key maps, and coverage weight `alpha=0.01`. Public128 uses seed `931`; uniform512 coverage uses seed `1931` and the pinned original generator. Public risk uses the complete time basis, including zero modes.

All **24 original execution plans** are measured: two layouts times Generic at four block sizes plus BF with/without cache at those four sizes. The original cold-service contract includes serialized-state loading, 128 answers, full covariance, eight contrast variances and their complete `8 x 8` covariance. Generic's factor SVD remains offline with preparation reported separately; BF's query cache is cold. Charges retain the original inventory/tracemalloc rule plus 256 KiB reserve. Selection covers all measured charged thresholds plus one byte and prespecified **16/32/64/128/256 MiB** budgets. Incomplete measurements do not produce a complete selection result.

The native driver confines all paths to its root. To preserve that rule, the wrapper physically copies nine necessary source/data files into **`RUN/runtime_inputs/`**, verifies them, and runs there. Outputs are **`RUN/runtime_inputs/results/scaled_reproduction/`**, not `RUN/experiment/`. Packaged inputs stay unchanged, and copy hashes appear in `run_manifest.json`.

These outputs concern public model risk and execution feasibility. They are not private-data accuracy or a transfer of a finite-family certificate to another family.

### Public covariance-model discrepancy

```bash
python3.12 /path/to/package/reproduction/reproduce.py covariance \
  --driver /path/to/package/drivers/public_covariance_discrepancy_v402.py \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/public-covariance \
  --cpu 0
```

This compares `R G G^T R^T` and `Diag(p) - p p^T` on the exact stored public Taxi binary64 `p,w`, using Decimal precision 80 and 120. It reads no protected counts and performs no fit. The discrepancy is between two public models, not a decoder rounding-error bound or certificate transfer. The result is `RUN/experiment/result.json`.

### BF public preparation under equal offline preparation

```bash
python3.12 /path/to/package/reproduction/reproduce.py bf-preparation \
  --driver /path/to/package/drivers/bf_preparation_v403.py \
  --root /path/to/package/inputs \
  --out /path/to/fresh-runs/bf-preparation-all12 \
  --scope all12 --cpu 0
```

This compares BF's original cold constructor with exact restoration of its deterministically prepared public constructor state. It preserves the original decoder methods, privacy calibration, layout risk, public-zero release, Public128 query order, all four requested outputs, reserve, and uninterrupted cold-trace charge. Projected-state loading stays inside the cold trace. The prepared public fields must round-trip with identical dtype, shape, array bytes, and scalar values. Generic's original complete offline factor bundles provide an independent numerical reference.

`--scope all12` runs **96 prepared BF cells**, **16 repeated original HDMM-L BF controls**, and **eight separate diagnostic workers**. Diagnostics never determine eligibility. `--scope hdmm_laplace` is the bounded two-layout control: 32 main cells and eight diagnostics. Each cell recomputes all four outputs on the same synthetic nonzero projected state after the charge snapshot, and checks them against BF and Generic references. The original main records remain historical references; repeated controls are not additional candidate plans. All fixed 2/3/4/8 MiB budgets and charged thresholds plus one byte are retained.

The package contains **12 layouts × two backend bundles = 24 original NPZ files** in one lossless ZIP_DEFLATED archive, plus an exact member manifest and the original `inputs/results/physical_plan_v175/measurements.json`. The files are `original_public_bundles.zip` and `original_public_bundles_manifest.json` in that same input directory. Every original file is retained; no layout is omitted. Prepared-state copies and output NPZ files remain indexed on their native node because this command regenerates them.

The wrapper copies eight pinned execution sources and the original measurements into `RUN/runtime_inputs/`, then restores exactly the 24 original member paths there. It checks each expanded size and SHA-256, requires the complete expected member list, caps total expanded input bytes at 40 MiB, and rejects traversal, symlinks, directories, duplicate or additional members, and encrypted entries. The package-size cap counts the delivered input archive; its expanded runtime inputs and generated outputs are additional disk use outside the package. Native output is `RUN/runtime_inputs/results/bf_preparation_reproduction/`. The native argument order is `--root ROOT --cpu CPU run --scope SCOPE --out OUT`; the wrapper preserves that subcommand interface.

The installed NumPy version and two source-file hashes are checked by the historical driver. The environment may be installed outside the runtime input directory. The supervisor cap remains **570 seconds**, each worker has at most **45 seconds**, and both are clipped by the explicitly requested future deadline. Instrumented cold-trace times are not uninstrumented serving-latency measurements. The updated feasible family does not inherit a numerical certificate merely by adding execution plans.

Data-file hashes, all recorded download entries, three upstream repository URLs and full commit identifiers, and the complete five-weight historical coverage freeze are documented in `DATA_PROVENANCE.md` and their packaged records. These records are retained independently of whether a method wins a comparison.

### Final 240-plan selection and fixed-batch service records

The logical directory `historical/bf_policy_fresh/BF_policy_fresh_v403/` in the added-history archive preserves the completed original policy study. It contains all **240 candidates**, all **24 fixed-budget policy rows**, the **36 existing layout/cohort accuracy summaries**, the **108 existing layout/batch accuracy summaries**, and all **27 new public-service worker reports**. The latter evaluate three publicly selected prepared BF plans on each of nine original fixed public batches. They preserve the uninterrupted complete-output cold contract and check nonzero outputs against batch-specific BF and Generic references. Protected accuracy was not recomputed, strategies were not refitted, and no new query batches or private releases were generated.

The actual orchestrator source is `bf_policy_fresh_v403.py`, SHA-256 `c9ed3ab5434068c3c20a5bcc277f187187a0d150c1ccd5a6d67d2344990b0079`; its complete result has SHA-256 `439d9d30213f2497b822993871913046096a5df869716c6e502661a9d8078646`. The preparation worker remains the unchanged `5bbb1560…` source listed below. Protocol, selection freeze, complete policy CSV, preparation records, every spec/log/report, and the exact source are retained. All 135 bundle/reference/output NPZ files are individually indexed on the actual native node.

This is a complete historical public-execution and accuracy-reanalysis record. There is **no standalone future `bf-policy` replay command**. Historical seven-call warm timings refer to identical serving kernels; they are not new prepared end-to-end latency measurements. The original interval records and explicit certificate-scope link are retained with their stated applicability and exclusions.

## Driver identities

| Command | Filename in `drivers/` | SHA-256 |
|---|---|---|
| `e2` | `e2_agm_v401.py` | `fe75b352028be9de527fd1d7c87367b30b159110faf565112d43907d58d8bd01` |
| `e3` | `e3_batch_v401.py` | `6addd9bea9cced6be5b1a3d7c2fd4672f1218fa9f48720163c17a33b7b47b39b` |
| `e4` | `e3_structured_control_v402.py` | `7a0563e0d780fa99dab5fae54a8e52baff020d187ecccb674b7d3fe3ef4a4cdd` |
| E4 module | `implicit_pcg.py` | `15ce1f7f819cb291f6c43feff6ac7874f32a7399c2ba81e52bd13d6b5a725cac` |
| `scaled` | `scaled_coverage_v402.py` | `ee9c846445d9b884210fd143e86f2d5858b349511db867be180fde54e952724e` |
| `covariance` | `public_covariance_discrepancy_v402.py` | `62b94889e760f8a0b2efe8dd75de082b22ef8b7abd5254dd6fc2e7ad13028001` |
| `bf-preparation` | `bf_preparation_v403.py` | `5bbb1560423ad0f8c4931acf491c2c4527bb8e4a116a178a0e9dcd030aa8b8a6` |

## Clocks and completion

The original sources contain **1795847389.9161437**, the authors' historical deadline. This wrapper never edits them or extends that original 12-hour window. It is for a **future independent run explicitly started by its user**, with a new start/deadline and output directory.

The default external allowance is **two hours per invocation**, including verification. `--hours` can shorten it. Above two hours, `--reason` is required; no invocation may exceed **12 hours**. A larger external allowance does not relax native limits:

| Command | Unchanged native cap |
|---|---|
| `e2` | 5,400 seconds |
| `e3` | Node 7,200 seconds; maximum covariance cell 5,400 seconds; shorter caps retained |
| `e4` | Supervisor 3,600 seconds; node 3,500 seconds; shorter caps retained |
| `scaled` | 2,400 seconds; default worker 120 seconds |
| `covariance` | 120 seconds; requires at least 150 seconds remaining on entry |
| `bf-preparation` | 570 seconds; maximum worker 45 seconds; the same original complete-service contract |

No timeout triggers an automatic retry or extension. Coordinate a separate overall budget for multiple invocations. Wall and monotonic deadlines are enforced; the wrapper kills the child process group on expiry. Final status writing and reaping may add a few seconds without starting new scientific work.

Each scientific run contains `request.json`, `run_manifest.json`, `deadline.patch`, `derived/`, `stdout.log`, `stderr.log`, native outputs, and `run_result.json`. The sole source difference changes `DEADLINE` (`ABSOLUTE_DEADLINE` for scaled and BF preparation). The E4 module is copied unchanged. The manifest records native output location and expected completion status.

Count a scientific invocation as complete only when wrapper `run_result.json` says `COMPLETE`, the child exit code is zero, and native `result.json` has its expected status: `COMPLETE` for E2/E3/E4, `COMPLETE_PUBLIC_SCALED_COVERAGE` for scaled, `COMPLETE_PUBLIC_MODEL_DISCREPANCY` for covariance, or `COMPLETE_PUBLIC_BF_PREPARATION_COMPARISON` for BF preparation. Successful `check` and `extract-history` invocations have no child: they mean integrity verification and, for the latter, complete historical-byte recovery. Retain incomplete outputs; any retry requires an explicit new invocation and fresh directory.
