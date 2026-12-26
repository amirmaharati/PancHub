# Open-field review: 26 December 2026

## Scope and results

This pass uses the user-provided 190-row PancHub catalog export, not the entire catalog. It covers **95 distinct accessions** with an open scientific field or a non-complete check status. A flag is a field containing “To check” (including a site/organ qualifier) or “Waiting for second check”. It includes 162 scientific field occurrences across 119 export records: 30 platform, 61 tissue, 65 presampling patient therapy, 6 experimental treatment. Six additional export records have only a non-complete check status; their existing open queue tasks are carried forward. Repeated rows/assays are not independent datasets.

| Disposition | Field/record occurrences |
|---|---:|
| Newly proposed exact canonical tissue value; second reader required | 3 |
| Addressed in existing draft audit PR #1; avoid duplicate commits | 13 |
| Partial source evidence, no exact value entered | 89 |
| Conflicting or unconfirmed evidence | 10 |
| Embargoed / partial evidence | 6 |
| Source incomplete or inaccessible in this pass | 47 |
| **Total** | **168** |

The 152 entries without a new canonical proposal or prior-PR pathway comprise 65 patient-therapy, 46 tissue, 30 platform, five experimental-treatment and six status-only items (84 unique accessions). None should be called independently resolved merely because a repository or paper was located. The three proposed values remain awaiting a real second curator; the prior-PR entries remain pending that PR's review/merge. The full repository's separate `needs_you.csv` queue is outside this export-based count; no queue row was falsely closed.

## Changes to canonical curation

- **PMID 42208978** and **PRJEB106112**: replace broad PDAC tissue/site-to-check proposal with **Subcutaneous tumor**. The JITC article's KPC tumor experiment and the [E-MTAB-16500 SDRF](https://www.ebi.ac.uk/biostudies/files/E-MTAB-16500/E-MTAB-16500.sdrf.txt) establish mouse tumor profiling; the manifest contains 15 unique sources (not 120 independent samples or the 16 described in the paper), with 10x 5′ v2 chemistry. These linked records should not be counted as independent cohorts.
- **PRJEB42275**: propose **Primary PDAC**, specifically the orthotopic mouse transplant model (not a human primary tumor). [SRA ERX4835891](https://www.ncbi.nlm.nih.gov/sra/ERX4835891) explicitly documents pancreatic orthotopic implantation and Chromium 3′ v3 chemistry; existing curation links the E-MTAB-9954 experiment. Confirm full run-to-model mapping as the second check.

The previous tissue labels and their provenance are preserved in the amended notes. Per `tools/outside_geo.py`, the new rows have blank verifier fields and render as Waiting for second check until an independent curator confirms them. This is intentional; no fabricated verifier, no assumed treatment-naive state.

## Evidence and follow-up files

- `catalog_open_fields.csv`: every flagged field and status-only record from the provided snapshot, with stable export row (header is row 1), accession, study key, species, assay, record, original value, disposition, proposed value (where supported), source URLs, evidence summary and specific follow-up.
- `unresolved_fields.csv`: filter of the same ledger excluding the three canonical proposals and thirteen occurrences covered by prior PR #1; the latter still require review.
- `accession_search_log.csv`: one row per accession, repository link/retrieval result, Europe PMC accession/title search outcome, exact linked literature when identified, and retrieved full-text XML count. An article candidate is not automatically an original paper. Direct searches also used PubMed, publisher pages, GEO/SRA, BioStudies, dbGaP, NGDC, Zenodo, Dryad and other original archives. Repository responses include summary pages and browser challenges; not all full texts or supplements could be opened.

## Review priorities

1. Patient pretreatment: require explicit patient/specimen mapping; baseline or surgery alone does not establish absence of earlier treatment. For OMIX002487, retain the matched primary/liver/portal-blood structure. For the Zenodo 24068169 ICB cohort (seven explicitly naive) versus four progression specimens, split before applying therapy.
2. Tissue: resolve biopsy or implantation site. For GSE274673, GSE345774, GSE272463 and GSE154763, diagnosis/stage alone is insufficient. For GSE212461/GSE212482 two shared GEO samples, resolve the treatment-none versus NAT cohort discrepancy.
3. Technology: obtain capture chemistry, not merely sequencer, Cell Ranger, STAR or Seurat. Human and mouse assays must not inherit each other's platform without mapping.
4. Restricted/private data: GSE288860 lists 2027-12-31 release; GSE282918/GSE282154 linked to Zenodo 23933322 list 2027-02-28. Dates may change; recheck GEO.
5. dbGaP/GSA-controlled data: authorized clinical/sample manifest or author clarification may be necessary. No controlled raw data were accessed.

## Validation and integration

`python tools/check_results.py`: exit 0, 0 problems; 20,567 sample values checked and 18 waiting.

`python tools/build_catalog.py`: exit 0; 777 series, 14,442 samples, 97 hand-curated and 830 imported entries. Existing warnings include GSE173433 (older treated/control disagreement) and PRJNA1420969 (summary without catalog entry). Generated data CSVs are unchanged. This is a source-only PR; after review, rerun the generator on the final merged source tree and commit the generated index, rather than overwrite concurrently proposed generated pages. No live site deployment or merge was performed.

This does not claim complete original full-text review for every accession. Some entries have only an indexed record / bibliographic candidate, and inaccessible or inconclusive studies are explicitly logged rather than guessed.
