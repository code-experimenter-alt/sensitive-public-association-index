# Full artifact

This file describes the complete artifact for the paper. Only the manuscripts and
their sources are published here; the material below is not in this repository
yet.

## What the full artifact contains

| Location | Materials |
| --- | --- |
| `01_paper/` | Manuscript and supplementary methods with LaTeX sources. |
| `02_experiments/replay_revision_v3.py` | Entry point for file checks and replay profiles. |
| `02_experiments/replay_profiles_v3.json` | Resource mappings, software versions, CPU requirements, and time limits. |
| `02_experiments/memory_after_timing.py` | Memory-measurement workflow. |
| `02_experiments/revision/` | Experiment and solver scripts, qualification and orchestration code, inputs, and configuration. |
| `02_experiments/plots/` | Plotting scripts, figure inputs, vector figures, and records. |
| `03_reproduction_v403/` | Legacy drivers, inputs, records, and archives. |

## Experiments

The reported results come from the experiments as run; preparation of the
artifact did not rerun them.

## Replay

The replay entry point treats its own directory as the package root and reads
`ARTIFACT_MANIFEST.json` there before staging or running a profile. Legacy
materials sit under `03_reproduction_v403/`, so the resource mappings and the
files must agree before `check` mode or `--stage-only` is used on this layout.

## Environments

The profiles use Python 3.12.3 and NumPy 2.3.5. The budget and signed-oracle
profiles also use mpmath 1.3.0; the Gowalla profile adds SciPy 1.16.3 and
PyArrow 22.0.0. Time limits range from five minutes (signed-oracle) to four hours
(Gowalla). Most profiles run on one CPU; `budget-r7` uses two. See
`replay_profiles_v3.json` for exact settings.

## Citation

Cite the accompanying manuscript and name the Git commit you used.

## License

No project-wide license has been established. Component notices remain
applicable.