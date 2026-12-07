"""Synthetic evidence tests. Run with python -m unittest discover -s tests."""
import copy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "examples" / "demo-profile.json"
REVIEW = ROOT / "examples" / "demo-review.json"
SCRIPT = ROOT / "scripts" / "evaluate_review.py"
SPEC = importlib.util.spec_from_file_location("evaluate_review", SCRIPT)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.profile = gate.read_json(PROFILE)
        self.review = gate.read_json(REVIEW)

    def state(self, mode="draft"):
        return gate.evaluate(self.profile, self.review, mode)["state"]

    def test_draft_and_submission_are_distinct(self):
        self.assertEqual(self.state(), "draft_ready")
        self.assertEqual(self.state("submission"), "blocked")
        self.review["rules"]["AUTHOR-EMAIL"] = copy.deepcopy(self.review["checks"]["structure"])
        result = gate.evaluate(self.profile, self.review, "submission")
        self.assertEqual(result["state"], "blocked")
        self.assertTrue(any("files" in reason for reason in result["blockers"]))

    def test_input_or_profile_change_invalidates_evidence(self):
        self.review["artifacts"]["source_sha256"] = "0" * 64
        with self.assertRaises(gate.InvalidRecord):
            self.state()
        self.review = gate.read_json(REVIEW)
        self.profile["variant"] = "匿名稿"
        with self.assertRaises(gate.InvalidRecord):
            self.state()

    def test_empty_profile_cannot_pass(self):
        self.profile["requirements"] = []
        with self.assertRaises(gate.InvalidRecord):
            self.state()

    def test_empty_structural_or_rule_evidence_blocks(self):
        for field in ("checks", "rules"):
            with self.subTest(field=field):
                self.review = gate.read_json(REVIEW)
                self.review[field] = {}
                self.assertEqual(self.state(), "blocked")

    def test_missing_visual_review_blocks(self):
        self.review["pages"] = []
        self.assertEqual(self.state(), "blocked")

    def test_unrendered_draft_blocks(self):
        self.review["artifacts"]["render_sha256"] = None
        self.review.update(page_count=None, pages=[])
        current_key = gate.run_key(self.profile, self.review["artifacts"], self.review["page_count"])
        for group in ("checks", "rules"):
            for finding in self.review[group].values():
                finding["run"] = current_key
        self.assertEqual(self.state(), "blocked")

    def test_truncating_visual_coverage_invalidates_run(self):
        self.review["page_count"] = 2
        with self.assertRaises(gate.InvalidRecord):
            self.state()

    def test_duplicate_page_rejected(self):
        self.review["pages"] *= 2
        with self.assertRaises(gate.InvalidRecord):
            self.state()

    def test_content_loss_is_never_deferred(self):
        self.review["checks"]["content_fidelity"]["status"] = "fail"
        self.assertEqual(self.state(), "blocked")
        self.review["checks"]["content_fidelity"] = self.review["rules"]["AUTHOR-EMAIL"]
        with self.assertRaises(gate.InvalidRecord):
            self.state()

    def test_author_deferral_requires_source_and_output_traces(self):
        self.review["rules"]["AUTHOR-EMAIL"].pop("source_evidence")
        with self.assertRaises(gate.InvalidRecord):
            self.state()

    def test_blank_or_unknown_results_rejected(self):
        self.review["checks"]["structure"]["evidence"] = " "
        with self.assertRaises(gate.InvalidRecord):
            self.state()
        self.review = gate.read_json(REVIEW)
        self.review["checks"]["structure"]["status"] = "warning"
        with self.assertRaises(gate.InvalidRecord):
            self.state()

    def make_bound_files(self, directory):
        paths = []
        for kind in ("source", "output", "render"):
            path = directory / kind
            content = ("bytes of " + kind).encode("utf-8")
            path.write_bytes(content)
            paths.append(path)
            self.review["artifacts"][kind + "_sha256"] = sha256(content).hexdigest()
        binding = gate.run_key(self.profile, self.review["artifacts"], self.review["page_count"])
        for group in ("checks", "rules"):
            for finding in self.review[group].values():
                finding["run"] = binding
        for page in self.review["pages"]:
            page["finding"]["run"] = binding
        return paths

    def test_completed_candidate_requires_current_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = self.make_bound_files(Path(tmp))
            self.review["rules"]["AUTHOR-EMAIL"] = copy.deepcopy(self.review["checks"]["structure"])
            result = gate.evaluate(self.profile, self.review, "submission", paths)
            self.assertEqual(result["state"], "submission_candidate")
            self.assertEqual(result["basis"], "supplied_evidence_and_verified_file_hashes")
            with self.assertRaises(gate.InvalidRecord):
                gate.evaluate(self.profile, self.review, "submission", [paths[0], paths[0], paths[2]])
            paths[2].write_bytes(b"old proof or altered PDF")
            with self.assertRaises(gate.InvalidRecord):
                gate.evaluate(self.profile, self.review, "submission", paths)

    def test_cli_files_can_verify_run_key_and_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            paths = self.make_bound_files(directory)
            review_path = directory / "record.json"
            review_path.write_text(json.dumps(self.review), encoding="utf-8")
            cli = [sys.executable, str(SCRIPT), str(PROFILE), str(review_path),
                   "--files", *map(str, paths)]
            for options in (["--run-key"], ["--mode", "draft"]):
                result = subprocess.run([*cli, *options], check=False, capture_output=True)
                self.assertEqual(result.returncode, 0)
                record = json.loads(result.stdout)
                if "--run-key" in options:
                    self.assertTrue(record["file_hashes_verified"])
                else:
                    self.assertEqual(record["basis"], "supplied_evidence_and_verified_file_hashes")
            paths[1].write_bytes(b"other article")
            result = subprocess.run([*cli, "--run-key"], check=False, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)["state"], "invalid_record")

    def test_cli_exit_codes(self):
        for mode, code in (("draft", 0), ("submission", 1)):
            result = subprocess.run([sys.executable, str(SCRIPT), str(PROFILE), str(REVIEW),
                                     "--mode", mode], capture_output=True, check=False)
            self.assertEqual(result.returncode, code)
            self.assertEqual(json.loads(result.stdout)["mode"], mode)
        bad = subprocess.run([sys.executable, str(SCRIPT), str(REVIEW), str(PROFILE),
                              "--mode", "draft"], capture_output=True, check=False)
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()