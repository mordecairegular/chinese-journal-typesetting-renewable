"""Read explicit formatting observations from a Word DOCX template."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from inspect_docx import relationships, section_record

WORD = {"http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "http://purl.oclc.org/ooxml/wordprocessingml/main"}
SKIP = {"del", "moveFrom", "txbxContent", "pPrChange", "sectPrChange", "rPrChange"}
EXAMPLES, TEXT_LIMIT, RUN_LIMIT = 24, 36, 3


def split(tag):
    return tag.rsplit("}", 1)[-1]


def attrs(node):
    if node is None:
        return None
    prefix = node.tag.partition("}")[0] + "}"
    return {split(k): v for k, v in node.attrib.items() if k.startswith(prefix)}


def sub(node, name):
    if node is None:
        return None
    return node.find(node.tag.partition("}")[0] + "}" + name)


def value(node, name):
    return (attrs(sub(node, name)) or {}).get("val")


def properties(node, names):
    return {name: attrs(child) for name in names if (child := sub(node, name)) is not None}


def run_properties(node):
    return properties(node, ["rStyle", "rFonts", "sz", "szCs", "b", "bCs", "i", "iCs", "vertAlign",
                             "lang", "color", "u", "spacing", "position", "snapToGrid"])


def para_properties(node):
    result = properties(node, ["jc", "ind", "spacing", "snapToGrid", "keepNext", "keepLines",
                               "pageBreakBefore", "widowControl", "contextualSpacing", "outlineLvl"])
    spacing = result.get("spacing", {})
    if "line" in spacing:
        # An omitted direct lineRule may be supplied by another level of the style cascade.
        rule = spacing.get("lineRule")
        result["line_unit"] = {"auto": "1/240 line", "exact": "1/20 pt",
                               "atLeast": "1/20 pt"}.get(rule, "depends on effective lineRule")
    return result


def styles_info(root):
    defaults = sub(root, "docDefaults")
    default_props = {"pPr": para_properties(sub(sub(defaults, "pPrDefault"), "pPr")),
                     "rPr": run_properties(sub(sub(defaults, "rPrDefault"), "rPr"))}
    styles = []
    if root is not None:
        for row in root.findall(root.tag.partition("}")[0] + "}style"):
            a = attrs(row)
            if a.get("type") in {"paragraph", "character"}:
                styles.append({"id": a.get("styleId"), "type": a.get("type"), "name": value(row, "name"),
                               "aliases": value(row, "aliases"), "default": a.get("default"),
                               "basedOn": value(row, "basedOn"), "link": value(row, "link"),
                               "pPr": para_properties(sub(row, "pPr")), "rPr": run_properties(sub(row, "rPr"))})
    return default_props, styles


def section(node, end, rels):
    # Keep the manuscript inventory's page and header/footer representation.
    return {"section_ends_at": end, "grid": attrs(sub(node, "docGrid")), **section_record(node, rels)}


def walk(root, namespace, targets, context="body"):
    for child in root:
        name = split(child.tag)
        if child.tag.startswith(namespace):
            if name in SKIP:
                continue
            if name in targets:
                yield child, context
                continue
        # Ignore embedded drawing alternatives and text boxes; neither is ordinary body flow.
        if not child.tag.startswith(namespace):
            continue
        yield from walk(child, namespace, targets, "table" if name == "tbl" else context)


def theme_info(package, path):
    if path is None:
        return None
    root = ET.fromstring(package.read(path))
    scheme = root.find("./{*}themeElements/{*}fontScheme")
    if scheme is None:
        return None
    result = {}
    for kind in ["majorFont", "minorFont"]:
        f = scheme.find("{*}" + kind)
        if f is not None:
            result[kind] = {split(e.tag): e.get("typeface") for e in f if split(e.tag) in {"latin", "ea", "cs"}}
            result[kind]["by_script"] = {e.get("script"): e.get("typeface") for e in f.findall("{*}font")
                                          if e.get("script") in {"Hans", "Hant", "Jpan", "Hang"}}
    return result


def body_info(body, ns, rels):
    counts, seen, examples, sections = Counter(), set(), [], []
    index = 0
    for node, context in walk(body, ns, {"p", "sectPr"}):
        if node.tag == ns + "sectPr":
            sections.append(section(node, "body-end", rels))
            continue
        props = sub(node, "pPr")
        style_id = value(props, "pStyle")
        counts[(context, style_id)] += 1
        index += 1
        if (sec := sub(props, "sectPr")) is not None:
            sections.append(section(sec, f"p[{index}]", rels))
        direct = para_properties(props)
        text, patterns, truncated_patterns = [], [], False
        for run, _ in walk(node, ns, {"r"}):
            if sum(map(len, text)) < TEXT_LIMIT:
                for token in run.findall(ns + "t"):
                    length = TEXT_LIMIT - sum(map(len, text))
                    if length > 0:
                        text.append((token.text or "")[:length])
            fmt = run_properties(sub(run, "rPr"))
            if fmt and fmt not in patterns:
                if len(patterns) < RUN_LIMIT:
                    patterns.append(fmt)
                else:
                    truncated_patterns = True
        # A single Normal style can represent the title and body via different direct formatting.
        signature = json.dumps([direct, patterns], sort_keys=True)
        pattern = (context, style_id, signature)
        if pattern not in seen and len(examples) < EXAMPLES:
            seen.add(pattern)
            examples.append({"paragraph_index": index, "context": context, "pStyle": style_id,
                             "text_prefix": "".join(text), "direct_pPr": direct, "run_rPr_samples": patterns,
                             "additional_run_formats": truncated_patterns})
    usage = [{"context": ctx, "pStyle": sid, "paragraphs": count} for (ctx, sid), count in counts.items()]
    return {"sections": sections, "paragraph_style_usage": usage, "paragraph_examples": examples}


def related_part(rels, kind, required=False):
    matches = [(target, state) for name, target, state in rels.values() if name == kind]
    if not matches and not required:
        return None
    if len(matches) != 1 or matches[0][1] != "internal":
        raise ValueError(f"Cannot resolve a unique internal {kind} part")
    return matches[0][0]


def inspect(path):
    digest = hashlib.sha256()
    with path.open("rb") as data:
        for block in iter(lambda: data.read(1024 * 1024), b""):
            digest.update(block)
        data.seek(0)
        with ZipFile(data) as z:
            names = z.namelist()
            if len(names) != len(set(names)) or z.testzip() is not None:
                raise ValueError("Duplicate or damaged ZIP member")
            primary = related_part(relationships(z, ""), "officeDocument", required=True)
            types = ET.fromstring(z.read("[Content_Types].xml"))
            if not any(item.get("PartName") == "/" + primary and item.get("ContentType") ==
                       "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
                       for item in types):
                raise ValueError("Expected a Word DOCX main document")
            rels = relationships(z, primary)
            style_path = related_part(rels, "styles")
            theme_path = related_part(rels, "theme")
            doc = ET.fromstring(z.read(primary))
            uri = doc.tag.partition("}")[0].lstrip("{")
            ns = "{" + uri + "}"
            body = sub(doc, "body")
            if uri not in WORD or doc.tag != ns + "document" or body is None:
                raise ValueError("Expected WordprocessingML document/body")
            style_root = ET.fromstring(z.read(style_path)) if style_path else None
            if style_root is not None and style_root.tag != ns + "styles":
                raise ValueError("Styles part does not match the Word namespace")
            defaults, styles = styles_info(style_root)
            return {"kind": "template_observations", "file": path.name, "sha256": digest.hexdigest(),
                    "scope": "Explicit XML observations, not verified editorial rules or rendered measurements. "
                             "Absent fields are unspecified here. Word can apply inherited styles, document defaults, "
                             "theme selection, numbering/table styles, direct formatting and font substitution. "
                             "Names are copied as stored; localized UI names may differ. Paragraph samples cover "
                             "ordinary main-body and table text, excluding text boxes, deleted text and alternate content.",
                    "units": {"page_size_and_margins": "integer dimensions: 1/20 pt; literal units retained",
                              "column_width_and_space": "integer w, space: 1/20 pt; literal units retained",
                              "font_size": "sz and szCs integers: 1/2 pt", "indent": "integer lengths: 1/20 pt; "
                              "*Chars: 1/100 character (200 = 2 characters)",
                              "paragraph_spacing": "before/after integers: 1/20 pt; beforeLines/afterLines: "
                              "1/100 of a line. For line, see line_unit."},
                    "parts": {"main": primary, "styles": style_path, "theme": theme_path,
                              "styles_with_effects": related_part(rels, "stylesWithEffects")},
                    "doc_defaults": defaults, "styles": styles, "theme_fonts": theme_info(z, theme_path),
                    **body_info(body, ns, rels)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    args = parser.parse_args()
    try:
        result = inspect(args.template)
    except (KeyError, ValueError, OSError, BadZipFile, RuntimeError, ET.ParseError) as exc:
        parser.exit(2, f"Template inspection failed: {exc}\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
