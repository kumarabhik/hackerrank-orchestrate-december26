"""Offline tests for the evidence pack (code/evidence). A tiny synthetic dataset is built in a temporary folder.

    python -B -I -m unittest discover -s code/evidence -p "test_evidence.py" -v      (from the repo root)
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evidence import Dataset, candidates, effective_limit, pick  # noqa: E402
from evidence.data import read_table  # noqa: E402

SCHEMA = {
    "case_scopes": ("scope_id,case_id,country,region,audience,platform,channel,device,os,language,age_band,eligible,"
                    "max_spend_usd"),
    "ads": "ad_id,campaign_id,ad_copy,cta,media_path,ad_source,brand",
    "delivery_report": "delivery_id,scope_id,delivery_date,impressions,clicks,interactions,video_starts,spend_usd,ad_id",
    "outcome_reports": "report_id,delivery_id,event,stage,count,reported_on,settles_on,measurement_definition",
    "secondary_reports": "report_id,delivery_id,metric,numerator,denominator,window_days,reported_on,settles_on",
    "ad_limits": "limit_id,scope_id,ad_id,max_spend_usd,remaining_capacity,effective_on,reported_on,reason",
    "ab_tests": "comparison_id,arm_id,delivery_id,assignment_method,changed_element,held_fixed,reported_on",
    "video_segment_metrics": ("segment_report_id,delivery_id,segment_start_ms,segment_end_ms,playbacks_at_start,"
                              "playbacks_at_end,cta_clicks,reported_on"),
}
ROWS = {
    "case_scopes": [("scope_1", "case_1", "US", "", "", "", "", "", "", "", "", 1, None),
                    ("scope_2", "case_1", "US", "", "", "", "", "", "", "", "", 0, 50.0)],
    "ads": [("ad_1", "campaign_01", "copy", "cta", "", "campaign", "b"),
            ("ad_9", "campaign_01", "peer", "cta", "", "competitor", "p")],
    "delivery_report": [("delivery_1", "scope_1", "2026-01-05", 0, 0, 0, 0, 100.0, "ad_1"),
                        ("delivery_2", "scope_1", "2026-01-20", 0, 0, 0, 0, 999.0, "ad_1"),     # after as_of
                        ("delivery_3", "scope_2", "2026-01-06", 0, 0, 0, 0, 40.0, "ad_1")],
    "outcome_reports": [("outcome-report_1", "delivery_1", "purchase", "", 5, "2026-01-08", "", ""),
                        ("outcome-report_2", "delivery_1", "purchase", "", 9, "2026-01-12", "", ""),   # after as_of
                        ("outcome-report_3", "delivery_3", "purchase", "", None, "2026-01-08", "", "")],
    "secondary_reports": [("secondary-report_1", "delivery_1", "refund_rate", 1, 50, 7, "2026-01-08", ""),
                          ("secondary-report_2", "delivery_3", "refund_rate", 1, 10, 7, "2026-01-08", "")],
    "ad_limits": [("ad-limit_1", "scope_1", "ad_1", 80.0, None, "2026-01-01", "2026-01-01", "cap"),
                  ("ad-limit_2", "scope_1", "ad_1", 20.0, None, "2026-01-15", "2026-01-02", "future cap")],
    "ab_tests": [], "video_segment_metrics": [],
}
REQ = dict(case_id="case_1", campaign_id="campaign_01", question="", as_of="2026-01-10", decision_deadline="",
           budget_usd="100", objective="max_confirmed_outcomes", success_event="purchase", outcome_value_usd="",
           incentive_cost_usd="", secondary_metric="refund_rate", secondary_operator="<=", secondary_limit_pct="5")


class EvidencePack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        for name, cols in SCHEMA.items():
            con = sqlite3.connect(d / f"{name}.sqlite")
            con.execute(f"create table {name} ({cols})")
            n = len(cols.split(","))
            con.executemany(f"insert into {name} values ({','.join('?' * n)})", ROWS[name])
            con.commit()
            con.close()
        cls.ds = Dataset(d)
        cls.rows = {(r["ad"], r["scope"]): r for r in candidates(cls.ds, REQ)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_pick_latest_on_or_before_as_of(self):
        snaps = [dict(report_id="r_1", reported_on="2026-01-08"), dict(report_id="r_2", reported_on="2026-01-12")]
        self.assertEqual(pick(snaps, "2026-01-10")["report_id"], "r_1")
        self.assertIsNone(pick(snaps, "2026-01-01"))

    def test_delivery_after_as_of_is_dropped(self):
        r = self.rows[("ad_1", "scope_1")]
        self.assertEqual((r["spend"], r["n_deliv"], r["delivery_ids"]), (100.0, 1, ["delivery_1"]))

    def test_snapshot_after_as_of_is_ignored(self):
        r = self.rows[("ad_1", "scope_1")]
        self.assertEqual((r["outs"], r["ps"], r["outcome_report_ids"]), (5, "confirmed", ["outcome-report_1"]))

    def test_limit_effective_after_as_of_is_ignored(self):
        self.assertEqual(effective_limit(self.ds, "scope_1", "ad_1", "2026-01-10")["limit_id"], "ad-limit_1")
        self.assertEqual(self.rows[("ad_1", "scope_1")]["ad_cap"], 80.0)

    def test_secondary_rate_and_pending_outcome(self):
        self.assertEqual((self.rows[("ad_1", "scope_1")]["rate"], self.rows[("ad_1", "scope_1")]["meets"]), (2.0, True))
        r2 = self.rows[("ad_1", "scope_2")]
        self.assertEqual((r2["ps"], r2["rate"], r2["meets"], r2["elig"], r2["scope_cap"]), ("pending", 10.0, False, 0, 50.0))

    def test_deterministic(self):
        self.assertEqual(candidates(self.ds, REQ), candidates(self.ds, REQ))

    def test_dataset_is_opened_read_only(self):
        path = Path(self.tmp.name) / "ads.sqlite"
        uri = "file:" + os.path.abspath(path).replace("\\", "/") + "?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("insert into ads values ('ad_x','c','','','','campaign','b')")
        con.close()
        self.assertEqual(len(read_table(Path(self.tmp.name), "ads")), 2)

    def test_missing_file_names_the_file(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(FileNotFoundError) as cm:
                Dataset(t)
        self.assertIn("case_scopes.sqlite", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
