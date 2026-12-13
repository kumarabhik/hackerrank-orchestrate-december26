"""Offline unit tests for code/providers (no network, fake client).

    python -I -m unittest -v code/providers/test_providers.py     (from the repo root)
    python -I code/providers/test_providers.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers import (CallCapExceeded, DiskCache, EnvConfig, GroqProvider, MissingKeyError,  # noqa: E402
                       ModelNotConfiguredError, OpenAIProvider, ProviderCallError, UsageLog,
                       VisionNotSupportedError, cache_key)

FAKE_KEY = "test-not-a-real-key-0000"
MODELS = {
    "groq": {"models": [
        {"name": "fake-text", "roles": ["text"], "vision": False, "placeholder": False},
        {"name": "fake-vision", "roles": ["vision"], "vision": True, "placeholder": False},
        {"name": "PLACEHOLDER", "roles": ["text"], "vision": False, "placeholder": True}]},
    "openai": {"models": [{"name": "fake-text", "roles": ["text"], "vision": False, "placeholder": False}]},
}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class FakeStatusError(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status} with key {FAKE_KEY}")
        self.status_code = status


class FakeClient:
    def __init__(self, fail_with=()):
        self.calls = 0
        self.kwargs = []
        self.fail_with = list(fail_with)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.models = SimpleNamespace(list=lambda: SimpleNamespace(data=[SimpleNamespace(id="fake-text")]))

    def _create(self, **kw):
        self.calls += 1
        self.kwargs.append(kw)
        if self.fail_with:
            raise self.fail_with.pop(0)
        return SimpleNamespace(model="fake-text-api", choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))],
                               usage=SimpleNamespace(prompt_tokens=7, completion_tokens=1))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.models_path = d / "models.json"
        self.models_path.write_text(json.dumps(MODELS), encoding="utf-8")
        self.cache = DiskCache(d / "cache")
        self.log = UsageLog(d / "usage.jsonl")
        self.client = FakeClient()
        self.factory_calls = 0

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, cls=GroqProvider, client=None, **kw):
        client = client or self.client

        def factory(key, base_url):
            self.factory_calls += 1
            self.factory_args = (key, base_url)
            return client
        kw.setdefault("env_config", EnvConfig(dotenv_path=None))   # tests never read a real .env file
        return cls(models_path=self.models_path, cache=self.cache, usage_log=self.log,
                   client_factory=factory, sleep=lambda s: None, **kw)


class T1CacheKey(unittest.TestCase):
    args = ("groq", "m1", 0, 50, "sys", "user", [b"abc", b"def"])

    def test_same_inputs_same_key(self):
        self.assertEqual(cache_key(*self.args), cache_key(*self.args))

    def test_model_changes_key(self):
        a = list(self.args); a[1] = "m2"
        self.assertNotEqual(cache_key(*self.args), cache_key(*a))

    def test_temperature_changes_key(self):
        a = list(self.args); a[2] = 0.5
        self.assertNotEqual(cache_key(*self.args), cache_key(*a))

    def test_one_image_byte_changes_key(self):
        a = list(self.args); a[6] = [b"abc", b"deg"]
        self.assertNotEqual(cache_key(*self.args), cache_key(*a))

    def test_provider_max_tokens_system_user_change_key(self):
        for i, v in ((0, "openai"), (3, 51), (4, "sys2"), (5, "user2")):
            a = list(self.args); a[i] = v
            self.assertNotEqual(cache_key(*self.args), cache_key(*a), i)


class T2Guards(Base):
    def test_missing_groq_key_names_variable(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingKeyError) as cm:
                self.make().complete("s", "u", model="fake-text", max_tokens=5)
        self.assertIn("GROQ_API_KEY", str(cm.exception))
        self.assertEqual(self.client.calls, 0)
        self.assertEqual(self.factory_calls, 0)

    def test_missing_openai_key_names_variable(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingKeyError) as cm:
                self.make(OpenAIProvider).list_models()
        self.assertIn("OPENAI_API_KEY", str(cm.exception))

    def test_non_vision_model_refused_before_any_call(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY}):
            with self.assertRaises(VisionNotSupportedError):
                self.make().complete_vision("s", "u", [PNG], model="fake-text", max_tokens=5)
        self.assertEqual(self.client.calls, 0)
        self.assertEqual(self.factory_calls, 0)

    def test_vision_guard_runs_even_without_key(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(VisionNotSupportedError):
                self.make().complete_vision("s", "u", [PNG], model="fake-text", max_tokens=5)

    def test_unlisted_and_placeholder_models_refused(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY}):
            p = self.make()
            for m in ("not-in-config", "PLACEHOLDER"):
                with self.assertRaises(ModelNotConfiguredError):
                    p.complete("s", "u", model=m, max_tokens=5)
        self.assertEqual(self.client.calls, 0)

    def test_groq_base_url_and_key_from_env(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY}):
            self.make().complete("s", "u", model="fake-text", max_tokens=5)
        self.assertEqual(self.factory_args, (FAKE_KEY, "https://api.groq.com/openai/v1"))

    def test_openai_uses_library_default_base_url(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": FAKE_KEY}):
            self.make(OpenAIProvider).complete("s", "u", model="fake-text", max_tokens=5)
        self.assertIsNone(self.factory_args[1])


class Behaviour(Base):
    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def test_usage_and_cache_hit(self):
        p = self.make()
        r1 = p.complete("Reply with one word.", "Say OK", model="fake-text", max_tokens=5, stage="t")
        r2 = p.complete("Reply with one word.", "Say OK", model="fake-text", max_tokens=5, stage="t")
        self.assertEqual((r1.text, r1.usage.model, r1.usage.input_tokens, r1.usage.output_tokens),
                         ("OK", "fake-text-api", 7, 1))
        self.assertFalse(r1.usage.cache_hit)
        self.assertTrue(r2.usage.cache_hit)
        self.assertEqual(r2.text, "OK")
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(p.live_calls, 1)
        recs = [json.loads(x) for x in self.log.path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["cache_hit"] for r in recs], [False, True])
        self.assertEqual(set(recs[0]), set(UsageLog.FIELDS))

    def test_usage_log_has_no_prompt_or_response_text(self):
        self.make().complete("SYSTEM-SENTINEL", "USER-SENTINEL", model="fake-text", max_tokens=5)
        raw = self.log.path.read_text(encoding="utf-8")
        for s in ("SYSTEM-SENTINEL", "USER-SENTINEL", '"OK"', FAKE_KEY):
            self.assertNotIn(s, raw)

    def test_vision_sends_base64_data_url(self):
        self.make().complete_vision("s", "u", [PNG], model="fake-vision", max_tokens=5)
        content = self.client.kwargs[0]["messages"][1]["content"]
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_retry_on_429_then_success(self):
        c = FakeClient(fail_with=[FakeStatusError(429), FakeStatusError(503)])
        r = self.make(client=c).complete("s", "u", model="fake-text", max_tokens=5)
        self.assertEqual((r.text, c.calls), ("OK", 3))

    def test_retry_stops_after_4_attempts(self):
        c = FakeClient(fail_with=[FakeStatusError(500)] * 10)
        with self.assertRaises(ProviderCallError) as cm:
            self.make(client=c).complete("s", "u", model="fake-text", max_tokens=5)
        self.assertEqual((c.calls, cm.exception.attempts), (4, 4))

    def test_no_retry_on_auth_or_bad_request_and_key_redacted(self):
        for status in (401, 400):
            c = FakeClient(fail_with=[FakeStatusError(status)])
            with self.assertRaises(ProviderCallError) as cm:
                self.make(client=c).complete("s", f"u{status}", model="fake-text", max_tokens=5)
            self.assertEqual(c.calls, 1)
            self.assertNotIn(FAKE_KEY, str(cm.exception))

    def test_live_call_cap_refuses_extra_calls(self):
        p = self.make(live_call_cap=2)
        p.complete("s", "a", model="fake-text", max_tokens=5)
        p.complete("s", "b", model="fake-text", max_tokens=5)
        p.complete("s", "a", model="fake-text", max_tokens=5)        # cache hit, not a live call
        with self.assertRaises(CallCapExceeded):
            p.complete("s", "c", model="fake-text", max_tokens=5)
        self.assertEqual((self.client.calls, p.live_calls), (2, 2))


class FailedCallLogging(Base):
    """Block 4c step 2: a live call that fails after the request is sent still writes one usage line."""

    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": FAKE_KEY})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def recs(self):
        return [json.loads(x) for x in self.log.path.read_text(encoding="utf-8").splitlines()]

    def test_failed_call_writes_one_failed_line_without_key_or_body(self):
        class SentThenFailed(FakeClient):
            def _create(self, **kw):
                self.calls += 1          # the request was sent; then the server answers with an error
                e = FakeStatusError(400)
                e.body = "RESPONSE-BODY-SENTINEL"
                raise e
        c = SentThenFailed()
        p = self.make(client=c, max_attempts=1)
        with self.assertRaises(ProviderCallError):
            p.complete("s", "u", model="fake-text", max_tokens=5, stage="t", case_id="case_x")
        recs = self.recs()
        raw = self.log.path.read_text(encoding="utf-8")
        print(f"\n  failed call -> usage lines: {len(recs)}; line: {recs[0]}")
        self.assertEqual((c.calls, p.live_calls, len(recs)), (1, 1, 1))
        self.assertEqual((recs[0]["status"], recs[0]["error_code"], recs[0]["case_id"]), ("failed", 400, "case_x"))
        self.assertTrue(recs[0]["prompt_hash"])
        self.assertEqual(set(recs[0]), set(UsageLog.FIELDS))
        for s in (FAKE_KEY, "RESPONSE-BODY-SENTINEL", '"u"'):
            self.assertNotIn(s, raw)

    def test_retry_writes_one_line_per_attempt(self):
        c = FakeClient(fail_with=[FakeStatusError(429)])
        self.make(client=c).complete("s", "u", model="fake-text", max_tokens=5)
        st = [(r["status"], r["error_code"]) for r in self.recs()]
        print(f"  429 then success -> lines: {st}")
        self.assertEqual(st, [("failed", 429), ("ok", None)])

    def test_cap_refusal_writes_no_line(self):
        p = self.make(live_call_cap=0)
        with self.assertRaises(CallCapExceeded):
            p.complete("s", "u", model="fake-text", max_tokens=5)
        self.assertFalse(self.log.path.exists())          # no request was sent, so no usage line


if __name__ == "__main__":
    unittest.main(verbosity=2)
