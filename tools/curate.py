"""Turn the rule-read sample rows into catalog values.

Order of work, applied by tools/build_catalog.py:
  1. curation/corrections.csv   fixes to type, assay, tissue, technology or assembly, each with a quote
  2. no-template controls       empty wells, not samples
  3. two treatment fields       patient therapy before sampling, experimental treatment
  4. open tags                  no blank or "Not stated" value is left unexplained
  5. curation/lab_treatment.csv "Treated" or "Untreated" for cells, organoids and animals
  6. curation/results/*.csv     findings; only rows checked by a second reader are used as answers
  7. curation/needs_you.csv     things the agents could not open
  8. curation/inferred_therapy.csv  patient therapy that the authors did not state; shown as "inferred",
                                     with a confidence level and a link
  9. curation/regimens.csv          the drugs that treated patients had, and if the source names them for the
                                     patient or sample, or only for the study as a whole
  9. one "check status" per sample

Experimental treatment has two answers. "Treated": something was applied to the sample (drug, knockdown,
knockout, overexpression, injury, radiation, low oxygen, co-culture, ...). "Untreated": nothing was applied,
or only a control (vehicle, DMSO, saline, control siRNA, empty vector), or only the switch that builds the
model in a control animal. Pools of both are "Mixed or pooled".
"""
import collections
import re

import check_results as check
import geo_parse as geo

TODO = "To check"
HELP = "Needs your help"
WAIT = "Waiting for second check"
COMPLETE = "Complete"
OPEN = (TODO, HELP, WAIT)
NA = "Not applicable"
NAIVE = "Treatment-naive"
BEFORE_SAMPLING = "Treated before sampling"
DURING = "Sampled during treatment"
NOT_PATIENT = "Not a cancer patient (donor or control)"
MIXED = "Mixed or pooled"
TREATED = "Treated"
UNTREATED = "Untreated"
BOTH = "Treated and untreated"
LAB_VALUES = (TREATED, UNTREATED, MIXED, TODO)
# Words used in findings written before the two answers were agreed.
TWO_ANSWERS = {"None": UNTREATED, "Vehicle or control": UNTREATED, "Drug or agent": TREATED,
               "Genetic perturbation": TREATED, "Disease induction or injury": TREATED,
               "Other intervention": TREATED}
NTC = "No-template control"
BULK_TECH = "Not applicable (no single-cell platform)"
SINGLE_CELL_OR_SPATIAL = {"scRNA-seq", "snRNA-seq", "Spatial transcriptomics", "Spatial ATAC-seq",
                          "Spatial DNA-seq", "scATAC-seq", "snATAC-seq", "TCR / BCR sequencing",
                          "Antibody / hashtag library", "CRISPR / barcode library"}
VAGUE_NAMES = {"PDAC tissue, site unspecified": "PDAC tissue (site to check)",
               "Tumor, organ not stated": "Tumor (organ to check)"}
VAGUE_TISSUE = set(VAGUE_NAMES.values())
# User decision (4 Dec 2026): cultured material gets no tissue site unless one is already known.
CULTURED = ("Cell line", "Organoid", "Primary cell culture")
CULTURED_NA = "Not applicable (cultured cells)"
# Probe and imaging assays map reads or spots to probes, not to a genome (decided 4 Dec 2026).
PROBE_TECH = ("GeoMx", "Xenium", "CosMx", "MERFISH", "Molecular Cartography")
PROBE_NA = "Not applicable (probe panel)"
IMAGING_INSTRUMENT = {"Xenium": "Xenium Analyzer (from technology)", "CosMx": "CosMx SMI (from technology)",
                      "MERFISH": "MERSCOPE (from technology)", "Molecular Cartography": "Resolve Molecular Cartography (from technology)"}
NTC_TEXT = re.compile(r"no[- ]template|\bNTC\b|empty control|template[_ ]control", re.I)
GENETIC_PREFIX = re.compile(r"\b(?:sh|sg|si)[A-Z]")
GENETIC_WORD = re.compile(r"shrna|sirna|sgrna|knock[ -]?(down|out)|crispr|over[ -]?express|transfect|transduc", re.I)

FIELD_COLUMN = {"patient_therapy": "ptx", "experimental_treatment": "exp", "tissue_group": "tissue",
                "technology": "platform", "genome_assembly": "assembly", "instrument": "instrument",
                "disease": "disease", "sex": "sex", "age": "age"}
DETAIL_COLUMNS = ("ptx", "exp")
# Where a therapy value comes from, by the source_type of the finding.
EVIDENCE = {"GEO sample": "Stated in the GEO sample record", "GEO series": "Stated on the GEO series page",
            "paper": "Stated in the paper or its supplement", "supplement": "Stated in the paper or its supplement",
            "preprint": "Stated in the paper or its supplement", "published atlas": "Stated in a published atlas",
            "project page": "Stated in another source", "author reply": "Stated in an answer from the authors"}
INFERRED = "Inferred, not stated by the authors"
REGIMEN_LEVELS = {"Patient or sample": "Confirmed for the patient or sample",
                  "Study only": "Reported for the study only"}
MAIN_FIELDS = ("ptx", "exp", "tissue", "platform", "assembly", "instrument")


def is_open(field, value):
    return value in OPEN or (field == "tissue" and value in VAGUE_TISSUE)


def worst(values):
    """One status for a set of (field, value) pairs."""
    pairs = list(values)
    for tag in (HELP, WAIT):
        if any(v == tag for _, v in pairs):
            return tag
    return TODO if any(is_open(f, v) for f, v in pairs) else COMPLETE


def human_patient(row):
    return row["species"].startswith("Human") and row["model"] == "Patient specimen"


CORRECTABLE = {"material": "model", "assay": "assay", "technology": "platform", "tissue": "tissue",
               "assembly": "assembly"}


def apply_corrections(rows, samples, members, corrections):
    for item in corrections:
        key = CORRECTABLE.get(item["field"])
        if not key:
            raise SystemExit("corrections.csv: cannot correct the field " + item["field"])
        table = series_table(members, item["series"])
        wanted = check.expand(item["samples"], table)
        if not wanted:
            raise SystemExit("corrections.csv: no sample matches for " + item["series"])
        for gsm in wanted:
            row = rows[gsm]
            row[key] = item["value"]
            if key == "model":
                row["tissue"] = MIXED if item["value"] == MIXED else geo.tissue_of(samples[gsm], item["value"])
            elif item["value"] == TODO:
                row.setdefault("record_notes", []).append('%s: the GEO record looks wrong ("%s"; %s).' % (
                    item["field"], item["quote"], item["source"]))


def mark_empty_controls(rows):
    for row in rows.values():
        text = " | ".join([row["title"], row["source_name"], row["tissue_written"], row["characteristics"]])
        if row["assay"].startswith("Spatial") and NTC_TEXT.search(text):
            row["model"] = NTC


def patient_therapy(row, written):
    quote = "GEO sample record: " + row["treatment_written"] if row["treatment_written"] else ""
    status = row["status"]
    if human_patient(row):
        if status == geo.UNTREATED:
            return NAIVE, quote
        if status == geo.TREATED:
            during = re.search(r"\bon[ _-]?(trt|treatment|prog)|during treatment", written, re.I)
            return (DURING if during else BEFORE_SAMPLING), quote
        if re.search(r"healthy control", written, re.I):
            return NOT_PATIENT, quote
        if status == geo.BEFORE:
            return TODO, ("Taken before the study treatment. Earlier therapy is not stated. " + quote).strip()
        return TODO, quote
    mouse_only = row["species"] == "Mouse" and row["model"] in ("Organoid", "Primary cell culture")
    if row["model"] in ("Cell line", "Mouse model", "Other animal model") or mouse_only:
        return NA, "Not a patient sample." if row["model"] != "Cell line" else "Cell line; donor therapy is not tracked."
    # Decision D1 (Amir, 4 Dec 2026): donor therapy is not tracked for patient-derived models.
    if row["model"] in ("Organoid", "Primary cell culture"):
        return CULTURED_NA, "Patient-derived culture; donor therapy is not tracked."
    if row["model"] == "PDX / xenograft":
        return "Not applicable (patient-derived model)", "Patient-derived xenograft; donor therapy is not tracked."
    if row["model"] == MIXED:
        return MIXED, "Material pooled from several sources."
    return TODO, "Patient-derived material. Earlier therapy of the patient is not recorded here."


def experiment(row, written):
    if human_patient(row):
        return NA, "Patient tissue; no experiment on the sample."
    quote = "GEO sample record: " + row["treatment_written"] if row["treatment_written"] else ""
    status = row["status"]
    if status == geo.UNTREATED:
        return UNTREATED, ("No treatment, as written. " + quote).strip()
    if status == geo.CONTROL:
        return UNTREATED, ("Control or vehicle only. " + quote).strip()
    if status == geo.BEFORE:
        return UNTREATED, ("Baseline sample taken before treatment. " + quote).strip()
    if status == geo.TREATED:
        genetic = GENETIC_PREFIX.search(written) or GENETIC_WORD.search(written)
        kind = "Genetic change." if genetic and not geo.DRUG_NAME.search(written) else "Drug or agent."
        return TREATED, (kind + " " + quote).strip()
    if status == geo.INDUCED:
        return TREATED, ("Injury or disease induction. " + quote).strip()
    if status == geo.NOT_APPLICABLE:
        return NA, quote
    return TODO, quote


def base_values(row):
    row["notes_open"] = row.pop("record_notes", [])
    if row["model"] == NTC:
        why = "Empty control well, not a biological sample."
        row["ptx"], row["ptx_detail"], row["exp"], row["exp_detail"] = NA, why, NA, why
        row["tissue"] = NA
        for key in ("platform", "assembly", "instrument"):
            if row[key] in ("", "Not stated"):
                row[key] = NA
        for key in ("disease", "sex", "age"):
            row[key] = row[key] or NA
        return
    written = re.sub(r"(^|; )[^:;]+: ", r"\1", row["treatment_written"])
    row["ptx"], row["ptx_detail"] = patient_therapy(row, row["treatment_written"])
    row["exp"], row["exp_detail"] = experiment(row, written)
    row["tissue"] = VAGUE_NAMES.get(row["tissue"], row["tissue"]) or TODO
    if row["model"] in CULTURED and (row["tissue"] == TODO or row["tissue"] in VAGUE_TISSUE):
        row["tissue"] = CULTURED_NA
    if not row["platform"]:
        row["platform"] = TODO if row["assay"] in SINGLE_CELL_OR_SPATIAL else BULK_TECH
    if row["instrument"] == "Not stated":
        row["instrument"] = IMAGING_INSTRUMENT.get(row["platform"], TODO)
    if row["assembly"] == "Not stated":
        row["assembly"] = TODO
    if row["assembly"] == TODO and row["platform"] in PROBE_TECH:
        row["assembly"] = PROBE_NA
    if human_patient(row):
        for key in ("disease", "sex", "age"):
            row[key] = row[key] or TODO


def series_table(members, accession):
    return [{"Sample": r["gsm"], "Sample title": r["title"], "All characteristics": r["characteristics"]}
            for r in members.get(accession, [])]


def apply_lab_treatment(rows, members, labels):
    """Treated or untreated for cells, organoids and animals. Later lines override earlier ones."""
    for number, item in enumerate(labels, 2):
        where = "lab_treatment.csv line %d (%s): " % (number, item["series"])
        if item["value"] not in LAB_VALUES:
            raise SystemExit(where + "value not allowed: " + item["value"])
        wanted = check.expand(item["samples"], series_table(members, item["series"]))
        if not wanted:
            raise SystemExit(where + "no sample matches " + item["samples"])
        for gsm in wanted:
            row = rows[gsm]
            if human_patient(row) or row["model"] == NTC:
                continue
            lead = {TREATED: "Treated", UNTREATED: "Untreated", MIXED: "Pool of different samples",
                    TODO: "Not clear from the GEO record"}[item["value"]]
            written = "GEO sample record: " + row["treatment_written"] if row["treatment_written"] else ""
            row["exp"] = item["value"]
            row["exp_detail"] = ("%s: %s (read by %s, %s). %s" % (
                lead, item["basis"], item["by"], item["date"], written)).strip()
            row["lab_read"] = True


def apply_results(rows, members, cur):
    table = {acc: series_table(members, acc) for acc in members}
    good, problems, _ = check.load(cur, table)
    if problems:
        raise SystemExit("Fix these first (python tools/check_results.py):\n  " + "\n  ".join(problems))
    differences = collections.Counter()
    for accession, found in good.items():
        for item in found:
            key = FIELD_COLUMN[item["field"]]
            note = item["notes"].strip()
            written = item["value"].strip()
            value = TWO_ANSWERS.get(written, written) if key == "exp" else written
            for gsm in check.expand(item["samples"], table[accession]):
                row = rows[gsm]
                proof = " ".join(p for p in (item["detail"].strip(), 'Quote: "%s"' % item["quote"].strip()
                                             if item["quote"].strip() else "", item["source_url"].strip()) if p)
                conflict = note.lower().startswith("conflict:")
                checked = bool(item["verified_by"].strip())
                if key == "exp" and row.get("lab_read") and row[key] != TODO:
                    if row[key] == value:
                        if checked:
                            row[key + "_detail"] += " Checked by %s and %s. %s" % (
                                item["found_by"], item["verified_by"], proof)
                        continue
                    if written in TWO_ANSWERS:
                        differences[(accession, row[key], written)] += 1
                        row[key + "_detail"] += ' A finding with the older wording says "%s".' % written
                        continue
                if key == "ptx" and checked and not conflict:
                    row["ptx_evidence"] = EVIDENCE.get(item["source_type"].strip(), "Stated in another source")
                    row["ptx_confidence"] = item["confidence"].strip().capitalize()
                    row["ptx_source"] = item["source_url"].strip().split()[0] if item["source_url"].strip() else ""
                if conflict:
                    if key == "exp" and row[key] == value:
                        continue
                    row[key] = TODO
                    text = "The two readers disagree. " + note
                elif checked:
                    row[key] = value
                    text = "Checked by %s and %s. %s" % (item["found_by"], item["verified_by"], proof)
                elif row[key] == value:
                    continue
                else:
                    row[key] = WAIT
                    text = "Proposed: %s (found by %s). %s" % (value, item["found_by"], proof)
                if key in DETAIL_COLUMNS:
                    row[key + "_detail"] = text
                else:
                    row["notes_open"].append("%s: %s" % (item["field"], text))
    for (accession, mine, theirs), count in sorted(differences.items()):
        print("note: %s: %d samples kept as %s; an older finding says %r" % (accession, count, mine, theirs))


def apply_needs(rows, members, needs):
    """Returns {accession: [needs]} for entries that have no GEO samples."""
    outside = collections.OrderedDict()
    for item in needs:
        if item["status"].strip().lower() == "done":
            continue
        accession = item["series"]
        if accession not in members:
            outside.setdefault(accession, []).append(item)
            continue
        if item["fields"].strip().lower() == "discovery_record":
            continue  # about the whole deposit, not sample values; shown on the entry by build_catalog.py
        if item["fields"].strip().lower() == "all":
            keys = MAIN_FIELDS
        else:
            keys = [FIELD_COLUMN[f.strip()] for f in item["fields"].split(";")]
        text = "See curation/needs_you.csv %s: %s %s" % (item["id"], item["what_to_find"], item["link"])
        for gsm in check.expand(item["samples"], series_table(members, accession)):
            row = rows[gsm]
            for key in keys:
                if row[key] == TODO:
                    row[key] = HELP
                    if key in DETAIL_COLUMNS:
                        row[key + "_detail"] = text
                    elif text not in row["notes_open"]:
                        row["notes_open"].append(text)
    return outside


def mark_inferred(rows, members, items):
    """Adds the reason to `ptx_basis` of samples whose therapy is a conclusion, not a statement of the authors."""
    for row in rows.values():
        row["ptx_basis"] = ""
    for number, item in enumerate(items, 2):
        wanted = check.expand(item["samples"], series_table(members, item["series"]))
        if not wanted or not item["reason"].strip():
            raise SystemExit("inferred_therapy.csv line %d (%s): no sample matches, or no reason" % (number, item["series"]))
        if item["confidence"] not in ("High", "Medium", "Low") or not item["source_url"].strip():
            raise SystemExit("inferred_therapy.csv line %d: needs a confidence (High, Medium, Low) and a link" % number)
        for gsm in wanted:
            if rows[gsm]["ptx"] in OPEN or rows[gsm]["ptx"] == check.NOT_REPORTED:
                raise SystemExit("inferred_therapy.csv line %d: %s has no therapy value to mark" % (number, gsm))
            row = rows[gsm]
            row["ptx_basis"] = item["reason"].strip()
            row["ptx_evidence"], row["ptx_confidence"] = INFERRED, item["confidence"]
            row["ptx_source"] = item["source_url"].strip()


def is_known_therapy(row):
    return human_patient(row) and row["ptx"] not in OPEN and row["ptx"] not in (NA, check.NOT_REPORTED)


def fill_evidence(rows):
    """Where the therapy value of each patient sample comes from. A value read from the GEO sample record
    links to that record. Samples without a therapy value get no evidence."""
    for row in rows.values():
        if not is_known_therapy(row):
            row["ptx_evidence"] = row["ptx_confidence"] = row["ptx_source"] = ""
        elif not row.get("ptx_evidence"):
            row["ptx_evidence"], row["ptx_confidence"] = EVIDENCE["GEO sample"], "High"
            row["ptx_source"] = row["url"]
        elif not row["ptx_source"]:
            row["ptx_source"] = row["url"]


def add_regimens(rows, members, items):
    """Names the drugs of treated patients. curation/regimens.csv wins; else the GEO sample record names them."""
    for row in rows.values():
        row["ptx_regimen"] = row["ptx_regimen_level"] = ""
        written = re.sub(r"^treatment[^:;]*: ", "", row["treatment_written"]).strip()
        if (human_patient(row) and row["ptx"] in (BEFORE_SAMPLING, DURING) and
                row["ptx_detail"].startswith("GEO sample record:") and geo.DRUG_NAME.search(written) and
                not written.lower().startswith("neoadjuvant therapy")):
            row["ptx_regimen"], row["ptx_regimen_level"] = written, REGIMEN_LEVELS["Patient or sample"]
    for number, item in enumerate(items, 2):
        where = "regimens.csv line %d (%s): " % (number, item["series"])
        if item["level"] not in REGIMEN_LEVELS or not item["regimen"].strip() or not item["source_url"].strip():
            raise SystemExit(where + "needs a regimen, a source and a level (%s)" % " or ".join(REGIMEN_LEVELS))
        treated = [g for g in check.expand(item["samples"], series_table(members, item["series"]))
                   if human_patient(rows[g]) and rows[g]["ptx"] in (BEFORE_SAMPLING, DURING, MIXED)]
        if not treated:
            raise SystemExit(where + "no treated patient sample matches " + item["samples"])
        for gsm in treated:
            # A regimen in the GEO sample record is about this sample, so a study-wide line does not replace it.
            if item["level"] == "Study only" and rows[gsm]["ptx_regimen"]:
                continue
            rows[gsm]["ptx_regimen"] = item["regimen"].strip()
            rows[gsm]["ptx_regimen_level"] = REGIMEN_LEVELS[item["level"]]


def finish(rows):
    for row in rows.values():
        row["check"] = worst((key, row[key]) for key in MAIN_FIELDS)
        row["check_notes"] = " | ".join(row.pop("notes_open"))


def run(rows, samples, members, cur, hand_labels):
    """rows: one dict per sample, changed in place. Returns the open needs for entries without GEO samples."""
    corrections = check.read(cur + "/corrections.csv")
    needs = check.read(cur + "/needs_you.csv")
    labels = check.read(cur + "/lab_treatment.csv")
    apply_corrections(rows, samples, members, corrections)
    mark_empty_controls(rows)
    for row in rows.values():
        base_values(row)
    for gsm, (therapy, why) in hand_labels.items():
        if gsm in rows and human_patient(rows[gsm]) and rows[gsm]["ptx"] == TODO:
            rows[gsm]["ptx"], rows[gsm]["ptx_detail"] = therapy, "Hand-curated catalog record. " + why
    apply_lab_treatment(rows, members, labels)
    apply_results(rows, members, cur)
    outside = apply_needs(rows, members, needs)
    mark_inferred(rows, members, check.read(cur + "/inferred_therapy.csv"))
    fill_evidence(rows)
    add_regimens(rows, members, check.read(cur + "/regimens.csv"))
    finish(rows)
    for row in rows.values():
        row.pop("lab_read", None)
    return outside


# --------------------------------------------------------------------------- hand-curated catalog records

HAND_THERAPY = {"Untreated": NAIVE, "Treated": BEFORE_SAMPLING}


def hand_sample_labels(entries):
    """Treatment that a hand-curated record gives to one named GEO sample."""
    labels = {}
    for entry in entries:
        for record in entry["records"]:
            found = re.search(r"acc=(GSM\d+)", record.get("source", ""))
            if found and record.get("level") == "Sample" and record.get("treatment") in HAND_THERAPY:
                labels[found.group(1)] = (HAND_THERAPY[record["treatment"]], record.get("detail", ""))
    return labels


def combine(values, field):
    """One value for a catalog record that stands for several samples."""
    found = set(values)
    if len(found) == 1:
        return found.pop()
    for tag in (HELP, WAIT, TODO):
        if tag in found:
            return tag
    if field == "tissue":
        return TODO
    if field == "exp" and found and found <= {TREATED, UNTREATED, MIXED, NA}:
        return BOTH if {TREATED, UNTREATED} <= found else MIXED
    return MIXED if found else TODO


def curated_values(entry, record, rows, members, outside):
    species = record.get("species") or "Human"
    model = record.get("model", "")
    mine = members.get(entry["id"], [])
    found = re.search(r"acc=(GSM\d+)", record.get("source", ""))
    if found and found.group(1) in rows:
        matched = [rows[found.group(1)]]
    else:
        matched = [r for r in mine if r["assay"] == record.get("modality") and r["species"] == species
                   and r["model"] == model]
        written = VAGUE_NAMES.get(record.get("tissue"), record.get("tissue"))
        same_tissue = [r for r in matched if r["tissue"] == written]
        matched = same_tissue or matched
    patient = species.startswith("Human") and model in ("Patient specimen", "")

    hand = record.get("treatment", "")
    if patient:
        written = record.get("therapy", "")
        if written not in check.VALUES["patient_therapy"]:
            written = ""
        therapy = written or HAND_THERAPY.get(hand) or (combine([r["ptx"] for r in matched], "ptx") if matched else TODO)
        test = NA
    else:
        mouse_only = species == "Mouse" and model in ("Organoid", "Primary cell culture")
        if model in ("Cell line", "Mouse model", "Other animal model") or mouse_only:
            therapy = NA
        else:
            written = record.get("therapy", "")
            therapy = combine([r["ptx"] for r in matched], "ptx") if matched else (
                written if written in check.VALUES["patient_therapy"] else TODO)
        test = combine([r["exp"] for r in matched], "exp") if matched else (
            hand if hand in (TREATED, UNTREATED, BOTH) else TODO)

    tissue = VAGUE_NAMES.get(record.get("tissue"), record.get("tissue")) or (combine([r["tissue"] for r in matched], "tissue") if matched else TODO)
    platform = record.get("platform", "")
    if not platform:
        if record.get("modality") in SINGLE_CELL_OR_SPATIAL:
            platform = combine([r["platform"] for r in matched], "platform") if matched else TODO
        else:
            platform = BULK_TECH

    values = {"therapy": therapy, "experiment": test, "tissue": tissue, "platform": platform}
    if entry["id"] in outside:
        for key, value in values.items():
            wanted = {n["fields"].strip().lower() for n in outside[entry["id"]]}
            if value == TODO and ("all" in wanted or (key == "therapy" and "patient_therapy" in wanted)):
                values[key] = HELP
    # Only when every sample behind the record is inferred and gives the same value.
    reasons = {r.get("ptx_basis", "") for r in matched if r["ptx"] == therapy}
    if patient and len(reasons) == 1 and "" not in reasons:
        values["inferred"] = reasons.pop()
    pairs = [("ptx", values["therapy"]), ("exp", values["experiment"]), ("tissue", values["tissue"]),
             ("platform", values["platform"])]
    pairs += [(key, r[key]) for r in matched for key in ("assembly", "instrument")]
    values["check"] = worst(pairs)
    return values
