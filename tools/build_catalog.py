"""Rebuild the sample tables and the generated parts of the catalog.

Inputs   data/geo_raw/*.soft.txt     GEO series and sample records, as downloaded
         data/new_datasets.json      GEO series to import automatically
         data/search_datasets.json   entries outside GEO from the search of 6 Dec 2026 (tools/search_import.py)
         curation/                   corrections, findings and the help list (see tools/curate.py)
         curation/patient_annotations.csv  study facts of the human patient studies (see tools/patient_annotations.py)
         curation/outside_geo.csv    checked values for the entries outside GEO (see tools/outside_geo.py)
         index.html
Outputs  data/samples.csv            one row per GEO sample
         data/series.csv             one row per GEO series
         data/superseries_not_listed.csv  SuperSeries with no entry of their own (see below)
         data/samples_left_out.csv    samples left out: not pancreas, or an assay out of scope (tools/scope.py)
         generated blocks inside the HTML file (between the START / END marks)

Run from the project folder:   python tools/build_catalog.py
Only the per-series facts block (year, sample count, file formats, raw reads, institute, country):
                               python tools/build_catalog.py --facts-only
Only accession-to-GEO sample links (from curation/results):
                               python tools/build_catalog.py --linked-geo-only
Needs only Python 3.8 or newer. No internet.

A series that already has an entry in the hand-curated `datasets` list is never
overwritten. To curate an imported entry, move it into that list and edit it.

A series in data/new_datasets.json with fit "SuperSeries" gets no entry: its single-cell, spatial and ATAC
samples all sit in other series, so an entry would count them twice. Instead each imported entry of its
parts gets a "Parent series" link to it, so a search for the SuperSeries number still finds the data.
Hand-curated entries are not changed here: the build warns if no entry names a SuperSeries.

PancHub keeps pancreas samples of single-cell, spatial and ATAC assays only (Amir, 11 Dec 2026).
tools/scope.py decides, after curation, which samples are left out. They go to data/samples_left_out.csv
with the rule, not to data/samples.csv or the page. An imported series left with no sample gets no entry
(marked in that file's "Entry removed" column and in data/series.csv by its catalog status).
"""
import base64
import collections
import csv
import datetime
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import check_results as check  # noqa: E402
import outside_geo  # noqa: E402
import linked_geo  # noqa: E402
import curate  # noqa: E402
import geo_parse as geo  # noqa: E402
import patient_annotations  # noqa: E402
import scope  # noqa: E402

HTML = os.path.join(ROOT, "index.html")
RAW = os.path.join(ROOT, "data", "geo_raw")
CURATION = os.path.join(ROOT, "curation")
IMPORT_LIST = os.path.join(ROOT, "data", "new_datasets.json")
SEARCH_LIST = os.path.join(ROOT, "data", "search_datasets.json")
SUPERSERIES_LIST = os.path.join(ROOT, "data", "superseries_not_listed.csv")
SUPERSERIES_STATUS = "SuperSeries, samples in other entries"
LEFT_OUT_LIST = os.path.join(ROOT, "data", "samples_left_out.csv")
NOT_PANCREAS_STATUS = "Left out: no pancreas single-cell, spatial or ATAC samples"
DATA_START = "// IMPORTED-DATASETS START (written by tools/build_catalog.py)"
DATA_END = "// IMPORTED-DATASETS END"
SAMPLE_START = "<!-- SAMPLE-DATA START (written by tools/build_catalog.py) -->"
SAMPLE_END = "<!-- SAMPLE-DATA END -->"
CURATED_START = "// CURATED-VALUES START (written by tools/build_catalog.py)"
CURATED_END = "// CURATED-VALUES END"
FACTS_START = "// ENTRY-FACTS START (written by tools/build_catalog.py)"
FACTS_END = "// ENTRY-FACTS END"
SUMMARIES = os.path.join(ROOT, "data", "study_summaries.json")
SUMMARY_START = "// STUDY-SUMMARIES START (written by tools/build_catalog.py)"
SUMMARY_END = "// STUDY-SUMMARIES END"
GEO_URL = "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc="
IMPORTED_ORIGIN = "Auto-imported from GEO"

EMBEDDED = ["gsm", "series", "title", "species", "source_name", "assay", "platform", "model", "tissue",
            "tissue_written", "ptx", "ptx_detail", "ptx_basis", "ptx_evidence", "ptx_confidence",
            "ptx_source", "ptx_regimen", "ptx_regimen_level", "exp", "exp_detail", "check", "check_notes",
            "treatment_written", "treatment_protocol", "characteristics",
            "description", "instrument", "assembly", "assembly_written", "library_strategy", "library_source",
            "library_selection", "molecule", "gpl", "growth_protocol", "submitted", "public", "files"]


def curated_entries(html):
    start = html.index("const datasets = [") + len("const datasets = ")
    end = html.index("\n];", start) + 3
    return json.loads(html[start:end - 1])


def safe_cell(value):
    text = str(value)
    if len(text) > 32000:
        text = text[:32000] + " [cut; see data/geo_raw]"
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows([[safe_cell(v) for v in row] for row in rows])


def counted(values):
    return ", ".join("%s %d" % (k, v) for k, v in collections.Counter(v for v in values if v).most_common())


def grouped_records(members):
    """Catalog records for the single-cell, spatial and ATAC samples of one series."""
    groups = collections.OrderedDict()
    for row in members:
        if row["assay"] not in geo.TARGET_ASSAYS or row["model"] == curate.NTC:
            continue
        key = (row["species"], row["assay"], row["platform"], row["tissue"], row["model"], row["ptx"], row["exp"],
               row["ptx_basis"])
        groups.setdefault(key, []).append(row)
    records = []
    for (species, assay, platform, tissue, model, therapy, test, inferred), rows in groups.items():
        detail = "Read automatically from GEO sample records."
        for title, key, field in (("Treatment as written", "treatment_written", ""),
                                  ("Patient therapy", "ptx_detail", "ptx"), ("Experiment", "exp_detail", "exp")):
            if field and not any(r[field] in (curate.WAIT, curate.HELP) or
                                 r[key].startswith(("Checked by", "Hand-curated")) for r in rows):
                continue
            written = []
            for row in rows:
                if row[key] and row[key] not in written:
                    written.append(row[key])
            if written:
                limit = 400 if field else 110
                shown = " / ".join(t if len(t) <= limit else t[:limit - 3] + "..." for t in written[:2])
                detail += " %s: %s" % (title, shown.rstrip(".")) + \
                          (" (and %d more)." % (len(written) - 2) if len(written) > 2 else ".")
        single = len(rows) == 1
        what = model if tissue in curate.OPEN or tissue in (curate.NA, curate.CULTURED_NA) or not tissue else tissue
        label = "%s · %s" % (rows[0]["gsm"], rows[0]["title"]) if single else "%d samples · %s" % (len(rows), what)
        records.append({
            "label": label, "species": species, "modality": assay, "platform": platform, "tissue": tissue,
            "model": model, "therapy": therapy, "experiment": test,
            "check": curate.worst((f, r[f]) for r in rows for f in curate.MAIN_FIELDS),
            "level": "Sample" if single else "Sample group",
            "source": GEO_URL + rows[0]["gsm"] if single else "", "detail": detail,
        })
        if inferred:
            records[-1]["inferred"] = inferred
    return records


def access_of(record, members):
    text = " ".join(record.get("Series_summary", []) + record.get("Series_overall_design", []) +
                    record.get("Series_relation", []))
    text += " " + " ".join(m["description"] for m in members[:50])
    if re.search(r"dbgap|\bEGA[SD]?\d*\b|controlled[- ]access|(raw|sequenc\w+) (data|files|reads)[^.]{0,90}"
                 r"(not (been )?(be )?(submitted|provided|deposited|available)|unavailable)|identifiable", text, re.I):
        return "Controlled raw data"
    if record.get("Series_supplementary_file") not in (None, ["NONE"]) or any(m["files"] for m in members):
        return "Public processed data"
    return curate.TODO


def study_groups(ids):
    """{accession: study key} from curation/study_groups.csv: deposits of one study under several accessions."""
    groups = {}
    for number, item in enumerate(check.read(os.path.join(CURATION, "study_groups.csv")), 2):
        acc, study = item["accession"].strip(), item["study"].strip()
        if acc not in ids or not study or not item["reason"].strip() or acc in groups:
            raise SystemExit("study_groups.csv line %d (%s): unknown or repeated accession, or an empty cell" %
                             (number, acc))
        groups[acc] = study
    return groups


def set_curated_study(html, acc, old, new):
    """Writes the study key of one hand-curated entry into the page."""
    start = html.index('"id": "%s"' % acc)
    place = html.index('"study": "%s"' % old, start)
    if html.index('"records":', start) < place:
        raise SystemExit("study key not found for " + acc)
    return html[:place] + '"study": "%s"' % new + html[place + len('"study": "%s"' % old):]


def imported_entry(item, series, members, study_of_pmid):
    acc = item["accession"]
    record = series[acc]
    records = grouped_records(members)
    fit = item.get("fit", "")
    note = item.get("note", "").replace("; has no entry of its own", "")
    status = "Catalog"
    if fit == "Related":
        status = "Related pancreas study"
    elif fit == "Check":
        status = "Needs check"
    if not records:
        status = "Needs check"
        note = (note + ". " if note else "") + "The GEO sample records show no single-cell, spatial or ATAC sample"
    pmids = record.get("Series_pubmed_id", [])
    study = next((study_of_pmid[p] for p in pmids if p in study_of_pmid), None)
    if not study:
        study = "pmid-" + pmids[0] if pmids else acc
    targets = [m for m in members if m["assay"] in geo.TARGET_ASSAYS]
    description = "%d GEO samples (%s). Assays: %s." % (
        len(members), counted(m["species"] for m in members), counted(m["assay"] for m in members))
    for title, key in (("Patient therapy before sampling", "ptx"), ("Experimental treatment", "exp")):
        found = counted(m[key] for m in targets if m[key] != curate.NA)
        if found:
            description += " %s (single-cell, spatial and ATAC samples): %s." % (title, found)
    if note:
        description += " Note: %s." % note.rstrip(".")
    links = [["Study paper", "https://pubmed.ncbi.nlm.nih.gov/%s/" % p] for p in pmids[:1]]
    for relation in record.get("Series_relation", []):
        if relation.startswith("SubSeries of:"):
            parent = relation.split()[-1]
            links.append(["Parent series", GEO_URL + parent])
    links += [l for l in item.get("links", []) if l not in links]
    return {
        "id": acc, "study": study, "title": geo.first(record, "Series_title"), "description": description,
        "records": records, "status": status, "repo": "GEO", "url": GEO_URL + acc,
        "access": access_of(record, members), "links": links, "origin": item.get("origin", IMPORTED_ORIGIN),
    }


def superseries_parts(acc, series, samples, rows):
    """The other GEO series (not SuperSeries) that hold the single-cell, spatial and ATAC samples of one
    SuperSeries, most samples first, and the number of those samples."""
    parts = collections.Counter()
    targets = [g for g in series[acc]["_samples"] if rows[g]["assay"] in geo.TARGET_ASSAYS]
    for gsm in targets:
        parts.update(x for x in samples[gsm]["_series"] if x != acc and x in series and
                     not geo.is_superseries(series[x]))
    return [p for p, _ in parts.most_common()], len(targets)


def name_superseries(parents, entries, imported_ids, series, samples, rows):
    """Give the imported entries of each SuperSeries' parts a "Parent series" link to it. Returns one row
    per SuperSeries for data/superseries_not_listed.csv."""
    by_id = {e["id"]: e for e in entries}
    table = []
    for item in parents:
        acc = item["accession"]
        parts, n_targets = superseries_parts(acc, series, samples, rows)
        named = []
        for part in parts:
            entry = by_id.get(part)
            if not entry:
                continue
            link = ["Parent series", GEO_URL + acc]
            if part in imported_ids and link not in entry["links"]:
                entry["links"].append(link)
            if any(acc in url for _, url in entry["links"]) or acc in entry.get("description", ""):
                named.append("%s (%s)" % (part, entry["status"]))
        if not named:
            print("warning: no entry names SuperSeries %s; add a \"Parent series\" link to the hand-curated "
                  "entry of one of its parts: %s" % (acc, ", ".join(parts) or "none found"))
        table.append([acc, geo.first(series[acc], "Series_title"), n_targets, ", ".join(parts),
                      ", ".join(named), item.get("note", ""), GEO_URL + acc])
    return table


def replace_block(html, start, end, body):
    a = html.index(start) + len(start)
    b = html.index(end)
    return html[:a] + "\n" + body + "\n" + html[b:]


# File name endings, checked in this order, and the format name shown in the app.
FORMATS = [
    ((".h5ad",), "h5ad"), ((".h5seurat",), "Seurat"), ((".rds", ".rda", ".rdata", ".robj"), "R object"),
    ((".h5", ".hdf5"), "HDF5"), ((".mtx",), "MTX"), ((".loom",), "loom"), ((".zarr",), "Zarr"),
    ((".parquet",), "Parquet"), (("fragments.tsv",), "Fragments"),
    ((".bed", ".narrowpeak", ".broadpeak"), "Peaks (BED)"), ((".bw", ".bigwig"), "bigWig"),
    ((".csv", ".tsv", ".txt", ".xlsx", ".xls"), "Table"), ((".png", ".jpg", ".jpeg", ".tif", ".tiff"), "Images"),
    ((".json",), "JSON"), ((".bam",), "BAM"), ((".fastq", ".fq"), "FASTQ"),
]


def file_format(name):
    """Format of one supplementary file name, or "" for a GEO RAW.tar bundle (its files are the sample files)."""
    low = name.lower().rsplit("/", 1)[-1]
    for ending in (".gz", ".bz2", ".zip", ".xz"):
        if low.endswith(ending):
            low = low[:-len(ending)]
    if low.endswith("_raw.tar"):
        return ""
    if low.endswith(".tar"):
        low = low[:-4]
        if not any(low.endswith(e) for endings, _ in FORMATS for e in endings):
            return "Archive"
    for endings, label in FORMATS:
        if any(low.endswith(e) for e in endings):
            return label
    return "Other"


def entry_facts(series, samples, members):
    """Facts per GEO series for the dataset cards and filters. Read from the stored GEO text only."""
    order = [label for _, label in FORMATS] + ["Archive", "Other"]
    facts = collections.OrderedDict()
    for acc in sorted(series, key=lambda a: int(a[3:])):
        record = series[acc]
        public = " ".join(record.get("Series_status", []))
        year = re.search(r"(19|20)\d\d", public)
        names = list(record.get("Series_supplementary_file", []))
        for member in members[acc]:
            names += member["files"].split()
        found = {file_format(n) for n in names if n.strip().upper() != "NONE"} - {""}
        relations = " ".join(record.get("Series_relation", []) +
                             [r for g in record["_samples"] for r in samples[g].get("Sample_relation", [])])
        facts[acc] = {
            "year": int(year.group(0)) if year else None,
            "samples": len(members[acc]),
            "formats": [label for label in order if label in found],
            "raw": "SRA:" in relations or "sra?term=" in relations,
            "institute": " | ".join(record.get("Series_contact_institute", [])),
            "country": " | ".join(record.get("Series_contact_country", [])),
        }
    return facts


def facts_block(series, samples, members):
    return "const entryFacts = " + json.dumps(entry_facts(series, samples, members), ensure_ascii=False,
                                               separators=(",", ":")).replace("</", "<\\/") + ";"


def summaries_block(ids):
    """The plain summary of each study (data/study_summaries.json), shown under its title and searchable."""
    with open(SUMMARIES, encoding="utf-8") as handle:
        written = json.load(handle)
    missing = [i for i in ids if not written.get(i, {}).get("summary")]
    if missing:
        print("warning: no study summary for %d entries; add them to data/study_summaries.json: %s" %
              (len(missing), ", ".join(missing)))
    unused = sorted(set(written) - set(ids))
    if unused:
        print("study summaries without a catalog entry: " + ", ".join(unused))
    lines = [json.dumps(i) + ": " + json.dumps(written[i]["summary"], ensure_ascii=False)
             for i in ids if i not in missing]
    return "const studySummaries = {\n" + ",\n".join(lines).replace("</", "<\\/") + "\n};"


def facts_only():
    series, samples = geo.load_all(RAW)
    rows = {gsm: geo.sample_row(gsm, sample, series) for gsm, sample in samples.items()}
    left_out = set()
    if os.path.exists(LEFT_OUT_LIST):
        left_out = {r["Sample"] for r in check.read(LEFT_OUT_LIST)}
    members = {acc: [rows[g] for g in record["_samples"] if g not in left_out] for acc, record in series.items()}
    with open(HTML, encoding="utf-8", newline="") as handle:
        html = handle.read()
    html = replace_block(html, FACTS_START, FACTS_END, facts_block(series, samples, members))
    with open(HTML, "w", encoding="utf-8", newline="") as handle:
        handle.write(html)
    print("facts written for %d GEO series" % len(series))


def main():
    series, samples = geo.load_all(RAW)
    rows = {gsm: geo.sample_row(gsm, sample, series) for gsm, sample in samples.items()}
    members = {acc: [rows[g] for g in record["_samples"]] for acc, record in series.items()}

    with open(HTML, encoding="utf-8", newline="") as handle:
        html = handle.read()
    curated = curated_entries(html)
    outside = curate.run(rows, samples, members, CURATION, curate.hand_sample_labels(curated))
    curated_ids = {e["id"] for e in curated}
    all_rows = rows
    left_out = scope.split(all_rows)
    rows = {g: r for g, r in all_rows.items() if g not in left_out}
    had_samples = {acc for acc, m in members.items() if m}
    members = {acc: [r for r in m if r["gsm"] not in left_out] for acc, m in members.items()}
    emptied = {acc for acc in had_samples if not members[acc]}
    study_of_pmid = {}
    for entry in curated:
        for pmid in series.get(entry["id"], {}).get("Series_pubmed_id", []):
            study_of_pmid.setdefault(pmid, entry["study"])

    with open(IMPORT_LIST, encoding="utf-8") as handle:
        wanted = json.load(handle)
    missing = [w["accession"] for w in wanted if w["accession"] not in series]
    if missing:
        raise SystemExit("No raw GEO file for: " + ", ".join(missing))
    parents = [w for w in wanted if w.get("fit") == "SuperSeries" and w["accession"] not in curated_ids]
    dropped_entries = [w["accession"] for w in wanted if w["accession"] in emptied and
                       w["accession"] not in curated_ids and w not in parents]
    imported = [imported_entry(w, series, members[w["accession"]], study_of_pmid)
                for w in wanted if w["accession"] not in curated_ids and w not in parents and
                w["accession"] not in emptied]
    for entry in curated:
        if entry["id"] in emptied:
            print("warning: hand-curated entry %s has no pancreas sample left; remove it by hand if it "
                  "does not belong in PancHub" % entry["id"])
    imported.sort(key=lambda e: -int(e["id"][3:]))
    if os.path.exists(SEARCH_LIST):
        with open(SEARCH_LIST, encoding="utf-8") as handle:
            found = [e for e in json.load(handle) if e["id"] not in curated_ids]
        outside_geo.apply(found, os.path.join(CURATION, "outside_geo.csv"),
                          os.path.join(CURATION, "assay_values.csv"))
        imported += [e for e in found if e["id"] not in scope.ENTRIES_LEFT_OUT]
    groups = study_groups(curated_ids | {e["id"] for e in imported})
    for entry in curated + imported:
        new = groups.get(entry["id"], entry["study"])
        if new != entry["study"] and entry["id"] in curated_ids:
            html = set_curated_study(html, entry["id"], entry["study"], new)
        entry["study"] = new
    outside_geo.apply_access(curated, imported, os.path.join(CURATION, "access_other.csv"))
    parent_rows = name_superseries(parents, curated + imported, {e["id"] for e in imported},
                                   series, samples, all_rows)
    write_csv(SUPERSERIES_LIST, ["SuperSeries", "Title", "Single-cell, spatial and ATAC samples",
                                 "Samples are in", "Named by catalog entries", "Note", "GEO series page"],
              parent_rows)

    values = collections.OrderedDict()
    for entry in curated:
        if entry["records"] or entry["id"] in outside:
            values[entry["id"]] = {
                "records": [curate.curated_values(entry, r, rows, members, outside) for r in entry["records"]],
                "check": curate.HELP if entry["id"] in outside else "",
                "needs": ["%s %s %s" % (n["id"], n["what_to_find"], n["link"]) for n in outside.get(entry["id"], [])],
            }
    for entry in imported:
        waiting = [n for n in check.read(os.path.join(CURATION, "needs_you.csv"))
                   if n["series"] == entry["id"] and n["status"].strip().lower() != "done"]
        if waiting:
            values[entry["id"]] = {"records": [], "check": "",
                                   "needs": ["%s %s %s" % (n["id"], n["what_to_find"], n["link"]) for n in waiting]}

    ordered = sorted(rows.values(), key=lambda r: (-int(r["series"].split(";")[0][3:]), int(r["gsm"][3:])))
    write_csv(os.path.join(ROOT, "data", "samples.csv"), [label for _, label in geo.CSV_COLUMNS],
              [[r[key] for key, _ in geo.CSV_COLUMNS] for r in ordered])

    left_rows = sorted((all_rows[g] for g in left_out),
                       key=lambda r: (-int(r["series"].split(";")[0][3:]), int(r["gsm"][3:])))
    write_csv(LEFT_OUT_LIST, ["Reason left out", "Entry removed"] + [label for _, label in geo.CSV_COLUMNS],
              [[left_out[r["gsm"]], "yes" if any(a in dropped_entries for a in r["series"].split(";")) else ""] +
               [r[key] for key, _ in geo.CSV_COLUMNS] for r in left_rows])

    status_of = {e["id"]: e["status"] for e in curated + imported}
    status_of.update((item["accession"], SUPERSERIES_STATUS) for item in parents)
    status_of.update((acc, NOT_PANCREAS_STATUS) for acc in dropped_entries)
    left_count = collections.Counter(a for g in left_out for a in all_rows[g]["series"].split(";"))
    series_rows = []
    for acc in sorted(series, key=lambda a: int(a[3:])):
        record = series[acc]
        join = lambda key: " | ".join(record.get(key, []))  # noqa: E731
        series_rows.append([
            acc, join("Series_title"), counted(m["species"] for m in members[acc]), len(members[acc]),
            counted(m["assay"] for m in members[acc]), status_of.get(acc, "Linked series, no catalog entry"),
            join("Series_overall_design"), join("Series_summary"), join("Series_pubmed_id"), join("Series_type"),
            join("Series_relation"), join("Series_supplementary_file"), join("Series_submission_date"),
            join("Series_status"), join("Series_contact_institute"), join("Series_contact_country"),
            GEO_URL + acc, left_count.get(acc, 0)])
    write_csv(os.path.join(ROOT, "data", "series.csv"),
              ["Series", "Title", "Species", "Samples", "Assays (read from samples)", "Catalog status",
               "Overall design", "Summary", "PubMed ID", "Type", "Relations", "Supplementary files",
               "Submitted", "Status", "Institute", "Country", "GEO series page",
               "Samples left out (not pancreas or assay out of scope)"], series_rows)

    lines = [json.dumps(e, ensure_ascii=False, separators=(", ", ": ")).replace("</", "<\\/") for e in imported]
    html = replace_block(html, DATA_START, DATA_END, "const importedDatasets = [\n" + ",\n".join(lines) + "\n];")

    html = replace_block(html, FACTS_START, FACTS_END, facts_block(series, samples, members))
    html = replace_block(html, SUMMARY_START, SUMMARY_END, summaries_block([e["id"] for e in curated + imported]))
    html = replace_block(html, patient_annotations.START, patient_annotations.END,
                         patient_annotations.block(CURATION, {e["id"] for e in curated + imported}))
    html = replace_block(html, CURATED_START, CURATED_END, "const curatedValues = " +
                         json.dumps(values, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";")

    def packed(row, key):
        if key == "files":
            prefix = "ftp://ftp.ncbi.nlm.nih.gov/geo/samples/%snnn/%s/suppl/" % (row["gsm"][:-3], row["gsm"])
            return " ".join(f[len(prefix):] if f.startswith(prefix) else f for f in row[key].split())
        return row[key]

    payload = {"built": datetime.date.today().isoformat(), "columns": EMBEDDED,
               "labels": dict(geo.CSV_COLUMNS), "rows": [[packed(r, k) for k in EMBEDDED] for r in ordered]}
    blob = gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9, mtime=0)
    text = base64.b64encode(blob).decode("ascii")
    wrapped = "\n".join(text[i:i + 160] for i in range(0, len(text), 160))
    html = replace_block(html, SAMPLE_START, SAMPLE_END,
                         '<script type="application/octet-stream" id="sample-data">\n' + wrapped + "\n</script>")
    html = linked_geo.update_html(html, CURATION)
    with open(HTML, "w", encoding="utf-8", newline="") as handle:
        handle.write(html)

    print("series: %d   samples: %d   curated entries: %d   imported entries: %d" %
          (len(series), len(rows), len(curated), len(imported)))
    print("imported by status:", counted(e["status"] for e in imported))
    print("SuperSeries without an entry of their own: %d (data/superseries_not_listed.csv)" % len(parents))
    print("left out of PancHub: %d samples (%s); entries removed: %d (%s) (data/samples_left_out.csv)" %
          (len(left_out), counted(v.split()[0] for v in left_out.values()), len(dropped_entries),
           ", ".join(dropped_entries)))
    print("check status of samples:", counted(r["check"] for r in rows.values()))
    for title, key in (("patient therapy", "ptx"), ("experimental treatment", "exp")):
        print("%s: %s" % (title, counted(r[key] for r in rows.values())))
    print("HTML size: %.1f MB" % (len(html.encode("utf-8")) / 1e6))


if __name__ == "__main__":
    if "--linked-geo-only" in sys.argv[1:]:
        linked_geo.rebuild(HTML, CURATION)
    elif "--facts-only" in sys.argv[1:]:
        facts_only()
    else:
        main()
