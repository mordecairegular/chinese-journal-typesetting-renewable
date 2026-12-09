"""Verify that an explicit target and the review profile resolve to the same journal."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "evaluate_review.py"


class JournalReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile_path = Path(tmp.name) / "profile.json"
        self.review_path = Path(tmp.name) / "review.json"
        self.profile = json.loads((ROOT / "examples" / "demo-profile.json").read_text(encoding="utf-8-sig"))
        self.review = json.loads((ROOT / "examples" / "demo-review.json").read_text(encoding="utf-8-sig"))
        self.save()

    def save(self):
        self.profile_path.write_text(json.dumps(self.profile), encoding="utf-8")
        self.review_path.write_text(json.dumps(self.review), encoding="utf-8")

    def invoke(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.profile_path),
                                 str(self.review_path), *args], capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_registered_titles_aliases_and_ids_bind_without_changing_run_key(self):
        self.profile["journal"] = "Acta Energiae Solaris Sinica"
        self.save()
        plain = self.invoke("--run-key")
        for query in ("tynxb", "《太阳能学报》", "Acta Energiae Solaris Sinica"):
            with self.subTest(query=query):
                self.assertEqual(self.invoke("--run-key", "--journal", query),
                                 {**plain, "journal_id": "tynxb"})
        for key in ("checks", "rules"):
            for finding in self.review[key].values():
                finding["run"] = plain["run"]
        for page in self.review["pages"]:
            page["finding"]["run"] = plain["run"]
        self.save()
        unscoped = self.invoke("--mode", "draft")
        self.assertEqual(self.invoke("--mode", "draft", "--journal", "《太阳能学报》"),
                         {**unscoped, "journal_id": "tynxb"})
        unscoped = self.invoke("--mode", "submission", expected=1)
        self.assertEqual(self.invoke("--mode", "submission", "--journal", "tynxb", expected=1),
                         {**unscoped, "journal_id": "tynxb"})

    def test_different_journals_and_unregistered_names_reject_the_record(self):
        for profile_title, target in (("可再生能源", "tynxb"), ("太阳能学报", "未知期刊"),
                                      ("未知期刊", "tynxb"), ("未知期刊", "未知期刊")):
            self.profile["journal"] = profile_title
            self.save()
            for operation in (["--run-key"], ["--mode", "draft"]):
                with self.subTest(profile=profile_title, target=target, operation=operation):
                    result = self.invoke(*operation, "--journal", target, expected=2)
                    self.assertEqual(set(result), {"state", "error"})
                    self.assertEqual(result["state"], "invalid_record")

    def test_legacy_demo_keeps_its_record_and_key_without_a_registered_journal(self):
        key = self.review["checks"]["structure"]["run"]
        self.assertEqual(self.invoke("--run-key"), {"run": key})
        record = self.invoke("--mode", "draft")
        self.assertEqual(set(record), {"state", "mode", "run", "blockers", "author_pending", "basis"})
        self.assertEqual(record["run"], key)
        self.assertEqual(record["state"], "draft_ready")


if __name__ == "__main__":
    unittest.main()
