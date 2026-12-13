"""Offline tests for the directive extractor (S4). Fake client from the provider tests; no network, fake key.

    python -B -I -m unittest discover -s code/extract -p "test_extract.py" -v      (from the repo root)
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

from extract import DirectiveExtractor, signals  # noqa: E402
from providers import DiskCache, EnvConfig, GroqProvider, UsageLog  # noqa: E402
from providers.test_providers import FAKE_KEY, MODELS, FakeClient, FakeStatusError  # noqa: E402

Q = ("We can run one more $125 block for Target. The signed contribution terms published and effective on "
     "2026-12-15 are $22 per qualifying unit for ad_09 and $25 for ad_11.")
REQ = {"case_id": "case_36", "question": Q}
GOOD = {"per_ad_values": [{"ad_id": "ad_09", "value_usd": "22", "basis": "per qualifying unit",
                           "quote": "$22 per qualifying unit for ad_09"}],
        "effective_date": {"date": "2026-12-15", "quote": "published and effective on 2026-12-15"},
        "gates": [], "test_prices": [], "ordering": [], "named_records": []}


class Scripted(FakeClient):
    def __init__(self, reply, fail_with=()):
        super().__init__(fail_with=fail_with)
        self.reply = reply

    def _create(self, **kw):
        r = super()._create(**kw)
        r.choices = [SimpleNamespace(message=SimpleNamespace(content=self.reply))]
        return r


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "models.json").write_text(json.dumps(MODELS), encoding="utf-8")
        self.cache, self.log, self.models = DiskCache(d / "cache"), UsageLog(d / "usage.jsonl"), d / "models.json"
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()
        self.sleeps = []

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def make(self, reply, fail_with=(), cap=40):
        self.client = Scripted(json.dumps(reply) if isinstance(reply, dict) else reply, fail_with)
        prov = GroqProvider(models_path=self.models, cache=self.cache, usage_log=self.log, max_attempts=1,
                            client_factory=lambda k, u: self.client, sleep=lambda s: None, live_call_cap=cap,
                            env_config=EnvConfig(dotenv_path=None))
        return DirectiveExtractor(provider=prov, model="fake-text", sleep=self.sleeps.append)


class Extractor(Base):
    def test_signals_fire_only_on_directive_text(self):
        self.assertEqual(signals(Q), ["per_ad_value"])
        self.assertEqual(signals("Which creative earns the next $145?"), [])

    def test_no_signal_means_no_call(self):
        ex = self.make(GOOD)
        r = ex.extract({"case_id": "c", "question": "Which creative earns the next $145?"})
        self.assertEqual((r.status, self.client.calls), ("no_signal", 0))

    def test_verbatim_values_accepted(self):
        ex = self.make(GOOD)
        r = ex.extract(REQ)
        print(f"\n  verbatim -> status={r.status} per_ad_values={r.directives['per_ad_values']} rejected={r.rejected}")
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.directives["per_ad_values"][0]["ad_id"], "ad_09")
        self.assertEqual(r.directives["effective_date"]["date"], "2026-12-15")
        self.assertEqual(r.rejected, [])
        self.assertEqual(self.client.kwargs[0]["temperature"], 0)

    def test_non_verbatim_value_rejected_and_counted(self):
        bad = json.loads(json.dumps(GOOD))
        bad["per_ad_values"].append({"ad_id": "ad_11", "value_usd": "26", "basis": "per unit",
                                     "quote": "$25 for ad_11"})                     # 26 is not in the quote
        bad["gates"] = [{"kind": "min_rate", "metric": "x", "operator": ">=", "value": "94",
                         "quote": "at least 94% must pass"}]                         # quote not in the question
        ex = self.make(bad)
        r = ex.extract(REQ)
        print(f"\n  non-verbatim -> kept {len(r.directives['per_ad_values'])} per_ad_values, rejected={r.rejected}")
        self.assertEqual(len(r.directives["per_ad_values"]), 1)
        self.assertEqual(len(r.rejected), 2)
        self.assertEqual(ex.summary()["rejected_values"], 2)

    def test_cache_hit_makes_no_second_call(self):
        ex = self.make(GOOD)
        r1, r2 = ex.extract(REQ), ex.extract(REQ)
        print(f"\n  cache -> client calls={self.client.calls}, second cache_hit={r2.cache_hit}, live={r2.live_calls}")
        self.assertEqual(self.client.calls, 1)
        self.assertEqual((r1.cache_hit, r2.cache_hit, r2.live_calls), (False, True, 0))
        self.assertEqual(r1.directives, r2.directives)

    def test_retry_then_success(self):
        # block 5d-finish: the 429 is waited out inside the provider and does not use an extractor attempt;
        # the 503 does. Client calls: 429, 503, success = 3; extractor attempts = 2.
        ex = self.make(GOOD, fail_with=[FakeStatusError(429), FakeStatusError(503)])
        r = ex.extract(REQ)
        print(f"\n  retry -> status={r.status} attempts={r.attempts} client calls={self.client.calls} sleeps={self.sleeps}")
        self.assertEqual((r.status, r.attempts, self.client.calls), ("ok", 2, 3))

    def test_retries_stop_after_three_and_case_fails(self):
        ex = self.make(GOOD, fail_with=[FakeStatusError(503)] * 6)
        r = ex.extract(REQ)
        print(f"\n  retry limit -> status={r.status} attempts={r.attempts} client calls={self.client.calls} "
              f"error={r.error[:60]!r}")
        self.assertEqual((r.status, r.attempts, self.client.calls), ("failed", 4, 4))
        self.assertEqual(r.directives["per_ad_values"], [])                         # not patched
        self.assertNotIn(FAKE_KEY, r.error)
        self.assertEqual(ex.summary()["failed"], ["case_36"])

    def test_invalid_json_fails_without_retry(self):
        ex = self.make("not json")
        r = ex.extract(REQ)
        self.assertEqual((r.status, r.attempts, self.client.calls), ("failed", 1, 1))

    def test_cap_refusal_fails_the_case(self):
        ex = self.make(GOOD, cap=0)
        r = ex.extract(REQ)
        self.assertEqual((r.status, self.client.calls), ("failed", 0))
        self.assertIn("CallCapExceeded", r.error)


Q636 = ("The release-notes team can reserve an experiment at $25 of media for each arm. First book the current "
        "Copilot ad with mature results up to the Northeast rollout cap.")


class PromptV2(Base):
    """Block 4c step 4 (E56): placeholder ids are rejected; test prices live in test_prices, one amount per arm."""

    def test_prompt_has_no_placeholder_id_and_names_the_test_price_field(self):
        from extract.extractor import PROMPT_VERSION, SYSTEM
        self.assertEqual(PROMPT_VERSION, "extract-v3")
        self.assertNotIn("ad_N", SYSTEM)
        self.assertIn("amount_usd_per_arm", SYSTEM)
        self.assertIn("EXAMPLE ONLY", SYSTEM)

    def test_text_cap_and_scenario_spend_fields(self):
        q = ("The shared cap published and effective on 2026-09-29 was $133. The shared cap published and "
             "effective on 2026-10-05 is $110. Seattle video: spend $60 on ad_13 in Seattle for 12 qualifying orders.")
        self.assertIn("text_cap", signals(q))
        self.assertIn("scenario_spend", signals(q))
        reply = {"caps": [{"amount_usd": "110", "effective_date": "2026-10-05",
                           "quote": "The shared cap published and effective on 2026-10-05 is $110"},
                          {"amount_usd": "120", "effective_date": "2026-10-05",
                           "quote": "The shared cap published and effective on 2026-10-05 is $110"}],
                 "scenario_spends": [{"ad_id": "ad_13", "amount_usd": "60", "outcomes": "12",
                                      "quote": "spend $60 on ad_13 in Seattle for 12 qualifying orders"}]}
        r = self.make(reply).extract({"case_id": "c", "question": q, "budget_usd": "125"})
        print(f"\n  caps -> kept {r.directives['caps']} rejected={r.rejected}")
        self.assertEqual([c["amount_usd"] for c in r.directives["caps"]], ["110"])      # 120 is not in its quote
        self.assertEqual(len(r.rejected), 1)
        self.assertEqual(r.directives["scenario_spends"][0]["ad_id"], "ad_13")

    def test_other_price_needs_the_budget_and_skips_it(self):
        self.assertEqual(signals("Which creative earns the next $145?", budget="145"), [])
        self.assertIn("other_price", signals("Which creative earns the next $145 if a block costs $99?", budget="145"))

    def test_placeholder_ad_n_is_rejected(self):
        reply = {"per_ad_values": [{"ad_id": "ad_N", "value_usd": "25", "basis": "per arm",
                                    "quote": "reserve an experiment at $25 of media for each arm"}],
                 "effective_date": None, "gates": [], "test_prices": [], "ordering": [], "named_records": []}
        r = self.make(reply).extract({"case_id": "case_636", "question": Q636})
        print(f"\n  placeholder -> per_ad_values={r.directives['per_ad_values']} rejected={r.rejected}")
        self.assertEqual(r.directives["per_ad_values"], [])
        self.assertEqual(len(r.rejected), 1)
        self.assertIn("not an ad id", r.rejected[0][1])

    def test_test_price_25_per_arm_accepted(self):
        reply = {"per_ad_values": [], "effective_date": None, "gates": [],
                 "test_prices": [{"amount_usd_per_arm": "25",
                                  "quote": "reserve an experiment at $25 of media for each arm"}],
                 "ordering": [], "named_records": []}
        r = self.make(reply).extract({"case_id": "case_636", "question": Q636})
        print(f"  test price -> test_prices={r.directives['test_prices']} rejected={r.rejected}")
        self.assertEqual((r.status, r.rejected), ("ok", []))
        self.assertEqual(r.directives["test_prices"][0]["amount_usd_per_arm"], "25")

    def test_verbatim_ad_id_accepted_and_foreign_ad_id_rejected(self):
        reply = {"per_ad_values": [
            {"ad_id": "ad_09", "value_usd": "22", "basis": "per qualifying unit", "quote": "$22 per qualifying unit for ad_09"},
            {"ad_id": "ad_000", "value_usd": "22", "basis": "x", "quote": "$22 per qualifying unit for ad_09"}],
            "effective_date": None, "gates": [], "test_prices": [], "ordering": [], "named_records": []}
        r = self.make(reply).extract(REQ)
        print(f"  ad ids -> kept {[v['ad_id'] for v in r.directives['per_ad_values']]} rejected={r.rejected}")
        self.assertEqual([v["ad_id"] for v in r.directives["per_ad_values"]], ["ad_09"])
        self.assertEqual(len(r.rejected), 1)          # ad_000 (the prompt's example id) is not in the question


def sample_question(cid):
    import csv
    with open(CODE.parent / "dataset" / "sample_marketing_requests.csv", encoding="utf-8", newline="") as f:
        return next(r for r in csv.DictReader(f) if r["case_id"] == cid)["question"]


Q44 = ("We can run one more $125 block for Barnes & Noble. The signed contribution terms published and effective on "
       "2026-12-15 are $22 per qualifying unit for ad_50 and $25 for ad_51. These amounts already reflect returns.")


class LocatedSentence(Base):
    """Block 5b, E61: the code locates the sentence holding each value; the model's quote is evidence, not a gate."""

    def test_lower_cased_model_quote_is_kept_as_evidence_and_values_accepted(self):
        reply = {"per_ad_values": [
            {"ad_id": "ad_50", "value_usd": "22", "basis": "per unit",
             "quote": "the signed contribution terms published and effective on 2026-12-15 are $22 per qualifying unit for ad_50"},
            {"ad_id": "ad_51", "value_usd": "25", "basis": "per unit", "quote": "are $25 for ad_51"}]}
        r = self.make(reply).extract({"case_id": "case_44", "question": Q44})
        sent = "The signed contribution terms published and effective on 2026-12-15 are $22 per qualifying unit for " \
               "ad_50 and $25 for ad_51."
        print(f"\n  E61 -> kept {[(v['ad_id'], v['value_usd']) for v in r.directives['per_ad_values']]} "
              f"rejected={r.rejected} verbatim={[v['model_quote_verbatim'] for v in r.directives['per_ad_values']]}")
        self.assertEqual(r.rejected, [])
        self.assertEqual([(v["ad_id"], v["value_usd"]) for v in r.directives["per_ad_values"]],
                         [("ad_50", "22"), ("ad_51", "25")])
        self.assertTrue(all(v["quote"] == sent for v in r.directives["per_ad_values"]))
        self.assertEqual([v["model_quote_verbatim"] for v in r.directives["per_ad_values"]], [False, False])

    def test_value_must_be_a_whole_token_in_the_question(self):
        reply = {"per_ad_values": [{"ad_id": "ad_50", "value_usd": "2", "basis": "x", "quote": "x"},
                                   {"ad_id": "ad_50", "value_usd": "26", "basis": "x", "quote": "x"}]}
        r = self.make(reply).extract({"case_id": "case_44", "question": Q44})
        self.assertEqual(r.directives["per_ad_values"], [])
        self.assertEqual([why for _, why in r.rejected], ["value of 'value_usd' is not in the question"] * 2)

    def test_values_from_two_sentences_are_rejected(self):
        q = ("The shared cap published and effective on 2026-09-29 was $133. The shared cap published and "
             "effective on 2026-10-05 is $110.")
        reply = {"caps": [{"amount_usd": "110", "effective_date": "2026-09-29", "quote": "x"},
                          {"amount_usd": "110", "effective_date": "2026-10-05", "quote": "x"}]}
        r = self.make(reply).extract({"case_id": "c", "question": q, "budget_usd": "125"})
        print(f"  two sentences -> kept {[(c['amount_usd'], c['effective_date']) for c in r.directives['caps']]} "
              f"rejected={r.rejected}")
        self.assertEqual([(c["amount_usd"], c["effective_date"]) for c in r.directives["caps"]], [("110", "2026-10-05")])
        self.assertIn("not together in one sentence", r.rejected[0][1])

    def test_item_without_a_value_keeps_the_verbatim_quote_rule(self):
        reply = {"ordering": [{"instruction": "x", "quote": "These amounts already reflect returns."},
                              {"instruction": "x", "quote": "these amounts already reflect returns."}]}
        r = self.make(reply).extract({"case_id": "case_44", "question": Q44})
        self.assertEqual(len(r.directives["ordering"]), 1)
        self.assertIn("verbatim", r.rejected[0][1])


class Case28OnlyIf(Base):
    """Block 5b, E63: case_28's 'only if' condition. Prompt v1 returned the truncated quote 'Count a paid and fulfilled
    order only if .'; prompt v3 returned no gate. The condition has no number, so its quote must be verbatim."""

    def test_case_28_signal_fires_and_only_if_condition_is_kept_verbatim(self):
        q = sample_question("case_28")
        cond = "Count a paid and fulfilled order only if it retains a featured Creme Bar after returns and substitutions."
        self.assertIn(cond, q)
        self.assertIn("extra_gate", signals(q))
        reply = {"gates": [{"kind": "condition", "metric": "qualifying order", "operator": None, "value": None,
                            "quote": cond},
                           {"kind": "condition", "metric": "qualifying order", "operator": None, "value": None,
                            "quote": "Count a paid and fulfilled order only if ."}]}
        r = self.make(reply).extract({"case_id": "case_28", "question": q})
        print(f"\n  case_28 -> gates kept {[g['quote'] for g in r.directives['gates']]} rejected={r.rejected}")
        self.assertEqual([g["quote"] for g in r.directives["gates"]], [cond])
        self.assertEqual(len(r.rejected), 1)


if __name__ == "__main__":
    unittest.main()
