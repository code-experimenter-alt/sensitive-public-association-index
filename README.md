# Workload-Aware Private Indexing for Sensitive-Public Associations

Artifact repository for a VLDB submission on workload-aware private indexing
for sensitive-public associations.

## Contents

- `01_paper/main.pdf`: main manuscript (13 pages).
- `01_paper/supplementary_methods.pdf`: supplementary methods (35 pages).
- `01_paper/source-final/`: LaTeX sources for the main manuscript.
- `01_paper/supplementary_methods.tex`: LaTeX source for the supplement.
- `01_paper/experiment_footnote.tex`: repository footnote inserted in the
  experiment section.

## Build

Both documents build with `pdflatex`:

```bash
cd 01_paper/source-final && pdflatex main && bibtex main && pdflatex main && pdflatex main
cd 01_paper && pdflatex supplementary_methods && pdflatex supplementary_methods
```

The supplement references the main manuscript, so build `main` first.

## Scope

The manuscripts and their sources are published here. The experiment code,
prepared inputs, and stored outputs described in `ARTIFACT_CONTENTS.md` are
not yet included; that document describes the full snapshot they come from.

## Licensing

No project-wide software or dataset license has been established. Existing
component notices remain applicable.