"""Generate explicit raw-deposit-to-GEO sample crosswalks from curation evidence.

Only complete, one-to-one mappings to retained GEO records are embedded. This
does not add samples or certify unverified evidence. Called by build_catalog.py.
"""
import base64
import csv
import gzip
import json
import re
from pathlib import Path

START = "// LINKED-GEO-SAMPLES START (written by tools/linked_geo.py)"
END = "// LINKED-GEO-SAMPLES END"


def read_payload(html):
    match = re.search(r'<script[^>]*id="sample-data"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise ValueError("No embedded GEO sample payload")
    return json.loads(gzip.decompress(base64.b64decode(match.group(1))))


def verified(row):
    return bool(row["verified_by"].strip() and
                row["verified_by"].strip() != row["found_by"].strip())


def build_aliases(cur, payload):
    columns = payload["columns"]
    gsm_col, series_col = columns.index("gsm"), columns.index("series")
    membership = {row[gsm_col]: set(row[series_col].split(";")) for row in payload["rows"]}
    aliases = {}
    for path in sorted((Path(cur) / "results").glob("PRJNA*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        duplicates = [r for r in rows if r["field"] == "duplicate_of" and
                      re.fullmatch(r"GSE\d+", r["value"])]
        crosswalk = [r for r in rows if r["field"] == "geo_sample"]
        # Other non-GEO evidence is intentionally not turned into sample records.
        if not duplicates or not crosswalk:
            continue
        if len(duplicates) != 1:
            raise ValueError(f"{path.name}: expected one GEO duplicate_of finding")
        parent = duplicates[0]
        alias, canonical = parent["series"], parent["value"]
        expected = set(parent["samples"].split(";"))
        seen, links = set(), {}
        for row in crosswalk:
            sam, gsm = row["samples"], row["value"]
            detail = row["detail"]
            srx = re.findall(r"\bSRX\d+\b", detail)
            srr = re.findall(r"\bSRR\d+\b", detail)
            if (alias != path.stem or row["series"] != alias or
                    not re.fullmatch(r"SAMN\d+", sam) or sam in seen or
                    gsm in links or canonical not in membership.get(gsm, set()) or
                    len(srx) != 1 or len(srr) != 1 or
                    not row["source_url"].startswith("https://www.ncbi.nlm.nih.gov/biosample/")):
                raise ValueError(f"{path.name}: invalid, duplicate, or excluded mapping {sam} -> {gsm}")
            seen.add(sam)
            links[gsm] = {"biosample": sam, "experiment": srx[0], "run": srr[0]}
        if expected != seen or len({v["experiment"] for v in links.values()}) != len(links) or len({v["run"] for v in links.values()}) != len(links):
            raise ValueError(f"{path.name}: incomplete or non-unique crosswalk")
        aliases[alias] = {"canonical": canonical, "samples": links,
                          "verified": all(verified(r) for r in [parent] + crosswalk)}
    return aliases


def update_html(html, cur):
    aliases = build_aliases(cur, read_payload(html))
    block = START + "\nconst linkedGeoDeposits = " + json.dumps(
        aliases, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n" + END
    if html.count(START) != 1 or html.count(END) != 1:
        raise ValueError("Missing or repeated linked GEO sample block markers")
    before, tail = html.split(START, 1)
    _, after = tail.split(END, 1)
    return before + block + after


def rebuild(html_path, cur):
    path = Path(html_path)
    with path.open(encoding="utf-8", newline="") as handle:
        html = handle.read()
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(update_html(html, cur))
