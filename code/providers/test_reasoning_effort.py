"""D18 (block 5d-close): reasoning_effort "low" is sent only on GPT-OSS text calls that ask for it; never on vision
calls or other models; a caller cannot choose another value. No API call.

    python -B -I -m unittest discover -s code/providers -p "test_reasoning_effort.py" -v      (from the repo root)
"""
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers import cache_key  # noqa: E402
from providers.base import REASONING_EFFORT, request_extras  # noqa: E402
from providers.test_providers import FAKE_KEY, PNG, Base, FakeClient  # noqa: E402

MODELS = {"groq": {"models": [
    {"name": "openai/gpt-oss-120b", "roles": ["text"], "vision": False, "placeholder": False},
    {"name": "openai/gpt-oss-20b", "roles": ["text"], "vision": False, "placeholder": False},
    {"name": "qwen/qwen3.8-27b", "roles": ["vision"], "vision": True, "placeholder": False},
    {"name": "fake-text", "roles": ["text"], "vision": False, "placeholder": False}]}}


class ReasoningEffort(Base):
    def setUp(self):
        super().setUp()
        self.models_path.write_text(json.dumps(MODELS), encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def sent(self, **call):
        c = FakeClient()
        p = self.make(client=c)
        if "images" in call:
            p.complete_vision("s", "u", call.pop("images"), max_tokens=5, **call)
        else:
            p.complete("s", "u", max_tokens=5, **call)
        return c.kwargs[-1]

    def test_gpt_oss_gets_low(self):
        for m in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
            kw = self.sent(model=m, low_reasoning=True)
            print(f"\n  {m} -> reasoning_effort={kw.get('reasoning_effort')!r}")
            self.assertEqual(kw.get("reasoning_effort"), "low")

    def test_vision_and_other_models_do_not(self):
        kw_v = self.sent(model="qwen/qwen3.8-27b", images=[PNG])
        kw_o = self.sent(model="fake-text", low_reasoning=True)
        kw_off = self.sent(model="openai/gpt-oss-120b")              # GPT-OSS but the caller did not ask (gate, S4)
        print(f"  vision -> {'reasoning_effort' in kw_v}; other model -> {'reasoning_effort' in kw_o}; "
              f"GPT-OSS without the flag -> {'reasoning_effort' in kw_off}")
        for kw in (kw_v, kw_o, kw_off):
            self.assertNotIn("reasoning_effort", kw)
        self.assertEqual(request_extras("qwen/qwen3.8-27b", low_reasoning=True, images=True), {})

    def test_caller_cannot_choose_another_value(self):
        c = FakeClient()
        p = self.make(client=c)
        with self.assertRaises(TypeError):
            p.complete("s", "u", model="openai/gpt-oss-120b", max_tokens=5, reasoning_effort="xhigh")
        self.assertEqual(c.calls, 0)
        kw = self.sent(model="openai/gpt-oss-120b", low_reasoning="xhigh")   # any truthy flag still means "low"
        self.assertEqual((kw["reasoning_effort"], REASONING_EFFORT), ("low", "low"))

    def test_cache_key_changes_only_with_extras(self):
        base = cache_key("groq", "m", 0, 5, "s", "u")
        self.assertEqual(base, cache_key("groq", "m", 0, 5, "s", "u", extras={}))   # gate and S4 keys unchanged
        self.assertNotEqual(base, cache_key("groq", "m", 0, 5, "s", "u", extras={"reasoning_effort": "low"}))

    def test_finish_reason_is_returned(self):
        class Len(FakeClient):
            def _create(self, **kw):
                r = super()._create(**kw)
                r.choices[0].finish_reason = "length"
                return r
        r = self.make(client=Len()).complete("s", "u", model="openai/gpt-oss-120b", max_tokens=5, low_reasoning=True)
        self.assertEqual(r.finish_reason, "length")


if __name__ == "__main__":
    unittest.main()
