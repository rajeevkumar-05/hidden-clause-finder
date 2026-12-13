"""Run:  python -m unittest discover tests"""
import json
import unittest

from trapgraph.chunker import load_pack
from trapgraph.extract import LLMBackend, Usage, llm_extract
from trapgraph.graph import TrapGraph
from trapgraph.pipeline import DEFAULT_PACK, run_audit
from trapgraph.redline import GateClosed, build_redline
from trapgraph.schema import validate_clauses


class StubBackend(LLMBackend):
    """Plays back canned model replies, so the retry logic is tested without a model."""
    name = "stub"

    def __init__(self, replies):
        super().__init__("stub")
        self.replies = list(replies)
        self.seen = []

    def chat(self, messages):
        self.seen.append(messages)
        return self.replies.pop(0), 100, 50


class TestHybrid(unittest.TestCase):
    def test_rules_fill_gaps_and_are_tagged(self):
        from trapgraph.extract import merge_hybrid
        model = [{"section": "6.1", "category": "SUBPROCESSOR", "stance": "NOTICE_PERIOD"},
                 {"section": "5", "category": "AI_TRAINING", "stance": "PERMITTED"}]
        rules = [{"section": "5", "category": "AI_TRAINING", "stance": "PERMITTED"},
                 {"section": "6.1", "category": "DATA_RESIDENCY", "stance": "NON_EU_TRANSFER"}]
        merged, added = merge_hybrid(model, rules)
        self.assertEqual(added, 1)
        self.assertEqual([c["source"] for c in merged], ["model", "model+rules", "rules"])


class TestGrounding(unittest.TestCase):
    sections = {"5.2": "Stratocast replicates encrypted snapshots of Customer Data to Ashburn, Virginia, United States."}

    def test_invented_quote_rejected(self):
        ok, errs = validate_clauses({"clauses": [{"section": "5.2", "category": "DATA_RESIDENCY",
                                                  "stance": "NON_EU_TRANSFER",
                                                  "verbatim_quote": "Data may be sent to the United States at any time."}]},
                                    self.sections)
        self.assertEqual(ok, [])
        self.assertIn("not an exact substring", errs[0])

    def test_bad_stance_and_section_rejected(self):
        _, errs = validate_clauses({"clauses": [
            {"section": "9.9", "category": "DATA_RESIDENCY", "stance": "NON_EU_TRANSFER", "verbatim_quote": "x" * 20},
            {"section": "5.2", "category": "DATA_RESIDENCY", "stance": "MAYBE", "verbatim_quote": "x" * 20}]},
            self.sections)
        self.assertEqual(len(errs), 2)


class TestLLMRetry(unittest.TestCase):
    def test_retry_fixes_bad_quote(self):
        doc = next(d for d in load_pack(DEFAULT_PACK) if d.id == "vendor_stratocast")
        bad = {"clauses": [{"section": "5.2", "category": "DATA_RESIDENCY", "stance": "NON_EU_TRANSFER",
                            "verbatim_quote": "Stratocast copies data to the USA for backups."}]}
        good = {"clauses": [{"section": "5.2", "category": "DATA_RESIDENCY", "stance": "NON_EU_TRANSFER",
                             "verbatim_quote": "Stratocast replicates encrypted snapshots of Customer Data to its secondary facility in Ashburn, Virginia, United States"}]}
        backend = StubBackend(["<think>hmm</think>" + json.dumps(bad), json.dumps(good)])
        usage = Usage("stub", "stub")
        clauses = llm_extract(doc, backend, usage)
        self.assertEqual(len(clauses), 1)
        self.assertEqual(usage.calls, 2)
        self.assertEqual(usage.retries, 1)
        self.assertIn("word for word", backend.seen[1][-1]["content"])


class TestAuditAndGate(unittest.TestCase):
    def setUp(self):
        self.g = TrapGraph(":memory:")
        run_audit(self.g, extractor="rules")

    def tearDown(self):
        self.g.close()

    def test_planted_traps_found(self):
        rules = sorted(f["rule"] for f in self.g.findings())
        self.assertEqual(rules.count("AI_TRAINING_CHAIN"), 2)
        self.assertEqual(rules.count("DATA_RESIDENCY_CONFLICT"), 2)
        self.assertIn("AUTO_RENEWAL_LOCKIN", rules)
        self.assertIn("IP_OWNERSHIP_CONFLICT", rules)
        self.assertIn("SUBPROCESSOR_NOTICE_GAP", rules)

    def test_multi_hop_chain(self):
        f = next(f for f in self.g.findings() if f["rule"] == "AI_TRAINING_CHAIN" and f["vendor"].startswith("Quillnote"))
        self.assertIn("Meridian Model Labs Inc.", f["chain"])
        self.assertEqual(f["chain"][0], "Halden Retail Group GmbH")

    def test_gate_rationale_override_and_redline(self):
        with self.assertRaises(GateClosed):
            build_redline(self.g)
        fp = next(f for f in self.g.findings() if f["vendor"].startswith("Canvasly") and f["rule"] == "AI_TRAINING_CHAIN")
        with self.assertRaises(ValueError):
            self.g.decide(fp["id"], "reject", "no")
        self.g.decide(fp["id"], "reject", "Aggregated usage statistics only, not customer content.")
        for f in self.g.findings():
            if f["status"] == "PENDING_REVIEW":
                self.g.decide(f["id"], "redline")
        # money clauses no rule covered must be read and confirmed too
        self.assertTrue(self.g.money_sections())
        with self.assertRaises(GateClosed):
            build_redline(self.g)
        with self.assertRaises(ValueError):
            self.g.ack_money_sections("ok")
        self.g.ack_money_sections("Read Stratocast section 2: standard fees, nothing hidden.")
        draft = build_redline(self.g)
        self.assertNotIn("aggregated, de-identified usage statistics (such", draft.split("## Not included")[0])
        self.assertIn("DRAFT - NOT SENT", draft)
        # rejection is remembered across a fresh audit
        run_audit(self.g, extractor="rules")
        again = next(f for f in self.g.findings() if f["vendor"].startswith("Canvasly") and f["rule"] == "AI_TRAINING_CHAIN")
        self.assertEqual(again["status"], "HUMAN_OVERRIDDEN")

    def test_posture_controls_findings(self):
        run_audit(self.g, extractor="rules", posture={"max_auto_renew_eur": 20000, "max_notice_days": 90,
                                                      "forbid_ai_training": False})
        rules = {f["rule"] for f in self.g.findings()}
        self.assertNotIn("AUTO_RENEWAL_LOCKIN", rules)
        self.assertNotIn("AI_TRAINING_CHAIN", rules)


if __name__ == "__main__":
    unittest.main()
