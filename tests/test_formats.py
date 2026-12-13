"""Real-world inputs: pasted plain text, saved web pages, Word files, scanned PDFs, founder tags.
Run:  python -m unittest discover tests"""
import tempfile
import unittest
import zipfile
from pathlib import Path

from trapgraph.chunker import (load_pack, read_tags, save_tags, scan_folder, split_sections)
from trapgraph.extract import rules_extract

PLAIN = """STRATOCAST CLOUD - HOSTING TERMS
This agreement is between Lumora Analytics SAS and Stratocast Cloud BV.

5. DATA LOCATION
5.1 Primary Hosting
Customer Data is hosted in Frankfurt, Germany.
5.2 Backups. Stratocast replicates encrypted snapshots of Customer Data to its secondary facility in Ashburn, Virginia, United States.
Section 9 - Term
This agreement renews automatically for successive 12-month periods unless cancelled 90 days before renewal.
"""

HTML = """<html><head><title>Stratocast DPA</title><style>.x{}</style></head><body>
<nav><a href="/">Home</a> Pricing Login</nav>
<main><h1>Stratocast Data Processing Addendum</h1>
<h2>5.2 Backups</h2><p>Stratocast replicates encrypted snapshots of Customer Data to its secondary
facility in Ashburn, Virginia, United States.</p>
<h2>6.1 Sub-processors</h2><p>Stratocast may engage sub-processors &amp; will give 10 days' notice.</p></main>
<footer>(c) Stratocast Cloud BV - Cookie settings</footer><script>track()</script></body></html>"""


def make_docx(path: Path, paras: list[tuple[str, str]]):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(
        f'<w:p>{f"<w:pPr><w:pStyle w:val=\"{style}\"/></w:pPr>" if style else ""}<w:r><w:t>{text}</w:t></w:r></w:p>'
        for style, text in paras)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {w}><w:body>{body}</w:body></w:document>')


class TestPlainHeadings(unittest.TestCase):
    def test_numbered_lines_become_sections(self):
        secs = {s.section: s for s in split_sections(PLAIN)}
        self.assertIn("5.1", secs)
        self.assertEqual(secs["5.1"].heading, "Primary Hosting")
        self.assertEqual(secs["5.2"].heading, "Backups")
        self.assertIn("Ashburn, Virginia, United States", secs["5.2"].text)   # clause text on the heading line is kept
        self.assertIn("9", secs)
        self.assertEqual(secs["9"].heading, "Term")

    def test_markdown_documents_ignore_plain_numbers(self):
        secs = split_sections("# 1. Scope\n1. first item\n2. second item\n# 2. Fees\nEUR 100.")
        self.assertEqual([s.section for s in secs], ["1", "2"])

    def test_rules_reader_finds_trap_in_plain_text(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "stratocast.txt").write_text(PLAIN, encoding="utf-8")
            doc = load_pack(d)[0]
        self.assertEqual(doc.counterparty, "Stratocast Cloud BV")       # guessed from "between X and Y"
        self.assertEqual(doc.role, "VENDOR")
        cats = {(c["section"], c["stance"]) for c in rules_extract(doc)}
        self.assertIn(("5.2", "NON_EU_TRANSFER"), cats)


class TestFormats(unittest.TestCase):
    def test_saved_web_page(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "dpa.html").write_text(HTML, encoding="utf-8")
            doc = load_pack(d)[0]
        secs = {s.section: s.text for s in doc.sections}
        self.assertEqual(doc.name, "Stratocast DPA")
        self.assertIn("United States", secs["5.2"])
        self.assertIn("sub-processors & will give 10 days' notice", secs["6.1"])
        all_text = " ".join(secs.values())
        self.assertNotIn("Pricing", all_text)        # navigation dropped
        self.assertNotIn("Cookie", all_text)         # footer dropped
        self.assertNotIn("track()", all_text)

    def test_word_file(self):
        with tempfile.TemporaryDirectory() as d:
            make_docx(Path(d, "terms.docx"), [("Title", "Pipeloop Terms"), ("Heading2", "3.1 Renewal"),
                                              ("", "The subscription renews automatically every 12 months."),
                                              ("Heading2", "5.1 Data"), ("", "Data is stored in Ireland.")])
            doc = load_pack(d)[0]
        self.assertEqual({s.section for s in doc.sections}, {"3.1", "5.1"})

    def test_broken_or_empty_files_are_reported_not_fatal(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "ok.txt").write_text(PLAIN, encoding="utf-8")
            Path(d, "broken.docx").write_bytes(b"not a zip")
            Path(d, "empty.txt").write_text("   ", encoding="utf-8")
            skipped = []
            docs = load_pack(d, skipped)
            self.assertEqual(len(docs), 1)
            self.assertEqual({f for f, _ in skipped}, {"broken.docx", "empty.txt"})
            problems = {f.file: f.problem for f in scan_folder(d)}
            self.assertIn("Re-save it from Word", problems["broken.docx"])


def make_pdf(path: Path, lines: list[str]):
    """A minimal one-page PDF with a real text layer (no extra dependency)."""
    ops = "BT /F1 10 Tf 50 780 Td 12 TL " + " ".join(
        "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(ops)} >>\nstream\n{ops}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("latin-1"))


class TestPdf(unittest.TestCase):
    def test_text_pdf_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            make_pdf(Path(d, "Stratocast_DPA.pdf"), PLAIN.splitlines() + ["Filler text for the page. " * 3] * 12)
            doc = load_pack(d)[0]
        self.assertIn("United States", {s.section: s.text for s in doc.sections}["5.2"])

    def test_scanned_pdf_gets_a_clear_message(self):
        with tempfile.TemporaryDirectory() as d:
            make_pdf(Path(d, "scan.pdf"), [])
            Path(d, "ok.txt").write_text(PLAIN, encoding="utf-8")
            problem = {f.file: f.problem for f in scan_folder(d)}["scan.pdf"]
        self.assertIn("probably a scan", problem)


class TestLongContracts(unittest.TestCase):
    def test_long_contract_is_sent_in_batches_that_fit(self):
        import json
        from trapgraph.chunker import Document, Section
        from trapgraph.extract import BATCH_CHARS, LLMBackend, Usage, batch_sections, llm_extract
        filler = "The parties shall cooperate in good faith on all operational matters. " * 40
        secs = [Section(str(i), f"Clause {i}", filler) for i in range(1, 40)]
        secs.append(Section("40", "Backups", "Snapshots are copied to Ashburn, Virginia, United States."))
        secs.append(Section("41", "Huge annex", (filler + "\n") * 12))    # one section bigger than a batch
        doc = Document("d", "Long DPA", "VENDOR_DPA", False, "Us SAS", "Vendor BV", "VENDOR", "data", "x", secs)
        batches = batch_sections(doc)
        self.assertGreater(len(batches), 5)
        for b in batches:
            self.assertLessEqual(sum(len(t) for _, _, t in b), BATCH_CHARS)
        self.assertGreater(sum(1 for b in batches for no, _, _ in b if no == "41"), 1)

        class Echo(LLMBackend):     # finds the backup clause in whichever batch contains it
            name = "stub"

            def chat(self, messages):
                hit = "[40] Backups" in messages[1]["content"]
                c = [{"section": "40", "category": "DATA_RESIDENCY", "stance": "NON_EU_TRANSFER",
                      "verbatim_quote": "Snapshots are copied to Ashburn, Virginia, United States."}] if hit else []
                return json.dumps({"clauses": c}), 10, 5

        usage = Usage("stub", "stub")
        clauses = llm_extract(doc, Echo("stub"), usage)
        self.assertEqual(usage.calls, len(batches))
        self.assertEqual([c["section"] for c in clauses], ["40"])


class TestRealWorldLessons(unittest.TestCase):
    """Found by auditing a real public vendor DPA web page (13 Dec)."""

    def test_one_page_heading_then_numbered_paragraphs(self):
        filler = "We will process the data with appropriate care and in line with the agreement. " * 12
        body = "<h1>Vendor DPA</h1>" + "".join(
            f"<p>{n} Clause title. {filler}</p>" for n in ("3.1", "3.2", "3.3", "6")) + \
            "<p>6.1 Transfers. We may store Customer Data in Oregon, United States.</p>"
        with tempfile.TemporaryDirectory() as d:
            Path(d, "Vendor_DPA.html").write_text(f"<html><head><title>Vendor DPA</title></head><body><svg><title>"
                                                  f"Logo</title></svg>{body}</body></html>", encoding="utf-8")
            doc = load_pack(d)[0]
        self.assertEqual(doc.name, "Vendor DPA")                      # not the logo's <title>
        self.assertEqual([s.section for s in doc.sections], ["3.1", "3.2", "3.3", "6", "6.1"])

    def test_laws_addresses_and_definitions_are_not_transfers(self):
        from trapgraph.extract import _classify
        for sent in ["We will process California Personal Information only as a Service Provider.",
                     "Address: Two Canal Park, Cambridge, MA 02141, USA. Activities: processing of personal data.",
                     '"Restricted Transfer" means a transfer of Personal Data to the United States.']:
            self.assertIsNone(_classify(sent), sent)
        for sent in ["Snapshots are replicated to its facility in Ashburn, Virginia, United States.",
                     "Meridian Labs Inc. (San Francisco, United States) processes tickets for inference."]:
            self.assertEqual(_classify(sent)[1], "NON_EU_TRANSFER", sent)

    def test_folder_without_tags_uses_one_company_name(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "Client_MSA.txt").write_text("Agreement between Lumora Analytics SAS and Halden GmbH.\n"
                                                 "7.1 Data Residency\nAll data stays in the EU.", encoding="utf-8")
            Path(d, "Acme_DPA.txt").write_text("DPA between Lumora Analytics SAS and Acme Inc.\n"
                                               "4.1 Location\nData is stored in Texas, United States.", encoding="utf-8")
            self.assertEqual({doc.self_party for doc in load_pack(d)}, {"Lumora Analytics SAS"})


class TestTags(unittest.TestCase):
    def test_founder_tags_override_guesses_and_skip(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "stratocast.txt").write_text(PLAIN, encoding="utf-8")
            Path(d, "notes.txt").write_text("1. Meeting notes\nNothing contractual here.", encoding="utf-8")
            save_tags(d, "Lumora Analytics SAS", {
                "stratocast.txt": {"role": "VENDOR", "counterparty": "Stratocast", "data_shared": "all client data"},
                "notes.txt": {"role": "SKIP"}})
            self.assertEqual(read_tags(d)["self"], "Lumora Analytics SAS")
            docs = load_pack(d)
            self.assertEqual(len(docs), 1)
            self.assertEqual((docs[0].counterparty, docs[0].data_shared, docs[0].self_party),
                             ("Stratocast", "all client data", "Lumora Analytics SAS"))
            info = {f.file: f for f in scan_folder(d)}
            self.assertEqual(info["stratocast.txt"].origin, "you")

    def test_client_contract_is_a_promise(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "Client_MSA.txt").write_text("7.1 Data Residency\nAll data stays in the EU.", encoding="utf-8")
            doc = load_pack(d)[0]
        self.assertTrue(doc.is_internal)
        self.assertEqual(doc.counterparty_role, "CLIENT")


if __name__ == "__main__":
    unittest.main()
