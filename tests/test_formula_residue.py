"""Exercise additive source-marker inventory through the public CLI on synthetic Word files."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from xml.sax.saxutils import escape

from test_docx_roundtrip import OFFICE, W, fixture_parts, inventory, paragraph, write_docx


def runs(*parts):
    return "".join(f"<w:r><w:t>{escape(part)}</w:t></w:r>" for part in parts)


def math_run(text):
    return f"<m:r><m:t>{escape(text)}</m:t></m:r>"


class FormulaResidue(unittest.TestCase):
    def inspect(self, body, header=""):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "manuscript.docx"
        parts = fixture_parts()
        document = parts["word/document.xml"]
        begin = document.index("<w:body>") + len("<w:body>")
        end = document.index("<w:sectPr>")
        parts["word/document.xml"] = document[:begin] + body + document[end:]
        parts["word/header1.xml"] = f'<w:hdr xmlns:w="{W}">{header}</w:hdr>'
        write_docx(path, parts)
        digest = hashlib.sha256(path.read_bytes()).digest()
        result = inventory(path)  # Invokes inspect_docx.py SOURCE --out PATH and checks exit status.
        self.assertEqual(digest, hashlib.sha256(path.read_bytes()).digest())
        return result["parts"]

    def test_markers_across_runs_in_table_inline_math_and_header(self):
        body = ("<w:p>" + runs("前缀 ", "$v", "_i$") + "</w:p>"
                + "<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:tc><w:p>"
                + runs("待排 ", "{{custom", ":A-7}}") + "</w:p></w:tc></w:tr></w:tbl>"
                + "<w:p>" + runs("式中 ") + "<m:oMath>"
                + math_run("\\fr") + math_run("ac") + "</m:oMath></w:p>")
        result = self.inspect(body, paragraph(r"速度 \sigma"))
        main = result["word/document.xml"]["source_review"]
        self.assertEqual(main["candidate_count"], 3)
        self.assertEqual([(item["paragraph"], item["character"], item["kind"], item["snippet"])
                          for item in main["examples"]], [
            (1, 4, "inline_math", "前缀 $v_i$"),
            (2, 4, "template_marker", "待排 {{custom:A-7}}"),
            (3, 4, "tex_command", r"式中 \frac"),
        ])
        self.assertEqual(result["word/header1.xml"]["source_review"]["candidate_count"], 1)

    def test_native_fraction_currency_and_nonvisible_sources(self):
        fraction = ("<m:oMath><m:f><m:num>" + math_run("1") + "</m:num><m:den>"
                    + math_run("2") + "</m:den></m:f></m:oMath>")
        body = (r"<w:p>" + fraction + "</w:p>"
                + paragraph("Cost $10.00, $20.00 and US$30.00–US$40.00.")
                + '<w:p><w:del w:id="1" w:author="A"><w:r><w:delText>\\sigma</w:delText></w:r></w:del>'
                + '<w:moveFrom w:id="2" w:author="A">' + runs("{{removed}}") + '</w:moveFrom></w:p>'
                + '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
                + '<w:r><w:instrText> DOCPROPERTY "{{hidden}}" </w:instrText></w:r>'
                + '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + runs("ordinary result")
                + '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
                + '<w:p><w:fldSimple w:instr="REF {{hidden}}">' + runs("shown") + "</w:fldSimple></w:p>"
                + "<w:p>" + runs("\\fr") + "<w:r><w:br/></w:r>" + runs("ac") + "</w:p>")
        report = self.inspect(body)["word/document.xml"]
        self.assertEqual(report["source_review"], {"candidate_count": 0, "examples": []})
        self.assertEqual(len(report["equations_in_xml_order"]), 1)
        self.assertEqual(report["object_counts"]["w:del"], 1)

    def test_caps_examples_per_story_and_keeps_candidate_total(self):
        body = "".join(paragraph(f"Code sample {{{{var_{index}}}}}") for index in range(25))
        scanned = self.inspect(body, paragraph("{{keep}}"))["word/document.xml"]["source_review"]
        self.assertEqual(scanned["candidate_count"], 25)
        self.assertEqual([entry["paragraph"] for entry in scanned["examples"]], list(range(1, 21)))


if __name__ == "__main__":
    unittest.main()

