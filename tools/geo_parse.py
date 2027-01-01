"""Read the saved GEO records (data/geo_raw/*.soft.txt) and describe every sample.

Every value shown in the catalog comes from these files, so new columns can be
added here later without opening GEO again. Assay, material, tissue and
treatment status are read from the record text by the rules below. They are not
hand-checked. The original text is always kept next to them.
"""
import glob
import os
import re
from collections import OrderedDict

# --------------------------------------------------------------------------- parsing


def parse_soft(path):
    """Return (series_dict, [sample_dict, ...]). Every value is a list of strings."""
    series, samples, current = OrderedDict(), [], None
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if line.startswith("^SERIES"):
                current = series
            elif line.startswith("^SAMPLE"):
                current = OrderedDict()
                samples.append(current)
            elif line.startswith("!") and current is not None and " = " in line:
                key, value = line[1:].split(" = ", 1)
                current.setdefault(key, []).append(value.strip())
    return series, samples


def load_all(raw_dir):
    series, samples = OrderedDict(), OrderedDict()
    for path in sorted(glob.glob(os.path.join(raw_dir, "*.soft.txt"))):
        acc = os.path.basename(path).split(".")[0]
        record, members = parse_soft(path)
        series[acc] = record
        record["_samples"] = []
        for member in members:
            gsm = member.get("Sample_geo_accession", [""])[0]
            if not gsm:
                continue
            record["_samples"].append(gsm)
            if gsm not in samples:
                member["_series"] = []
                samples[gsm] = member
            samples[gsm]["_series"].append(acc)
    # list the most specific series first (a SuperSeries repeats the samples of its parts)
    for sample in samples.values():
        sample["_series"].sort(key=lambda a: (is_superseries(series[a]), len(series[a]["_samples"]), a))
    return series, samples


def is_superseries(record):
    return any(v.startswith("SuperSeries of:") for v in record.get("Series_relation", []))


def first(record, key, default=""):
    return record.get(key, [default])[0]


def joined(record, *keys, sep=" "):
    return sep.join(v for key in keys for v in record.get(key, []))


def characteristics(sample):
    pairs = []
    for key, values in sample.items():
        if key.startswith("Sample_characteristics_ch"):
            channel = key.rsplit("ch", 1)[1]
            for value in values:
                if ":" in value:
                    name, text = value.split(":", 1)
                else:
                    name, text = "", value
                name = name.strip()
                if channel != "1":
                    name += " (channel %s)" % channel
                pairs.append((name, text.strip()))
    return pairs


def pick(pairs, *names):
    wanted = set(names)
    seen = []
    for name, value in pairs:
        if name.lower() in wanted and value and value.lower() not in EMPTY and value not in seen:
            seen.append(value)
    return "; ".join(seen)


EMPTY = {"na", "n/a", "not applicable", "n.a.", "nan", "-", "none", "unknown", ""}


def rx(pattern):
    return re.compile(pattern, re.I)


def species_of(sample):
    names = []
    for key, values in sample.items():
        if key.startswith("Sample_organism_ch"):
            names += values
    out = []
    for name in names:
        label = {
            "homo sapiens": "Human", "mus musculus": "Mouse", "mus": "Mouse",
            "rattus norvegicus": "Rat", "danio rerio": "Zebrafish",
            "mesocricetus auratus": "Hamster",
        }.get(name.lower(), "Other")
        if label not in out:
            out.append(label)
    return " + ".join(out)


# --------------------------------------------------------------------------- assay

SPATIAL = rx(r"visium|geomx|xenium|cosmx|slide-?seq|stereo-?seq|merfish|digital spatial profil|"
             r"\bDSP\b|space ?ranger|curio ?seeker|\bdbit|spatial(ly)?[ -](resolved[ -])?"
             r"(transcriptom|gene expression|profil|rna|multi-?om)|spatial transcriptomic|molecular cartography|resolve biosciences")
SPATIAL_KIT = rx(r"spatial gene expression (slide|reagent|kit|solution)|visium (spatial |cytassist )?(slide|gene expression|ffpe)|"
                 r"(placed|mounted|sectioned) (on|onto) (the |a )?visium")
DROPLET_KIT = rx(r"chromium (single|next ?gem)|single[ -]cell (3'|5'|gene expression)|gel ?bead|\bGEMs\b")
SC_WORD = rx(r"single[ -]?cells?[ -]?(rna|transcriptom|gene|3'|5'|librar|sequencing|seq|multiom)|"
             r"\bsc-?rna|\bsn-?rna|single[ -]?nucle(us|i)|multiome|\bscRNA|\bsnRNA|\bsingle ((circulating|tumou?r|pancreatic|PDAC|PDA|cancer|epithelial) )+cells?\b")
SC_METHOD = rx(r"10x ?(genomics)? ?(chromium|single|3'|5')|chromium (single|next ?gem|controller|x\b|gem)|"
               r"drop-?seq|\bindrops?\b|seq-?well|split-?seq|\bevercode\b|parse biosciences|"
               r"bd ?rhapsody|gel ?beads?|\bGEMs\b|single[ -]?cells?[ -](rna|transcriptom|3'|5'|gene expression|librar)|"
               r"single[ -]?nucle(us|i)[ -](rna|transcriptom|3'|gene|librar)|\bsc-?rna|\bsn-?rna|multiome|"
               r"chromium .{0,40}single cell|fluidigm c1|\bC1 (system|fluidigm|instrument|chip|IFC)|micromanipulat|"
               r"single[ -]cells? (were )?(captured|picked|micromanipulated)|single[ -]cell capture")
SC_PIPELINE = rx(r"cell ?ranger(?![ -]?(atac))|\bSTARsolo\b|\bkb[- ]count\b|CeleScope|dropEst|Drop-seq tools")
SC_TITLE = rx(r"single[ -]?cell|single[ -]?nucle|\bsc-?rna|\bsn-?rna|\bscRNA|\bsnRNA|multiome|10x")
NUCLEUS = rx(r"single[ -]?nucle|\bsn-?rna|\bsnRNA|\bsn-?atac|\bsnATAC|multiome|nuclei isolation|"
             r"isolat\w* (of )?(single )?nuclei|nuclear rna")
NUCLEUS_TITLE = rx(r"single[ -]?nucle|\bsn-?rna|\bsnRNA|\bsn-?atac|\bsnATAC|multiome|\bnuclei\b|\bsn\b")
CELL_TITLE = rx(r"single[ -]?cell|\bsc-?rna|\bscRNA|\bsc-?atac|\bscATAC")
ATAC_SC_SHORT = rx(r"\bsc-?atac|\bsn-?atac|scATAC|snATAC|single[ -]?(cell|nucle(us|i))[ -]?(multiome[ -]?)?atac|multiome|10x")
ATAC_SC_LONG = rx(r"cell ?ranger[ -]?(atac|arc)|chromium (next ?gem )?single[ -]?cell (atac|multiome)|"
                  r"single[ -]?(cell|nucle(us|i))[ -]?atac|\bs[cn]-?atac|multiome atac|10x multiome|\bArchR\b|\bSignac\b|sci-?atac")

SC_ASSAYS = ("scRNA-seq", "snRNA-seq", "scATAC-seq", "snATAC-seq")
# Libraries made from the same single cells (decided 4 Dec 2026: they take the platform of their cells).
SC_LINKED = ("TCR / BCR sequencing", "Antibody / hashtag library", "CRISPR / barcode library")
TARGET_ASSAYS = SC_ASSAYS + ("ATAC-seq", "Spatial transcriptomics", "Spatial ATAC-seq", "Spatial DNA-seq")


def assay_of(sample, series_record):
    strategy = first(sample, "Sample_library_strategy")
    source = first(sample, "Sample_library_source")
    pairs = characteristics(sample)
    title = first(sample, "Sample_title")
    own = " | ".join([title, joined(sample, "Sample_source_name_ch1", "Sample_description")] +
                     ["%s: %s" % p for p in pairs])
    protocol = joined(sample, "Sample_extract_protocol_ch1", "Sample_growth_protocol_ch1",
                      "Sample_treatment_protocol_ch1")
    processing = joined(sample, "Sample_data_processing")
    series_title = first(series_record, "Series_title")
    library = first(sample, "Sample_library_selection")

    if strategy == "ChIP-Seq":
        if re.search(r"cut ?(&|and) ?(run|tag)|cutandrun|cut&tag|cut_?run|cut_?tag", own + protocol, re.I):
            return "CUT&RUN / CUT&Tag"
        return "ChIP-seq"
    if strategy == "Hi-C":
        return "Hi-C"
    if strategy == "miRNA-Seq":
        return "miRNA-seq"

    if strategy == "ATAC-seq":
        if SPATIAL.search(title) or re.search(r"spatial[ -]atac", own + protocol, re.I):
            return "Spatial ATAC-seq"
        if re.search(r"\bbulk\b", title, re.I):
            return "ATAC-seq"
        single = (source == "genomic single cell" or ATAC_SC_SHORT.search(own) or
                  ATAC_SC_LONG.search(protocol) or ATAC_SC_LONG.search(processing))
        if not single:
            return "ATAC-seq"
        if re.search(r"multiome|cell ?ranger[ -]?arc", protocol + " " + processing, re.I) and not CELL_TITLE.search(title):
            return "snATAC-seq"
        for text in (title, own, series_title, protocol):
            if NUCLEUS_TITLE.search(text) and (text != protocol or NUCLEUS.search(text)):
                return "snATAC-seq"
            if CELL_TITLE.search(text):
                return "scATAC-seq"
        return "scATAC-seq"

    if not strategy:
        if SPATIAL.search(series_title) or SPATIAL.search(own) or SPATIAL.search(protocol) or SPATIAL.search(processing):
            return "Spatial transcriptomics"
        if re.search(r"array|hybridi", protocol + joined(sample, "Sample_hyb_protocol", "Sample_scan_protocol",
                                                          "Sample_label_protocol_ch1"), re.I):
            return "Microarray"
        return "Other / not stated"

    # side libraries that travel with a single-cell or spatial experiment
    main_words = re.search(r"gex|gene expression|\brna\b|rna-?seq|transcriptom|cdna|mrna|\b5'|\b3'", title, re.I)
    if not main_words:
        if re.search(r"(?<![a-z])(sc)?(tcr|bcr)(?![a-z])|(?<![a-z])vdj(?![a-z])|v\(d\)j|immune repertoire", title, re.I):
            return "TCR / BCR sequencing"
        if re.search(r"(?<![a-z])(adt|hto|ab[ _-]?capture|antibody[ -]derived|hashtags?|hashing|cell ?plex|cmo)(?![a-z])|surface protein|feature barcod", title, re.I):
            return "Antibody / hashtag library"
        if re.search(r"(sgrna|crispr|guide|gdna|lineage|barcode)[ _-]?(barcode[ _-]?)?(library|seq|amplicon|enrichment)", title, re.I):
            return "CRISPR / barcode library"
    if re.search(r"whole[ -](exome|genome) seq|\bWES\b|\bWGS\b", title):
        return "DNA sequencing"
    if re.search(r"cut ?(&|and) ?(run|tag)|cutandrun", title, re.I):
        return "CUT&RUN / CUT&Tag"
    if strategy == "OTHER" and re.search(r"(?<![a-z])atac(?![a-z])|[sc|sn]atac", title, re.I) and not main_words:
        return "snATAC-seq" if NUCLEUS_TITLE.search(title + " " + series_title) else "scATAC-seq"

    rna_title = re.search(r"gex|gene expression|(?<![a-z])(sc|sn)?-?rna|rna-?seq", title, re.I)
    if not rna_title and (source.startswith("genomic") or first(sample, "Sample_molecule_ch1") == "genomic DNA"):
        if re.search(r"nome-?seq|scnmt|methyl|bisulfite", title + " " + protocol, re.I):
            return "DNA methylation"
        if re.search(r"crispr|sg-?rna|screen", title + " " + protocol, re.I):
            return "CRISPR / barcode library"
        if re.search(r"exome|whole[ -]genome|(?<![a-z])(wes|wgs)(?![a-z])", title + " " + protocol, re.I):
            return "DNA sequencing"
        if re.search(r"atac", title, re.I):
            nuclei = NUCLEUS_TITLE.search(title + " " + series_title) or re.search(r"multiome|cell ?ranger[ -]?arc", protocol, re.I)
            return "snATAC-seq" if nuclei else "scATAC-seq"
        if re.search(r"space ?ranger|visium", title + " " + protocol, re.I):
            return "Spatial transcriptomics"
        return "Other DNA assay"
    if re.search(r"\bbulk\b", title, re.I):
        return "Bulk RNA-seq"
    cells_in = pick(pairs, "cell number input")
    if cells_in:
        return "scRNA-seq" if cells_in == "1" else "Bulk RNA-seq"

    def nucleus_or_cell():
        if NUCLEUS_TITLE.search(title):
            return "snRNA-seq"
        if CELL_TITLE.search(title):
            return "scRNA-seq"
        if NUCLEUS_TITLE.search(own):
            return "snRNA-seq"
        if CELL_TITLE.search(own):
            return "scRNA-seq"
        rna_protocol = " ".join(part for part in re.split(r"(?<=[.;])\s+", protocol) if not re.search(r"atac", part, re.I))
        if NUCLEUS.search(rna_protocol) or first(sample, "Sample_molecule_ch1") == "nuclear RNA" \
                or re.search(r"multiome|cell ?ranger[ -]?arc|pipeline arc", protocol + " " + processing, re.I) \
                and not re.search(r"single[ -]cell (3'|5'|\u2032)", protocol, re.I):
            return "snRNA-seq"
        if re.search(r"single[ -]?cell", rna_protocol, re.I):
            return "scRNA-seq"
        if NUCLEUS_TITLE.search(series_title):
            return "snRNA-seq"
        return "scRNA-seq"

    if strategy == "Spatial Transcriptomics":
        return "Spatial transcriptomics"
    if SPATIAL.search(title) and not SC_TITLE.search(title.replace("10x", "")):
        return "Spatial transcriptomics"
    if re.search(r"(?<![A-Za-z0-9])ST([-_ ]?\d+)?(?![A-Za-z0-9])", title) and not SC_TITLE.search(title) and \
            re.search(r"spatial", series_title + " " + protocol + " " + joined(series_record, "Series_overall_design"), re.I):
        return "Spatial transcriptomics"
    if re.search(r"\bs[cn]-?rna|single[ -]?(cell|nucle)", title, re.I):
        return nucleus_or_cell()
    if SPATIAL.search(own) and not SC_WORD.search(own):
        return "Spatial transcriptomics"
    if SPATIAL_KIT.search(protocol) and not DROPLET_KIT.search(protocol):
        return "Spatial transcriptomics"
    if SPATIAL.search(protocol) and not SC_METHOD.search(protocol):
        return "Spatial transcriptomics"
    if SPATIAL.search(processing) and not (SC_METHOD.search(protocol) or SC_PIPELINE.search(processing)):
        return "Spatial transcriptomics"
    if source == "transcriptomic single cell":
        return nucleus_or_cell()
    if SC_WORD.search(own) or SC_METHOD.search(protocol):
        return nucleus_or_cell()
    if SC_PIPELINE.search(processing) or re.search(r"10x|chromium", title + " " + library, re.I):
        return nucleus_or_cell()
    if strategy == "RNA-Seq":
        about = " ".join([series_title, joined(series_record, "Series_summary", "Series_overall_design")])
        if SC_TITLE.search(about) and not re.search(r"\bbulk\b|smart-?seq|quantseq", about, re.I) and not re.search(
                r"total rna (was |were )?(isolated|extracted|purified|harvested)|rna (for rna-?seq )?was (isolated|extracted|harvested)|"
                r"rneasy|trizol|qiazol|quantseq|\bbulk\b", protocol, re.I):
            return "RNA-seq (single-cell or bulk not stated)"
        return "Bulk RNA-seq"
    return "Other / not stated"


def platform_of(sample, assay):
    tiers = [first(sample, "Sample_title") + " " + joined(sample, "Sample_source_name_ch1", "Sample_description",
                                                           "Sample_characteristics_ch1"),
             joined(sample, "Sample_extract_protocol_ch1", "Sample_growth_protocol_ch1"),
             joined(sample, "Sample_data_processing")]
    if assay.startswith("Spatial"):
        table = [("Visium HD", r"visium[ -]?hd"), ("Xenium", r"xenium"), ("CosMx", r"cosmx"),
                 ("Molecular Cartography", r"molecular cartography|resolve biosciences"),
                 ("GeoMx", r"geomx|digital spatial profil"), ("Visium", r"visium|space ?ranger|cytassist|spatial gene expression"),
                 ("Stereo-seq", r"stereo-?seq"), ("Slide-seq", r"slide-?seq|curio"), ("MERFISH", r"merfish|merscope"),
                 ("Array-based ST", r"spatial transcriptomics (slide|array)|\bST arrays?\b")]
    elif assay in SC_ASSAYS + SC_LINKED:
        table = [("10x Multiome", r"multiome|cell ?ranger[ -]?arc"), ("BD Rhapsody", r"rhapsody"),
                 ("Parse Evercode", r"evercode|parse biosciences|split-?pipe"), ("Seq-Well", r"seq-?well"),
                 ("inDrop", r"\bindrops?\b"), ("Drop-seq", r"drop-?seq"), ("Fluidigm C1", r"fluidigm c1|\bC1 (system|fluidigm|instrument|chip|IFC)"),
                 ("10x Chromium", r"10x ?genomic|chromium|cell ?ranger|(?<![0-9])10x[ -](single|3'|5'|3\u2032|5\u2032|multiome|sc|sn|gex|v[23]\b|platform|librar|protocol)"),
                 ("Smart-seq", r"smart-?seq"), ("HIVE", r"\bHIVE\b|honeycomb"), ("ICELL8", r"icell ?8"),
                 ("DNBelab C4", r"dnbelab"), ("SeekOne", r"seekone|seekgene"), ("Singleron GEXSCOPE", r"gexscope|singleron"),
                 ("MobiNova", r"mobinova"), ("CEL-Seq2", r"cel-?seq ?2"), ("PIPseq", r"pipseq|pipseeker"),
                 ("Bio-Rad ddSEQ", r"ddseq|surecell"), ("Micromanipulation (manual picking)", r"micromanipulat")]
    else:
        return ""
    if assay in SC_ASSAYS:
        everything = " ".join(tiers)
        if re.search(r"multiome|cell ?ranger[ -]?arc|pipeline arc", everything, re.I) and \
                not re.search(r"single[ -]cell (3'|5'|\u2032)|chromium (next ?gem )?single[ -]cell (3|5)", everything, re.I):
            return "10x Multiome"
    if assay == "Spatial transcriptomics" and re.search(r"(?<![A-Za-z0-9])ST([-_ ]?\d+)?(?![A-Za-z0-9])", tiers[0]) \
            and re.search(r"spatially barcoded arrays?", " ".join(tiers), re.I):
        return "Array-based ST"
    for text in tiers:
        for name, pattern in table:
            if re.search(pattern, text, re.I):
                return name
    if assay in SC_ASSAYS + SC_LINKED and re.search(r"(?<![0-9a-z])10x(?![0-9a-z])", first(sample, "Sample_title"), re.I):
        return "10x Chromium"
    return ""


# --------------------------------------------------------------------------- material and tissue

MODELS = ("Patient specimen", "Mouse model", "PDX / xenograft", "Organoid", "Cell line", "Primary cell culture",
          "Other animal model")


def material_of(sample, species):
    pairs = characteristics(sample)
    title = first(sample, "Sample_title")
    source = joined(sample, "Sample_source_name_ch1")
    keep = [value for name, value in pairs
            if not re.search(r"genotype|strain|allele|antibody|batch", name, re.I) and value.lower() not in EMPTY]
    own = " | ".join([title, source] + keep)
    cell_line = pick(pairs, "cell line", "cell_line", "cellline", "cell line name")
    if re.match(r"^(primary( cells?)?|--+|no|none|not a cell line)$", cell_line, re.I):
        cell_line = ""
    tissue = pick(pairs, "tissue", "tissue type", "biopsy site", "tissue source", "organ") + " " + source

    if re.search(r"xenograft|\bPDOX|\bPDX(?!-?1(?!\d))(?![a-z])|\bCDX\b|patient[- ]derived xeno", own, re.I):
        return "PDX / xenograft"
    if re.search(r"organoid|\btumou?roid|\bPDOs?\b", own, re.I):
        return "Organoid"
    transplanted = re.search(r"orthotopic|allograft|syngeneic|subcutaneous|implant|inject|transplant", own, re.I)
    in_animal = re.search(r"tumou?r|metasta|liver|lung|pancreas", tissue, re.I)
    if transplanted and in_animal and species == "Mouse":
        return "Mouse model"
    if re.search(r"primary (cell )?cultures?|primary (human |mouse )?(CAF|fibroblast|stellate)|patient[- ]derived (cell|culture|CAF)",
                 own + " " + cell_line, re.I):
        return "Primary cell culture"
    cultured = re.search(r"cell[ -]?lines?\b|cultured|in vitro|monolayer", title + " " + source, re.I)
    if (cell_line and not (species == "Mouse" and re.search(r"tumou?r", tissue, re.I) and transplanted)) or cultured:
        return "Cell line"
    if species.startswith("Human"):
        return "Patient specimen"
    if species == "Mouse":
        return "Mouse model"
    return "Other animal model"


OTHER_ORGANS = r"lung|breast|colon|colorectal|melanoma|ovar|gastric|prostat|glio|renal|kidney|bladder|head and neck|esophag|hepatocellular|cholangio|endometri|lymphoma|leukemia|sarcoma|thyroid|cervi"


def tissue_text(sample):
    pairs = characteristics(sample)
    written = pick(pairs, "tissue", "tissue type", "tissue_type", "biopsy site", "tissue source", "organ",
                   "tissue subtype", "tumor location", "tumor.location", "tumor_site", "location", "harvest-site",
                   "tissue/specimen type", "origin", "site")
    return written or first(sample, "Sample_source_name_ch1")


def tissue_of(sample, model):
    if model == "Mixed or pooled":
        return model
    if model in ("Cell line", "Organoid", "Primary cell culture"):
        return ""
    pairs = characteristics(sample)
    written = tissue_text(sample)
    state = pick(pairs, "disease state", "diseasestatus", "disease", "pathology", "condition", "diagnosis",
                 "disease pathology", "aoi pathology", "histology", "sample type", "tumor type", "cancer type")
    text = " | ".join([written, first(sample, "Sample_source_name_ch1"), state, first(sample, "Sample_title")]).lower()
    place = (written + " " + first(sample, "Sample_source_name_ch1")).lower()
    pancreas = re.search(r"pancrea|pdac|\bpda\b|panin|ipmn|acinar", text)
    if re.search(r"normal\w*\s*(,|and|/|\+|&|or)\s*tumou?r|tumou?r\w*\s*(,|and|/|\+|&|or)\s*(adjacent )?normal", written, re.I):
        return "Mixed tumor and normal"
    if re.search(r"pbmc|blood|\bplasma\b|buffy", place):
        return "Blood / PBMC"
    normal = re.search(r"\bnormal\b|healthy|adjacent|non-?tumou?r|non-?malignant|uninvolved|\bNAT\b", written + " | " + state, re.I)
    metastatic = re.search(r"metasta|\bmets?\b", text)
    if re.search(r"liver|hepatic", place):
        if normal and not metastatic:
            return "Non-malignant liver"
        return "Liver metastasis" if metastatic else "Liver"
    if re.search(r"lymph[ -]?node", place):
        return "Lymph node metastasis" if metastatic else "Lymph node"
    if re.search(r"\blung", place) and pancreas:
        return "Lung metastasis" if metastatic else "Lung"
    if re.search(r"periton|ascites|oment", place):
        return "Peritoneum / ascites"
    if re.search(r"spleen", place):
        return "Spleen"
    if re.search(r"bone marrow", place):
        return "Bone marrow"
    if not pancreas and re.search(OTHER_ORGANS, text):
        return "Other organ or cancer"
    if re.search(r"pancreatitis|caerulein|cerulein", written + " " + state, re.I):
        return "Pancreatitis / injury"
    if re.search(r"panin|ipmn|\bmcn\b|precursor|pre-?neoplas|pre-?malignan|intraepithelial neoplasia", written + " " + state, re.I):
        return "PanIN / precursor lesion"
    if re.search(r"acinar[- ]to[- ]ductal|\bADM\b", written + " " + state):
        return "Acinar ductal metaplasia"
    if re.search(r"neuroendocrine|pannet|\bPNET\b", text, re.I):
        return "Other pancreatic tumor"
    if normal and re.search(r"pancrea", text):
        return "Non-malignant tissue"
    if re.search(r"\bislets?\b", place):
        return "Pancreatic islets"
    if metastatic:
        return "Metastatic PDAC"
    if re.search(r"primary (pancreatic )?(tumou?r|pdac|pda\b|pancreatic (cancer|ductal|adeno))", text):
        return "Primary PDAC"
    if re.search(r"pdac|\bpda\b|ductal adenocarcinoma|pancreatic (cancer|tumou?r|adenocarcinoma|carcinoma)|tumou?r|adenocarcinoma", text):
        return "PDAC tissue, site unspecified" if pancreas else "Tumor, organ not stated"
    if pancreas:
        return "Pancreatic tissue"
    return ""


# --------------------------------------------------------------------------- treatment

UNTREATED = "Untreated"
TREATED = "Treated"
CONTROL = "Vehicle / control"
INDUCED = "Induction or injury"
BEFORE = "Pre-treatment sample"
UNCLEAR = "Other or unclear (read text)"
NOT_APPLICABLE = "Not applicable"
NOT_STATED = "Not stated"
STATUSES = (UNTREATED, TREATED, BEFORE, CONTROL, INDUCED, UNCLEAR, NOT_APPLICABLE, NOT_STATED)

# fields that decide the status
MAIN_KEYS = rx(r"^(treatment|treatment / other annotation|treatment status|treatment_status|treatment history|"
               r"treatments?|therapy|drug|drug treatment|compound|mice treatment|prior treatment|pre-?treatment|"
               r"neoadjuvant( therapy| treatment| chemotherapy)?|neoadjuvant_therapy|chemotherapy|"
               r"preoperative (treatment|therapy)|treatment group|treatment arm)$")
TIMING_KEYS = rx(r"biopsy timepoint|treatment stage|treatment time ?point|sample collection time ?point|^time ?point$")
# everything shown as "treatment as written"
SHOWN_KEYS = rx(r"treat|therap|neoadj|chemo|drug|compound|^agent|stimul|inject|diet|response|biopsy timepoint|regimen")

UNTREATED_VALUE = rx(r"^(untreated|un-treated|none|no|no[ _-]treatment|not treated|not tretaed|w/o treatment|without treatment|"
                     r"na[iï]ve|untreated control|none \(untreated\)|bulk cell line, untreated|"
                     r"(treatment|chemo(therapy)?|therapy)[ _-]?na[iï]ve( (pda|pdac|patient|tumou?r))?|"
                     r"no (prior |neoadjuvant )?(treatment|therapy|chemotherapy))\.?$")
CONTROL_VALUE = rx(r"^(vehicle|veh\b|dmso|saline|pbs|igg|isotype|mock|control\b|ctrl\b|sham|carrier|corn oil|normal feed|aqua dest|water\b)")
INDUCTION = rx(r"tamoxifen|c(a)?erulein|doxycycline|\bdox(on|off)?\b|diphtheria|pancreatitis|\bCIP[_ ]")
DRUG_NAMES = (r"gemcitabine|folfirinox|folfox|folfiri|abraxane|paclitaxel|capecitabine|cisplatin|oxaliplatin|irinotecan|"
              r"5-?fu\b|fluorouracil|erlotinib|neoadjuvant|chemo(?!.{0,4}na)|radio|radiation|\bsbrt\b|\bgy\b|trametinib|mrtx|"
              r"rmc[- ]?\d|amg ?510|sotorasib|adagrasib|chloroquine|\banti-|(?<![a-z])a(pd-?l?1|cd\d+|ctla|tnf)|ctla|inhibitor|"
              r"agonist|antagonist|antibody|\w+mab\b|\bmab\b|\w+(tinib|ciclib|parib)\b|vaccine|vax|car[- ]?t\b|\bifn|interferon|"
              r"tgf|\bil-?\d+\b|losartan|paricalcitol|lgk-?974|sb505124|chidamide|elraglusib|inflachromene|rapamycin|metformin|"
              r"dexamethasone|\blps\b|5-aza|perhexiline")
DRUG = rx(DRUG_NAMES + r"|(?<!un)(?<!not )\btreated\b|\d ?(µ|u|n|m)(g|m)(/(ml|kg))?\b|\bstimulat")
DRUG_NAME = rx(DRUG_NAMES)


def classify_value(value, series_acc=""):
    text = value.strip()
    low = text.lower()
    if low in ("na", "n/a", "not applicable", "n.a.", "nan", "-"):
        return NOT_APPLICABLE
    if low in ("unknown", "not available", "not reported", ""):
        return NOT_STATED
    if UNTREATED_VALUE.match(text):
        return UNTREATED
    if re.search(r"pooled sample|mixed sample|mixed|with or without|before and after|treated with vehicle,|"
                 r"excluded|no template|sorted|negitive", low):
        return UNCLEAR
    if series_acc in ("GSE202051", "GSE199102") and re.match(r"^crt(l|ln)?$", low):
        return TREATED
    if low == "crt":
        return TREATED
    if re.search(r"\b(sensitive|resistant)$", low):
        return UNCLEAR
    listed = [part.strip() for part in re.split(r",| & | and ", low) if part.strip()]
    if len(listed) > 1 and any(CONTROL_VALUE.match(p) or UNTREATED_VALUE.match(p) for p in listed) \
            and any(DRUG_NAME.search(p) for p in listed):
        return UNCLEAR
    if UNTREATED_VALUE.match(listed[0] if listed else low) is None and re.search(r"\buntreated\b|\bna[iï]ve\b", low):
        if re.search(r"treatment[- ]na[iï]ve|chemo(therapy)?[- ]na[iï]ve", low) and not DRUG.search(low):
            return UNTREATED
        return UNCLEAR
    if CONTROL_VALUE.match(text):
        return TREATED if "+" in text and DRUG.search(text.split("+", 1)[1]) else CONTROL
    if INDUCTION.search(text):
        return TREATED if DRUG_NAME.search(INDUCTION.sub(" ", text)) else INDUCED
    if DRUG.search(text) or re.search(r"\b[A-Z0-9]{2,}i\b", text):
        return TREATED
    return UNCLEAR


def treatment_of(sample, series_acc):
    pairs = characteristics(sample)
    shown = ["%s: %s" % (n, v) for n, v in pairs if SHOWN_KEYS.search(n)]
    timing = None
    for name, value in pairs:
        if TIMING_KEYS.search(name):
            low = value.lower().replace("_", "-")
            if re.match(r"^(pre($|-)|baseline|before)", low):
                timing = BEFORE
            elif re.match(r"^(on($|-)|post($|-)|after|during)", low):
                timing = TREATED
            if timing:
                if "%s: %s" % (name, value) not in shown:
                    shown.append("%s: %s" % (name, value))
                break
    found = []
    for name, value in pairs:
        if not MAIN_KEYS.match(name.strip()):
            continue
        key = name.lower()
        if value.strip().lower() == "yes" and key.startswith(("neoadj", "chemo", "prior", "pre")):
            found.append(TREATED)
        elif value.strip().lower() in ("no", "none") and key.startswith("treatment arm"):
            found.append(UNCLEAR)
        elif key == "treatment arm" and len(value.strip()) <= 2:
            found.append(UNCLEAR)
        else:
            found.append(classify_value(value, series_acc))
    if not found:
        for name, value in pairs:
            if name.lower() in ("condition", "disease state", "culture condition") and \
                    re.match(r"^(untreated|(treatment|chemo(therapy)?)[ -]?na[iï]ve)$", value.strip(), re.I):
                found.append(UNTREATED)
    if timing:
        status = timing
    else:
        real = [s for s in found if s not in (NOT_APPLICABLE, NOT_STATED)]
        if not real:
            status = NOT_APPLICABLE if NOT_APPLICABLE in found else NOT_STATED
        elif UNCLEAR in real:
            status = UNCLEAR
        elif TREATED in real:
            status = UNCLEAR if UNTREATED in real else TREATED
        elif INDUCED in real:
            status = INDUCED
        elif CONTROL in real:
            status = CONTROL
        else:
            status = UNTREATED
    return status, "; ".join(shown)


# --------------------------------------------------------------------------- genome assembly

ASSEMBLY_LINE = rx(r"^\s*(assembly|genome[_ ]?build|genome[_ ]assembly|reference genome)\s*[:=]\s*(.+)$")
BUILDS = [
    ("GRCh38", r"GRCh38|hg38|human build 38"), ("GRCh37", r"GRCh37|hg19|human build 37|\bb37\b"),
    ("GRCm39", r"GRCm39|\bmm39"), ("GRCm38", r"GRCm38|\bmm10"), ("mm9", r"\bmm9\b|MGSCv37|NCBIM37"),
    ("T2T-CHM13", r"T2T|CHM13"), ("Rat", r"\brn[67]\b|Rnor|mRatBN"), ("GRCz11", r"GRCz1[01]|danRer1[01]"),
]


def builds_in(text):
    return [name for name, pattern in BUILDS if re.search(r"(?<![a-z])(%s)" % pattern, text, re.I)]


def assembly_of(sample):
    lines = sample.get("Sample_data_processing", [])
    written = [m.group(2).strip() for m in (ASSEMBLY_LINE.match(line) for line in lines) if m]
    text = " | ".join(written)
    found = builds_in(text)
    if not found:
        found = builds_in(" ".join(lines))
    return ("; ".join(found) if found else "Not stated"), text


# --------------------------------------------------------------------------- one flat row per sample

CSV_COLUMNS = [
    ("gsm", "Sample"), ("series", "Series"), ("title", "Sample title"), ("species", "Species"),
    ("source_name", "Source name"), ("assay", "Assay (read from record)"), ("platform", "Technology"),
    ("model", "Material (read from record)"), ("tissue", "Tissue group"),
    ("tissue_written", "Tissue as written"), ("ptx", "Patient therapy before sampling"),
    ("ptx_detail", "Patient therapy detail"), ("ptx_basis", "Patient therapy inferred, not stated by authors"),
    ("ptx_evidence", "Patient therapy evidence"), ("ptx_confidence", "Patient therapy confidence"),
    ("ptx_source", "Patient therapy source"), ("ptx_regimen", "Regimen"),
    ("ptx_regimen_level", "Regimen evidence"),
    ("exp", "Experimental treatment"),
    ("exp_detail", "Experimental treatment detail"), ("check", "Check status"),
    ("check_notes", "Check notes"),
    ("treatment_written", "Treatment as written"), ("treatment_protocol", "Treatment protocol"),
    ("disease", "Disease or pathology"), ("cell_type", "Cell type"), ("cell_line", "Cell line"),
    ("genotype", "Genotype"), ("strain", "Strain"), ("sex", "Sex"), ("age", "Age"),
    ("characteristics", "All characteristics"), ("description", "Description"),
    ("instrument", "Instrument model"), ("assembly", "Genome assembly"),
    ("assembly_written", "Assembly as written"), ("library_strategy", "Library strategy"),
    ("library_source", "Library source"), ("library_selection", "Library selection"), ("molecule", "Molecule"),
    ("gpl", "GEO platform"), ("growth_protocol", "Growth protocol"), ("submitted", "Submitted"),
    ("public", "Public"), ("files", "Supplementary files"), ("url", "GEO sample page"),
]


def sample_row(gsm, sample, series):
    acc = sample["_series"][0]
    pairs = characteristics(sample)
    species = species_of(sample)
    assay = assay_of(sample, series[acc])
    model = material_of(sample, species)
    status, treatment_written = treatment_of(sample, acc)
    assembly, assembly_written = assembly_of(sample)
    files = [v for k, vs in sample.items() if k.startswith("Sample_supplementary_file") for v in vs if v != "NONE"]
    public = first(sample, "Sample_status")
    return {
        "gsm": gsm, "series": ";".join(sample["_series"]), "title": first(sample, "Sample_title"), "species": species,
        "source_name": joined(sample, "Sample_source_name_ch1", sep="; "), "assay": assay,
        "platform": platform_of(sample, assay), "model": model, "tissue": tissue_of(sample, model),
        "tissue_written": tissue_text(sample), "status": status, "treatment_written": treatment_written,
        "treatment_protocol": joined(sample, "Sample_treatment_protocol_ch1"),
        "disease": pick(pairs, "disease state", "diseasestatus", "disease", "pathology", "diagnosis", "disease pathology"),
        "cell_type": pick(pairs, "cell type", "cell_type", "sorted cell_type", "cell subpopulation"),
        "cell_line": pick(pairs, "cell line", "cell_line", "cellline"),
        "genotype": pick(pairs, "genotype", "detailed genotype", "genotype/variation", "alleles", "alleles (gemm)"),
        "strain": pick(pairs, "strain", "strain background"), "sex": pick(pairs, "sex", "gender", "patient sex"),
        "age": pick(pairs, "age", "patient age", "diagnosis.age"),
        "characteristics": " | ".join("%s: %s" % p if p[0] else p[1] for p in pairs),
        "description": joined(sample, "Sample_description", sep=" | "),
        "instrument": joined(sample, "Sample_instrument_model", sep="; ") or "Not stated",
        "assembly": assembly, "assembly_written": assembly_written,
        "library_strategy": first(sample, "Sample_library_strategy"),
        "library_source": first(sample, "Sample_library_source"),
        "library_selection": first(sample, "Sample_library_selection"),
        "molecule": first(sample, "Sample_molecule_ch1"), "gpl": first(sample, "Sample_platform_id"),
        "growth_protocol": joined(sample, "Sample_growth_protocol_ch1"),
        "submitted": first(sample, "Sample_submission_date"),
        "public": public.replace("Public on ", ""), "files": " ".join(files),
        "url": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=" + gsm,
    }
