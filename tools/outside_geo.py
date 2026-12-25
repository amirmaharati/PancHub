"""Values for the entries outside GEO (data/search_datasets.json), read from curation/outside_geo.csv.

Columns: id, field, value, found_by, found_date, verified_by, verified_date, source, notes.
field:   species, modality, platform, tissue, model, therapy, experiment, access. Several assays or species: joined with "; ".
A value with verified_by is an answer. A value without it is shown as "Waiting for second check".
A deposit with several assays or species gets one record for each. Run by tools/build_catalog.py. Python 3.8 or newer.
"""
import copy
import csv
import os
import re

WAIT, TODO = "Waiting for second check", "To check"
SPATIAL = {"GeoMx", "CosMx", "Visium", "Visium HD", "Xenium", "MERFISH", "Stereo-seq", "Slide-seq", "Curio Seeker",
           "Molecular Cartography", "HybISS", "In situ sequencing", "BaiCreate S1000"}
BULK_TECH = "Not applicable (no single-cell platform)"


def platform_fits(assay, platform):
    """One technology is given for the whole deposit; keep it only for the assay it belongs to."""
    if platform in (TODO, WAIT, "Mixed or pooled"):
        return True
    if assay == "ATAC-seq" or platform == BULK_TECH:
        return assay == "ATAC-seq" and platform == BULK_TECH
    return (platform in SPATIAL) == assay.startswith("Spatial")


FIELDS = ("species", "modality", "platform", "tissue", "model", "therapy", "experiment")
NAMES = {"species": "species", "modality": "assay", "platform": "technology", "tissue": "tissue", "model": "model",
         "therapy": "patient therapy", "experiment": "experimental treatment"}
COLUMNS = ["id", "field", "value", "found_by", "found_date", "verified_by", "verified_date", "source", "notes"]


def assay_values(path, by_id):
    """Checked values for one assay of a deposit, where the assays differ (for example human ATAC-seq and mouse
    scRNA-seq). Read from curation/assay_values.csv. Returns {id: {assay: {field: value}}}."""
    table = {}
    if not os.path.exists(path):
        return table
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), 2):
            fields = table.setdefault(row["id"], {}).setdefault(row["assay"], {})
            if row["id"] not in by_id or row["field"] not in FIELDS or row["field"] in ("modality",) or \
                    row["field"] in fields or not row["value"].strip():
                raise SystemExit("assay_values.csv line %d: unknown id or field, repeated, or no value" % number)
            fields[row["field"]] = row["value"].strip() if row["verified_by"].strip() else WAIT
    return table


def check_of(record):
    values = [record[f] for f in FIELDS]
    return WAIT if WAIT in values else TODO if TODO in values else "Complete"


def apply(entries, path, assay_path=""):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_id = {e["id"]: e for e in entries}
    table = {}
    for number, row in enumerate(rows, 2):
        if row["id"] not in by_id or row["field"] not in FIELDS + ("access",) or not row["value"].strip():
            raise SystemExit("outside_geo.csv line %d: unknown id or field, or no value" % number)
        if (row["id"], row["field"]) in table:
            raise SystemExit("outside_geo.csv line %d: %s has two values for %s" % (number, row["id"], row["field"]))
        table[row["id"], row["field"]] = row
    by_assay = assay_values(assay_path, by_id)
    done = 0
    for entry in entries:
        mine = {f: table[entry["id"], f] for f in FIELDS + ("access",) if (entry["id"], f) in table}
        if not mine:
            continue
        record, proof = entry["records"][0], []
        assays = [record["modality"]]
        for field, row in mine.items():
            checked = bool(row["verified_by"].strip())
            value = row["value"].strip()
            if field == "access":
                if checked:
                    entry["access"] = value
                continue
            if field == "modality" and checked:
                assays = [v.strip() for v in value.split(";")]
            else:
                record[field] = value if checked else WAIT
                if field == "modality":
                    assays = [WAIT]
            if row["notes"].startswith("Values: "):
                proof.append("%s: %s." % (NAMES[field][0].upper() + NAMES[field][1:], row["notes"][8:].split(" Confirmed")[0].rstrip(". ")))
            elif not checked:
                proof.append("Proposed %s: %s." % (NAMES[field], value))
        values = [record[f] for f in FIELDS if f != "modality"] + assays
        record["check"] = WAIT if WAIT in values else TODO if TODO in values else "Complete"
        record["label"] = "Whole deposit"
        record["detail"] = " ".join(["Values for the whole deposit, not for single samples."] + proof)
        entry["records"] = []
        for assay, species in ((a, s.strip()) for a in assays for s in record["species"].split(";")):
            one = copy.deepcopy(record)
            one["modality"], one["species"] = assay, species
            if len(assays) > 1 and not platform_fits(assay, one["platform"]):
                one["platform"] = BULK_TECH if assay == "ATAC-seq" else TODO
            own = by_assay.get(entry["id"], {}).get(assay)
            if own:
                one.update(own)
                one["check"] = check_of(one)
            if one not in entry["records"]:
                entry["records"].append(one)
        unknown = set(by_assay.get(entry["id"], {})) - {r["modality"] for r in entry["records"]}
        if unknown:
            raise SystemExit("assay_values.csv: %s has no record for %s" % (entry["id"], ", ".join(sorted(unknown))))
        if TODO not in assays and WAIT not in assays:
            done += 1
        shown = entry["records"] if entry["id"] in by_assay else [record]
        open_fields = [NAMES[f] for f in FIELDS if f != "modality" and any(r[f] in (TODO, WAIT) for r in shown)]
        open_fields = (["assay"] if assays[0] in (TODO, WAIT) else []) + open_fields
        text = ("Open values: %s." % ", ".join(open_fields)) if open_fields else ""
        entry["description"] = re.sub(r'Not curated yet: assay, species, tissue, model and treatment are "To check"\.', text,
                                      entry["description"]).replace("  ", " ")
        entry["origin"] = "Search of 6 Dec 2026"
    print("entries outside GEO with values: %d of %d; assay checked: %d" % (len({r["id"] for r in rows}), len(entries), done))


def apply_access(curated, imported, path):
    """Access labels for the entries that outside_geo.csv cannot hold: hand-curated entries, GEO SuperSeries and
    entries with several record groups. Read from curation/access_other.csv (same columns, field "access" only).
    Only the access label changes, never the records. A hand-curated entry keeps its label in the HTML file, so
    the build stops if that label differs from the checked one."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_hand, by_id, seen = {e["id"]: e for e in curated}, {e["id"]: e for e in imported}, set()
    for number, row in enumerate(rows, 2):
        entry_id, value = row["id"], row["value"].strip()
        if row["field"] != "access" or not value or entry_id in seen or \
                (entry_id not in by_hand and entry_id not in by_id):
            raise SystemExit("access_other.csv line %d: unknown or repeated id, wrong field, or no value" % number)
        seen.add(entry_id)
        if not row["verified_by"].strip():
            continue
        if entry_id in by_hand:
            if by_hand[entry_id]["access"] != value:
                raise SystemExit('access_other.csv line %d: set "access" of %s to "%s" in the HTML file' %
                                 (number, entry_id, value))
        else:
            by_id[entry_id]["access"] = value
