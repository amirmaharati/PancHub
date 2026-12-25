"""Regression checks for the 2026-12-25 evidence-backed scope fixes.

Uses representative titles from saved GEO records, not the network.\nRun from the repository root.
"""
import csv
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import curate
import scope


class AuditScopeTest(unittest.TestCase):
    def test_benchmark_titles(self):
        def row(gsm, title, tissue):
            return {"gsm": gsm, "series": "GSE211895", "title": title,
                    "tissue": tissue, "assay": "Spatial transcriptomics"}
        for donor in "ABC":
            self.assertEqual(scope.reason_left_out(row("GSM6505133", "Donor" + donor + ", FFPE, probes", "Primary PDAC"), set()), "")
        for title in ["B16, day 10, mouse 1", "MC38, day 16, mouse 6", "Rat brain"]:
            self.assertTrue(scope.reason_left_out(row("GSM6505136", title, "Subcutaneous tumor"), set()).startswith("R6"))

    def test_bulk_child_correction(self):
        with (ROOT / "curation/corrections.csv").open(encoding="utf-8-sig", newline="") as handle:
            fixes = [r for r in csv.DictReader(handle) if r["series"] == "GSE171603" and r["field"] == "assay"]
        corrected = {g for r in fixes if r["value"] == "Bulk RNA-seq" for g in r["samples"].split(";")}
        self.assertEqual(corrected, {"GSM" + str(n) for n in range(5229290, 5229300)})
        samples = {}
        for n in range(5229290, 5229302):
            gsm = "GSM" + str(n)
            samples[gsm] = {"gsm": gsm, "series": "GSE171603;GSE171602", "title": "orthotopic PDAC tumor",
                            "tissue": "Primary PDAC", "assay": "scRNA-seq", "characteristics": ""}
        curate.apply_corrections(samples, {}, {"GSE171603": list(samples.values())}, fixes)
        for gsm, row in samples.items():
            if gsm in corrected:
                self.assertEqual(row["assay"], "Bulk RNA-seq")
                self.assertTrue(scope.reason_left_out(row, set()).startswith("R7"))
            else:
                self.assertEqual(row["assay"], "scRNA-seq")
                self.assertEqual(scope.reason_left_out(row, set()), "")
        imports = {r["accession"]: r for r in json.loads((ROOT / "data/new_datasets.json").read_text(encoding="utf-8"))}
        self.assertEqual(imports["GSE171603"]["fit"], "SuperSeries")
        self.assertEqual(imports["GSE171602"]["fit"], "Core")


if __name__ == "__main__":
    unittest.main()
