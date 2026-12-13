"""Read-only access to dataset/ (S1). Ported from docs/checks/challenge.py.

Every SQLite file is opened with a `mode=ro` URI, so no write is possible. Rows keep SQLite rowid order, which the
evidence pack relies on for a deterministic table order. CSV files are read with the csv module.
"""
from __future__ import annotations

import csv
import os
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Optional, Union

CODE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = CODE_DIR.parent / "dataset"
TABLES = ("case_scopes", "ads", "delivery_report", "outcome_reports", "secondary_reports", "ad_limits", "ab_tests",
          "video_segment_metrics")

csv.field_size_limit(10 ** 9)


def fnum(x) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def read_table(dataset: Path, name: str) -> list:
    path = Path(dataset) / f"{name}.sqlite"
    if not path.exists():
        raise FileNotFoundError(f"missing dataset file: {path.name} (expected under {Path(dataset).as_posix()})")
    uri = "file:" + os.path.abspath(path).replace("\\", "/") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        cur = con.execute(f"select * from {name} order by rowid")
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur]
    finally:
        con.close()


def read_csv(path: Union[str, Path]) -> list:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class Dataset:
    """All tables in memory, indexed by the keys the evidence pack needs."""

    def __init__(self, root: Union[str, Path] = DEFAULT_DATASET):
        self.root = Path(root)
        t = {n: read_table(self.root, n) for n in TABLES}
        self.scopes = {r["scope_id"]: r for r in t["case_scopes"]}
        self.ads = {r["ad_id"]: r for r in t["ads"]}
        self.deliveries = {r["delivery_id"]: r for r in t["delivery_report"]}
        self.outcomes = {r["report_id"]: r for r in t["outcome_reports"]}
        self.secondaries = {r["report_id"]: r for r in t["secondary_reports"]}
        self.limits = {r["limit_id"]: r for r in t["ad_limits"]}
        self.ab_rows = t["ab_tests"]
        self.segments = {r["segment_report_id"]: r for r in t["video_segment_metrics"]}
        self.outcomes_by_delivery = defaultdict(list)
        self.secondaries_by_delivery = defaultdict(list)
        self.deliveries_by_scope = defaultdict(list)
        self.scopes_by_case = defaultdict(list)
        self.limits_by_pair = defaultdict(list)
        self.segments_by_delivery = defaultdict(list)
        for r in t["outcome_reports"]:
            self.outcomes_by_delivery[r["delivery_id"]].append(r)
        for r in t["secondary_reports"]:
            self.secondaries_by_delivery[r["delivery_id"]].append(r)
        for d in t["delivery_report"]:
            self.deliveries_by_scope[d["scope_id"]].append(d)
        for s in t["case_scopes"]:
            if s["case_id"]:
                self.scopes_by_case[s["case_id"]].append(s)
        for l in t["ad_limits"]:
            self.limits_by_pair[(l["scope_id"], l["ad_id"])].append(l)
        for s in t["video_segment_metrics"]:
            self.segments_by_delivery[s["delivery_id"]].append(s)
        self.comparisons = defaultdict(list)
        for r in t["ab_tests"]:
            self.comparisons[r["comparison_id"]].append(r)

    def requests(self, name: str = "marketing_requests.csv") -> list:
        return read_csv(self.root / name)

    def sample_output(self) -> dict:
        return {r["case_id"]: r for r in read_csv(self.root / "sample_output.csv")}

    def output_header(self) -> list:
        with open(self.root / "output.csv", encoding="utf-8", newline="") as f:
            return next(csv.reader(f))

    def known_ids(self) -> set:
        """Every id a plan may cite, across all tables."""
        ids = set(self.scopes) | set(self.ads) | set(self.deliveries) | set(self.outcomes) | set(self.secondaries)
        ids |= set(self.limits) | set(self.segments) | set(self.comparisons)
        ids |= {r["arm_id"] for r in self.ab_rows}
        return ids
