"""Tests for the knowledge-intake extractor. Stdlib only, synthetic fixtures (no real data).
Run: python tools/test_intake.py
"""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugins/agentjig/skills/knowledge-intake/scripts"))
import intake  # noqa: E402

M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
PR = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'


def make_xlsx(path: Path, vba=False, doctype=False, utf16=False):
    sheet = (f'<?xml version="1.0"' + (' encoding="UTF-16"' if utf16 else '') + '?>' + ('<!DOCTYPE x [<!ENTITY a "b">]>' if doctype else "") +
             f'<worksheet {M}><dimension ref="A1:D5"/><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
             '<c r="C1" t="inlineStr"><is><t>Due</t></is></c></row>'
             '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>987654</v></c>'
             '<c r="C2"><f t="shared" ref="C2:C5" si="0">A2*$B$1+1</f><v>1</v></c>'
             '<c r="D2"><f>IF(C2&gt;10,"LATE A1",LOG10(C2))</f></c></row>'
             '<row r="3"><c r="C3"><f t="shared" si="0"/></c><c r="D3"><f>IF(C3&gt;10,"LATE A1",LOG10(C3))</f></c></row>'
             '<row r="4"><c r="C4"><f t="shared" si="0"/></c></row>'
             '<row r="5"><c r="C5"><f t="shared" si="0"/></c></row>'
             '</sheetData>'
             '<conditionalFormatting sqref="C2:C5"><cfRule type="expression"><formula>C2&gt;100</formula></cfRule></conditionalFormatting>'
             '<dataValidations><dataValidation type="list" sqref="B2:B5"><formula1>"L1,L2,PK"</formula1></dataValidation></dataValidations>'
             '</worksheet>')
    files = {
        "[Content_Types].xml": "<Types/>",
        "xl/workbook.xml": f'<workbook {M} {R}><sheets><sheet name="Plan" sheetId="1" r:id="rId1"/>'
                           f'<sheet name="Hidden" sheetId="2" state="hidden" r:id="rId2"/></sheets>'
                           f'<definedNames><definedName name="Rate">Plan!$B$1</definedName></definedNames></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships {PR}><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                                      f'<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet.encode("utf-16") if utf16 else sheet,
        "xl/worksheets/_rels/sheet1.xml.rels": f'<Relationships {PR}><Relationship Id="t1" Target="../tables/table1.xml"/></Relationships>',
        "xl/tables/table1.xml": f'<table {M} name="Orders" displayName="Orders" ref="A1:C5"><tableColumns count="2">'
                                f'<tableColumn id="1" name="Order"/><tableColumn id="2" name="Line"/></tableColumns></table>',
        "xl/externalLinks/externalLink1.xml": f'<externalLink {M}/>',
        "xl/connections.xml": f'<connections {M}><connection id="1" name="SAP_Export" type="1" description="ODBC"/></connections>',
        "customXml/item1.xml": '<DataMashup xmlns="http://schemas.microsoft.com/DataMashup">AAAA</DataMashup>',
        "xl/worksheets/sheet2.xml": f'<worksheet {M}><sheetData/></worksheet>',
        "xl/sharedStrings.xml": f'<sst {M}><si><t>Order</t></si><si><t>Line</t></si><si><t>SECRET-ORDER-4711</t></si></sst>',
    }
    if vba:
        files["xl/vbaProject.bin"] = "binary"
    with zipfile.ZipFile(path, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)


def make_docx(path: Path):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    doc = (f'<w:document {w}><w:body>'
           '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Scope</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>Line 2 cannot run allergens after 14:00.</w:t></w:r></w:p>'
           '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Rule</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Type</w:t></w:r></w:p></w:tc></w:tr>'
           '<w:tr><w:tc><w:p><w:r><w:t>No overlap</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Hard</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
           '</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)


def make_pptx(path: Path):
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    slide = lambda t: f'<p:sld xmlns:p="x" {a}><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:sld>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ppt/slides/slide10.xml", slide("Tenth"))
        z.writestr("ppt/slides/slide2.xml", slide("Second"))
        z.writestr("ppt/slides/_rels/slide2.xml.rels",
                   f'<Relationships {PR}><Relationship Id="r1" Target="../notesSlides/notesSlide1.xml"/></Relationships>')
        z.writestr("ppt/notesSlides/notesSlide1.xml", slide("Speaker note here"))


VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
<v Jane Doe>We schedule bottling first.</v>

00:00:04.500 --> 00:00:06.000
<v Jane Doe>Then packing.</v>

00:01:10.000 --> 00:01:12.000
<v John Roe>Line 3 is down Tuesdays.</v>

00:02:00.000 --> 00:02:03.000
<v Jane Doe>Can we move it?</v> <v John Roe>Agreed.</v>

00:02:05.000 --> 00:02:06.000
Line 3: down again tomorrow
"""
SRT = """1
00:00:02,000 --> 00:00:03,000
Alex Poe: Changeover takes 45 minutes.
"""
BAS = """Attribute VB_Name = "Module1"
Public Sub BuildPlan()
End Sub
Private Function Rate(x)
End Function
"""


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name) / "src"
        self.out = Path(self.tmp.name) / "out"
        (self.src / "meetings").mkdir(parents=True)
        make_xlsx(self.src / "plan.xlsm", vba=True)
        make_docx(self.src / "notes.docx")
        make_pptx(self.src / "deck.pptx")
        (self.src / "meetings" / "kickoff.vtt").write_text(VTT, encoding="utf-8")
        (self.src / "meetings" / "kickoff.mp4").write_bytes(b"\x00")
        (self.src / "rules.srt").write_text(SRT, encoding="utf-8")
        (self.src / "Module1.bas").write_text(BAS, encoding="utf-8")
        (self.src / "orders.csv").write_text("Order,Qty\n4711,10\n4712,20\n", encoding="utf-8")
        (self.src / "~$plan.xlsm").write_text("lock", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_intake(self, **kw):
        return intake.run(self.src, self.out, kw.get("smap", {}), kw.get("keep", False), 50, kw.get("force", False))

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def test_formula_normalization_literal(self):
        self.assertEqual(intake.normalize_formula("A2*$B$1+1", "C2"), "R[0]C[-2]*R1C2+1")
        self.assertEqual(intake.normalize_formula("A3*$B$1+1", "C3"), "R[0]C[-2]*R1C2+1")
        self.assertEqual(intake.normalize_formula('IF(C2>10,"LATE A1",LOG10(C2))', "D2"),
                         'IF(R[0]C[-1]>10,"LATE A1",LOG10(R[0]C[-1]))')
        self.assertEqual(intake.normalize_formula("Plan!$A1:B$2", "A1"), "Plan!R[0]C1:R2C[1]")

    def test_excel_inventory(self):
        m = self.run_intake()
        e = m["files"]["plan.xlsm"]
        self.assertEqual(e["kind"], "excel")
        md = self.read("plan.xlsm.md")
        self.assertIn("VBA project: YES", md)
        self.assertIn("Formula cells: 6", md)               # 4 shared + 2 plain
        self.assertIn("Unique formula patterns: 2", md)
        self.assertIn("| 1 | 4 | C2 | `R[0]C[-2]*R1C2+1` |", md)  # shared group counted as 4 cells
        self.assertIn("`A1` Order", md)
        self.assertIn("`C1` Due", md)
        self.assertIn('"L1,L2,PK"', md)
        self.assertIn("R[0]C[-2]>100".replace("R[0]C[-2]", "C2"), md)  # cond. formatting kept verbatim
        self.assertIn("## Sheet: Hidden (hidden)", md)      # absolute rel target resolved
        self.assertIn("| Rate | workbook | Plan!$B$1 |", md)

    def test_sheet_names_and_quotes_preserved(self):
        self.assertEqual(intake.normalize_formula("'WK12'!B5", "C2"), "'WK12'!R[3]C[-1]")
        self.assertEqual(intake.normalize_formula("'WK12'!B5", "C3"), "'WK12'!R[2]C[-1]")
        self.assertEqual(intake.normalize_formula("WK12!B5", "C2"), "WK12!R[3]C[-1]")
        self.assertEqual(intake.normalize_formula("'Q1 Plan'!A1&\"A1\"", "A1"), "'Q1 Plan'!R[0]C[0]&\"A1\"")

    def test_no_data_rows_tables_links_connections(self):
        self.run_intake()
        md = self.read("plan.xlsm.md")
        self.assertNotIn("987654", md)
        self.assertNotIn("SECRET-ORDER-4711", md)
        self.assertIn("Table `Orders` A1:C5: Order, Line", md)
        self.assertIn("External links: 1", md)
        self.assertIn("| SAP_Export | 1 | ODBC |", md)
        self.assertIn("Power Query: YES", md)

    def test_utf16_doctype_rejected(self):
        make_xlsx(self.src / "evil16.xlsx", doctype=True, utf16=True)
        m = self.run_intake()
        self.assertEqual(m["files"]["evil16.xlsx"]["kind"], "error")
        self.assertIn("DTD", m["files"]["evil16.xlsx"]["status"])

    def test_size_caps(self):
        old = intake.MAX_UNZIPPED
        try:
            intake.MAX_UNZIPPED = 100
            m = self.run_intake()
            self.assertIn("zip bomb", m["files"]["plan.xlsm"]["status"])
        finally:
            intake.MAX_UNZIPPED = old
        old = intake.MAX_BYTES
        try:
            intake.MAX_BYTES = 10
            m = self.run_intake(force=True)
            self.assertEqual(m["files"]["Module1.bas"]["kind"], "too-large")
        finally:
            intake.MAX_BYTES = old

    def test_docx_transcript_warns_names_kept(self):
        w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        paras = "".join(f'<w:p><w:r><w:t>{t}</w:t></w:r></w:p>' for t in
                        ["Jane Doe   0:03", "Hello.", "John Roe   0:10", "Hi.", "Jane Doe   0:15", "Bye."])
        with zipfile.ZipFile(self.src / "standup.docx", "w") as z:
            z.writestr("word/document.xml", f'<w:document {w}><w:body>{paras}</w:body></w:document>')
        m = self.run_intake()
        self.assertIn("names kept", m["files"]["standup.docx"]["summary"])
        self.assertIn("NOT pseudonymized", self.read("standup.docx.md"))

    def test_doctype_rejected(self):
        make_xlsx(self.src / "evil.xlsx", doctype=True)
        m = self.run_intake()
        self.assertEqual(m["files"]["evil.xlsx"]["kind"], "error")
        self.assertIn("DTD", m["files"]["evil.xlsx"]["status"])

    def test_transcripts_pseudonymized_and_merged(self):
        self.run_intake()
        md = self.read("meetings/kickoff.vtt.md")
        self.assertNotIn("Jane", md)
        self.assertIn("[00:00:01] **Speaker 1**: We schedule bottling first. Then packing.", md)
        self.assertIn("[00:01:10] **Speaker 2**: Line 3 is down Tuesdays.", md)
        self.assertIn("[00:02:00] **Speaker 1**: Can we move it?", md)
        self.assertIn("[00:02:00] **Speaker 2**: Agreed.", md)               # second voice in one cue kept
        self.assertIn("[00:02:05] **Unknown**: Line 3: down again tomorrow", md)  # not a speaker
        smap = json.loads(self.read(".speaker-map.local.json"))
        self.assertEqual(smap["Jane Doe"], "Speaker 1")
        srt = self.read("rules.srt.md")
        self.assertIn("[00:00:02] **Speaker 3**: Changeover takes 45 minutes.", srt)

    def test_speaker_map_and_keep_names(self):
        self.run_intake(smap={"Jane Doe": "Domain owner"})
        self.assertIn("**Domain owner**: We schedule", self.read("meetings/kickoff.vtt.md"))
        self.run_intake(keep=True, force=True)
        self.assertIn("**Jane Doe**", self.read("meetings/kickoff.vtt.md"))

    def test_docx_pptx_vba_csv_media(self):
        m = self.run_intake()
        d = self.read("notes.docx.md")
        self.assertIn("## Scope", d)
        self.assertIn("| No overlap | Hard |", d)
        p = self.read("deck.pptx.md")
        self.assertLess(p.index("Slide 2"), p.index("Slide 10"))
        self.assertIn("Notes: Speaker note here", p)
        v = self.read("Module1.bas.md")
        self.assertIn("Private Function Rate(x)", v)                        # source included
        self.assertIn("| 2 | Sub | BuildPlan |", v)
        self.assertIn("| 4 | Function | Rate |", v)
        c = self.read("orders.csv.md")
        self.assertIn("Data rows: 2", c)
        self.assertNotIn("4711", c)
        self.assertIn("transcript found: kickoff.vtt", m["files"]["meetings/kickoff.mp4"]["status"])
        self.assertNotIn("~$plan.xlsm", m["files"])

    def test_incremental_and_removed(self):
        self.run_intake()
        target = self.out / "notes.docx.md"
        target.write_text("sentinel", encoding="utf-8")
        self.run_intake()                                     # unchanged source: skipped
        self.assertEqual(target.read_text(encoding="utf-8"), "sentinel")
        (self.src / "notes.docx").unlink()
        m = self.run_intake()
        self.assertEqual(m["files"]["notes.docx"]["status"], "source removed")
        make_docx(self.src / "notes.docx")                                    # restored
        m = self.run_intake()
        self.assertEqual(m["files"]["notes.docx"]["status"], "ok")
        (self.out / "deck.pptx.md").unlink()                                  # output deleted
        self.run_intake()
        self.assertTrue((self.out / "deck.pptx.md").exists())

    def test_out_inside_src_refused(self):
        with self.assertRaises(SystemExit):
            intake.run(self.src, self.src / "out", {}, False, 50, False)

    def test_sources_never_modified(self):
        before = {p: p.read_bytes() for p in self.src.rglob("*") if p.is_file()}
        self.run_intake()
        after = {p: p.read_bytes() for p in self.src.rglob("*") if p.is_file()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=1)
