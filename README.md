# Workload-Aware Private Indexing for Sensitive-Public Associations

Artifact for our VLDB submission on differentially private indexes for
sensitive-key counts over public time intervals. It contains the supplementary
methods, the experiment code, and the prepared experiment data.

## Contents

```
supplement/                     Supplementary methods (PDF and LaTeX source)
code/
├── replay_revision_v3.py       replay entry point
├── replay_profiles_v3.json     replay profiles: CPUs, time limit, dependencies
├── memory_after_timing.py      memory qualification for a completed timing run
├── ARTIFACT_MANIFEST.json      file hashes used by the byte check
├── revision/                   experiment and solver scripts, prepared inputs
├── plots/                      plotting scripts, figure inputs, vector figures
└── legacy/reproduction_v403/   earlier drivers, inputs, and records
```

`revision/` holds the experiments reported in the paper. `legacy/reproduction_v403/`
holds the earlier stages they build on, kept for provenance; a `v403` file is
not a new execution of that version.

Records under `plots/records/` and `legacy/` keep the absolute paths and host
names where the measurements were taken. They document provenance and are not
installation instructions.

## Verifying the package

```bash
cd code
python3 replay_revision_v3.py check
```

This compares every packaged file against `ARTIFACT_MANIFEST.json` without
importing any experiment code. A clean run prints `BYTE_VERIFIED`.

## Environment

Replays are pinned to Python 3.12.3 and NumPy 2.3.5. `budget-r7` and
`signed-oracle` also need mpmath 1.3.0; `gowalla-new-release` adds SciPy 1.16.3
and PyArrow 22.0.0. The timing profiles need only NumPy. `replay_revision_v3.py`
refuses to execute under a different Python version, so create a virtual
environment first:

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install numpy==2.3.5 mpmath==1.3.0 scipy==1.16.3 pyarrow==22.0.0
```

## Running an experiment

Each experiment is a named profile in `replay_profiles_v3.json`. A profile is
staged into a fresh directory before anything runs:

```bash
cd code
python3 replay_revision_v3.py budget-r7 --stage-only --cpus 0,1 --hours 0.5 --out /tmp/replay
```

`--cpus` must name exactly as many distinct CPUs as the profile declares, and
`--hours` sets a wall-clock allowance at most that profile's limit. Dropping
`--stage-only` runs the profile; its logs and records are written under `--out`.

| Profile | What it replays | CPUs | Limit |
| --- | --- | --- | --- |
| `budget-r7` | budget-constrained layout selection | 2 | 30 min |
| `signed-oracle` | signed-map oracle calculations | 1 | 5 min |
| `timing-r7-pair0` … `pair3` | paired BF/Generic service timings | 1 | 1.5 h (`pair2`: 2.5 h) |
| `gowalla-new-release` | Gowalla release construction | 1 | 4 h |

## Interpreting the results

The reported results come from the experiments as originally run. Replaying a
profile produces a new run and does not regenerate the stored results, so
compare a replay against the records in the paper rather than expecting
byte-identical output.

## Building the supplement

```bash
cd supplement
pdflatex supplementary_methods && pdflatex supplementary_methods
```

The supplement is self-contained; the main manuscript is not part of this
repository.

## Citation

If you use this artifact, please cite the accompanying manuscript and note the
Git commit you worked from.

## License

No project-wide license has been established. Component notices remain
applicable.