# PancHub open-check audit — 2026-12-25

Baseline: public main `1179cb03618e9061c8b5284dd86ee4fd28f1acd5`, whose embedded sample data were built 2026-12-25. This is a **baseline inventory**, not a claim that all outstanding scientific metadata have been independently verified. Counts overlap, and are not additive; the live UI's linked-GEO overlay can replace initial labels after loading. The 927 initial entry objects include 899 Catalog, 21 Related pancreas study, 5 Needs check, 1 Parent study and 1 Atlas resource.

## Complete static inventory

| Layer | Count | File |
|---|---:|---|
| Catalog record field flags | 195 across 107 entries | [catalog_fields.csv](catalog_fields.csv) |
| Entry-level status, review request, or record flag (union) | 207 | [entries.csv](entries.csv) |
| GEO sample rows with non-Complete check status | 83 of 14,451 | [samples.csv](samples.csv) |
| Open ledger requests | 240 of 357 | [requests.csv](requests.csv) |
| Outside-GEO proposed values not second-checked | 13 (including one already-excluded entry) | [external_pending.csv](external_pending.csv) |

Catalog field numbers: 62 tissue, 92 patient therapy, 31 platform, 7 experimental treatment, 2 model, 1 species. GEO sample checks: 71 Needs your help, 9 To check, 3 Waiting for second check. The open ledger covers GEO and outside-GEO sample metadata, study-discovery items and repository searches. Entries can have open ledger requests even where all existing sample rows say Complete. The inventory retains source URLs, exact sample/record flags and ledger selectors to support follow-up. These are flags, not unique patients.

## Source fixes in this PR

| Accession(s) | Correction | Evidence |
|---|---|---|
| GSE194247, GSE235315 | Replace stale vague cohort tissue with Primary PDAC, using already double-checked findings for 5 RNA and 7 spatial libraries. | [RNA finding](../results/GSE194247.csv), [spatial finding](../results/GSE235315.csv), [paper](https://doi.org/10.1186/s13073-024-01287-7) |
| GSE241327, GSE299970 | Primary PDAC for the two tumor ATAC libraries (not adjacent tissue) and one spatial specimen, respectively. | [ATAC finding](../results/GSE241327.csv), [Visium finding](../results/GSE299970.csv) |
| GSE211895 | Three human pancreatic donor sections only; remove the stale rat and mouse groups from the hand card; apply a series-specific R6 scope rule so the 11 B16 melanoma and MC38 colorectal allograft libraries do not remain in PancHub. | [Verified findings](../results/GSE211895.csv), [GEO](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE211895) |
| GSE211644 | Primary PDAC cohort separated from GSM6481925 (IPMN without invasive carcinoma; use existing precursor-lesion category), uninvolved tissue and cultures. | [Verified findings](../results/GSE211644.csv), [paper and Table S2](https://pmc.ncbi.nlm.nih.gov/articles/PMC9547957/) |
| GSE318413 | Split 4 PDOX RNA libraries into 3 pancreatic primary and 1 peritoneal lesion; update deposited organoid library count to 16 (not 15; no claim these are 16 unique patients). | [Verified findings](../results/GSE318413.csv), [Fig. 4A](https://pmc.ncbi.nlm.nih.gov/articles/PMC12998334/) |
| GSE158356 | Replace two obsolete mouse groups with four primary pancreatic tumor libraries; keep five human liver metastases and two normal pancreas controls. | [Verified findings including scaffold exclusions](../results/GSE158356.csv) |
| GSE191203, GSE191193 | Close N75/N78; the existing verified findings already give Subcutaneous tumor for the two ATAC and one RNA libraries. | [ATAC finding](../results/GSE191203.csv), [RNA finding](../results/GSE191193.csv), [paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC10350825/) |
| GSE171603 / GSE171602 (N270) | Ten sorted bulk RNA-seq libraries GSM5229290–GSM5229299 are outside scope, not Smart-seq single-cell data. Mark parent as SuperSeries and retain 2 Chromium libraries GSM5229300–GSM5229301 in GSE171602. | [Bulk child](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE171601), [single-cell child](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE171602), [bulk GSM](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSM5229290), [single-cell GSM](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSM5229300) |

The 3 ledger requests are marked done in the curation source, not by manufacturing new findings. Eight hand-curated entries are corrected. Remaining 237 ledger requests are open. The source corrections deliberately leave generated blocks untouched, in line with the repository's README.

## Remaining work and verification

Do not convert missing patient therapy to treatment-naive, unknown implantation site to primary PDAC, or an unspecified chemistry to 10x without source evidence. Do not treat controlled access as a failed scientific dataset. Prior ledger descriptions document blockers (inaccessible supplements, unreported patient history, sample-to-patient crosswalks, missing repository manifests, source conflicts, second checks). Review these individually; in particular, GSE203612 GSM6177618 has conflicting pancreas/ovarian sample annotations and must not be assigned a site until reconciled. GSE325036 has published evidence of paired scRNA/TCR methods, but exact archive mapping remains unverified. The audit does not represent independent source review of every one of the 240 requests.

Before merge/deployment, run in the full canonical source checkout:

```sh
python tools/check_results.py
python tests/test_audit_scope.py
python tools/build_catalog.py
```

Then inspect regenerated CSVs and generated index blocks: GSE171603 should appear only as a parent link, two GSM5229300–1 retained once, ten bulk GSMs excluded under R7; GSE211895 should retain three human donor samples and exclude the eleven mouse samples under R6. Check the corrected hand cards and candidate request counts. The public mirror is synced from a private main branch, so carry these source fixes into the canonical repository; a public-only change may be overwritten. This PR has not deployed a new version of the site.
