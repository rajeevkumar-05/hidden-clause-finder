"""End-to-end audit: load -> extract -> build graph -> run rules. Writes a timed run report."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .chunker import load_pack
from .extract import extract_documents
from .graph import TrapGraph
from . import watchlist as wl
from .explain import explain_all

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PACK = ROOT / "data" / "founder_contract_pack"
OUT = ROOT / "out"


def report_path() -> Path:
    """out/run_report.json for the founder's graph; a graph chosen with TRAPGRAPH_STORE keeps its own report
    next to it, so a test or demo database never overwrites the real one."""
    import os
    store = os.environ.get("TRAPGRAPH_STORE")
    return Path(store + "_run_report.json") if store else OUT / "run_report.json"


def _health(skipped: list, usage) -> list[str]:
    """Everything that makes this audit less than complete, in plain words. Empty list = nothing known missing."""
    out = [f"{f} was not read: {r}" for f, r in skipped]
    out += [f"The AI model failed on {x.split(':')[0]}; only the offline rules read it." for x in usage.fallbacks]
    if usage.dropped_clauses:
        out.append(f"{usage.dropped_clauses} clause(s) the AI model reported were dropped because their quotes "
                   "did not back them up (not found word for word, or no sign of what they claimed).")
    if usage.numbers_fixed:
        out.append(f"{len(usage.numbers_fixed)} figure(s) from the AI model did not match the contract text and were "
                   "corrected or removed (see the run report): check amounts against the quotes.")
    if usage.backend == "rules":
        out.append("Only the offline keyword rules read these contracts (no AI model): unusual wording can be missed.")
    return out


def _plain_summary(g: TrapGraph, usage) -> dict:
    if usage is None:
        return {"written": 0, "note": "No AI model used, so findings have no plain-words summary."}
    st = [f["plain_status"] for f in g.findings()]
    return {"written": st.count("ok"), "hidden_failed_check": st.count("hidden"), "failed": st.count("failed"),
            **usage.as_dict()}


def run_audit(g: TrapGraph, pack=DEFAULT_PACK, extractor: str = "ollama", posture: dict | None = None,
              use_cache: bool = True, progress=None, explain: bool = True) -> dict:
    """progress(i, n, name, stage) with stage "reading" or "explaining". explain=False skips the
    'In plain words' summaries (the evaluation measures extraction only)."""
    timings = {}
    t = time.perf_counter()
    skipped: list = []
    docs = load_pack(pack, skipped)
    timings["load_and_chunk_s"] = time.perf_counter() - t

    t = time.perf_counter()
    watch = g.watchlist()
    # The AI reader is shown the founder's own phrases (to catch reworded versions); the starter list
    # is matched exactly, which keeps the model's prompt short.
    mine = [w for w in watch if w.get("source") != "starter"]
    reading = (lambda i, n, name: progress(i, n, name, "reading")) if progress else None
    g.release()          # the AI reading can take many minutes: do not block the app's pages meanwhile
    extracted, usage = extract_documents(docs, extractor, use_cache=use_cache, progress=reading, watch=mine)
    timings["extraction_s"] = time.perf_counter() - t

    # Safety net 1: exact watchlist matches, whichever reader was used.
    hits = {w["id"]: 0 for w in watch}
    for d in docs:
        if d.role == "PRIVACY":          # our own policy: the founder wrote it
            extracted[d.id] = [c for c in extracted[d.id] if c["category"] != "WATCHLIST"]
            continue
        exact = wl.matches(d, watch)
        keys = {(c["section"], c["watch_id"]) for c in exact}
        extracted[d.id] = [c for c in extracted[d.id]
                           if c["category"] != "WATCHLIST" or (c["section"], c.get("watch_id")) not in keys] + exact
        for c in extracted[d.id]:
            if c["category"] == "WATCHLIST" and c.get("watch_id") in hits:
                hits[c["watch_id"]] += 1

    t = time.perf_counter()
    g.reset_audit()
    g.set_posture(posture or {})
    for d in docs:
        g.ingest(d, extracted[d.id], usage.model)
    timings["graph_build_s"] = time.perf_counter() - t

    t = time.perf_counter()
    g.run_rules()
    g.set_watch_hits(hits)
    # Safety net 2: money and deadline clauses that no reader or rule picked up go to the founder.
    covered = {(r["d"], r["s"]) for r in g.q("MATCH (c:Clause) RETURN c.doc_id AS d, c.section AS s")}
    # a figure we could not confirm in the text means a person must read that section
    covered -= {(x["doc"], x["section"]) for x in usage.numbers_fixed if "removed" in x["note"]}
    money = wl.uncovered_money_sections(docs, covered)
    g.record_money_sections(money)
    timings["rules_s"] = time.perf_counter() - t

    # 'In plain words': the AI model explains each flagged clause; every figure and place it names is checked.
    plain = None
    if explain:
        t = time.perf_counter()
        plain = explain_all(g, extractor, use_cache=use_cache, progress=progress)
        timings["plain_words_s"] = time.perf_counter() - t
    timings["total_s"] = sum(timings.values())

    report = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pack": str(pack),
        "documents": len(docs),
        "words": sum(d.word_count for d in docs),
        "skipped_files": [{"file": f, "reason": r} for f, r in skipped],
        "watchlist_matches": sum(hits.values()),
        "money_sections_to_review": len(money),
        "health": _health(skipped, usage),
        "extractor": usage.as_dict(),
        "plain_words": _plain_summary(g, plain),
        "timings_measured": {k: round(v, 2) for k, v in timings.items()},
        "graph": g.stats(),
        "posture": g.posture(),
    }
    # Only the real (on-disk) graph owns out/run_report.json; tests and `eval` use in-memory graphs
    # and must not overwrite the report the app shows for the founder's last audit.
    if not getattr(g, "in_memory", False):
        rp = report_path()
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
