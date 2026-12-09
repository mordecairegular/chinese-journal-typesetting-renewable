"""Regression checks on a small, synthetic WordprocessingML package."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "inspect_template.py"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
TYPES = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Override PartName="/word/document.xml"
 ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml"
 ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>"""
STYLES = f"""<w:styles xmlns:w="{W}">
<w:style w:type="paragraph" w:styleId="Text"><w:name w:val="正文"/>
<w:basedOn w:val="Normal"/><w:pPr><w:ind w:firstLineChars="200"/>
<w:spacing w:lineRule="auto" w:line="360"/></w:pPr>
<w:rPr><w:rFonts w:eastAsia="宋体" w:asciiTheme="minorHAnsi"/><w:sz w:val="21"/></w:rPr>
</w:style></w:styles>"""
DOCUMENT = f"""<w:document xmlns:w="{W}"><w:body>
<w:p><w:pPr><w:pStyle w:val="Text"/><w:sectPr><w:pgSz w:w="12000" w:h="16000"/>
<w:cols w:num="2" w:equalWidth="0"><w:col w:w="5000" w:space="400"/>
<w:col w:w="4000"/></w:cols></w:sectPr></w:pPr>
<w:r><w:rPr><w:rFonts w:eastAsia="楷体"/></w:rPr><w:t>测试段落</w:t></w:r></w:p>
<w:p><w:pPr><w:spacing w:line="280" w:lineRule="exact"/></w:pPr><w:r><w:t>X</w:t></w:r></w:p>
<w:sectPr/></w:body></w:document>"""


class TemplateInspectionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "fixture.docx"
        self.write_package()

    def write_package(self, styles=STYLES, document=DOCUMENT):
        with ZipFile(self.path, "w") as package:
            package.writestr("[Content_Types].xml", TYPES)
            package.writestr("_rels/.rels", f'<Relationships xmlns="{REL}">'
                            f'<Relationship Id="rD" Type="{OFFICE}officeDocument" Target="word/document.xml"/>'
                            '</Relationships>')
            package.writestr("word/_rels/document.xml.rels", f'<Relationships xmlns="{REL}">'
                            f'<Relationship Id="rS" Type="{OFFICE}styles" Target="styles.xml"/></Relationships>')
            package.writestr("word/document.xml", document)
            package.writestr("word/styles.xml", styles)

    def invoke(self):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.path)], capture_output=True)

    def observations(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_style_units_and_direct_run(self):
        original = self.path.read_bytes()
        result = self.observations()
        self.assertEqual(self.path.read_bytes(), original)
        style = result["styles"][0]
        self.assertEqual((style["id"], style["name"], style["basedOn"]), ("Text", "正文", "Normal"))
        self.assertEqual(style["pPr"]["ind"]["firstLineChars"], "200")
        self.assertEqual(style["pPr"]["line_unit"], "1/240 line")
        self.assertEqual(style["rPr"]["sz"]["val"], "21")
        self.assertEqual(style["rPr"]["rFonts"]["asciiTheme"], "minorHAnsi")
        para, next_para = result["paragraph_examples"]
        self.assertEqual(para["run_rPr_samples"][0]["rFonts"]["eastAsia"], "楷体")
        self.assertEqual(next_para["direct_pPr"]["line_unit"], "1/20 pt")

        direct_paragraph = ('<w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr>'
                            '<w:r><w:rPr><w:sz w:val="{}"/></w:rPr><w:t>X</w:t></w:r></w:p>')
        samples = direct_paragraph.format(28) + direct_paragraph.format(18) + direct_paragraph.format(18)
        self.write_package(document=DOCUMENT.replace("<w:sectPr/>", samples + "<w:sectPr/>"))
        normal = [p for p in self.observations()["paragraph_examples"] if p["pStyle"] == "Normal"]
        self.assertEqual([p["run_rPr_samples"][0]["sz"]["val"] for p in normal], ["28", "18"])

    def test_section_columns_and_absent_fields(self):
        first, second = self.observations()["sections"]
        self.assertEqual(first["section_ends_at"], "p[1]")
        self.assertEqual(first["page"]["w:pgSz"], {"w:w": "12000", "w:h": "16000"})
        self.assertEqual(first["page"]["w:cols"]["columns"],
                         [{"w:w": "5000", "w:space": "400"}, {"w:w": "4000"}])
        self.assertNotIn("w:pgMar", first["page"])
        self.assertEqual(second["section_ends_at"], "body-end")
        self.assertNotIn("w:cols", second["page"])
        self.assertNotIn("w:pgSz", second["page"])

    def test_relocated_style_part_and_unused_lookalike(self):
        # Template evidence must follow the package relationships, including its theme.
        with ZipFile(self.path) as package:
            parts = {k: package.read(k) for k in package.namelist()}
        parts["word/styles-invalid.xml"] = b"<broken"
        parts["word/editorial/active.xml"] = parts["word/styles.xml"]
        parts["word/styles.xml"] = b"<unused/>"
        parts["[Content_Types].xml"] = TYPES.replace("/word/styles.xml", "/word/editorial/active.xml")
        parts["word/_rels/document.xml.rels"] = (
            f'<Relationships xmlns="{REL}"><Relationship Id="rS" Type="{OFFICE}styles" '
            f'Target="editorial/active.xml"/><Relationship Id="rT" Type="{OFFICE}theme" '
            'Target="editorial/palette.xml"/></Relationships>')
        parts["word/editorial/palette.xml"] = (
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:themeElements><a:fontScheme><a:minorFont><a:latin typeface="Latin Example"/>'
            '<a:font script="Hans" typeface="CJK Example"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>')
        with ZipFile(self.path, "w") as package:
            for name, content in parts.items():
                package.writestr(name, content)
        report = self.observations()
        self.assertEqual(report["parts"]["styles"], "word/editorial/active.xml")
        self.assertEqual(report["theme_fonts"]["minorFont"]["by_script"]["Hans"], "CJK Example")
        self.assertEqual(report["styles"][0]["id"], "Text")

    def test_rejects_broken_zip_and_xml(self):
        self.path.write_bytes(b"invalid ZIP")
        self.assertEqual(self.invoke().returncode, 2)
        self.write_package(styles=b"<broken")
        self.assertEqual(self.invoke().returncode, 2)


if __name__ == "__main__":
    unittest.main()
