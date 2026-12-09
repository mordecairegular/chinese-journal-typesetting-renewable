"""Find an exact journal route from journals/<id>/journal.json. Python 3.10+."""
import argparse
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
import unicodedata


ROOT = Path(__file__).resolve().parents[1]
FIELDS = {"id", "title", "aliases", "guide", "integration", "validation"}
JOURNAL_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)


def lookup_key(text):
    key = "".join(unicodedata.normalize("NFKC", text).split()).casefold()
    if key.startswith("《") and key.endswith("》"):
        key = key[1:-1]
    return key


def unique_keys(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError(f"duplicate JSON field: {name}")
        obj[name] = value
    return obj


def checked_guide(directory, raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("guide must be a relative Markdown file")
    path = PurePosixPath(raw)
    if (path.suffix.lower() != ".md" or "\\" in raw or PureWindowsPath(raw).drive
            or ":" in raw or path.is_absolute() or ".." in path.parts):
        raise ValueError(f"guide must stay inside the journal directory: {raw!r}")
    local = directory / path
    if not local.resolve().is_relative_to(directory.resolve()) or not local.is_file():
        raise ValueError(f"guide missing or outside journal directory: {raw!r}")
    return local.relative_to(ROOT).as_posix()


def read_entry(directory):
    config = directory / "journal.json"
    if not config.resolve().is_relative_to(directory.resolve()):
        raise ValueError("journal.json is outside the journal directory")
    entry = json.loads(config.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(entry, dict) or set(entry) != FIELDS:
        raise ValueError(f"expected exactly these fields: {', '.join(sorted(FIELDS))}")
    if entry["id"] != directory.name or not JOURNAL_ID.fullmatch(directory.name):
        raise ValueError("id must match the directory name and use lowercase ASCII letters, digits and hyphens")
    if not isinstance(entry["title"], str) or not lookup_key(entry["title"]):
        raise ValueError("title must be a nonempty journal name")
    if not isinstance(entry["aliases"], list) or not all(
        isinstance(alias, str) and lookup_key(alias) for alias in entry["aliases"]
    ):
        raise ValueError("aliases must be a list of nonempty names")
    if entry["integration"] not in ("external-compiler", "editorial-rules"):
        raise ValueError("unrecognized integration")
    if entry["validation"] not in ("documented", "fixture-tested", "manuscript-verified"):
        raise ValueError("unrecognized validation")
    entry["guide"] = checked_guide(directory, entry["guide"])
    return entry


def discover():
    registry = ROOT / "journals"
    entries, index = [], {}
    for directory in sorted(registry.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        try:
            if directory.resolve().parent != registry.resolve():
                raise ValueError("journal directory is outside the registry")
            entry = read_entry(directory)
            for text in (entry["id"], entry["title"], *entry["aliases"]):
                key = lookup_key(text)
                if key in index and index[key]["id"] != entry["id"]:
                    raise ValueError(f"{text!r} also identifies {index[key]['id']!r}")
                index[key] = entry
            entries.append(entry)
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError(f"journals/{directory.name}: {exc}") from exc
    return entries, index


def route(entry, mode):
    needs_compiler = mode == "submission" and entry["integration"] == "external-compiler"
    if mode == "draft":
        step = "保留协作母稿和现有批注、修订及引用域，在副本上按本刊指南排版本轮内容，记录待补项。"
    elif needs_compiler:
        step = "按本刊指南核实外部编译器、版本和输入，执行投稿流程并核查本次输出。"
    else:
        step = "按本刊指南及有效投稿要求落实规则，核查对象、内容与本次逐页校样。"
    return {"status": "matched", **entry, "mode": mode, "external_compiler_required": needs_compiler,
            "readiness": "not_evaluated", "next_step": step}


def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--list", action="store_true", help="list all registered journals")
    actions.add_argument("--check", action="store_true", help="validate all journal definitions")
    actions.add_argument("query", nargs="?", help="exact registered journal title, alias or id")
    parser.add_argument("--mode", choices=("draft", "submission"), default="draft")
    args = parser.parse_args()
    try:
        entries, index = discover()
    except (OSError, ValueError, RuntimeError) as exc:
        emit({"status": "invalid_registry", "error": str(exc)})
        return 2
    if args.list:
        emit({"status": "listed", "journals": entries})
    elif args.check:
        emit({"status": "valid", "count": len(entries)})
    else:
        entry = index.get(lookup_key(args.query))
        if entry is None:
            step = ("按通用建档指南收集本刊最新投稿须知、模板或编辑来信，记录来源和待核规则，"
                    "可新增 journals/<id>/journal.json 与本刊指南后重试。")
            if args.mode == "draft":
                step += " 本轮保留协作母稿和批注、修订及引用域。"
            emit({"status": "unknown_journal", "query": args.query, "mode": args.mode,
                  "guide": "references/journal-profiles.md", "external_compiler_required": None,
                  "readiness": "not_evaluated", "next_step": step})
            return 1
        emit(route(entry, args.mode))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
