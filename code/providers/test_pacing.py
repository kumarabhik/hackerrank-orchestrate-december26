"""Token pacing and 429 handling (block 5d-finish, step 6), with a fake clock. No API call.

    python -B -I -m unittest discover -s code/providers -p "test_pacing.py" -v      (from the repo root)
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers import EnvConfig, TokenPacer, estimate_tokens, retry_after_s  # noqa: E402
from providers.budget import tokens_per_minute  # noqa: E402
from providers.test_providers import FAKE_KEY, Base, FakeClient, FakeStatusError  # noqa: E402


class Clock:
    def __init__(self):
        self.t, self.slept = 1000.0, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 2))
        self.t += s


class RateLimited(FakeStatusError):
    def __init__(self, wait_text="Please try again in 46.192s."):
        super().__init__(429)
        self.args = (f"Error code: 429 - Rate limit reached on tokens per minute (TPM): Limit 8000. {wait_text}",)


class TokenWindow(unittest.TestCase):
    def test_call_waits_when_the_window_is_full(self):
        c = Clock()
        p = TokenPacer(8000, sleep=c.sleep, clock=c.now)
        p.wait(3500); p.record(3500)
        c.t += 10
        p.wait(3500); p.record(3500)           # 7000 used: fits
        self.assertEqual(c.slept, [])
        c.t += 5
        p.wait(3500)                           # 10500 > 8000: wait until the first call leaves the window
        print(f"\n  window full -> waited {c.slept} s")
        self.assertEqual(len(c.slept), 1)
        self.assertAlmostEqual(c.slept[0], 60 - 15 + 0.01, places=2)

    def test_estimate_and_tpm_default(self):
        self.assertEqual(estimate_tokens("abcdef"), 2)
        self.assertEqual(estimate_tokens("abcdefg"), 3)
        self.assertEqual(tokens_per_minute(EnvConfig(dotenv_path=None)), (8000, "default"))
        with mock.patch.dict(os.environ, {"GROQ_TPM": "6000"}):
            self.assertEqual(tokens_per_minute(EnvConfig(dotenv_path=None)), (6000, "set"))


class RateLimit(Base):
    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def test_429_requested_wait_is_honoured_and_written_to_usage(self):
        c = FakeClient(fail_with=[RateLimited(), RateLimited("Please try again in 1m2.5s.")])
        clock = Clock()
        p = self.make(client=c, max_attempts=1)
        p._sleep = clock.sleep
        r = p.complete("s", "u", model="fake-text", max_tokens=5, stage="planner", case_id="case_x")
        lines = self.log.path.read_text(encoding="utf-8").splitlines()
        print(f"  429 x2 -> slept {clock.slept}; rate_limit_waits {p.rate_limit_waits}; live calls {p.live_calls}; "
              f"usage lines {len(lines)}")
        self.assertEqual(r.text, "OK")
        self.assertEqual(p.rate_limit_waits, [46.19, 62.5])
        self.assertEqual(clock.slept, [46.69, 63.0])          # requested time plus 0.5 s
        self.assertEqual((p.live_calls, len(lines)), (3, 3))  # every attempt, including 429s, is logged

    def test_retry_after_header_wins(self):
        e = RateLimited()
        e.response = type("R", (), {"headers": {"retry-after": "7"}})()
        self.assertEqual(retry_after_s(e), 7.0)

    def test_provider_waits_for_token_window(self):
        clock = Clock()
        p = self.make(max_attempts=1)
        p.token_pacer = TokenPacer(100, sleep=clock.sleep, clock=clock.now)
        p.complete("s", "u" * 120, model="fake-text", max_tokens=50)        # estimate 41 + 50 = 91
        p.complete("s", "v" * 120, model="fake-text", max_tokens=50)        # 91 + 91 > 100: waits ~60 s
        print(f"  token window in provider -> waited {clock.slept}")
        self.assertEqual(len(clock.slept), 1)
        self.assertGreater(clock.slept[0], 59)


class StopRule(Base):
    """A 429 does not count toward the three-failure stop; a non-429 error does."""

    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def planner(self, client):
        from planner import Planner
        p = self.make(client=client, max_attempts=1)
        return Planner(p, "fake-text", sleep=lambda s: None), p

    def real(self):
        from evidence import Dataset, candidates
        from planner import build_context
        from solver.allocate import plan_request
        from writer import build_row
        ds = Dataset()
        req = next(r for r in ds.requests("sample_marketing_requests.csv") if r["case_id"] == "case_02")
        t = candidates(ds, req)
        plan = plan_request(req, t)
        return build_row(ds, req, t, plan), build_context(ds, req, t, plan)

    def test_429_does_not_count(self):
        reply = '{"creative_recommendations":[],"comparisons":[],"evidence_refs":[],"rationale":"Keep the plan."}'

        class Client(FakeClient):
            def _create(self, **kw):
                r = super()._create(**kw)
                r.choices[0].message.content = reply
                return r
        c = Client(fail_with=[RateLimited()] * 5)
        pl, p = self.planner(c)
        row, ctx = self.real()
        r = pl.plan(row, ctx)
        print(f"  5 x 429 then reply -> planner {r.status}, attempts {len(r.attempts)}, live calls {p.live_calls}")
        self.assertEqual((r.status, len(r.attempts), p.live_calls), ("ok", 1, 6))

    def test_non_429_error_counts(self):
        c = FakeClient(fail_with=[FakeStatusError(503)] * 3)
        pl, p = self.planner(c)
        row, ctx = self.real()
        r = pl.plan(row, ctx)
        print(f"  3 x 503 -> planner {r.status}, attempts {len(r.attempts)}, live calls {p.live_calls}")
        self.assertEqual((r.status, len(r.attempts), p.live_calls), ("call_failed", 3, 3))


if __name__ == "__main__":
    unittest.main()
