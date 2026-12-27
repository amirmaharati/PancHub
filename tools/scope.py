"""Which GEO samples belong in PancHub: pancreas samples (R1-R6) of in-scope assays (R7) only (Amir, 11 Dec 2026).

PancHub keeps samples of the pancreas, pancreatic tumours and their metastases, pancreatic cell
models (cell lines, organoids, primary cultures, PDX) and stem cells made into pancreas cells.
It also keeps blood, spleen, bone marrow, lymph node and liver taken from pancreatic cancer
patients or animals (host organs of a pancreatic study). Everything else is left out:

  R1  tissue group "Other organ or cancer" (another organ, another cancer, whole organism)
  R2  a pool of many organs, or a pool from a multi-organ series that names nothing pancreatic
  R3  a cell line or tumour model that is not pancreatic (pools that include a pancreatic line stay)
  R4  the sample text names another cancer or organ model and nothing pancreatic (not applied to
      pancreatic tumour, metastasis and lesion tissue groups)
  R5  a multi-organ series (one with R1 samples and no pancreatic disease sample, such as a normal
      organ atlas): every sample whose text names nothing pancreatic
  R6  pan-cancer or multi-tissue series whose sample titles give the cancer type or organ: only
      pancreatic titles stay (PAN_CANCER below)
  R7  an assay outside PancHub's scope (Amir, 11 Dec 2026): bulk RNA-seq, ChIP-seq, CUT&RUN, DNA
      methylation, microarray, Hi-C, DNA sequencing, bulk CRISPR or barcode counts, unstated assays.
      Kept: single-cell and single-nucleus RNA and ATAC, spatial, bulk ATAC-seq, and the TCR/BCR and
      hashtag libraries of single-cell runs.

The build writes the samples it leaves out to data/samples_left_out.csv with the rule.
To keep a sample that a rule drops, add it to KEEP below with the reason.
"""
import re

import geo_parse as geo

PANCREATIC_WORDS = re.compile(
    r"pancrea|\bpdac\b|\bpaad\b|\bpaca\b|\bpda\b|\bkpc|\bkc\b|panin|ipmn|islet|insulin|\bpnet|pannet|"
    r"acinar|ductal adenocarcinoma|\bbeta[- ]cell|\bbeta-tc|capan|panc[- ]?0?[0-9]|\bpanc1\b|\bpanc-1\b|"
    r"bxpc|aspc|mia ?paca|hpaf|suit-?2|cfpac|sw1990|patu|kp4|pk45|hs ?766|hs700t|t3m4|"
    r"hpde|hpne|\bpsc\d?\b|stellate|colo ?357", re.I)

OTHER_CANCER_WORDS = re.compile(
    r"melanoma|breast|colorectal|\bcolon\b|lung (cancer|adeno)|\bnsclc\b|glioblastoma|glioma|"
    r"\brenal\b|kidney|prostate|ovar(y|ian)|leuka?emi|lymphoma|hepatocellular|\bhek ?293|cervical|"
    r"gastric|esophag|bladder|neuroblastoma|sarcoma|myeloma|cholangio|thyroid|endometri|uter(us|ine)|"
    r"tonsil|tongue|lung carcinoma|lung tumou?r|pharyn|head and neck|rectum|cecum|rectosigmoid|lung organoid|liver and spleen|"
    r"\bakps\b|embryonic fibroblast|\bmefs?\b|\bthp-?1\b|detroit ?562", re.I)

# Cell lines and tumour models of other organs (lower case, as written in GEO).
NON_PANCREATIC_LINES = {
    "hct-15", "mel270", "b16f10", "b16-f10", "b16", "mc38", "renca", "4t1", "mcf-7", "mcf7", "hcc1806",
    "llc", "ll2", "ct26", "ct26wt", "detroit 562", "es-2", "hcc1954", "sf268", "rvh-421", "skg-ii",
    "ovcar-8", "hek293t", "hek293t and nih/3t3", "hek293t and ms5", "nih/3t3", "ms5", "t98g",
    "raw 264.7", "mc9-cell", "mmtv-pymt", "mmt-pymt gemm females", "emt6", "gl261", "h23", "h441",
    "h2030", "h2122", "thp-1", "huvec", "gm12878", "a549", "ht29", "hap1", "k562", "jurkat",
    "e14", "cj7", "1383d6", "a375", "mewo",
}

ASSAYS_IN_SCOPE = set(geo.TARGET_ASSAYS) | {"TCR / BCR sequencing", "Antibody / hashtag library"}

HOST_ORGANS = {"Liver", "Spleen", "Blood / PBMC", "Bone marrow", "Lymph node", "Non-malignant liver"}

DISEASE_GROUPS = {
    "Primary PDAC", "PanIN / precursor lesion", "Pancreatitis / injury", "Acinar ductal metaplasia",
    "Liver metastasis", "Lung metastasis", "Lymph node metastasis", "Peritoneum / ascites",
    "Metastatic PDAC", "Metastatic PDAC (a metastasis, organ not given)", "Subcutaneous tumor",
    "Other pancreatic tumor", "Mixed tumor and normal", "PDAC tissue (site to check)",
    "Tumor (organ to check)", "Pancreatic islets",
}
PANCREATIC_DISEASE_WORDS = re.compile(
    r"pdac|\bpda\b|\bkpc|\bkc\b|tumou?r|cancer|carcinoma|metasta|panin|ipmn|pancreatitis|caerulein|"
    r"kras|insulinoma|\bpnet|pannet|diabet|\bt1d\b|\bt2d\b|\bnod\b", re.I)

# Pan-cancer series: a regular expression on the sample title that marks the pancreatic samples.
PAN_CANCER = {
    "GSE212890": r"^PACA-",
    "GSE211895": r"^Donor[ABC],",  # three human PDAC sections; also B16 melanoma, MC38 colon and rat tissue
    "GSE206256": r"^Pancrea(tic cancer|s) 3D in vitro vascular network$",  # also marrow, heart, skin and lung cultures
    "GSE256014": r"^pancreas",   # USPPAR methods paper: also liver, spleen, PBMC, maize and cell lines
}

# Samples a pancreas rule (R1-R6) would drop but that belong in PancHub: {"GSM...": "reason"}.
# The assay rule R7 still applies to them.
KEEP = {
    "GSM8269393": "P14 CD8 T cells from KPC-GP tumours (GSE290082)",
    "GSM8269404": "P14 CD8 T cells from KPC-GP tumours (GSE290082)",
    "GSM4008723": "stem cells made into pancreatic islet cells (GSE134355)",
    "GSM7957064": "macrophages co-cultured with patient PDAC organoids (FPCO, GSE249673)",
}

# Entries outside GEO taken out of PancHub, with the reason (Amir, 25 Dec 2026). They stay in
# data/search_datasets.json and curation/outside_geo.csv; the build leaves them off the page.
ENTRIES_LEFT_OUT = {
    "PRJNA851257": "bulk RNA-seq of PANC-1 cells with or without RSL3 (R7)",
    "PRJNA1420969": "bulk RNA-seq of capan-1 cells with or without HAS2 overexpression (R7); no cell barcodes in the raw reads",
}


def _text(row):
    return " ".join(row.get(k, "") for k in ("title", "source_name", "cell_type", "cell_line", "disease",
                                             "tissue_written", "characteristics"))


def _lines(cell_line):
    parts = re.split(r"\s*(?:;|,| - | and |\+)\s*", cell_line.strip().lower())
    return [p for p in (x.strip(" .") for x in parts) if p]


def reason_left_out(row, disease_series, atlas_series=()):
    """Return the rule that leaves this sample out, or '' if it belongs in PancHub."""
    why = _reason_not_pancreas(row, disease_series, atlas_series)
    if why:
        return why
    if row["assay"] not in ASSAYS_IN_SCOPE:
        return "R7 assay out of scope (bulk or other non-single-cell assay)"
    return ""


def _reason_not_pancreas(row, disease_series, atlas_series):
    if row["gsm"] in KEEP:
        return ""
    series = row["series"].split(";")
    text = _text(row)
    pancreatic = bool(PANCREATIC_WORDS.search(text))
    for acc in series:
        if acc in PAN_CANCER:
            return "" if re.search(PAN_CANCER[acc], row["title"]) else "R6 pan-cancer or multi-tissue series, not a pancreatic sample"
    tissue = row["tissue"]
    if tissue == "Other organ or cancer":
        return "R1 other organ or cancer"
    written = row.get("tissue_written", "")
    if tissue == "Mixed or pooled" and (written.count(",") >= 2 or re.search(r"\borgans\b", written, re.I)
                                        or (any(acc in atlas_series for acc in series) and not pancreatic)):
        return "R2 pool of many organs, or a pool with nothing pancreatic"
    lines = _lines(row.get("cell_line", ""))
    if lines and all(l in NON_PANCREATIC_LINES for l in lines):
        return "R3 non-pancreatic cell line or tumour model"
    if OTHER_CANCER_WORDS.search(text) and not pancreatic and tissue not in DISEASE_GROUPS:
        return "R4 another cancer or organ named, nothing pancreatic"
    if any(acc in atlas_series and acc not in disease_series for acc in series) and not pancreatic:
        return "R5 multi-organ series without pancreatic disease, sample names nothing pancreatic"
    return ""


def split(rows):
    """rows: {gsm: sample row}. Returns {gsm: rule} for the samples PancHub leaves out."""
    disease_series, atlas_series = set(), set()
    for row in rows.values():
        if row["tissue"] in DISEASE_GROUPS:
            disease_series.update(row["series"].split(";"))
        if row["tissue"] == "Other organ or cancer":
            atlas_series.update(row["series"].split(";"))
    out = {}
    for gsm, row in rows.items():
        why = reason_left_out(row, disease_series, atlas_series)
        if why:
            out[gsm] = why
    return out
