"""The database must not be held while the AI model works, so the app's pages and a founder's decisions are
never blocked by a long audit (Relate allows one writer at a time).  Run:  python -m unittest discover tests"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from trapgraph import explain, pipeline
from trapgraph.extract import extract_documents
from trapgraph.graph import GraphBusy, TrapGraph
from trapgraph.pipeline import DEFAULT_PACK, run_audit


class TestStoreLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = str(Path(self.tmp.name) / "graph")
        # an on-disk graph writes a run report: keep it in the temp folder, never over the founder's out/ report
        patcher = mock.patch.object(pipeline, "report_path", return_value=Path(self.tmp.name) / "report.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_busy_store_gives_a_plain_message(self):
        with TrapGraph(self.store):
            with self.assertRaises(GraphBusy) as e:
                TrapGraph(self.store, wait_s=0.5)
        self.assertIn("busy", str(e.exception))

    def test_released_store_can_be_used_elsewhere_and_is_taken_back(self):
        with TrapGraph(self.store) as g:
            g.set_posture({"max_notice_days": 45})
            g.release()
            with TrapGraph(self.store, wait_s=0.5) as other:      # e.g. a page refresh during an audit
                other.set_posture({"max_notice_days": 60})
            self.assertEqual(g.posture()["max_notice_days"], 60)  # reconnects by itself

    def test_audit_does_not_hold_the_store_while_reading(self):
        seen = []

        def reading(*a, **k):                    # stands in for minutes of AI model calls
            with TrapGraph(self.store, wait_s=0.5) as other:
                seen.append(other.posture()["max_notice_days"])
            return extract_documents(*a, **k)

        with TrapGraph(self.store) as g, mock.patch.object(pipeline, "extract_documents", side_effect=reading):
            rep = run_audit(g, DEFAULT_PACK, "rules", posture={"max_notice_days": 30})
        self.assertTrue(seen)
        self.assertGreater(rep["graph"]["findings"], 0)

    def test_plain_words_do_not_hold_the_store(self):
        with TrapGraph(self.store) as g:
            run_audit(g, DEFAULT_PACK, "rules", posture={})

            def answer(f, backend, usage, use_cache=True, us=""):
                with TrapGraph(self.store, wait_s=0.5):           # the store is free during the model call
                    pass
                return {"plain": "This clause lets the vendor do more than you promised.", "status": "ok",
                        "note": "", "model": "fake"}

            backend = mock.Mock(model="fake", available=mock.Mock(return_value=True))
            with mock.patch.object(explain, "make_backend", return_value=backend), \
                    mock.patch.object(explain, "explain_finding", side_effect=answer):
                explain.explain_all(g, "hybrid")
            self.assertTrue(all(f["plain_status"] == "ok" for f in g.findings()))


if __name__ == "__main__":
    unittest.main()
