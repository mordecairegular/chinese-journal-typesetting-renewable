"""Evaluate recorded evidence for one journal, article type, editorial stage and variant.

This tool verifies evidence and can verify file hashes. It does not evaluate page content. A reviewer supplies
artifact SHA-256 hashes, the rendered page count, and evidence locations. The run
key binds findings to those declarations and the complete resolved rule profile.
Run with --run-key after supplying the artifact hashes and before recording checks.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


class InvalidRecord(ValueError):
    """A profile or review does not follow the evidence format."""


def require(condition, message):
    if not condition:
        raise InvalidRecord(message)


def distinct_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=distinct_keys)


def nonempty_text(value):
    return isinstance(value, str) and bool(value.strip())


def fields(record, required, optional=()):
    require(isinstance(record, dict), "Expected a JSON object.")
    missing = set(required) - record.keys()
    unknown = record.keys() - set(required) - set(optional)
    require(not missing and not unknown,
            f"Missing fields: {sorted(missing)}. Unexpected fields: {sorted(unknown)}.")


def validate_profile(profile):
    fields(profile, ["journal", "article_type", "editorial_stage", "variant", "requirements"])
    for field in ("journal", "article_type", "editorial_stage", "variant"):
        require(nonempty_text(profile[field]), f"Missing profile scope: {field}")
    rules = profile["requirements"]
    require(isinstance(rules, list) and rules, "A resolved profile needs applicable requirements.")
    indexed = {}
    for rule in rules:
        fields(rule, ["id", "kind", "requirement", "source"])
        require(all(nonempty_text(v) for v in rule.values()), "Rule fields must contain text.")
        rid = rule["id"]
        require(rid not in indexed, f"Duplicate rule: {rid}")
        require(rule["kind"] in ("format", "author_input"), f"Unknown rule kind: {rid}")
        indexed[rid] = rule["kind"]
    require("format" in indexed.values(), "A typesetting profile must include a format requirement.")
    return indexed


def run_key(profile, artifacts, page_count):
    fields(artifacts, ["source_sha256", "output_sha256", "render_sha256"])
    for key, value in artifacts.items():
        if key == "render_sha256" and value is None:
            continue
        require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value),
                f"Invalid SHA-256 in {key}")
    if artifacts["render_sha256"] is None:
        require(page_count is None, "An unavailable rendering must have a null page count.")
    else:
        require(type(page_count) is int and page_count > 0,
                "A rendering requires a measured positive page count.")
    material = json.dumps([profile, artifacts, page_count], ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
    return sha256(material).hexdigest()


def check_finding(finding, expected_key, author_input=False):
    """A deferred item needs positive evidence at both source and proof output."""
    fields(finding, ["run", "status", "evidence"], ["source_evidence", "output_evidence"])
    require(finding["run"] == expected_key, "Stale finding: run key does not match the current inputs.")
    status = finding["status"]
    require(status in ("pass", "fail", "unchecked", "source_pending"), "Unknown finding status.")
    require(nonempty_text(finding["evidence"]), "Cite a location and observation or explain the gap.")
    extra = set(finding) & {"source_evidence", "output_evidence"}
    if status == "source_pending":
        require(author_input, "Only a declared author_input rule can be deferred.")
        for field in ("source_evidence", "output_evidence"):
            require(nonempty_text(finding.get(field)), "Deferral needs source and output evidence.")
    else:
        require(not extra, "Source/output deferral evidence belongs to source_pending only.")
    return status


def verify_files(artifacts, filenames):
    """Read files in binary chunks. Never modify or replace any supplied path."""
    require(len(filenames) == 3, "Provide SOURCE, OUTPUT and PDF for --files.")
    paths = [Path(name) for name in filenames]
    require(all(path.is_file() for path in paths), "An artifact is missing or not a regular file.")
    require(not paths[0].samefile(paths[1]), "SOURCE and OUTPUT must be distinct files.")
    require(not paths[0].samefile(paths[2]), "SOURCE and rendered proof must be distinct files.")
    for name, path in zip(("source_sha256", "output_sha256", "render_sha256"), paths):
        digest = sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        require(digest.hexdigest() == artifacts[name], f"Actual artifact hash mismatch: {name}")


def evaluate(profile, review, mode, files=None):
    require(mode in ("draft", "submission"), "Unknown review mode.")
    required_rules = validate_profile(profile)
    fields(review, ["artifacts", "page_count", "checks", "pages", "rules"])
    binding = run_key(profile, review["artifacts"], review["page_count"])
    if files is not None:
        verify_files(review["artifacts"], files)
    blockers = []
    pending = []

    def assess(label, finding, kind="format"):
        status = check_finding(finding, binding, kind == "author_input")
        if status == "source_pending":
            pending.append(label)
            if mode == "submission":
                blockers.append(label + ": required author input outstanding")
        elif status != "pass":
            blockers.append(label + ": " + status)

    checks = review["checks"]
    fields(checks, [], ["structure", "content_fidelity"])
    for key in ("structure", "content_fidelity"):
        if key in checks:
            assess(key, checks[key])
        else:
            blockers.append(key + ": no evidence")

    rules = review["rules"]
    fields(rules, [], required_rules.keys())
    for rid, kind in required_rules.items():
        if rid in rules:
            assess("rule/" + rid, rules[rid], kind)
        else:
            blockers.append("rule/" + rid + ": no evidence")

    count = review["page_count"]
    pages = review["pages"]
    require(isinstance(pages, list), "pages must be an array.")
    if review["artifacts"]["render_sha256"] is None:
        require(count is None and not pages, "Pages recorded without a rendering.")
        blockers.append("visual: rendering unavailable")
    else:
        require(type(count) is int and count > 0, "A rendering requires a positive page count.")
        seen = set()
        for item in pages:
            fields(item, ["page", "finding"])
            page = item["page"]
            require(type(page) is int and 1 <= page <= count and page not in seen,
                    f"Duplicate or out-of-range page: {page}")
            seen.add(page)
            assess(f"page/{page}", item["finding"])
        if len(seen) != count:
            blockers.append(f"visual: {count - len(seen)} of {count} pages lack evidence")

    if mode == "submission" and not blockers and files is None:
        blockers.append("files: provide --files SOURCE OUTPUT PDF to verify the current artifacts")
    basis = "supplied_evidence_and_verified_file_hashes" if files is not None else "supplied_evidence_only"
    state = "blocked" if blockers else ("draft_ready" if mode == "draft" else "submission_candidate")
    return {"state": state, "mode": mode, "run": binding, "blockers": blockers,
            "author_pending": pending, "basis": basis}


def verify_journal(requested, profile_journal):
    """Verify an explicit target without changing the already-bound profile text."""
    from resolve_journal import discover, lookup_key

    _, index = discover()
    target = index.get(lookup_key(requested))
    require(target is not None, f"Unregistered --journal: {requested!r}")
    actual = index.get(lookup_key(profile_journal))
    require(actual is not None, f"Unregistered profile.journal: {profile_journal!r}")
    require(target["id"] == actual["id"],
            f"Journal mismatch: --journal resolves to {target['id']!r}, "
            f"profile.journal to {actual['id']!r}.")
    return target["id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", help="Resolved, source-identified journal requirements JSON.")
    parser.add_argument("review", help="Review JSON. --run-key needs artifacts and the measured page_count.")
    parser.add_argument("--files", nargs=3, metavar=("SOURCE", "OUTPUT", "PDF"),
                        help="Verify SHA-256 against these files. Required for a submission candidate.")
    parser.add_argument("--journal", help="Check that this registered title, alias or ID matches profile.journal.")
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--mode", choices=("draft", "submission"))
    operation.add_argument("--run-key", action="store_true",
                           help="Print the key to use for newly recorded evidence.")
    args = parser.parse_args()
    try:
        profile = read_json(args.profile)
        review = read_json(args.review)
        validate_profile(profile)
        journal_id = verify_journal(args.journal, profile["journal"]) if args.journal is not None else None
        require(isinstance(review, dict) and {"artifacts", "page_count"} <= review.keys(),
                "Expected review.artifacts and review.page_count.")
        if args.run_key:
            result = {"run": run_key(profile, review["artifacts"], review["page_count"])}
            if args.files is not None:
                verify_files(review["artifacts"], args.files)
                result["file_hashes_verified"] = True
        else:
            result = evaluate(profile, review, args.mode, args.files)
        if journal_id is not None:
            result["journal_id"] = journal_id
        exit_code = int(result.get("state") == "blocked")
    except (OSError, ValueError, UnicodeError) as error:
        result = {"state": "invalid_record", "error": str(error)}
        exit_code = 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())