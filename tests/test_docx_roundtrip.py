"""End-to-end CLI tests on a synthetic DOCX. No third-party packages or network needed."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile
import zlib


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
DRAW = "http://schemas.openxmlformats.org/drawingml/2006/"
QW = "{" + W + "}"
MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml."
PROFILES = {
    "wide-column": ("SimSun", "Times New Roman", 10.5, 1440, 720),
    "narrow-column": ("SimHei", "Arial", 13, 720, 1440),
}


def plot_png(rising):
    """Encode two visually distinct 200 x 40 plots without an imaging dependency."""
    width, height = 200, 40
    pixels = bytearray()
    for y in range(height):
        pixels.append(0)  # No PNG row filter.
        for x in range(width):
            line_y = 32 - x * 24 // width if rising else 8 + x * 24 // width
            if abs(y - line_y) <= 1:
                color = (23, 98, 129) if rising else (178, 78, 35)
            elif x == 2 or y == height - 3:
                color = (133, 143, 154)
            else:
                color = (244, 247, 249)
            pixels.extend(color)

    def chunk(kind, payload):
        crc = zlib.crc32(kind + payload)
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def picture(index):
    return f"""<w:p><w:r><w:drawing><wp:inline><wp:extent cx="2880000" cy="576000"/>
    <wp:docPr id="{index}" name="Plot {index}"/>
    <a:graphic><a:graphicData uri="{DRAW}picture"><pic:pic>
    <pic:nvPicPr><pic:cNvPr id="{index}" name="Plot {index}"/><pic:cNvPicPr/></pic:nvPicPr>
    <pic:blipFill><a:blip r:embed="rPlot{index}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
    <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="2880000" cy="576000"/></a:xfrm>
    <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
    </pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"""


def paragraph(value):
    # All values are fixed synthetic fixture strings, with no reserved XML characters.
    return f"<w:p><w:r><w:t>{value}</w:t></w:r></w:p>"


def relationships(items):
    return (f'<Relationships xmlns="{REL}">' + "".join(
        f'<Relationship Id="{rid}" Type="{OFFICE}relationships/{kind}" Target="{target}"/>'
        for rid, kind, target in items) + "</Relationships>")


def fixture_parts():
    table = ('<w:tbl><w:tblPr><w:tblW w:w="4200" w:type="dxa"/></w:tblPr>'
             '<w:tblGrid><w:gridCol w:w="2700"/><w:gridCol w:w="1500"/></w:tblGrid>')
    for row in (("指标", "数值"), ("峰值功率 / kW", "81.5")):
        table += "<w:tr>"
        for width, cell in zip((2700, 1500), row):
            table += (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr>'
                      + paragraph(cell) + "</w:tc>")
        table += "</w:tr>"
    body = (paragraph("风光互补特性回归样稿") + paragraph("本页使用合成数据。")
            + '<w:p><w:r><w:t>速度 v</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="subscript"/>'
            + '</w:rPr><w:t>i</w:t></w:r><w:r><w:t>，面积单位 m</w:t></w:r>'
            + '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r></w:p>'
            + '<w:p><m:oMath><m:sSup><m:e><m:r><m:t>v</m:t></m:r></m:e>'
            + '<m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup></m:oMath></w:p>'
            + table + "</w:tbl>" + picture(1) + paragraph("图 1 上升曲线")
            + picture(2) + paragraph("图 2 下降曲线")
            + '<w:sectPr><w:headerReference w:type="default" r:id="rHeader"/>'
            + '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:bottom="1000"'
            + ' w:left="1000" w:right="1000" w:header="550" w:footer="550" w:gutter="0"/></w:sectPr>')
    document = (f'<w:document xmlns:w="{W}" xmlns:r="{OFFICE}relationships" xmlns:m="{OFFICE}math"'
                f' xmlns:wp="{DRAW}wordprocessingDrawing" xmlns:a="{DRAW}main" xmlns:pic="{DRAW}picture">'
                f"<w:body>{body}</w:body></w:document>")
    styles = (f'<w:styles xmlns:w="{W}"><w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
              '<w:name w:val="Normal"/><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"'
              ' w:eastAsia="SimSun"/><w:sz w:val="22"/></w:rPr></w:style></w:styles>')
    types = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Default Extension="png" ContentType="image/png"/>')
    for part, kind in (("document", "document.main"), ("styles", "styles"), ("header1", "header")):
        types += f'<Override PartName="/word/{part}.xml" ContentType="{MEDIA}{kind}+xml"/>'
    return {
        "[Content_Types].xml": types + "</Types>",
        "_rels/.rels": relationships([("rDoc", "officeDocument", "word/document.xml")]),
        "word/_rels/document.xml.rels": relationships([
            ("rStyles", "styles", "styles.xml"), ("rHeader", "header", "header1.xml"),
            ("rPlot1", "image", "media/plot1.png"), ("rPlot2", "image", "media/plot2.png")]),
        "word/document.xml": document,
        "word/styles.xml": styles,
        "word/header1.xml": f'<w:hdr xmlns:w="{W}">{paragraph("旧刊页眉样例")}</w:hdr>',
        "word/media/plot1.png": plot_png(True),
        "word/media/plot2.png": plot_png(False),
    }


def write_docx(path, parts):
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)


def run_cli(script, *args):
    process = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                             capture_output=True, encoding="utf-8", errors="replace")
    if process.returncode:
        raise AssertionError(f"{script} exited {process.returncode}: {process.stderr}")


def inventory(docx):
    output = docx.with_suffix(".inventory.json")
    run_cli("inspect_docx.py", docx, "--out", output)
    return json.loads(output.read_text(encoding="utf-8"))


def apply_profile(source, folder, profile):
    east, latin, size, top, left = PROFILES[profile]
    mm = {720: 12.7, 1440: 25.4}
    spec = {"styles": {"Normal": {"east_asia_font": east, "latin_font": latin, "size_pt": size}},
            "margins_mm": {"top": mm[top], "bottom": mm[top], "left": mm[left], "right": mm[left]}}
    rules, output = folder / (profile + ".json"), folder / (profile + ".docx")
    rules.write_text(json.dumps(spec), encoding="utf-8")
    run_cli("format_docx.py", source, rules, output)
    return output


class DocxRoundtrip(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.parts = fixture_parts()
        self.source = self.folder / "source.docx"
        write_docx(self.source, self.parts)
        self.source_report = inventory(self.source)
        self.main = self.source_report["main_part"]
        self.original = self.source_report["parts"][self.main]

    def test_two_layouts_preserve_source_content(self):
        source_digest = hashlib.sha256(self.source.read_bytes()).digest()
        self.assertEqual(len(self.original["equations_in_xml_order"]), 1)
        self.assertEqual(len(self.original["table_structure_sha256_in_order"]), 1)
        pictures = self.original["images_in_xml_order"]
        self.assertEqual([p["sha256"] for p in pictures], [
            hashlib.sha256(self.parts[f"word/media/plot{i}.png"]).hexdigest() for i in (1, 2)])
        self.assertNotEqual(pictures[0]["paragraph"], pictures[1]["paragraph"])

        for profile, (east, latin, size, top, left) in PROFILES.items():
            with self.subTest(profile=profile):
                output = apply_profile(self.source, self.folder, profile)
                report = inventory(output)
                main = report["parts"][self.main]
                for field in self.original:
                    if field != "sections_in_xml_order":
                        self.assertEqual(self.original[field], main[field], field)
                self.assertEqual(report["parts"]["word/header1.xml"],
                                 self.source_report["parts"]["word/header1.xml"])
                before, after = (s["sections_in_xml_order"][0] for s in (self.original, main))
                self.assertEqual(after["header_footer_references"], before["header_footer_references"])
                margins = after["page"]["w:pgMar"]
                self.assertEqual([int(margins["w:" + side]) for side in ("top", "bottom", "left", "right")],
                                 [top, top, left, left])
                with ZipFile(output) as archive:
                    styles = ET.fromstring(archive.read("word/styles.xml"))
                    run = styles.find(f"{QW}style[@{QW}styleId='Normal']/{QW}rPr")
                    font = run.find(QW + "rFonts")
                    self.assertEqual([font.get(QW + key) for key in ("eastAsia", "ascii", "hAnsi")],
                                     [east, latin, latin])
                    self.assertEqual(run.find(QW + "sz").get(QW + "val"), str(int(size * 2)))
                    doc = ET.fromstring(archive.read(self.main))
                    self.assertEqual([n.get(QW + "val") for n in doc.iter(QW + "vertAlign")],
                                     ["subscript", "superscript"])
                    for name in self.parts.keys() - {self.main, "word/styles.xml"}:
                        before_bytes = self.parts[name]
                        if isinstance(before_bytes, str):
                            before_bytes = before_bytes.encode("utf-8")
                        self.assertEqual(archive.read(name), before_bytes, name)
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).digest(), source_digest)

    def test_inventory_detects_three_same_count_mutations(self):
        media_rels = "word/_rels/document.xml.rels"
        number = self.parts[self.main].replace(">81.5<", ">81.6<")
        formula = self.parts[self.main].replace("<m:t>2</m:t>", "<m:t>3</m:t>")
        rels = self.parts[media_rels].replace("plot1.png", "TEMP").replace(
            "plot2.png", "plot1.png").replace("TEMP", "plot2.png")
        for label, name, value, field in (
            ("number", self.main, number, "table_structure_sha256_in_order"),
            ("exponent", self.main, formula, "equations_in_xml_order"),
            ("image-swap", media_rels, rels, "images_in_xml_order"),
        ):
            with self.subTest(mutation=label):
                target = self.folder / (label + ".docx")
                write_docx(target, dict(self.parts, **{name: value}))
                observed = inventory(target)["parts"][self.main]
                self.assertEqual(observed["object_counts"], self.original["object_counts"])
                self.assertNotEqual(observed[field], self.original[field], label)
                if label == "image-swap":
                    self.assertEqual(sorted(p["sha256"] for p in observed[field]),
                                     sorted(p["sha256"] for p in self.original[field]))


if __name__ == "__main__":
    unittest.main()
