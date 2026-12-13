"""Offline tests for the run guard and code/main.py pre-flight. No network; the key is a fake value or absent.

    python -B -I -m unittest discover -s code/gate -p "test_guard.py" -v      (from the repo root)
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
ROOT = CODE.parent
sys.path.insert(0, str(CODE))

from gate.guard import GateNotReady, check_gate_ready  # noqa: E402

TEXT_Q = "Fund the best ad. Placement approval requires the shipped creative to use the cost and capacity sizing guide message."
VISUAL_Q = "Fund the best ad. Placement approval requires the shipped creative to use the Apple Watch close-up."


class Guard(unittest.TestCase):
    def test_no_key_and_text_requirement_stops(self):
        with self.assertRaises(GateNotReady) as cm:
            check_gate_ready([{"case_id": "case_1", "question": TEXT_Q}], env={})
        self.assertIn("GROQ_API_KEY is not set", str(cm.exception))
        self.assertIn("No output was written", str(cm.exception))

    def test_key_set_passes(self):
        s = check_gate_ready([{"case_id": "case_1", "question": TEXT_Q}], env={"GROQ_API_KEY": "fake-for-test"})
        self.assertEqual((s["groq_key_set"], s["text_or_mixed_requirements"]), (True, 1))

    def test_visual_only_does_not_need_the_key(self):
        s = check_gate_ready([{"case_id": "case_1", "question": VISUAL_Q}], env={})
        self.assertEqual(s["text_or_mixed_requirements"], 0)

    def test_message_never_contains_the_key(self):
        try:
            check_gate_ready([{"case_id": "c", "question": TEXT_Q}], env={"GROQ_API_KEY": "   "})
        except GateNotReady as e:
            self.assertNotIn("   x", str(e))
        else:
            self.fail("a blank key must count as not set")

    def test_saved_verdicts_replace_the_key_only_when_they_cover_every_request(self):
        reqs = [{"case_id": "case_1", "question": TEXT_Q}, {"case_id": "case_2", "question": TEXT_Q}]
        s = check_gate_ready(reqs, env={}, saved_verdicts={("case_1", "ad_1"): "pass", ("case_2", "ad_2"): "fail"})
        self.assertTrue(s["saved_verdicts_cover_all"])
        with self.assertRaises(GateNotReady):
            check_gate_ready(reqs, env={}, saved_verdicts={("case_1", "ad_1"): "pass"})   # case_2 not covered


class MainEntryPoint(unittest.TestCase):
    def run_main(self, env):
        with tempfile.TemporaryDirectory() as t:
            missing_dotenv = str(Path(t) / "no-such.env")          # never read the real repo-root .env in tests
            r = subprocess.run([sys.executable, "-B", str(CODE / "main.py"), "--dotenv", missing_dotenv], cwd=t,
                               env=env, capture_output=True, text=True)
            written = sorted(p.name for p in Path(t).iterdir())
        return r, written

    def test_main_stops_without_key_and_writes_nothing(self):
        env = {k: v for k, v in os.environ.items() if k not in ("GROQ_API_KEY", "OPENAI_API_KEY")}
        before = (ROOT / "output.csv").exists()
        r, written = self.run_main(env)
        print(f"\n  exit={r.returncode}\n  stderr: {r.stderr.strip()}")
        self.assertEqual(r.returncode, 2)
        self.assertIn("STOPPED: GROQ_API_KEY is not set", r.stderr)
        self.assertEqual(written, [])                              # nothing in the working directory
        self.assertEqual((ROOT / "output.csv").exists(), before)   # nothing at the repo root


if __name__ == "__main__":
    unittest.main()
