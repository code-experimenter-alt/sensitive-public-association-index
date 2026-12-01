# Artifact contents

Description of the prepared artifact snapshot for the manuscript, covering the
paper, LaTeX sources, experiment scripts, prepared inputs, stored outputs, and
figure-generation materials.

**The experiments were not rerun during preparation.** The supplied results
record their original executions.

## Contents

| Location | Materials |
| --- | --- |
| `01_paper/` | Main manuscript and supplementary methods, with their LaTeX sources. |
| `02_experiments/replay_revision_v3.py` | Entry point for file checks and registered replay profiles. |
| `02_experiments/replay_profiles_v3.json` | Resource mappings, software versions, CPU requirements, and replay time limits. |
| `02_experiments/memory_after_timing.py` | Entry point for the recorded memory-measurement workflow. |
| `02_experiments/revision/` | Experiment and solver scripts, qualification and orchestration code, prepared inputs, and configuration files. |
| `02_experiments/plots/` | Plotting scripts, stored figure inputs, vector figures, and associated records. |
| `03_reproduction_v403/` | Retained legacy drivers, inputs, historical records, and archives with their original manifests. |

Version labels in these directories identify the materials' origins; a `v403`
component is not a new execution of that version. The manuscripts define the
scientific assumptions, protocol, and interpretation of the results.

## Replay

The replay entry point uses its own directory as the default `--package`
directory and reads `ARTIFACT_MANIFEST.json` there before staging or executing
a selected profile. Legacy materials were relocated to `03_reproduction_v403/`,
so the resource mappings and the files must agree before `check` mode or
`--stage-only` is used on this layout.

## Replay environments

The profiles declare Python 3.12.3 and NumPy 2.3.5. The budget and
signed-oracle profiles also declare mpmath 1.3.0; the Gowalla profile
additionally declares SciPy 1.16.3 and PyArrow 22.0.0. Profile time limits
range from five minutes for the signed-oracle profile to four hours for
Gowalla; most use one CPU and `budget-r7` declares two. See
`replay_profiles_v3.json` for each profile's settings.

## Citation

When reporting work based on this repository, cite the accompanying manuscript
and identify the Git commit you used.

## Licensing

No project-wide software or dataset license has been established for this
snapshot. Existing component notices remain applicable.