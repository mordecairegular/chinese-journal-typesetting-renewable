"""Exercise the journal selector through its public CLI in an isolated skill tree."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "resolve_journal.py"


class JournalRegistryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.registry = self.root / "journals"
        self.registry.mkdir()
        scripts = self.root / "scripts"
        scripts.mkdir()
        self.script = scripts / SCRIPT.name
        shutil.copyfile(SCRIPT, self.script)
        self.add_journal("wind-review", "风能样刊", ["Wind Review", "风刊"], "external-compiler")
        self.add_journal("solar-review", "太阳能样刊", ["Solar Review"], "editorial-rules")

    def add_journal(self, journal_id, title, aliases, integration):
        directory = self.registry / journal_id
        directory.mkdir()
        guides = directory / "guides"
        guides.mkdir()
        (guides / "workflow.md").write_text("# Synthetic guide\n", encoding="utf-8")
        self.save(journal_id, {
            "id": journal_id, "title": title, "aliases": aliases, "integration": integration,
            "validation": "documented", "guide": "guides/workflow.md",
        })

    def save(self, journal_id, entry):
        (self.registry / journal_id / "journal.json").write_text(
            json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    def read(self, journal_id):
        return json.loads((self.registry / journal_id / "journal.json").read_text(encoding="utf-8"))

    def resolve(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(self.script), *args], cwd=self.root.parent,
                                capture_output=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def test_fullwidth_whitespace_brackets_aliases_and_ids_resolve(self):
        for query in (" 《 风能样刊 》 ", " ＷＩＮＤ　Ｒｅｖｉｅｗ ", "WIND-REVIEW", "风刊"):
            with self.subTest(query=query):
                hit = self.resolve(query)
                self.assertEqual(hit["id"], "wind-review")
                self.assertEqual(hit["guide"], "journals/wind-review/guides/workflow.md")
                self.assertEqual(hit["mode"], "draft")
                self.assertIn("保留协作母稿", hit["next_step"])
                self.assertEqual(hit["readiness"], "not_evaluated")

    def test_two_submission_routes_remain_separate_and_new_journal_is_automatic(self):
        a = self.resolve("风刊", "--mode", "submission")
        b = self.resolve("solar-review", "--mode", "submission")
        self.assertTrue(a["external_compiler_required"])
        self.assertFalse(b["external_compiler_required"])
        self.assertEqual((a["integration"], b["integration"]), ("external-compiler", "editorial-rules"))
        self.assertNotEqual(a["guide"], b["guide"])
        self.assertEqual(a["readiness"], b["readiness"])
        self.assertFalse(self.resolve("风刊")["external_compiler_required"])
        self.assertEqual(self.resolve("--check"), {"status": "valid", "count": 2})
        self.add_journal("storage-review", "储能样刊", [], "editorial-rules")
        self.assertEqual(self.resolve("储能样刊")["id"], "storage-review")
        self.assertEqual(self.resolve("--check")["count"], 3)
        self.assertEqual([row["id"] for row in self.resolve("--list")["journals"]],
                         ["solar-review", "storage-review", "wind-review"])

    def test_unknown_and_partial_names_offer_profiling_without_selecting_a_journal(self):
        for query in ("风能", "未知期刊"):
            with self.subTest(query=query):
                result = self.resolve(query, "--mode", "submission", expected=1)
                self.assertEqual(result["status"], "unknown_journal")
                self.assertNotIn("id", result)
                self.assertIsNone(result["external_compiler_required"])
                self.assertEqual(result["guide"], "references/journal-profiles.md")
                self.assertIn("待核", result["next_step"])
        self.assertIn("保留协作母稿", self.resolve("未知", expected=1)["next_step"])

    def test_cross_journal_collision_invalidates_listing_and_unrelated_lookup(self):
        entry = self.read("solar-review")
        entry["aliases"].append("《 ＷＩＮＤ　Review 》")
        self.save("solar-review", entry)
        for args in (("--check",), ("--list",), ("太阳能样刊",)):
            with self.subTest(args=args):
                bad = self.resolve(*args, expected=2)
                self.assertEqual(bad["status"], "invalid_registry")
                self.assertIn("also identifies", bad["error"])

    def test_guides_cannot_escape_and_must_be_present_markdown_files(self):
        entry = self.read("solar-review")
        for path in ("../wind-review/guides/workflow.md", "/outside.md", "C:/outside.md",
                     "C:outside.md", r"..\wind-review\guides\workflow.md",
                     "guides/missing.md", "journal.json", "guides"):
            with self.subTest(path=path):
                self.save("solar-review", {**entry, "guide": path})
                self.assertEqual(self.resolve("--check", expected=2)["status"], "invalid_registry")

    def test_invalid_records_fail_closed(self):
        base = self.read("solar-review")
        variants = [{**base, "id": "other"}, {**base, "aliases": ["《 》"]},
                    {**base, "title": []}, {**base, "guide": None}, {**base, "validation": "ready"},
                    {**base, "integration": "run-command"}, {**base, "command": "irrelevant"},
                    {k: v for k, v in base.items() if k != "validation"}]
        for record in variants:
            with self.subTest(record=record):
                self.save("solar-review", record)
                self.assertEqual(self.resolve("--check", expected=2)["status"], "invalid_registry")
        target = self.registry / "solar-review" / "journal.json"
        target.write_text('{"id":"one","id":"two"}', encoding="utf-8")
        self.assertIn("duplicate JSON field", self.resolve("--check", expected=2)["error"])


if __name__ == "__main__":
    unittest.main()
