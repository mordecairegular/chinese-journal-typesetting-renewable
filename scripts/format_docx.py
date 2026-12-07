"""Apply a narrow set of verified style and margin edits to an existing DOCX (Python 3.9+)."""
import argparse
from copy import copy
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path
import sys
import tempfile
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/package/2006/relationships"
C = "http://schemas.openxmlformats.org/package/2006/content-types"
OD = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
XMLNS = "http://www.w3.org/2000/xmlns/"
DOCUMENT = "word/document.xml"
STYLES = "word/styles.xml"
STYLE_KEYS = {"latin_font", "east_asia_font", "size_pt"}
SIDES = {"top", "bottom", "left", "right"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def fields(value, allowed, label):
    require(isinstance(value, dict) and value, f"{label} must be a nonempty object")
    extra = set(value) - allowed
    require(not extra, f"Unknown fields in {label}: {sorted(extra)}")


def number(value, lower, upper, label):
    require(type(value) in (int, Decimal), f"{label} must be a JSON number")
    value = Decimal(value)
    require(value.is_finite() and lower <= value <= upper, f"{label} outside {lower}..{upper}")
    return value


def rules_from(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys,
                      parse_float=Decimal)
    fields(data, {"styles", "margins_mm"}, "rules")
    if "styles" in data:
        styles = data["styles"]
        require(isinstance(styles, dict) and styles, "styles must be a nonempty ID map")
        for style_id, spec in styles.items():
            require(style_id.strip() == style_id and style_id, "Empty or padded style ID")
            fields(spec, STYLE_KEYS, style_id)
            for key, value in spec.items():
                if key == "size_pt":
                    twice = 2 * number(value, 1, 1638, key)
                    require(twice == twice.to_integral_value(), "size_pt must use 0.5 pt increments")
                    spec[key] = str(int(twice))
                else:
                    require(isinstance(value, str) and value.strip() == value and value
                            and all(ord(c) >= 32 for c in value), f"Invalid {key} value")
    if "margins_mm" in data:
        margins = data["margins_mm"]
        fields(margins, SIDES, "margins_mm")
        for side, value in margins.items():
            mm = number(value, 0, 558, side)
            margins[side] = str(int((mm * 1440 / Decimal("25.4")).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP)))
    return data


def xml(blob):
    # OPC XML parts do not allow DTDs. Strip null bytes in this check for UTF-16 input.
    require(b"<!DOCTYPE" not in blob.replace(b"\x00", b"").upper(), "DTD in package XML")
    return minidom.parseString(blob)


def kids(node, namespace, name):
    return [e for e in node.childNodes if e.nodeType == Node.ELEMENT_NODE
            and e.namespaceURI == namespace and e.localName == name]


def one(node, name):
    matches = kids(node, W, name)
    require(len(matches) <= 1, f"Multiple {name} nodes in {node.nodeName}")
    return matches[0] if matches else None


def wpref(node):
    if node.prefix:
        return node.prefix
    # Default namespaces do not apply to attributes. Reserve a prefix on this node.
    ancestor = node
    bindings = {}
    while ancestor.nodeType == Node.ELEMENT_NODE:
        for key in ancestor.attributes.keys():
            if key.startswith("xmlns:"):
                bindings.setdefault(key[6:], ancestor.getAttribute(key))
        ancestor = ancestor.parentNode
    for prefix, uri in bindings.items():
        if uri == W:
            return prefix
    prefix = "w"
    while prefix in bindings:
        prefix += "x"
    node.setAttributeNS(XMLNS, "xmlns:" + prefix, W)
    return prefix


def put(node, name, value):
    prev = node.getAttributeNodeNS(W, name)
    qualified = prev.name if prev else wpref(node) + ":" + name
    node.setAttributeNS(W, qualified, value)


def prop(parent, name, before):
    child = one(parent, name)
    if child is None:
        child = parent.ownerDocument.createElementNS(W, wpref(parent) + ":" + name)
        later = next((e for e in parent.childNodes if e.nodeType == Node.ELEMENT_NODE
                      and e.namespaceURI == W and e.localName in before), None)
        parent.insertBefore(child, later)
    return child


def edit_styles(root, rules):
    require((root.namespaceURI, root.localName) == (W, "styles"), "Unsupported styles part")
    for style_id, spec in rules.items():
        found = [s for s in kids(root, W, "style") if s.getAttributeNS(W, "styleId") == style_id]
        require(len(found) == 1 and found[0].getAttributeNS(W, "type") == "paragraph",
                f"Expected one paragraph style with ID {style_id}")
        run = prop(found[0], "rPr", {"tblPr", "trPr", "tcPr", "tblStylePr"})
        if "east_asia_font" in spec or "latin_font" in spec:
            # rFonts follows rStyle, and precedes all other CT_RPr properties.
            later = {e.localName for e in run.childNodes if e.nodeType == Node.ELEMENT_NODE}
            fonts = prop(run, "rFonts", later - {"rStyle", "rFonts"})
            for key, names in (("east_asia_font", ("eastAsia",)), ("latin_font", ("ascii", "hAnsi"))):
                if key in spec:
                    for name in names:
                        theme = name + "Theme"
                        if fonts.hasAttributeNS(W, theme):
                            fonts.removeAttributeNS(W, theme)
                        put(fonts, name, spec[key])
        if "size_pt" in spec:
            later = {"szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign",
                     "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath", "rPrChange"}
            put(prop(run, "sz", later), "val", spec["size_pt"])


def edit_margins(root, rules):
    require((root.namespaceURI, root.localName) == (W, "document"), "Unsupported document part")
    require(not root.getElementsByTagNameNS(W, "altChunk"), "Imported altChunk sections need another adapter")
    sections = []
    for sec in root.getElementsByTagNameNS(W, "sectPr"):
        chain = []
        node = sec.parentNode
        while node.nodeType == Node.ELEMENT_NODE:
            chain.append((node.namespaceURI, node.localName))
            node = node.parentNode
        if any(ns == W and tag in {"del", "moveFrom", "sectPrChange", "pPrChange"}
               for ns, tag in chain):
            continue
        require(chain and (chain[0] == (W, "body") or chain[:2] == [(W, "pPr"), (W, "p")])
                and (W, "body") in chain
                and not any(tag == "AlternateContent" for _, tag in chain),
                "Unsupported section location or alternate section markup")
        sections.append(sec)
    require(sections, "No current section properties")
    for sec in sections:
        margin = one(sec, "pgMar")
        require(margin is not None, "Explicit pgMar required on each current section")
        for side, twips in rules.items():
            put(margin, side, twips)
        size = one(sec, "pgSz")
        if size:
            for dimension, edges in (("w", ("left", "right")), ("h", ("top", "bottom"))):
                extent = size.getAttributeNS(W, dimension)
                values = [margin.getAttributeNS(W, edge) for edge in edges]
                if extent and all(values):
                    require(sum(map(int, values)) < int(extent), "Margins consume the page extent")
    return len(sections)


def package_checks(archive, needs_styles):
    names = archive.namelist()
    folded = {name.casefold() for name in names}
    require(len(folded) == len(names), "Duplicate package entry")
    require(not any("_xmlsignatures/" in name for name in folded), "Digitally signed package")
    types = xml(archive.read("[Content_Types].xml")).documentElement
    require(not any("digital-signature" in e.getAttribute("ContentType").lower()
                    for e in types.getElementsByTagName("*")), "Digitally signed package")
    require(any(e.getAttribute("PartName") == "/" + DOCUMENT
                and e.getAttribute("ContentType") == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
                for e in kids(types, C, "Override")), "Expected a standard transitional DOCX package")
    root_rels = xml(archive.read("_rels/.rels")).documentElement
    def target(rels, reltype, choices):
        hits = [e for e in kids(rels, R, "Relationship") if e.getAttribute("Type") == OD + reltype]
        require(len(hits) == 1 and hits[0].getAttribute("Target") in choices
                and hits[0].getAttribute("TargetMode") in ("", "Internal"),
                f"Unsupported {reltype} part target")

    target(root_rels, "officeDocument", {DOCUMENT, "/" + DOCUMENT})
    body_root = xml(archive.read(DOCUMENT)).documentElement
    require((body_root.namespaceURI, body_root.localName) == (W, "document")
            and len(kids(body_root, W, "body")) == 1, "Invalid or unsupported Word document part")
    if needs_styles:
        rels = xml(archive.read("word/_rels/document.xml.rels")).documentElement
        target(rels, "styles", {"styles.xml", "/" + STYLES})
    require(archive.testzip() is None, "Corrupt ZIP entry")


def change_parts(archive, rules):
    documents = {}
    sections = 0
    if "styles" in rules:
        documents[STYLES] = xml(archive.read(STYLES))
        edit_styles(documents[STYLES].documentElement, rules["styles"])
    if "margins_mm" in rules:
        documents[DOCUMENT] = xml(archive.read(DOCUMENT))
        sections = edit_margins(documents[DOCUMENT].documentElement, rules["margins_mm"])
    parts = {}
    for name, dom in documents.items():
        blob = dom.toxml(encoding="utf-8")
        require(xml(blob).toxml(encoding="utf-8") == blob, f"XML round-trip changed {name}")
        parts[name] = blob
    return parts, sections


def readback_styles(blob, styles):
    root = xml(blob).documentElement
    by_id = {e.getAttributeNS(W, "styleId"): e for e in kids(root, W, "style")}
    for style_id, spec in styles.items():
        run = one(by_id[style_id], "rPr")
        for key, attrs in (("latin_font", ("ascii", "hAnsi")), ("east_asia_font", ("eastAsia",))):
            if key in spec:
                fonts = one(run, "rFonts")
                require(fonts is not None and all(fonts.getAttributeNS(W, a) == spec[key]
                        and not fonts.hasAttributeNS(W, a + "Theme") for a in attrs),
                        f"Font verification failed for {style_id}")
        if "size_pt" in spec:
            size = one(run, "sz")
            require(size is not None and size.getAttributeNS(W, "val") == spec["size_pt"],
                    f"Size verification failed for {style_id}")


def apply(source, rule_path, output):
    require(source.suffix.lower() == output.suffix.lower() == ".docx", "Input and output must use .docx")
    require(not output.exists() and not output.is_symlink(), "Output must be a new file")
    rules = rules_from(rule_path)
    with ZipFile(source) as original:
        package_checks(original, "styles" in rules)
        parts, sections = change_parts(original, rules)
        fd, temporary = tempfile.mkstemp(prefix=".journal-", dir=output.parent)
        os.close(fd)
        try:
            with ZipFile(temporary, "w") as built:
                built.comment = original.comment
                for entry in original.infolist():
                    blob = parts[entry.filename] if entry.filename in parts else original.read(entry)
                    # writestr mutates its ZipInfo argument; keep the input reader's offsets intact.
                    built.writestr(copy(entry), blob)
            with ZipFile(temporary) as checked:
                require(original.namelist() == checked.namelist(), "Package membership changed")
                for name in original.namelist():
                    expected = parts[name] if name in parts else original.read(name)
                    require(checked.read(name) == expected, f"Part verification failed: {name}")
                if STYLES in parts:
                    readback_styles(checked.read(STYLES), rules["styles"])
                # Reapplying all requested values must leave the changed XML byte-identical.
                again, _ = change_parts(checked, rules)
                require(parts == again, "Style or margin verification failed")
            if os.name == "nt":
                os.rename(temporary, output)
            else:
                os.link(temporary, output)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return {"styles": list(rules.get("styles", {})), "sections_with_margin_edits": sections,
            "verified": "package payloads and requested OOXML properties",
            "pending": "Check direct formatting, font availability, and rendered pages."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "rules", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        result = apply(args.source, args.rules, args.output)
    except (ValueError, KeyError, OSError, BadZipFile, ExpatError) as exc:
        parser.exit(2, f"Cannot format DOCX: {exc}\n")
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
