"""Smoke-test the two shipped guides and the copy-in third-journal example."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ShippedJournals(unittest.TestCase):
    def test_add_example_journal_alongside_both_real_guides(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "journals", root / "journals")
            shutil.copytree(ROOT / "examples/journals/example-journal",
                            root / "journals/example-journal")
            scripts = root / "scripts"
            scripts.mkdir()
            program = scripts / "resolve_journal.py"
            shutil.copyfile(ROOT / "scripts/resolve_journal.py", program)

            def run(*args, expected=0):
                p = subprocess.run([sys.executable, str(program), *args], capture_output=True,
                                   encoding="utf-8", cwd=root)
                self.assertEqual(p.returncode, expected, p.stderr + p.stdout)
                return json.loads(p.stdout)

            self.assertGreaterEqual(run("--check")["count"], 3)
            ids = {entry["id"] for entry in run("--list")["journals"]}
            self.assertTrue({"tynxb", "renewable-energy", "example-journal"} <= ids)
            for title, key, external in [
                ("《太阳能学报》", "tynxb", True),
                ("ISSN 1671-5292", "renewable-energy", True),
                ("合成示例学报", "example-journal", False),
            ]:
                for mode in ("draft", "submission"):
                    with self.subTest(title=title, mode=mode):
                        hit = run(title, "--mode", mode)
                        self.assertEqual(hit["id"], key)
                        self.assertTrue((root / hit["guide"]).is_file())
                        self.assertEqual(hit["external_compiler_required"], external and mode == "submission")
                        self.assertEqual(hit["readiness"], "not_evaluated")
            # If one of these is registered independently in the future, its exact
            # identity is valid. It still must not select the similarly named Chinese journal.
            for title, wrong in [("Solar Energy", "tynxb"), ("Renewable Energy", "renewable-energy")]:
                known = any(title.casefold() == n.casefold()
                            for row in run("--list")["journals"] for n in [row["title"], *row["aliases"]])
                hit = run(title, expected=0 if known else 1)
                self.assertNotEqual(hit.get("id"), wrong)
