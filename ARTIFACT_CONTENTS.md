**Upload notice (2026-12-02):** This document describes the complete prepared snapshot. The repository currently contains only the revised text subset; the PDFs and full artifact are pending transfer.

# v414 manuscript and artifact snapshot

This README describes the prepared artifact snapshot for the v414 manuscript, assembled from `MinimalRepro_v414_20261202`. It includes the paper, LaTeX sources, experiment scripts, prepared inputs, stored outputs, and figure-generation materials.

Intended repository: <https://github.com/code-experimenter-alt/sensitive-public-association-index-v414>

**Experiments were not rerun during this preparation.** The supplied results remain records of their original executions. File verification, manuscript compilation, and experimental reproduction are separate checks.

## Contents

| Location | Materials |
| --- | --- |
| `01_paper/main.pdf` | Current main manuscript deliverable. |
| `01_paper/supplementary_methods.pdf` | Current supplementary methods deliverable. |
| `01_paper/source-final/` | LaTeX source tree and manuscript assets. |
| `02_experiments/replay_revision_v3.py` | Existing entry point for file checks and registered replay profiles. |
| `02_experiments/replay_profiles_v3.json` | Resource mappings, software versions, CPU requirements, and replay time limits. |
| `02_experiments/memory_after_timing.py` | Companion entry point for the recorded memory-measurement workflow. |
| `02_experiments/revision/` | Experiment and solver scripts, qualification and orchestration code, prepared inputs, and configuration files. |
| `02_experiments/plots/` | Plotting scripts, stored figure inputs, vector figures, and associated records. |
| `03_reproduction_v403/` | Retained legacy drivers, inputs, historical records, and archives with their original manifests. |

Version labels in these directories identify the materials' origins. Retaining a `v403` component does not represent a new execution of that version. The main manuscript and supplementary methods provide the scientific definitions, assumptions, evaluation protocol, and interpretation of results.

## Replay layout and verification status

The replay entry point uses its own directory as the default `--package` directory. It reads `ARTIFACT_MANIFEST.json` there and checks the recorded resource paths before staging or executing a selected profile.

That retained manifest uses an earlier package layout, including paths beginning with:

```text
legacy/reproduction_v403/inputs/
legacy/reproduction_v403/drivers/
```

The current snapshot places legacy materials under the sibling directory `03_reproduction_v403/`. **This directory relocation remains a replay-layout issue.** The existing entry point is therefore not presented as a verified one-command reproduction interface for the current layout. Its `check` mode and `--stage-only` option describe the original workflow; successful use in this checkout requires the resource mappings and corresponding files to agree.

Current manifest checks and any verified missing resources are reported in the accompanying publication receipt. Missing-resource claims should follow those checks, rather than an incomplete directory listing.

The source archive used during preparation was checked against 637 external manifest entries, all of which matched. It contained 638 regular files; the additional file was the archive's own manifest. This verifies the source archive against that manifest. Revised manuscript files and other publication changes require their own current file hashes.

The revised main manuscript compiled successfully during preparation. The general deliverable names are `main.pdf` and `supplementary_methods.pdf`; retained historical build receipts refer to their original versions.

## Recorded replay environments

The existing profiles declare Python 3.12.3 and NumPy 2.3.5. The budget and signed-oracle profiles also declare mpmath 1.3.0; the Gowalla profile additionally declares SciPy 1.16.3 and PyArrow 22.0.0.

Recorded configurations range from a five-minute signed-oracle profile to a four-hour Gowalla profile. Most use one CPU; `budget-r7` declares two. These are profile settings, not new runtime measurements or confirmation that an environment was installed and tested for this preparation. Consult `replay_profiles_v3.json` for each profile's precise settings.

## Historical records and citation

Existing assembly-status files, input manifests, archive manifests, and provenance records describe their original stages and paths. They do not certify a fresh experimental execution. Original absolute paths are provenance, not portable installation instructions.

Use the publication receipt for current preparation checks. Identify the Git commit when reporting work based on a published checkout, distinguish supplied results from newly executed results, and cite the accompanying manuscript using its bibliographic information.

## Licensing

A project-wide software or dataset license has not been established for this snapshot. This README grants no new license; existing component notices remain applicable.
