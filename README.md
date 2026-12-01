# Workload-Aware Private Indexing for Sensitive-Public Associations

Artifact for a VLDB submission on differentially private indexes for
sensitive-key counts over public time intervals. The repository contains the
supplementary methods, the experiment code, and the prepared experiment data.

## Contents

```
supplement/                     Supplementary methods (PDF and LaTeX source)
code/
├── replay_revision_v3.py       replay entry point
├── replay_profiles_v3.json     replay profiles: CPU, time limit, dependencies
├── memory_after_timing.py      memory-measurement workflow
├── revision/                   experiment and solver scripts, prepared inputs
├── plots/                      plotting scripts, figure inputs, vector figures
└── legacy/reproduction_v403/   earlier drivers, inputs, and records
```

The two experiment directories are `revision/` (the current experiments) and
`legacy/reproduction_v403/` (earlier stages, kept for provenance). Version
labels in these paths record where materials come from; a `v403` component is
not a new execution of that version.

## Verifying the package

```bash
cd code
python3 replay_revision_v3.py check
```

This checks every packaged file against `ARTIFACT_MANIFEST.json` and reads no
scientific code. A passing run reports `BYTE_VERIFIED`.

## Running an experiment

Each experiment is a named profile in `replay_profiles_v3.json`. A profile is
staged into a fresh directory before anything runs:

```bash
cd code
python3 replay_revision_v3.py budget-r7 --stage-only --cpus 0,1 --hours 0.5 --out /tmp/replay
```

`--cpus` must name exactly as many distinct CPUs as the profile declares, and
`--hours` sets the wall-clock allowance. Dropping `--stage-only` executes the
profile; the logs and records are written under `--out`.

| Profile | What it replays | CPUs | Time limit |
| --- | --- | --- | --- |
| `budget-r7` | budget-constrained layout selection | 2 | 30 min |
| `signed-oracle` | signed-map oracle calculations | 1 | 5 min |
| `timing-r7-pair0` | paired BF/Generic service timings | 1 | 1.5 h |
| `timing-r7-pair1`, `pair3` | paired BF/Generic service timings | 1 | 1.5 h |
| `timing-r7-pair2` | paired BF/Generic service timings | 1 | 2.5 h |
| `gowalla-new-release` | Gowalla release construction | 1 | 4 h |

## Environment

The profiles declare Python 3.12.3 and NumPy 2.3.5. `budget-r7` and
`signed-oracle` also use mpmath 1.3.0; `gowalla-new-release` adds SciPy 1.16.3
and PyArrow 22.0.0. See `replay_profiles_v3.json` for the exact specification of
each profile.

## Experiments

The reported results come from the experiments as originally run. Replaying a
profile produces a new run; it does not regenerate the stored results.

## Building the supplement

```bash
cd supplement
pdflatex supplementary_methods && pdflatex supplementary_methods
```

## Citation

Cite the accompanying manuscript and name the Git commit you used.

## License

No project-wide license has been established. Component notices remain
applicable.