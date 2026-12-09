#!/usr/bin/env python3
"""Read-only DOCX inventory. Run: python inspect_docx.py document.docx [--out inventory.json]."""
import argparse
import collections
import hashlib
import json
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile

BASE = "http://schemas.openxmlformats.org/"
STRICT = "http://purl.oclc.org/ooxml/"
NS = {"w": "wordprocessingml/2006/main", "m": "officeDocument/2006/math",
      "r": "officeDocument/2006/relationships", "a": "drawingml/2006/main"}
STRICT_NS = {"w": "wordprocessingml/main", "m": "officeDocument/math",
             "r": "officeDocument/relationships", "a": "drawingml/main"}
PREFIX = {BASE + n: k for k, n in NS.items()}
PREFIX.update({STRICT + n: k for k, n in STRICT_NS.items()})
PREFIX.update({"urn:schemas-microsoft-com:vml": "v",
               "urn:schemas-microsoft-com:office:office": "o",
               "http://schemas.openxmlformats.org/markup-compatibility/2006": "mc"})
REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
STORIES = {"header", "footer", "footnotes", "endnotes", "comments", "glossaryDocument"}
SOURCE_MARKERS = re.compile(
    r"(?P<template_marker>\{\{[^{}\r\n]+\}\})"
    r"|(?P<display_math>(?<!\\)\$\$(?:[^$\r\n]*\$\$)?)"
    r"|(?P<inline_math>(?<![\\$])\$(?![\s$])[^$\r\n]{1,140}?(?<![\s\\])\$(?![\d$]|\.\d))"
    r"|(?P<tex_command>\\(?:frac|dfrac|tfrac|sqrt|sigma|alpha|beta|gamma|theta|lambda|mu|sum|"
    r"mathrm|mathbf|begin|end)(?![A-Za-z])|\\[()\[\]])"
    r"|(?P<braced_script>[_^]\{[^{}\r\n]+\})"
)


def name(qname):
    if not qname.startswith("{"):
        return qname
    ns, local = qname[1:].split("}", 1)
    return PREFIX.get(ns, "other") + ":" + local


def attrs(element):
    return {name(k): v for k, v in element.attrib.items()}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(obj):
    return sha(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def relationships(archive, part):
    directory, leaf = posixpath.split(part)
    path = posixpath.join(directory, "_rels", leaf + ".rels")
    if path not in archive.NameToInfo:
        return {}
    root = ET.fromstring(archive.read(path))
    result = {}
    for rel in root.findall(REL_NS + "Relationship"):
        rid, kind, raw = (rel.attrib[k] for k in ("Id", "Type", "Target"))
        if rid in result:
            raise ValueError("duplicate relationship ID")
        if rel.get("TargetMode") == "External":
            result[rid] = (kind.rsplit("/", 1)[-1], None, "external")
            continue
        uri = unquote(raw.split("#", 1)[0])
        target = posixpath.normpath(posixpath.join(directory, uri)).lstrip("/")
        valid = uri and "\\" not in uri and target != ".." and not target.startswith("../")
        state = "internal" if valid and target in archive.NameToInfo else "missing"
        result[rid] = (kind.rsplit("/", 1)[-1], target, state)
    return result


def visible_nodes(node):
    """Traverse this paragraph only. A text-box paragraph has a separate anchor."""
    for child in node:
        if name(child.tag) == "w:p":
            continue
        yield child
        yield from visible_nodes(child)


def text_signature(nodes):
    # Contiguous text sharing a role is independent of run boundaries.
    pieces = []
    for node in nodes:
        tag = name(node.tag)
        if tag in {"w:t", "w:delText"}:
            value = node.text or ""
            if not value:
                continue
            if pieces and pieces[-1][0] == tag:
                pieces[-1][1] += value
            else:
                pieces.append([tag, value])
        elif tag in {"w:tab", "w:br", "w:cr", "w:noBreakHyphen", "w:softHyphen", "w:sym"}:
            pieces.append([tag, sorted(attrs(node).items())])
    return pieces


def source_review(root, para_for_node):
    """Collect candidates in visible paragraph text without changing the historical inventory."""
    paragraphs = {}

    def collect(node):
        tag = name(node.tag)
        if tag in {"w:del", "w:moveFrom", "w:delText", "w:instrText", "w:delInstrText"}:
            return
        if tag == "mc:AlternateContent":
            # The inventory includes both branches, but scanning both would duplicate excerpts.
            for branch in node:
                if name(branch.tag) in {"mc:Choice", "mc:Fallback"}:
                    collect(branch)
                    break
            return
        if tag in {"w:t", "m:t", "w:tab", "w:br", "w:cr", "w:noBreakHyphen", "w:softHyphen"}:
            paragraph = para_for_node.get(node)
            if paragraph is not None:
                value = (node.text or "") if tag in {"w:t", "m:t"} else "\n"
                paragraphs.setdefault(paragraph, []).append(value)
            return
        for child in node:
            collect(child)

    collect(root)
    count, examples = 0, []
    for paragraph, pieces in sorted(paragraphs.items()):
        text = "".join(pieces)
        for match in SOURCE_MARKERS.finditer(text):
            count += 1
            if len(examples) < 20:
                start = match.start()
                examples.append({"paragraph": paragraph, "character": start + 1, "kind": match.lastgroup,
                                 "snippet": text[max(0, start - 20):min(match.end(), start + 60) + 20]})
    return {"candidate_count": count, "examples": examples}


def math_tokens(node):
    """Keep mathematical order, parameters and text. Ignore Word typography."""
    tag = name(node.tag)
    if tag in {"m:ctrlPr", "m:rPr", "w:rPr"}:
        return []
    if tag in {"m:t", "w:t"}:
        return [["text", node.text or ""]]
    children = []
    for child in node:
        for token in math_tokens(child):
            if children and children[-1][0] == token[0] == "text":
                children[-1][1] += token[1]
            else:
                children.append(token)
    if tag == "m:r" or not tag.startswith("m:"):
        return children
    return [[tag, sorted(attrs(node).items()), children]]


def table_shapes(node, paragraph_hash, nested=False):
    """Track cell boundaries and merges even if all words remain in the same order."""
    tag = name(node.tag)
    if tag == "w:p":
        return [paragraph_hash[node]]
    if tag == "w:tbl" and nested:
        return [["nested_table"]]  # It receives its own complete fingerprint.
    values = []
    for child in node:
        values.extend(table_shapes(child, paragraph_hash, True))
    if tag in {"w:tr", "w:tc", "w:tbl"}:
        return [[tag, values]]
    if tag in {"w:gridSpan", "w:vMerge", "w:hMerge", "w:gridBefore", "w:gridAfter"}:
        return [[tag, attrs(node).get("w:val")]]
    return values


def read_story(archive, part):
    root = ET.fromstring(archive.read(part))
    ids = relationships(archive, part)
    counters = collections.Counter(name(n.tag) for n in root.iter())
    obj_counts = {key: counters[key] for key in (
        "w:drawing", "m:oMath", "w:tbl", "w:comment", "w:commentRangeStart",
        "w:commentReference", "w:ins", "w:del", "w:moveFrom", "w:moveTo",
        "w:fldSimple", "w:fldChar", "w:instrText", "w:pict", "v:shape", "v:imagedata",
        "o:OLEObject", "mc:AlternateContent", "w:altChunk", "w:txbxContent")}
    rows, images, equations, field_tokens, sections = [], [], [], [], []
    object_hashes = {}
    text_chars = 0
    para_for_node = {}
    paragraph_hash = {}
    for n in root.iter():
        if name(n.tag) != "w:p":
            continue
        idx = len(rows) + 1
        nodes = list(visible_nodes(n))
        tokens = text_signature(nodes)
        text_chars += sum(len(v) for t, v in tokens if t in {"w:t", "w:delText"})
        rows.append(fingerprint(tokens))
        paragraph_hash[n] = rows[-1]
        for child in nodes:
            para_for_node[child] = idx
    for node in root.iter():
        tag = name(node.tag)
        at = attrs(node)
        paragraph = para_for_node.get(node)
        if tag in {"a:blip", "v:imagedata"}:
            rids = [at[k] for k in ("r:embed", "r:link", "r:id", "o:relid") if k in at]
            for rid in rids or [None]:
                kind, target, state = ids.get(rid, (None, None, "unresolved"))
                obj = {"paragraph": paragraph, "representation": tag, "status": state,
                       "relationship_kind": kind, "sha256": None}
                if kind == "image" and state == "internal":
                    if target not in object_hashes:
                        object_hashes[target] = sha(archive.read(target))
                    obj["sha256"] = object_hashes[target]
                images.append(obj)
        elif tag == "m:oMath":
            equations.append({"paragraph": paragraph, "structure_sha256": fingerprint(math_tokens(node))})
        elif tag in {"w:instrText", "w:delInstrText", "w:fldSimple", "w:fldChar"}:
            value = (node.text or "") if tag.endswith("InstrText") or tag == "w:instrText" else at.get(
                "w:instr", at.get("w:fldCharType", ""))
            if field_tokens and field_tokens[-1][:2] == [paragraph, tag] and tag.endswith(("instrText", "InstrText")):
                field_tokens[-1][2] += value
            else:
                field_tokens.append([paragraph, tag, value])
    # Removed historical settings in sectPrChange are not active page sections.
    def visit_sections(node):
        tag = name(node.tag)
        if tag == "w:sectPrChange":
            return
        if tag == "w:sectPr":
            sections.append(section_record(node, ids))
            return
        for child in node:
            visit_sections(child)

    visit_sections(root)
    tables = [fingerprint(table_shapes(n, paragraph_hash)) for n in root.iter() if name(n.tag) == "w:tbl"]
    return {"paragraph_sha256_in_order": rows, "word_text_characters_including_deleted": text_chars,
            "images_in_xml_order": images, "equations_in_xml_order": equations,
            "table_structure_sha256_in_order": tables, "object_counts": obj_counts, "field_instructions_sha256": fingerprint(field_tokens),
            "sections_in_xml_order": sections, "source_review": source_review(root, para_for_node)}, ids


def section_record(node, ids):
    record = {"page": {}, "header_footer_references": []}
    for child in node:
        tag = name(child.tag)
        values = attrs(child)
        if tag in {"w:pgSz", "w:pgMar", "w:cols", "w:titlePg", "w:type"}:
            record["page"][tag] = {k: v for k, v in values.items() if k.startswith("w:")}
            if tag == "w:cols":
                record["page"][tag]["columns"] = [attrs(c) for c in child if name(c.tag) == "w:col"]
        elif tag in {"w:headerReference", "w:footerReference"}:
            kind, target, state = ids.get(values.get("r:id"), (None, None, "unresolved"))
            record["header_footer_references"].append({
                "type": tag, "variant": values.get("w:type"), "relationship_kind": kind,
                "part": target if state == "internal" else None, "status": state})
    return record


def inspect(path):
    with ZipFile(path) as archive:
        if len(archive.infolist()) != len(archive.NameToInfo):
            raise ValueError("duplicate package entry")
        documents = [target for kind, target, state in relationships(archive, "").values()
                     if kind == "officeDocument" and state == "internal"]
        if len(documents) != 1:
            raise ValueError("cannot identify a unique internal office document")
        primary = documents[0]
        root_tag = name(ET.fromstring(archive.read(primary)).tag)
        if root_tag != "w:document":
            raise ValueError("office document is not a Word manuscript")
        stories = {}
        todo = [primary]
        even_odd = None
        graphics_seen = set()
        while todo:
            part = todo.pop()
            if part in stories:
                continue
            story, rels = read_story(archive, part)
            stories[part] = story
            for kind, target, state in rels.values():
                if state == "internal" and kind in STORIES and target not in stories:
                    todo.append(target)
                if kind in {"chart", "diagramData", "oleObject", "package", "aFChunk"}:
                    graphics_seen.add(kind)
                if part == primary and kind == "settings" and state == "internal":
                    values = [attrs(n).get("w:val", "true") for n in ET.fromstring(archive.read(target)).iter()
                              if name(n.tag) == "w:evenAndOddHeaders"]
                    even_odd = values[-1] if values else "false"
        return {"schema": 1, "scope": "Structural inventory; no format or submission verdict.",
                "main_part": primary, "even_and_odd_headers_setting": even_odd, "parts": stories,
                "additional_relationship_types_to_review": sorted(graphics_seen),
                "interpretation": [
                    "Paragraph positions are 1-based XML order within each part, not print order or page numbers.",
                    "Paragraph hashes exclude math, field instructions and formatting. Deleted text is distinguished.",
                    "Source review is heuristic. It scans joined visible Word and math text in each paragraph "
                    "for common TeX and template markers, including tables and the first compatibility branch. "
                    "Character offsets are 1-based within that text. At most 20 examples per part are shown. "
                    "Code and currency can be legitimate; review candidates in context. Zero hits is not proof.",
                    "Equation hashes preserve supported OMML order and parameters while ignoring run typography.",
                    "Image digests describe embedded bytes; match each to its intended caption and rendered page.",
                    "Header/footer references are explicit. Missing variants may inherit from preceding sections.",
                    "Alternative compatibility branches are inventoried together. VML, OLE, charts, drawings without image matches, revision history, layout, fonts and field results require additional inspection.",
                    "A matching inventory cannot establish content identity or visual compliance."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx", type=Path)
    parser.add_argument("--out", type=Path, help="create a new UTF-8 JSON file; default: stdout")
    args = parser.parse_args()
    try:
        report = inspect(args.docx)
        data = json.dumps(report, ensure_ascii=True, indent=2) + "\n"
        if args.out:
            with args.out.open("x", encoding="utf-8") as stream:
                stream.write(data)
        else:
            sys.stdout.write(data)
        return 0
    except (OSError, BadZipFile, ET.ParseError, KeyError, ValueError, RuntimeError) as exc:
        print(f"Inventory unavailable ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
