"""Offline tests for the creative gate (Fix C). No network and no real key; uses the FakeClient from the provider tests.

    python -B -I -m unittest discover -s code/gate -p "test_gate.py" -v      (from the repo root)
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))

from gate import MAX_LIVE_CALLS, SKIP_NO_KEY, CreativeGate, keyword_coverage  # noqa: E402
from providers import DiskCache, EnvConfig, GroqProvider, UsageLog  # noqa: E402
from providers.test_providers import FAKE_KEY, MODELS, FakeClient  # noqa: E402

AD = {"ad_copy": "Build your AI factory with our infrastructure guide. Plan cost and capacity sizing in one place.",
      "cta": "Read the guide"}
TEXT_REQ = "cost and capacity sizing guide message"         # classified "text"
VISUAL_REQ = "Apple Watch close-up"                           # classified "visual"


class ScriptedClient(FakeClient):
    """The provider tests' FakeClient, with a scripted reply instead of 'OK'."""

    def __init__(self, reply):
        super().__init__()
        self.reply = reply

    def _create(self, **kw):
        r = super()._create(**kw)
        r.choices = [SimpleNamespace(message=SimpleNamespace(content=self.reply(kw) if callable(self.reply) else self.reply))]
        return r


class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.models_path = d / "models.json"
        self.models_path.write_text(json.dumps(MODELS), encoding="utf-8")
        self.cache = DiskCache(d / "cache")
        self.log = UsageLog(d / "usage.jsonl")
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def gate(self, reply, cap=MAX_LIVE_CALLS):
        self.client = ScriptedClient(reply)
        prov = GroqProvider(models_path=self.models_path, cache=self.cache, usage_log=self.log,
                            client_factory=lambda key, url: self.client, sleep=lambda s: None, live_call_cap=cap,
                            env_config=EnvConfig(dotenv_path=None))
        return CreativeGate(provider=prov, model="fake-text", max_calls=cap)


class Verdicts(GateBase):
    def test_verbatim_quote_accepted(self):
        g = self.gate('{"verdict": "pass", "quote": "Plan cost and capacity"}')
        j = g.judge(TEXT_REQ, AD, case_id="case_x")
        print(f"\n  verbatim quote -> verdict={j.verdict} quote={j.quote!r} rejected={j.rejected}")
        self.assertEqual(j.verdict, "pass")
        self.assertFalse(j.rejected)
        self.assertEqual((g.rejections, g.quote_rejections, g.calls), (0, 0, 1))
        self.assertEqual(self.client.kwargs[0]["temperature"], 0)

    def test_non_verbatim_quote_rejected_and_counted(self):
        g = self.gate('{"verdict": "pass", "quote": "plan COST and capacity"}')   # case changed: not verbatim
        j = g.judge(TEXT_REQ, AD)
        print(f"\n  paraphrased quote -> verdict={j.verdict} reason={j.reason!r}")
        self.assertEqual(j.verdict, "unknown")
        self.assertTrue(j.rejected)
        self.assertEqual((g.rejections, g.quote_rejections), (1, 1))

    def test_quote_from_cta_is_accepted(self):
        j = self.gate('{"verdict": "fail", "quote": "Read the guide"}').judge(TEXT_REQ, AD)
        self.assertEqual(j.verdict, "fail")

    def test_mixed_pass_is_capped_to_unknown(self):
        j = self.gate('{"verdict": "pass", "quote": "Read the guide"}').judge("guide wording and visual", AD)
        self.assertEqual((j.verdict, j.capped), ("unknown", True))


class KeywordsNeverPass(GateBase):
    def test_full_keyword_coverage_without_a_model_is_unknown(self):
        cov = keyword_coverage(TEXT_REQ, AD["ad_copy"], AD["cta"])
        with mock.patch.dict(os.environ, {}, clear=True):
            g = CreativeGate.from_environment(models_path=self.models_path, env_config=EnvConfig(dotenv_path=None))
        j = g.judge(TEXT_REQ, AD)
        print(f"\n  keyword coverage={cov:.2f}, no model -> verdict={j.verdict}")
        self.assertEqual(cov, 1.0)
        self.assertEqual(j.verdict, "unknown")

    def test_full_keyword_coverage_with_model_unknown_stays_unknown(self):
        j = self.gate('{"verdict": "unknown", "quote": ""}').judge(TEXT_REQ, AD)
        self.assertEqual(j.verdict, "unknown")


class CapAndCache(GateBase):
    def test_40_call_cap(self):
        g = self.gate(lambda kw: '{"verdict": "unknown", "quote": ""}')
        reqs = [f"{TEXT_REQ} variant {i}" for i in range(MAX_LIVE_CALLS + 5)]   # 45 distinct prompts
        js = [g.judge(r, AD) for r in reqs]
        refused = [j for j in js if "cap" in j.reason]
        print(f"\n  45 distinct prompts -> live calls={g.calls}, client calls={self.client.calls}, refused={len(refused)}")
        self.assertEqual(g.calls, 40)
        self.assertEqual(self.client.calls, 40)
        self.assertEqual(len(refused), 5)
        self.assertTrue(all(j.verdict == "unknown" for j in refused))
        again = g.judge(reqs[0], AD)                                             # cached: served after the cap
        self.assertTrue(again.cache_hit)
        self.assertEqual(self.client.calls, 40)

    def test_cache_hit_makes_no_second_call(self):
        g = self.gate('{"verdict": "pass", "quote": "Plan cost and capacity"}')
        j1, j2 = g.judge(TEXT_REQ, AD), g.judge(TEXT_REQ, AD)
        print(f"\n  same prompt twice -> client calls={self.client.calls}, second cache_hit={j2.cache_hit}")
        self.assertEqual(self.client.calls, 1)
        self.assertEqual((j1.cache_hit, j2.cache_hit), (False, True))
        self.assertEqual((j1.verdict, j2.verdict), ("pass", "pass"))
        self.assertEqual(len(list(Path(self.tmp.name, "cache").glob("*.json"))), 1)


class NoKey(GateBase):
    def test_no_key_makes_no_call_and_says_so(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            g = CreativeGate.from_environment(models_path=self.models_path, env_config=EnvConfig(dotenv_path=None))
        j_text = g.judge(TEXT_REQ, AD)
        j_mixed = g.judge("guide wording and visual", AD)
        j_vis = g.judge(VISUAL_REQ, AD)
        print(f"\n  no key -> status={g.summary()['status']!r}; text={j_text.verdict} ({j_text.reason}); "
              f"mixed={j_mixed.verdict}; visual={j_vis.verdict} ({j_vis.reason})")
        self.assertIsNone(g.provider)
        self.assertEqual(g.summary()["status"], SKIP_NO_KEY)
        self.assertEqual(SKIP_NO_KEY, "gate skipped: no GROQ_API_KEY")
        self.assertEqual((j_text.verdict, j_mixed.verdict, j_vis.verdict), ("unknown",) * 3)
        self.assertEqual(j_text.reason, SKIP_NO_KEY)
        self.assertEqual(g.calls, 0)

    def test_visual_requirement_never_reaches_the_model(self):
        g = self.gate('{"verdict": "pass", "quote": "Read the guide"}')
        j = g.judge(VISUAL_REQ, AD)
        self.assertEqual(j.verdict, "unknown")
        self.assertEqual(self.client.calls, 0)


if __name__ == "__main__":
    unittest.main()
