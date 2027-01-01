# PancHub

PancHub is a searchable catalog of single-cell, spatial and chromatin accessibility (ATAC) datasets for pancreatic cancer (PDAC) and its precursors. Every entry links back to its repository record and paper. GEO series can also be searched sample by sample.

**Open PancHub:** https://amirmaharati.github.io/PancHub/

## Use it offline

Download this repository and double-click `index.html`. It runs in any modern browser, with no server or install. Links to studies and repositories open online.

## Help improve PancHub

Open an issue with one of the two forms:

- [Submit a missing dataset](https://github.com/amirmaharati/PancHub/issues/new?template=missing-dataset.yml)
- [Report a wrong label](https://github.com/amirmaharati/PancHub/issues/new?template=wrong-label.yml)

A curator checks each report against the original record before anything changes.

## What is in this repository

| Path | What it holds |
| --- | --- |
| `index.html` | The whole app: data, styles and code in one file. |
| `data/geo_raw/` | The saved GEO text of each series and its samples (contact e-mail, phone and address lines removed). |
| `data/samples.csv` | One row per sample shown in PancHub (pancreas samples only). |
| `data/samples_left_out.csv` | Samples left out, with the rule that left them out (see `tools/scope.py`). |
| `data/series.csv` | One row per GEO series. |
| `data/new_datasets.json`, `data/search_datasets.json` | The GEO series imported automatically, and entries from other repositories. |
| `data/reviewed_not_added.csv` | Series that were checked and left out, with the reason. |
| `curation/corrections.csv` | Fixes to labels, each with a quote from the source. |
| `curation/lab_treatment.csv` | Treated or untreated, for cell, organoid and animal samples. |
| `curation/results/` | Findings with their proof. A finding is used only after a second reader confirms it. |
| `curation/outside_geo.csv` | Values for the datasets outside GEO, with their source. A value without a second check is marked as waiting. |
| `curation/patient_annotations.csv` | Treatment, collection, preservation, people and overlap of the human patient studies. |
| `curation/inferred_therapy.csv` | Therapy values that the authors did not state, with their basis, confidence and source. |
| `curation/regimens.csv` | Therapy regimens, and if the source gives them for the patient or only for the study. |
| `curation/study_groups.csv` | Accessions of one paper or project that are counted as one study. |
| `curation/needs_you.csv` | Facts that could not be checked because the source was not open. |
| `tools/` | The Python scripts that read GEO records, apply curation and build the page. |
| `tests/ui_check.py` | Browser checks of the page (needs `pip install playwright`). |

## Rebuild the page

With Python 3.8 or newer, from this folder:

```
python tools/build_catalog.py
```

It rebuilds the CSV files and the generated parts of `index.html` from `data/` and `curation/`. Do not edit the generated blocks in `index.html` by hand (they sit between `START` and `END` comments).

Labels for assay, material, tissue, treatment and genome assembly are first read by rules from the record text. Most are not hand-checked; the original text is kept beside them.

## License

- Code (`tools/`, `tests/` and the app code in `index.html`): MIT License, see `LICENSE`.
- Catalog data and curation (`data/`, `curation/`, and the dataset records in `index.html`): CC BY 4.0, see `LICENSE-DATA`. The original records belong to their repositories (GEO and others) and authors; please cite the original studies when you use their data.

## Cite

See `CITATION.cff`, or use "Cite this repository" on GitHub.
