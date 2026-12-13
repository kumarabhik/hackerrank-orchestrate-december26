"""D16 (block 5d-finish): organisation ids in provider error text are redacted before they are logged, stored or
printed. The planted id is assembled at run time so this file holds no id-shaped string.

    python -B -I -m unittest discover -s code/providers -p "test_redact_org.py" -v      (from the repo root)
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers import ProviderCallError, redact_org  # noqa: E402
from providers.base import ORG_REDACTED  # noqa: E402
from providers.test_providers import FAKE_KEY, Base, FakeClient  # noqa: E402

PLANTED = "org" + "_" + "PLANTEDtest01k8"
ORG_RX = re.compile(r"\borg[_-](?=[A-Za-z0-9]*\d)[A-Za-z0-9]{10,}")


class PlantedOrgError(Exception):
    def __init__(self):
        super().__init__(f"Error code: 400 - Bad request for model in organization `{PLANTED}` service tier on_demand")
        self.status_code = 400


class RedactOrg(Base):
    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def test_redact_org_function(self):
        out = redact_org(f"limit reached in organization `{PLANTED}` now")
        self.assertNotRegex(out, ORG_RX)
        self.assertIn(ORG_REDACTED, out)
        self.assertEqual(redact_org("docs/checks/org_scan.py"), "docs/checks/org_scan.py")   # a file name, not an id

    def test_stored_error_text_has_no_org_id(self):
        c = FakeClient(fail_with=[PlantedOrgError()])
        p = self.make(client=c, max_attempts=1)
        with self.assertRaises(ProviderCallError) as cm:
            p.complete("s", "u", model="fake-text", max_tokens=5, stage="planner", case_id="case_x")
        msg = str(cm.exception)
        log = self.log.path.read_text(encoding="utf-8")
        print(f"\n  stored error text: {msg}")
        self.assertIsNone(ORG_RX.search(msg))
        self.assertIsNone(ORG_RX.search(log))
        self.assertIn(ORG_REDACTED, msg)

    def test_planner_attempt_record_has_no_org_id(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from evidence import Dataset, candidates
        from planner import Planner, build_context
        from solver.allocate import plan_request
        from writer import build_row

        class Raising:
            live_calls = 0

            def complete(self, *a, **k):
                self.live_calls += 1
                raise RuntimeError(f"organization `{PLANTED}` said no")
        ds = Dataset()
        req = next(r for r in ds.requests("sample_marketing_requests.csv") if r["case_id"] == "case_02")
        t = candidates(ds, req)
        plan = plan_request(req, t)
        prov = Raising()
        r = Planner(prov, "fake").plan(build_row(ds, req, t, plan), build_context(ds, req, t, plan))
        stored = json.dumps(r.attempts)
        self.assertEqual(prov.live_calls, 3)                 # the error came from the call, not from prompt building
        self.assertIsNone(ORG_RX.search(stored))
        self.assertIn(ORG_REDACTED, stored)
        self.assertEqual(r.status, "call_failed")


if __name__ == "__main__":
    unittest.main()
