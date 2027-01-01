"""Study facts for the human patient studies: treatment, collection, pairs, people, preservation, overlap, cell labels.

Source   curation/patient_annotations.csv   one row per study; `series` lists its GEO series, separated by ";"
Column   `inferred`   "field: reason" pairs, separated by " | ". These values are not stated by the authors,
                      so the page shows them with an "inferred" label (Amir, 26 Dec 2026).
Column   `inferred_confidence`   "field: High, Medium or Low" for each inferred field, separated by " | ".
Called by tools/build_catalog.py, which writes the rows into the page as `patientStudies`.
"""
import csv
import json
import os
import re

START = "// PATIENT-STUDIES START (written by tools/build_catalog.py)"
END = "// PATIENT-STUDIES END"
SHOWN = ["treatment", "regimens", "treatment_setting", "collection", "collection_detail", "paired", "paired_detail",
         "people", "specimens", "preservation", "preservation_detail", "overlap", "overlap_basis", "cell_labels",
         "cell_labels_where", "cell_labels_level", "sources_disagree", "notes", "sources_read", "paper_link"]
CAN_BE_INFERRED = {"treatment", "collection", "paired", "people", "preservation", "overlap", "cell_labels"}


def load(cur):
    """[{"series": [...], "inferred": {field: reason}, field: value, ...}]. Stops at a row that is not valid."""
    path = os.path.join(cur, "patient_annotations.csv")
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    studies, seen = [], {}
    for number, row in enumerate(rows, 2):
        where = "patient_annotations.csv line %d: " % number
        series = [s.strip() for s in row["series"].split(";") if s.strip()]
        if not series or not all(re.fullmatch(r"GSE\d+", s) for s in series):
            raise SystemExit(where + "series must be GEO series: " + row["series"])
        inferred = {}
        for part in filter(None, (p.strip() for p in row["inferred"].split(" | "))):
            field, _, reason = part.partition(": ")
            if field not in CAN_BE_INFERRED or not reason or not row[field].strip():
                raise SystemExit(where + "write inferred as \"field: reason\": " + part)
            inferred[field] = reason
        confidence = dict(p.split(": ") for p in row["inferred_confidence"].split(" | ") if p)
        if set(confidence) != set(inferred) or not set(confidence.values()) <= {"High", "Medium", "Low"}:
            raise SystemExit(where + "inferred_confidence needs High, Medium or Low for each inferred field")
        study = {"series": series, "inferred": inferred}
        if confidence:
            study["inferred_confidence"] = confidence
        study.update((key, row[key].strip()) for key in SHOWN if row[key].strip())
        seen.setdefault(series[0], []).append(number)
        studies.append(study)
    twice = {s: lines for s, lines in seen.items() if len(lines) > 1}
    if twice:
        raise SystemExit("patient_annotations.csv: studies listed twice: %s" % twice)
    return studies


def block(cur, ids):
    """The JavaScript block. A study none of whose series has a catalog entry is reported, not dropped silently."""
    studies = load(cur)
    for study in studies:
        if not ids.intersection(study["series"]):
            print("warning: patient_annotations.csv: no catalog entry for " + ";".join(study["series"]))
    lines = [json.dumps(study, ensure_ascii=False, separators=(",", ":")) for study in studies]
    return "const patientStudies = [\n" + ",\n".join(lines).replace("</", "<\\/") + "\n];"
