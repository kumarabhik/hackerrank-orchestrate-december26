"""Offline tests for the writer (code/writer). Files go to temporary folders; output.csv at the repo root is never
written (the refusal tests check that it does not appear).

    python -B -I -m unittest discover -s code/writer -p "test_writer.py" -v      (from the repo root)
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))

from writer import FINAL_OUTPUT, WriteRefused, allocations_cell, dumps, money, read_header, write_rows  # noqa: E402

HEADER = read_header()
TEXT_Q = "Placement approval requires the shipped creative to use the cost and capacity sizing guide message."


def row(cid="case_1"):
    return {"case_id": cid, "allocations_json": allocations_cell([("ad_1", "scope_1", 77.0)]),
            "unallocated_budget_usd": "3", "decision_metrics_json": "[]", "creative_recommendations_json": "[]",
            "comparisons_json": "[]", "evidence_refs_json": dumps([{"source_id": "case_1", "detail": "café, “quoted”"}]),
            "rationale": "line one, with a comma"}


class Writer(unittest.TestCase):
    def test_header_is_exactly_dataset_output_csv(self):
        raw = (CODE.parent / "dataset" / "output.csv").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(",".join(HEADER), raw)
        self.assertEqual(len(HEADER), 8)

    def test_compact_utf8_json_and_int_money(self):
        self.assertEqual(allocations_cell([("ad_1", "scope_1", 77.0)]),
                         '[{"ad_variant_id":"ad_1","scope":{"scope_id":"scope_1"},"allocation_usd":77}]')
        self.assertEqual((money(77.0), money(77.5), money("36")), (77, 77.5, 36))
        self.assertIn("café", dumps({"x": "café"}))
        self.assertNotIn("\\u", dumps({"x": "café"}))

    def test_lf_line_endings_and_round_trip(self):
        with tempfile.TemporaryDirectory() as t:
            p = write_rows(Path(t) / "draft.csv", [row("case_1"), row("case_2")], HEADER)
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw)
            self.assertEqual(raw.count(b"\n"), 3)
            with open(p, encoding="utf-8", newline="") as fh:
                back = list(csv.DictReader(fh))
            self.assertEqual([r["case_id"] for r in back], ["case_1", "case_2"])
            self.assertEqual(json.loads(back[0]["evidence_refs_json"])[0]["detail"], "café, “quoted”")
            self.assertEqual(back[0]["rationale"], "line one, with a comma")

    def test_atomic_failure_leaves_old_file_and_no_temp(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "draft.csv"
            write_rows(p, [row()], HEADER)
            before = p.read_bytes()
            bad = dict(row(), not_a_column="x")
            with self.assertRaises(ValueError):
                write_rows(p, [bad], HEADER)
            with mock.patch("writer.csvfile.os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    write_rows(p, [row("case_9")], HEADER)
            self.assertEqual(p.read_bytes(), before)
            self.assertEqual(sorted(x.name for x in Path(t).iterdir()), ["draft.csv"])

    def test_root_output_refused_without_go_ahead(self):
        existed = FINAL_OUTPUT.exists()
        with self.assertRaises(WriteRefused) as cm:
            write_rows(FINAL_OUTPUT, [row()], HEADER, requests=[], allow_final=False)
        self.assertIn("go-ahead", str(cm.exception))
        self.assertEqual(FINAL_OUTPUT.exists(), existed)

    def test_root_output_refused_when_guard_fails(self):
        existed = FINAL_OUTPUT.exists()
        with self.assertRaises(WriteRefused) as cm:
            write_rows(FINAL_OUTPUT, [row()], HEADER, requests=[{"case_id": "c", "question": TEXT_Q}],
                       allow_final=True, guard_env={})          # no GROQ_API_KEY in this mapping
        print("\n  refusal:", cm.exception)
        self.assertIn("GROQ_API_KEY is not set", str(cm.exception))
        self.assertEqual(FINAL_OUTPUT.exists(), existed)


if __name__ == "__main__":
    unittest.main()
