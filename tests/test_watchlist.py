"""The founder's watchlist and the money-clause safety net.  Run:  python -m unittest discover tests"""
import json
import tempfile
import unittest
from pathlib import Path

from trapgraph.chunker import load_pack
from trapgraph.extract import LLMBackend, Usage, llm_extract
from trapgraph.graph import TrapGraph
from trapgraph.pipeline import run_audit
from trapgraph.redline import GateClosed, build_redline
from trapgraph.schema import validate_clauses
from trapgraph.watchlist import STARTER, phrase_regex

VENDOR = """Acme Analytics - Terms
This agreement is between Lumora Analytics SAS and Acme Analytics Inc.
3.1 Suspension. Acme may suspend the service at any time without notice if an invoice is disputed.
4.2 Fees. Fees paid are non-refundable.
6 Exit. Customer may download its data on request.
"""
CLIENT = """Client agreement between Lumora Analytics SAS and Halden GmbH.
7.1 Data Residency
All data is stored and processed in the European Union.
"""


class TestPhrases(unittest.TestCase):
    def test_gaps_case_and_punctuation(self):
        rx = phrase_regex("may suspend ... without notice")
        self.assertTrue(rx.search("Acme MAY suspend the service at any time without  notice."))
        self.assertFalse(rx.search("Acme may not suspend; notice is always given."))
        self.assertTrue(phrase_regex("non-refundable").search("Fees are Non-Refundable."))
        self.assertFalse(phrase_regex("refundable").search("Fees are non-refundable."))   # whole words only

    def test_starter_phrases_compile(self):
        for phrase, sev, why in STARTER:
            phrase_regex(phrase)


class TestWatchlistInAudits(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        Path(self.dir.name, "Acme_Terms.txt").write_text(VENDOR, encoding="utf-8")
        Path(self.dir.name, "Client_MSA.txt").write_text(CLIENT, encoding="utf-8")
        self.g = TrapGraph(":memory:")

    def tearDown(self):
        self.g.close()
        self.dir.cleanup()

    def audit(self):
        return run_audit(self.g, self.dir.name, extractor="rules")

    def test_founder_phrase_becomes_a_finding_and_survives_audits(self):
        with self.assertRaises(ValueError):
            self.g.add_watch("may suspend ... without notice", "HIGH", "short")      # reason required
        wid = self.g.add_watch("may suspend ... without notice", "HIGH",
                               "Our CRM was suspended for a week over a disputed invoice.")
        self.audit()
        hits = [f for f in self.g.findings() if f["rule"] == "WATCHLIST_HIT"]
        sus = next(f for f in hits if "suspend" in f["title"])
        self.assertEqual(sus["severity"], "HIGH")
        self.assertIn("disputed invoice", sus["summary"])
        self.assertEqual(sus["clauses"][0]["section"], "3.1")
        self.assertEqual(sus["clauses"][0]["source"], "watchlist")
        self.assertTrue(any("non-refundable" in f["title"] for f in hits))          # starter list too
        self.audit()                                                                  # a new audit keeps it
        self.assertIn(wid, {w["id"] for w in self.g.watchlist()})
        self.assertEqual(next(w for w in self.g.watchlist() if w["id"] == wid)["hits"], 1)

    def test_rejections_are_counted_and_deleted_starters_stay_deleted(self):
        self.audit()
        f = next(f for f in self.g.findings() if "non-refundable" in f["title"])
        self.g.decide(f["id"], "reject", "Monthly plan, so nothing is paid in advance.")
        w = next(w for w in self.g.watchlist() if w["phrase"] == "non-refundable")
        self.assertEqual(w["rejected"], 1)
        self.g.decide(f["id"], "redline")                                             # changed my mind
        self.assertEqual(next(x for x in self.g.watchlist() if x["id"] == w["id"])["rejected"], 0)
        self.g.delete_watch(w["id"])
        self.audit()
        self.assertNotIn("non-refundable", {x["phrase"] for x in self.g.watchlist()})
        self.assertFalse(any("non-refundable" in f["title"] for f in self.g.findings()))

    def test_money_sections_must_be_read_before_the_redline(self):
        self.audit()
        money = self.g.money_sections()
        self.assertIn("3.1", {m["section"] for m in money})        # suspension over an invoice, no rule covers it
        self.assertNotIn("6", {m["section"] for m in money})       # no money words
        for f in self.g.findings():
            self.g.decide(f["id"], "redline")
        with self.assertRaises(GateClosed):
            build_redline(self.g)
        self.g.ack_money_sections("Read 3.1: suspension risk accepted for now.")
        self.assertIn("DRAFT - NOT SENT", build_redline(self.g))

    def test_health_lists_what_is_missing(self):
        Path(self.dir.name, "broken.docx").write_bytes(b"not a zip")
        report = self.audit()
        self.assertTrue(any("broken.docx" in h for h in report["health"]))
        self.assertTrue(any("offline keyword rules" in h for h in report["health"]))


class TestRewordedByModel(unittest.TestCase):
    def test_model_can_report_a_reworded_match(self):
        sections = {"3.1": "Acme may interrupt access to the platform at its discretion when payment is contested."}
        payload = {"clauses": [{"section": "3.1", "category": "WATCHLIST", "stance": "FLAGGED", "watch_item": 1,
                                "verbatim_quote": "Acme may interrupt access to the platform at its discretion"}]}
        ok, errs = validate_clauses(payload, sections, watch_items=1)
        self.assertEqual((len(ok), errs), (1, []))
        _, errs = validate_clauses(payload, sections)                       # no watchlist: not allowed
        self.assertTrue(errs)
        payload["clauses"][0]["watch_item"] = 7
        _, errs = validate_clauses(payload, sections, watch_items=1)         # unknown item number
        self.assertIn("watch_item", errs[0])

    def test_watch_item_becomes_watch_id_and_prompt_lists_phrases(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "Acme_Terms.txt").write_text(VENDOR, encoding="utf-8")
            doc = load_pack(d)[0]
        watch = [{"id": "W-1", "phrase": "may suspend ... without notice", "why": "We lost a week of sales."}]

        class Stub(LLMBackend):
            name = "stub"

            def __init__(self):
                super().__init__("stub")
                self.system = ""

            def chat(self, messages):
                self.system = messages[0]["content"]
                return json.dumps({"clauses": [{"section": "3.1", "category": "WATCHLIST", "stance": "FLAGGED",
                                                "watch_item": 1, "verbatim_quote":
                                                "Acme may suspend the service at any time without notice"}]}), 1, 1

        stub = Stub()
        out = llm_extract(doc, stub, Usage("stub", "stub"), watch)
        self.assertEqual(out[0]["watch_id"], "W-1")
        self.assertIn("We lost a week of sales.", stub.system)


class TestNumbersMustBeInTheQuote(unittest.TestCase):
    """A real model read 'EUR 12,000 per year' as 144,000: every figure must be written in its quote."""

    def test_wrong_figures_are_corrected_or_removed(self):
        from trapgraph.schema import ground_numbers
        c = {"section": "3.1", "verbatim_quote": "The Growth Plan costs EUR 12,000 per year, payable annually.",
             "amount_eur": 144000.0, "notice_days": None, "term_months": None, "percent": None}
        self.assertEqual(len(ground_numbers(c)), 1)
        self.assertEqual(c["amount_eur"], 12000.0)
        monthly = {"section": "2", "verbatim_quote": "Seats cost EUR 49 per month each.", "amount_eur": 588.0,
                   "notice_days": None, "term_months": None, "percent": None}
        self.assertEqual(ground_numbers(monthly), [])                 # 12 x a monthly price is allowed
        days = {"section": "6.1", "verbatim_quote": "Quillnote uses the following sub-processors: Meridian Labs.",
                "amount_eur": None, "notice_days": 10, "term_months": None, "percent": None}
        ground_numbers(days)
        self.assertIsNone(days["notice_days"])                         # no number in the quote: removed
        words = {"section": "5", "verbatim_quote": "We give thirty (30) days' notice of new sub-processors.",
                 "amount_eur": None, "notice_days": 30, "term_months": None, "percent": None}
        self.assertEqual(ground_numbers(words), [])

    def test_model_is_told_and_clause_is_kept(self):
        sections = {"3.1": "The Growth Plan costs EUR 12,000 per year, payable annually in advance."}
        ok, errs = validate_clauses({"clauses": [{"section": "3.1", "category": "FEES", "stance": "RECURRING_FEE",
                                                  "amount_eur": 144000, "verbatim_quote":
                                                  "The Growth Plan costs EUR 12,000 per year"}]}, sections)
        self.assertEqual(ok[0]["amount_eur"], 12000.0)
        self.assertIn("not a number written in the quote", errs[0])


class TestRealDpaNoise(unittest.TestCase):
    """A real DPA produced 14 'data leaves the EU' cards for one vendor, half without any evidence."""

    def test_transfer_needs_evidence_in_the_quote(self):
        from trapgraph.schema import transfer_evidence
        self.assertEqual(transfer_evidence("We require HTTPS encryption on all login interfaces."), 0)
        self.assertEqual(transfer_evidence("We certify we Process California Personal Information as a Service Provider."), 0)
        self.assertEqual(transfer_evidence("Backups are copied to Ashburn, Virginia, United States."), 3)
        self.assertEqual(transfer_evidence("We may Process Customer Personal Data on a global basis."), 2)
        sections = {"3": "In-transit: We require HTTPS encryption on all login interfaces."}
        ok, errs = validate_clauses({"clauses": [{"section": "3", "category": "DATA_RESIDENCY",
                                                  "stance": "NON_EU_TRANSFER", "verbatim_quote":
                                                  "We require HTTPS encryption on all login interfaces"}]}, sections)
        self.assertEqual(ok, [])
        self.assertIn("needs a quote that shows data leaving the EU", errs[0])

    def test_one_finding_per_vendor_with_supporting_clauses(self):
        vendor = ("Acme Hosting DPA between Lumora Analytics SAS and Acme Hosting Inc.\n"
                  "4.1 Location\nCustomer data is processed in data centres in Oregon, United States.\n"
                  "4.2 Backups\nBackups are stored in Virginia, United States.\n")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "Acme_DPA.txt").write_text(vendor, encoding="utf-8")
            Path(d, "Client_MSA.txt").write_text(CLIENT, encoding="utf-8")
            with TrapGraph(":memory:") as g:
                run_audit(g, d, extractor="rules")
                res = [f for f in g.findings() if f["rule"] == "DATA_RESIDENCY_CONFLICT"]
        self.assertEqual(len(res), 1)
        roles = sorted((c["role"], c["section"]) for c in res[0]["clauses"] if c["role"] != "promise")
        self.assertEqual(roles, [("context", "4.2"), ("vendor", "4.1")])
        self.assertIn("1 more clause", res[0]["detail"])


if __name__ == "__main__":
    unittest.main()
