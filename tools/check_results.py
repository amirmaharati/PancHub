"""Check the finding files in curation/results/ before anything goes into the catalog.

Run from the project folder:  python tools/check_results.py
"""
import collections
import csv
import glob
import os
import re

csv.field_size_limit(10 ** 8)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLUMNS = ["series", "samples", "field", "value", "detail", "quote", "location", "source_type", "source_url",
           "mapping_basis", "confidence", "checked_sources", "found_by", "found_date", "verified_by",
           "verified_date", "notes"]
NOT_REPORTED = "Not reported by authors"
VALUES = {
    "patient_therapy": ["Treatment-naive", "Treated before sampling", "Sampled during treatment",
                        "Not a cancer patient (donor or control)", "Mixed or pooled", "Not applicable", NOT_REPORTED],
    # Use "Treated" or "Untreated". The longer words are accepted for earlier rows and read as one of the two.
    "experimental_treatment": ["Treated", "Untreated", "Mixed or pooled", "Not applicable", NOT_REPORTED,
                               "None", "Vehicle or control", "Drug or agent", "Genetic perturbation",
                               "Disease induction or injury", "Other intervention"],
    "tissue_group": None, "technology": None, "genome_assembly": None, "instrument": None,
    "disease": None, "sex": None, "age": None,
}
SOURCE_TYPES = ["GEO series", "GEO sample", "paper", "supplement", "preprint", "project page", "cell line database",
                "author reply", "published atlas"]
AGENTS = ["Claude", "ChatGPT", "user"]


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def members():
    """Samples per series, including those PancHub leaves out (data/samples_left_out.csv), so that
    findings about them still check."""
    table = collections.defaultdict(list)
    rows = read(os.path.join(ROOT, "data", "samples.csv"))
    left_out = os.path.join(ROOT, "data", "samples_left_out.csv")
    if os.path.exists(left_out):
        rows += read(left_out)
    for row in rows:
        for accession in row["Series"].split(";"):
            table[accession.strip()].append(row)
    return table


def expand(text, rows):
    """ALL, a ;-list of GSM numbers, title~<regular expression> or char~<regular expression>."""
    text = text.strip()
    if text == "ALL":
        return [r["Sample"] for r in rows]
    if text.startswith("title~"):
        pattern = re.compile(text[6:])
        return [r["Sample"] for r in rows if pattern.search(r["Sample title"])]
    if text.startswith("char~"):
        pattern = re.compile(text[5:])
        return [r["Sample"] for r in rows if pattern.search(r["All characteristics"])]
    wanted = [t.strip() for t in text.split(";") if t.strip()]
    known = {r["Sample"] for r in rows}
    missing = [w for w in wanted if w not in known]
    if missing:
        raise ValueError("samples not in this series: " + ", ".join(missing[:5]))
    return wanted


def load(cur, table=None):
    table = members() if table is None else table
    good, problems, covered = {}, [], collections.Counter()
    for path in sorted(glob.glob(os.path.join(cur, "results", "GSE*.csv"))):
        name = os.path.basename(path)
        rows = read(path)
        seen = {}
        for number, row in enumerate(rows, 2):
            where = "%s line %d: " % (name, number)
            bad = []
            if [c for c in COLUMNS if c not in row]:
                problems.append(where + "columns are missing")
                continue
            field, value = row["field"], row["value"].strip()
            if row["series"] != name.split(".")[0]:
                bad.append("series does not match the file name")
            if field not in VALUES:
                bad.append("unknown field " + field)
            elif not value or (VALUES[field] and value not in VALUES[field]):
                bad.append("value not allowed: %r" % value)
            if value == NOT_REPORTED:
                if not row["checked_sources"].strip():
                    bad.append("list the sources you checked")
            else:
                if not row["quote"].strip() or len(row["quote"].split()) >= 15:
                    bad.append("give a quote of fewer than 15 words")
                if not row["source_url"].startswith("http"):
                    bad.append("source_url is missing")
                if row["source_type"] not in SOURCE_TYPES:
                    bad.append("unknown source_type")
            if row["confidence"] not in ("high", "medium"):
                bad.append("confidence must be high or medium; leave guesses out")
            if row["found_by"] not in AGENTS:
                bad.append("found_by must be one of " + ", ".join(AGENTS))
            if row["verified_by"] and row["verified_by"] == row["found_by"]:
                bad.append("the finder cannot verify their own row")
            try:
                gsms = expand(row["samples"], table.get(row["series"], []))
                if not gsms:
                    bad.append("matches no sample")
            except (ValueError, re.error) as error:
                gsms = []
                bad.append(str(error))
            for gsm in gsms:
                if seen.get((gsm, field), value) != value:
                    bad.append("conflicts with another row for " + gsm)
                    break
                seen[(gsm, field)] = value
            if bad:
                problems.append(where + "; ".join(bad))
            else:
                good.setdefault(row["series"], []).append(row)
                covered["checked" if row["verified_by"] else "waiting for check"] += len(gsms)
    return good, problems, covered


if __name__ == "__main__":
    good, problems, covered = load(os.path.join(ROOT, "curation"))
    print("series with accepted rows: %d" % len(good))
    for label, count in covered.items():
        print("sample values %s: %d" % (label, count))
    print("problems: %d" % len(problems))
    for line in problems:
        print("  " + line)
