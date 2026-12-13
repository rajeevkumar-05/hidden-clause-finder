"""'In plain words' summaries: checked against the contract, hidden when they state anything it does not say.
Run:  python -m unittest discover tests"""
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from trapgraph import explain
from trapgraph.explain import check_plain, explain_all, explain_finding, source_text
from trapgraph.extract import LLMBackend, Usage
from trapgraph.graph import TrapGraph
from trapgraph.pipeline import DEFAULT_PACK, run_audit

SOURCE = ('Contract: Pipeloop_Terms.md\nClause §4.1: "The subscription renews automatically for successive '
          '12-month terms at EUR 1,090 per month unless cancelled ninety (90) days before renewal."')


class Scripted(LLMBackend):
    """A fake model that gives the scripted answers in order."""
    name = "fake"

    def __init__(self, *answers):
        super().__init__("fake-model")
        self.answers = list(answers)
        self.prompts = []

    def available(self):
        return True

    def chat(self, messages):
        self.prompts.append(messages)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a, 100, 20


def finding(fid="F-01"):
    return {"id": fid, "clauses": [
        {"role": "promise", "doc": "Client.md", "section": "7.1", "quote": "Data stays in the EU.", "full": ""},
        {"role": "vendor", "doc": "Pipeloop_Terms.md", "section": "4.1", "full": "",
         "quote": "The subscription renews automatically for successive 12-month terms at EUR 1,090 per month "
                  "unless cancelled ninety (90) days before renewal."}]}


class TestCheck(unittest.TestCase):
    def test_faithful_summary_passes(self):
        self.assertIsNone(check_plain("Unless you cancel 90 days before, you pay EUR 1,090 a month for another "
                                      "12 months, about EUR 13,080 a year. It lets us plan.", SOURCE))

    def test_invented_figure_is_caught(self):
        self.assertIn("144,000", check_plain("You would owe EUR 144,000 a year.", SOURCE))
        self.assertIn("30", check_plain("You must cancel 30 days ahead.", SOURCE))

    def test_invented_place_is_caught(self):
        self.assertIn("United States", check_plain("Your data may be stored in the United States.", SOURCE))
        self.assertIn("US", check_plain("Your data may go to the US.", SOURCE))
        self.assertIsNone(check_plain("The vendor can bill us again unless we cancel.", SOURCE))   # pronoun

    def test_reassurance_is_rejected(self):
        self.assertIn("reassured", check_plain("This helps keep your business running during issues.", SOURCE))
        self.assertIn("reassured", check_plain("This clause is harmless.", SOURCE))

    def test_founder_side_is_named(self):
        src = source_text({**finding(), "vendor": "Pipeloop"}, us="Lumora Analytics SAS")
        self.assertIn('("you"): Lumora Analytics SAS. The other party: Pipeloop', src)

    def test_empty_or_long_is_rejected(self):
        self.assertIsNotNone(check_plain("  ", SOURCE))
        self.assertIsNotNone(check_plain("word " * 120, SOURCE))

    def test_source_is_the_vendor_clause_not_the_promise(self):
        src = source_text(finding())
        self.assertIn("EUR 1,090", src)
        self.assertNotIn("Data stays in the EU", src)


class TestExplain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(explain, "CACHE_DIR", Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_retry_fixes_a_wrong_figure(self):
        b = Scripted('{"plain": "You owe EUR 144,000 a year."}',
                     '{"plain": "It renews for 12 months at EUR 1,090 a month unless you cancel 90 days ahead."}')
        u = Usage("fake", "fake-model")
        r = explain_finding(finding(), b, u)
        self.assertEqual(r["status"], "ok")
        self.assertEqual((u.calls, u.retries), (2, 1))
        self.assertIn("144,000", b.prompts[1][-1]["content"])      # the model was told the exact problem

    def test_hidden_when_still_wrong(self):
        b = Scripted('{"plain": "You owe EUR 144,000."}', '{"plain": "Cancel 30 days ahead."}')
        r = explain_finding(finding(), b, Usage("fake", "fake-model"))
        self.assertEqual((r["status"], r["plain"]), ("hidden", ""))
        self.assertIn("30", r["note"])

    def test_model_down_never_breaks_the_audit(self):
        r = explain_finding(finding(), Scripted(urllib.error.URLError("refused")), Usage("fake", "fake-model"))
        self.assertEqual(r["status"], "failed")

    def test_cached_answer_costs_no_call(self):
        ok = '{"plain": "It renews automatically unless you cancel 90 days before."}'
        explain_finding(finding(), Scripted(ok), Usage("fake", "fake-model"))
        u = Usage("fake", "fake-model")
        r = explain_finding(finding(), Scripted(), u)
        self.assertEqual((r["status"], u.calls, u.cache_hits), ("ok", 0, 1))


class TestInAudit(unittest.TestCase):
    def test_rules_reader_writes_no_summaries(self):
        with TrapGraph(":memory:") as g:
            rep = run_audit(g, DEFAULT_PACK, "rules", posture={})
            self.assertEqual(rep["plain_words"]["written"], 0)
            self.assertTrue(all(f["plain"] == "" for f in g.findings()))

    def test_every_finding_gets_a_checked_summary(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(explain, "CACHE_DIR", Path(tmp)), \
                TrapGraph(":memory:") as g:
            run_audit(g, DEFAULT_PACK, "rules", posture={})
            n = len(g.findings())
            b = Scripted(*['{"plain": "This clause lets the vendor do more than you promised your client."}'] * n)
            with mock.patch.object(explain, "make_backend", return_value=b):
                u = explain_all(g, "hybrid")
            fs = g.findings()
            self.assertEqual(u.calls, n)
            self.assertTrue(all(f["plain_status"] == "ok" and f["plain"] for f in fs))
            self.assertEqual(fs[0]["plain_model"], "fake-model")


if __name__ == "__main__":
    unittest.main()
