# Workload-Aware Private Indexing for Sensitive-Public Associations

Differentially private indexes for sensitive-key counts over public time intervals.
This repository holds the supplementary methods and the LaTeX sources for both
the paper and its supplement.

## Documents

The compiled supplement is [`01_paper/supplementary_methods.pdf`](01_paper/supplementary_methods.pdf)
(35 pages). The main manuscript is provided as LaTeX source under
`01_paper/source-final/` and builds to 14 pages; its compiled PDF is not
uploaded yet.

## Layout

```
01_paper/
├── supplementary_methods.pdf     compiled supplement
├── supplementary_methods.tex     supplement source
└── source-final/                 main manuscript source, figures, and
                                  sections shared with the supplement
```

## Building

The supplement cross-references the main manuscript, so build `main` first:

```bash
cd 01_paper/source-final
pdflatex main && bibtex main && pdflatex main && pdflatex main

cd ..
cp source-final/main.aux source-final/main.bbl .
pdflatex supplementary_methods && pdflatex supplementary_methods
```

`main.aux` and `main.bbl` are build artifacts and are not tracked. Building the
supplement without them compiles but leaves its cross-references unresolved.

## Scope

Only the manuscript sources are published here. The experiment code, prepared
inputs, and stored outputs are described in
[`ARTIFACT_CONTENTS.md`](ARTIFACT_CONTENTS.md) and are not part of this
repository yet.

## License

No project-wide license has been established. Component notices remain
applicable.