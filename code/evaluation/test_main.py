"""Test for the evaluator entry point code/evaluation/main.py (block 4f step 9). Runs it as a subprocess on a temporary
copy of the samples (draft rows built by the pipeline, plus a copy of the sample requests file) and checks the
markdown output. Nothing is written outside the temporary folder.

    python -B -I -m unittest discover -s code/evaluation -p "test_main.py" -v      (from the repo root)
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
ROOT = CODE.parent
sys.path.insert(0, str(CODE))

from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from writer import build_row, read_header, write_rows  # noqa: E402


class EntryPoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        ds = Dataset()
        rows = []
        for r in ds.requests("sample_marketing_requests.csv"):
            t = candidates(ds, r)
            rows.append(build_row(ds, r, t, plan_request(r, t)))
        cls.draft = write_rows(d / "draft.csv", rows, read_header())
        cls.reqs = d / "requests.csv"
        shutil.copyfile(ROOT / "dataset" / "sample_marketing_requests.csv", cls.reqs)
        cls.out = d / "evaluation.md"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_main(self, *extra):
        return subprocess.run([sys.executable, "-B", str(CODE / "evaluation" / "main.py"), "--draft", str(self.draft),
                               "--requests", str(self.reqs), *extra], capture_output=True, text=True, encoding="utf-8")

    def test_1_writes_the_evaluation_file(self):
        r = self.run_main("--out", str(self.out))
        total = [l for l in r.stdout.splitlines() if l.startswith("TOTAL")]
        print(f"\n  exit={r.returncode}; {total[0] if total else 'no TOTAL line'}; file written: {self.out.exists()}")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.out.exists())
        lines = self.out.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "| case_id | verdict | reason | steps |")
        self.assertEqual(len(lines) - 2, 37)                       # header + separator + one row per sample
        self.assertIn("TOTAL cases 37", total[0])
        self.assertIn("FAIL 0", total[0])

    def test_2_refuses_to_overwrite(self):
        if not self.out.exists():
            self.run_main("--out", str(self.out))
        before = self.out.read_bytes()
        r = self.run_main("--out", str(self.out))
        self.assertEqual(r.returncode, 2)
        self.assertIn("refusing to overwrite", r.stderr)
        self.assertEqual(self.out.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
