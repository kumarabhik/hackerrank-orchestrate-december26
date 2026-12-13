"""Offline tests for the environment loader (code/providers/envconfig.py).

    python -B -I -m unittest discover -s code/providers -p "test_envconfig.py" -v      (from the repo root)

Every .env file here is temporary and holds the dummy value TEST_DUMMY_NOT_A_KEY. No test prints a value.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers import EnvConfig, EnvFileError, GroqProvider, MissingKeyError, parse_dotenv  # noqa: E402

DUMMY = "TEST_DUMMY_NOT_A_KEY"


class EnvLoader(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.dotenv = self.d / ".env"
        self.dotenv.write_text(
            "# comment line\n\n"
            f"GROQ_API_KEY={DUMMY}\n"
            "export OPENAI_MODEL=\"quoted-model\"\n"
            "LLM_REQUESTS_PER_MINUTE=10  # inline comment\n"
            "BLANK_IN_FILE=\n"
            "this line is not key value\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_environment_wins_over_dotenv(self):
        cfg = EnvConfig(environ={"GROQ_API_KEY": "from-process-env"}, dotenv_path=self.dotenv)
        self.assertEqual(cfg.status("GROQ_API_KEY"), ("set", "env"))
        self.assertEqual(cfg.get_value("GROQ_API_KEY"), "from-process-env")

    def test_dotenv_used_when_variable_unset(self):
        cfg = EnvConfig(environ={}, dotenv_path=self.dotenv)
        self.assertEqual(cfg.status("GROQ_API_KEY"), ("set", ".env"))
        self.assertEqual(cfg.get_value("GROQ_API_KEY"), DUMMY)

    def test_blank_environment_value_falls_through_to_dotenv(self):
        cfg = EnvConfig(environ={"GROQ_API_KEY": "   "}, dotenv_path=self.dotenv)
        self.assertEqual(cfg.status("GROQ_API_KEY"), ("set", ".env"))

    def test_missing_dotenv_is_fine(self):
        cfg = EnvConfig(environ={}, dotenv_path=self.d / "does-not-exist.env")
        self.assertEqual(cfg.status("GROQ_API_KEY"), ("not set", "none"))
        self.assertIsNone(cfg.get_value("GROQ_API_KEY"))
        self.assertEqual(cfg.bad_lines, [])

    def test_parser_rules(self):
        vals, bad = parse_dotenv(self.dotenv)
        self.assertEqual(vals["OPENAI_MODEL"], "quoted-model")             # export prefix and quotes
        self.assertEqual(vals["LLM_REQUESTS_PER_MINUTE"], "10")            # inline comment dropped
        self.assertEqual(EnvConfig(environ={}, dotenv_path=self.dotenv).status("BLANK_IN_FILE"), ("not set", "none"))
        self.assertEqual(bad, [7])                                         # line number only

    def test_groq_model_names_read_from_dotenv(self):
        f = self.d / "models.env"
        f.write_text("GROQ_TEXT_MODEL=dummy-text-model\nGROQ_VISION_MODEL=dummy-vision-model\n", encoding="utf-8")
        cfg = EnvConfig(environ={}, dotenv_path=f)
        self.assertEqual(cfg.status("GROQ_TEXT_MODEL"), ("set", ".env"))
        self.assertEqual(cfg.status("GROQ_VISION_MODEL"), ("set", ".env"))
        self.assertEqual((cfg.groq_model("text"), cfg.groq_model("vision")), ("dummy-text-model", "dummy-vision-model"))

    def test_provider_uses_env_model_names_and_gates_vision(self):
        models = self.d / "models.json"
        models.write_text(json.dumps({"groq": {"models": [
            {"name": "REPLACE_T", "roles": ["text"], "vision": False, "placeholder": True},
            {"name": "REPLACE_V", "roles": ["vision"], "vision": False, "placeholder": True}]}}), encoding="utf-8")
        f = self.d / "models.env"
        f.write_text("GROQ_TEXT_MODEL=dummy-text-model\nGROQ_VISION_MODEL=dummy-vision-model\n", encoding="utf-8")
        p = GroqProvider(models_path=models, env_config=EnvConfig(environ={}, dotenv_path=f))
        self.assertEqual(p.model_for("text"), "dummy-text-model")
        self.assertEqual(p.model_entry("dummy-vision-model")["vision"], False)        # not confirmed: refused later
        p2 = GroqProvider(models_path=models, env_config=EnvConfig(environ={}, dotenv_path=f), vision_confirmed=True)
        self.assertEqual(p2.model_entry("dummy-vision-model")["vision"], True)
        self.assertFalse(any(m.get("placeholder") for m in p2.configured_models()))

    def test_empty_model_names_are_not_set(self):
        f = self.d / "empty.env"
        f.write_text("GROQ_TEXT_MODEL=\nGROQ_VISION_MODEL=   \n", encoding="utf-8")
        cfg = EnvConfig(environ={}, dotenv_path=f)
        self.assertEqual(cfg.status("GROQ_TEXT_MODEL"), ("not set", "none"))
        self.assertEqual(cfg.status("GROQ_VISION_MODEL"), ("not set", "none"))
        self.assertIsNone(cfg.groq_model("text"))

    def test_report_holds_no_values(self):
        rep = EnvConfig(environ={}, dotenv_path=self.dotenv).report()
        print("\n  report:", rep)
        self.assertNotIn(DUMMY, repr(rep))
        self.assertIn(("GROQ_API_KEY", "set", ".env"), rep)

    def test_value_never_in_exception_messages(self):
        # 1) missing key: the provider's error names the variable, never a value
        models = self.d / "models.json"
        models.write_text(json.dumps({"groq": {"models": [{"name": "m", "roles": ["text"], "placeholder": False}]}}),
                          encoding="utf-8")
        other = self.d / "other.env"
        other.write_text(f"OPENAI_API_KEY={DUMMY}\n", encoding="utf-8")   # a value is present, for a different name
        with mock.patch.dict(os.environ, {}, clear=True):
            p = GroqProvider(models_path=models, env_config=EnvConfig(dotenv_path=other),
                             client_factory=lambda k, u: None)
            with self.assertRaises(MissingKeyError) as cm:
                p.complete("s", "u", model="m", max_tokens=5)
        print("\n  missing-key message:", cm.exception)
        self.assertIn("GROQ_API_KEY", str(cm.exception))
        self.assertNotIn(DUMMY, str(cm.exception))
        # 2) unreadable .env: the error names the file and the error type, never content
        bad = self.d / "bad.env"
        bad.write_bytes(b"GROQ_API_KEY=" + DUMMY.encode() + b"\xff\xfe\n")
        with self.assertRaises(EnvFileError) as cm2:
            EnvConfig(environ={}, dotenv_path=bad)
        print("  unreadable-file message:", cm2.exception)
        self.assertNotIn(DUMMY, str(cm2.exception))

    def test_provider_uses_dotenv_fallback(self):
        models = self.d / "models.json"
        models.write_text(json.dumps({"groq": {"models": [{"name": "m", "roles": ["text"], "placeholder": False}]}}),
                          encoding="utf-8")
        seen = {}

        def factory(key, url):
            seen["key_is_dummy"] = key == DUMMY          # compared, not printed
            raise RuntimeError("stop before any request")

        with mock.patch.dict(os.environ, {}, clear=True):
            p = GroqProvider(models_path=models, env_config=EnvConfig(dotenv_path=self.dotenv), client_factory=factory)
            with self.assertRaises(RuntimeError):
                p.complete("s", "u", model="m", max_tokens=5)
        self.assertTrue(seen["key_is_dummy"])


if __name__ == "__main__":
    unittest.main()
