"""Score an extractor against the hand-written answer key: clause precision/recall and
whether each planted trap is found. Writes out/eval_<extractor>_<model>.json and prints a table."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .graph import TrapGraph
from .pipeline import DEFAULT_PACK, OUT, run_audit

ROOT = Path(__file__).resolve().parent.parent
KEY = ROOT / "data" / "answer_key.json"


def evaluate(extractor: str, pack=DEFAULT_PACK, use_cache: bool = True) -> dict:
    key = json.loads(KEY.read_text(encoding="utf-8"))
    with TrapGraph(":memory:") as g:
        report = run_audit(g, pack, extractor, posture={}, use_cache=use_cache, explain=False)
        got = {tuple(r.values()) for r in g.q(
            "MATCH (d:Document)-[:CONTAINS]->(c:Clause) WHERE c.category <> 'WATCHLIST' RETURN d.id AS d, c.section AS s, c.category AS c, c.stance AS st")}
        found = g.q("""MATCH (f:Finding)-[:FLAGS {role: 'vendor'}]->(c:Clause)
                       RETURN f.rule AS rule, f.vendor_doc AS doc, c.section AS section""")
    truth = {tuple(c) for c in key["clauses"]}
    tp = truth & got
    # Watchlist matches are a separate safety net (wording to read), not planted traps; reported on their own.
    watch_hits = sorted((f["rule"], f["doc"], f["section"]) for f in found if f["rule"] == "WATCHLIST_HIT")
    found_set = {(f["rule"], f["doc"], f["section"]) for f in found if f["rule"] != "WATCHLIST_HIT"}
    expected = {(f["rule"], f["vendor_doc"], f["section"]): f for f in key["findings"]}
    result = {
        "extractor": report["extractor"]["backend"],
        "model": report["extractor"]["model"],
        "clause_precision": round(len(tp) / len(got), 3) if got else 0.0,
        "clause_recall": round(len(tp) / len(truth), 3),
        "missed_clauses": sorted(truth - got),
        "extra_clauses": sorted(got - truth),
        "traps_found": sum(1 for k in expected if k in found_set),
        "traps_total": len(expected),
        "missed_traps": [expected[k]["planted"] for k in expected if k not in found_set],
        "unexpected_findings": sorted(found_set - set(expected)),
        "watchlist_matches": watch_hits,
        "money_sections_to_review": report.get("money_sections_to_review", 0),
        "usage": report["extractor"],
        "timings_measured": report["timings_measured"],
    }
    OUT.mkdir(exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", f"eval_{result['extractor']}_{result['model']}")
    (OUT / f"{name}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def print_result(r: dict):
    print(f"\nExtractor: {r['extractor']} / {r['model']}")
    print(f"  Clause precision {r['clause_precision']:.0%}   recall {r['clause_recall']:.0%}")
    print(f"  Planted traps found: {r['traps_found']}/{r['traps_total']}")
    for m in r["missed_traps"]:
        print(f"    MISSED: {m}")
    for u in r["unexpected_findings"]:
        print(f"    UNEXPECTED: {u}")
    for c in r["missed_clauses"]:
        print(f"    missed clause: {c}")
    print(f"  Safety nets: {len(r.get('watchlist_matches', []))} watchlist match(es), "
          f"{r.get('money_sections_to_review', 0)} money section(s) left for the founder to read")
    u = r["usage"]
    print(f"  Model calls {u['calls']} (retries {u['retries']}, cache hits {u['cache_hits']}), "
          f"tokens {u['total_tokens']}, total time {r['timings_measured']['total_s']}s")
