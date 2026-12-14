"""Embedded Relate graph: storage, deterministic Cypher trap rules, human decisions.

The LLM only *reads* contracts. Whether something is a trap is decided here, by fixed Cypher
rules over the graph, so results are repeatable and every finding carries the exact path and
quotes that produced it.

Schema (single `neo4j` namespace):
  (:Document)-[:CONTAINS]->(:Clause)-[:INVOLVES]->(:Party)
  (:Party)-[:SHARES_DATA_WITH {data_type, restriction}]->(:Party)
  (:Clause)-[:CONTRADICTS {rule, severity, reason}]->(:Clause)
  (:Clause)-[:BREACHES {reason}]->(:RiskThreshold)
  (:Finding)-[:FLAGS {role}]->(:Clause)    -- Finding.plain: checked 'In plain words' summary by the AI model
  (:Finding)-[:EVALUATED_BY]->(:HumanDecision)<-[:EVALUATED_BY]-(:Clause)
  (:Override {fingerprint, rationale})   -- remembered false positives, survive re-audits
  (:WatchPhrase {id, phrase, severity, why, source, rejected})  -- the founder's watchlist, survives re-audits
  (:MoneySection {doc_id, section, ...}) + (:CoverageAck)       -- money clauses no rule covered, per audit
"""
from __future__ import annotations

import hashlib
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import relate

from .chunker import Document
from .schema import normalize

ROOT = Path(__file__).resolve().parent.parent
# TRAPGRAPH_STORE points the app at another graph, e.g. to try things without touching real decisions.
DEFAULT_STORE = Path(os.environ.get("TRAPGRAPH_STORE") or ROOT / ".trapgraph" / "graph")

DEFAULT_POSTURE = {
    "max_auto_renew_eur": 1500.0,     # largest renewal commitment accepted without review
    "max_notice_days": 30,            # longest cancellation notice accepted
    "require_eu_residency": True,
    "forbid_ai_training": True,
    "require_ip_ownership": True,
}

ACTIONS = {
    "accept": "ACCEPTED_RISK",
    "reject": "HUMAN_OVERRIDDEN",
    "redline": "REDLINE_APPROVED",
    "escalate": "ESCALATED_TO_LAWYER",
}
NEEDS_RATIONALE = {"accept", "reject"}
OPEN = "PENDING_REVIEW"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class GraphBusy(RuntimeError):
    """The store is held by another connection for longer than we wait."""


BUSY_MESSAGE = ("The contract database is busy: an audit is still saving its results, or another copy of "
                "Hidden Clause Finder is open on this folder. Wait a moment and refresh the page; if it keeps "
                "happening, close the other copy (its PowerShell window).")


class TrapGraph:
    def __init__(self, store: str | Path = DEFAULT_STORE, wait_s: float = 10):
        self.store = str(store)
        self.in_memory = self.store == ":memory:"
        if not self.in_memory:
            Path(store).parent.mkdir(parents=True, exist_ok=True)
        self.conn = None
        self._connect(wait_s)

    def _connect(self, wait_s: float):
        # Relate allows one writer per store. A page refresh can start while another connection is still open,
        # so wait for the lock instead of failing on the first try. Long model work never holds it (release()).
        deadline = time.monotonic() + wait_s
        while True:
            try:
                self.conn = relate.connect(self.store)
                return
            except relate.exceptions.OperationalError as e:
                if "locked" not in str(e):
                    raise
                if time.monotonic() >= deadline:
                    raise GraphBusy(BUSY_MESSAGE) from e
                time.sleep(0.25)

    def release(self):
        """Let go of the store during long work (AI model calls), so pages and decisions are not blocked.
        The next query reconnects. No-op for an in-memory graph, which would lose its data."""
        if not self.in_memory and self.conn is not None:
            self.conn.close()
            self.conn = None

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def q(self, cypher: str, params: dict | None = None) -> list[dict]:
        if self.conn is None:              # released during model work: take the store back (pages hold it briefly)
            self._connect(120)
        return [r.data() for r in self.conn.execute(cypher, params or {})]

    # ------------------------------------------------------------------ build

    def reset_audit(self):
        """Clear the previous audit. Remembered overrides and the watchlist are kept on purpose."""
        self.q("MATCH (n) WHERE NOT n:Override AND NOT n:WatchPhrase AND NOT n:WatchMeta DETACH DELETE n")

    # ------------------------------------------------------------------ watchlist (survives every audit)

    def watchlist(self) -> list[dict]:
        """The founder's watch phrases. The starter list of money traps is added once, on first use;
        phrases the founder deletes stay deleted."""
        from .watchlist import STARTER, watch_id
        if not self.q("MATCH (m:WatchMeta {id: 'seeded'}) RETURN m.id AS id"):
            for phrase, sev, why in STARTER:
                self.q("""MERGE (w:WatchPhrase {id: $id}) ON CREATE SET w.phrase = $p, w.severity = $s, w.why = $y,
                          w.source = 'starter', w.rejected = 0, w.created_at = $at""",
                       {"id": watch_id(phrase), "p": phrase, "s": sev, "y": why, "at": _now()})
            self.q("CREATE (:WatchMeta {id: 'seeded', at: $at})", {"at": _now()})
        rows = self.q("MATCH (w:WatchPhrase) RETURN properties(w) AS w")
        out = [{"rejected": 0, "hits": None, **r["w"]} for r in rows]     # hits None = not in an audit yet
        rank = {"you": 0, "starter": 1}
        return sorted(out, key=lambda w: (rank.get(w.get("source"), 0), w.get("created_at", ""), w["phrase"]))

    def add_watch(self, phrase: str, severity: str, why: str, source: str = "you") -> str:
        from .watchlist import SEVERITIES, phrase_regex, watch_id
        phrase, why = (phrase or "").strip(), (why or "").strip()
        phrase_regex(phrase)                                   # raises ValueError with a readable message
        if len(phrase.replace(".", "").strip()) < 4:
            raise ValueError("The phrase is too short: it would match almost everything.")
        if severity not in SEVERITIES:
            raise ValueError(f"Severity must be one of {SEVERITIES}.")
        if len(why) < 10:
            raise ValueError("Write a short reason (at least 10 characters): it is shown on every match.")
        self.watchlist()                                       # make sure the starter list is seeded first
        wid = watch_id(phrase)
        self.q("""MERGE (w:WatchPhrase {id: $id}) SET w.phrase = $p, w.severity = $s, w.why = $y,
                  w.source = $src, w.created_at = coalesce(w.created_at, $at), w.rejected = coalesce(w.rejected, 0)""",
               {"id": wid, "p": phrase, "s": severity, "y": why, "src": source, "at": _now()})
        return wid

    def delete_watch(self, wid: str):
        self.watchlist()
        self.q("MATCH (w:WatchPhrase {id: $id}) DETACH DELETE w", {"id": wid})

    def set_watch_hits(self, hits: dict[str, int]):
        for wid, n in hits.items():
            self.q("MATCH (w:WatchPhrase {id: $id}) SET w.hits = $n", {"id": wid, "n": n})

    # ------------------------------------------------------------------ money clauses no rule covered

    def record_money_sections(self, sections: list[dict]):
        for i, m in enumerate(sections, 1):
            self.q("""CREATE (:MoneySection {id: $id, doc_id: $doc_id, doc: $doc, counterparty: $cp, section: $sec,
                                             heading: $head, terms: $terms, text: $text})""",
                   {"id": f"M-{i:03d}", "doc_id": m["doc_id"], "doc": m["doc"], "cp": m["counterparty"],
                    "sec": m["section"], "head": m["heading"], "terms": m["terms"], "text": m["text"]})

    def money_sections(self) -> list[dict]:
        return [r["m"] for r in self.q("MATCH (m:MoneySection) RETURN properties(m) AS m ORDER BY m.id")]

    def money_review(self) -> dict | None:
        rows = self.q("MATCH (a:CoverageAck) RETURN properties(a) AS a")
        return rows[0]["a"] if rows else None

    def ack_money_sections(self, note: str, decided_by: str = "founder"):
        note = (note or "").strip()
        if len(note) < 10:
            raise ValueError("Write a short note (at least 10 characters) on what you checked.")
        self.q("MATCH (a:CoverageAck) DELETE a")
        self.q("CREATE (:CoverageAck {note: $n, decided_by: $by, decided_at: $at, sections: $c})",
               {"n": note, "by": decided_by, "at": _now(), "c": len(self.money_sections())})

    def set_posture(self, posture: dict):
        p = {**DEFAULT_POSTURE, **posture}
        p["max_auto_renew_eur"] = float(p["max_auto_renew_eur"])
        p["max_notice_days"] = int(p["max_notice_days"])
        self.q("MERGE (t:RiskThreshold {id: 'active'}) SET t += $p, t.set_at = $at", {"p": p, "at": _now()})

    def posture(self) -> dict:
        rows = self.q("MATCH (t:RiskThreshold {id: 'active'}) RETURN properties(t) AS p")
        return {**DEFAULT_POSTURE, **(rows[0]["p"] if rows else {})}

    def ingest(self, doc: Document, clauses: list[dict], extractor: str):
        """Write one document in a single explicit transaction (Relate: single-level, one writer)."""
        self.conn.autocommit = False
        try:
            self.q("""CREATE (:Document {id: $id, name: $name, doc_type: $doc_type, is_internal: $internal,
                                         counterparty: $cp, path: $path, words: $words, extractor: $ex})""",
                   {"id": doc.id, "name": doc.name, "doc_type": doc.doc_type, "internal": doc.is_internal,
                    "cp": doc.counterparty, "path": doc.path, "words": doc.word_count, "ex": extractor})
            self.q("MERGE (s:Party {name: $n}) SET s.role = 'SELF'", {"n": doc.self_party})
            self.q("MERGE (c:Party {name: $n}) ON CREATE SET c.role = $r", {"n": doc.counterparty, "r": doc.counterparty_role})
            if doc.counterparty_role == "VENDOR":   # we send data to the vendor
                self.q("""MATCH (s:Party {name: $s}), (c:Party {name: $c})
                          MERGE (s)-[e:SHARES_DATA_WITH]->(c) SET e.data_type = $dt, e.source = $doc""",
                       {"s": doc.self_party, "c": doc.counterparty, "dt": doc.data_shared, "doc": doc.id})
            else:                                   # client / data subjects send data to us
                self.q("""MATCH (s:Party {name: $s}), (c:Party {name: $c})
                          MERGE (c)-[e:SHARES_DATA_WITH]->(s) SET e.data_type = $dt, e.source = $doc""",
                       {"s": doc.self_party, "c": doc.counterparty, "dt": doc.data_shared, "doc": doc.id})
            short = doc.counterparty.split()[0] if not doc.is_internal else doc.name.split("(")[0].strip()
            section_text = {s.section: s.text for s in doc.sections}
            for n, c in enumerate(clauses):
                cid = f"{doc.id}:{c['section']}:{c['category']}:{n}"
                self.q("""MATCH (d:Document {id: $doc}), (p:Party {name: $cp})
                          CREATE (d)-[:CONTAINS]->(cl:Clause {id: $id, name: $name, section: $section,
                                  verbatim_quote: $quote, section_text: $full, category: $category, stance: $stance,
                                  amount_eur: $amount, notice_days: $notice, term_months: $term,
                                  percent: $pct, doc_id: $doc, source: $src, watch_id: $watch})-[:INVOLVES]->(p)""",
                       {"doc": doc.id, "cp": doc.counterparty, "id": cid, "name": f"{short} §{c['section']}",
                        "section": c["section"], "quote": c["verbatim_quote"], "category": c["category"],
                        "full": section_text.get(c["section"], ""),
                        "stance": c["stance"], "amount": c.get("amount_eur"), "notice": c.get("notice_days"),
                        "term": c.get("term_months"), "pct": c.get("percent"),
                        "src": c.get("source") or "unknown", "watch": c.get("watch_id") or ""})
                for f in c.get("data_flows", []):
                    self.q("""MERGE (r:Party {name: $r}) ON CREATE SET r.role = 'SUBPROCESSOR'
                              WITH r MATCH (cp:Party {name: $cp}), (cl:Clause {id: $cid})
                              MERGE (cp)-[e:SHARES_DATA_WITH]->(r)
                              SET e.data_type = 'data received under ' + $docname, e.restriction = $purpose
                              MERGE (cl)-[:INVOLVES]->(r)""",
                           {"r": f["recipient"], "cp": doc.counterparty, "cid": cid,
                            "docname": doc.name, "purpose": f.get("purpose") or "unspecified"})
                    if f.get("country"):
                        self.q("MATCH (r:Party {name: $r}) SET r.country = $c", {"r": f["recipient"], "c": f["country"]})
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            self.conn.autocommit = True

    # ------------------------------------------------------------------ rules

    CHAIN_RULES = {
        # rule: (promise category, promise stance, vendor category, vendor stance, posture flag, extra WHERE)
        "DATA_RESIDENCY_CONFLICT": ("DATA_RESIDENCY", "EU_ONLY", "DATA_RESIDENCY", "NON_EU_TRANSFER", "require_eu_residency", ""),
        "AI_TRAINING_CHAIN": ("AI_TRAINING", "FORBIDDEN", "AI_TRAINING", "PERMITTED", "forbid_ai_training", ""),
        "SUBPROCESSOR_NOTICE_GAP": ("SUBPROCESSOR", "NOTICE_PERIOD", "SUBPROCESSOR", "NOTICE_PERIOD", None,
                                    "AND v.notice_days < p.notice_days"),
        "IP_OWNERSHIP_CONFLICT": ("IP_OWNERSHIP", "CUSTOMER_OWNS", "IP_OWNERSHIP", "VENDOR_LICENSE", "require_ip_ownership", ""),
    }

    META = {
        "DATA_RESIDENCY_CONFLICT": ("HIGH", "Data can leave the EU",
            "You promised EU-only processing, but data you pass along this chain may be stored or processed outside the EU.",
            "Encrypted backups abroad usually still count as a transfer. Check whether the vendor offers an EU-only option, and whether client data actually reaches this vendor."),
        "AI_TRAINING_CHAIN": ("HIGH", "Your data may train someone's AI model",
            "You promised no AI training on this data, but a party further down the data chain is permitted to use it for training or model improvement.",
            "Check whether the permitted use covers customer content, or only aggregated, de-identified statistics. An opt-out reduces the risk only if someone actually sends it in time."),
        "SUBPROCESSOR_NOTICE_GAP": ("MEDIUM", "Vendor can add sub-processors faster than you promised to warn your client",
            "You must give your client advance notice of new sub-processors, but this vendor gives you less notice than that.",
            "This only matters if the vendor processes client data. A vendor list you monitor yourself may be an acceptable workaround."),
        "IP_OWNERSHIP_CONFLICT": ("HIGH", "Vendor claims rights over work your client owns",
            "You promised your client exclusive ownership of deliverables, but this vendor takes a broad licence over content and outputs made with its tool.",
            "Only applies if client deliverables are created or stored in this tool. Check for a business-plan licence that excludes marketing use."),
        "WATCHLIST_HIT": ("MEDIUM", "Matches your watchlist",
            "This wording matches a phrase you marked as risky.",
            "Flagged from experience, not proven by a rule. Read the clause and decide."),
        "AUTO_RENEWAL_LOCKIN": ("HIGH", "Auto-renewal commitment above your limit",
            "This contract renews automatically and commits you to more than your posture allows, or needs more notice than you accept.",
            "Amounts come from the fee clause; seat counts or usage fees may change the real figure. Put the notice deadline in your calendar if you accept."),
    }

    def run_rules(self) -> list[dict]:
        posture = self.posture()
        overrides = {r["fp"]: r["why"] for r in self.q("MATCH (o:Override) RETURN o.fingerprint AS fp, o.rationale AS why")}
        drafts: list[dict] = []

        for rule, (pc, ps, vc, vs, flag, extra) in self.CHAIN_RULES.items():
            if flag and not posture.get(flag):
                continue
            rows = self.q(f"""
                MATCH (di:Document {{is_internal: true}})-[:CONTAINS]->(p:Clause {{category: $pc, stance: $ps}})
                MATCH (src:Party {{name: di.counterparty}})
                MATCH path = (src)-[:SHARES_DATA_WITH*1..4]->(x:Party)<-[:INVOLVES]-(v:Clause {{category: $vc, stance: $vs}})
                MATCH (dv:Document {{is_internal: false}})-[:CONTAINS]->(v)
                WHERE true {extra}
                OPTIONAL MATCH (di)-[:CONTAINS]->(cap:Clause {{category: 'LIABILITY'}})
                RETURN p.id AS promise, v.id AS vclause, dv.id AS vdoc, dv.counterparty AS vendor,
                       [n IN nodes(path) | coalesce(n.name, '?')] AS chain, length(path) AS hops,
                       max(cap.amount_eur) AS cap, p.notice_days AS pdays, v.notice_days AS vdays
            """, {"pc": pc, "ps": ps, "vc": vc, "vs": vs})
            by_vendor_clause: dict[str, dict] = {}
            for r in rows:
                d = by_vendor_clause.setdefault(r["vclause"], {
                    "rule": rule, "vendor_clause": r["vclause"], "vendor_doc": r["vdoc"], "vendor": r["vendor"],
                    "promises": [], "chain": r["chain"], "exposure": None, "context": []})
                if r["promise"] not in d["promises"]:
                    d["promises"].append(r["promise"])
                if len(r["chain"]) > len(d["chain"]):        # keep the longest (most revealing) chain
                    d["chain"] = r["chain"]
                if rule != "IP_OWNERSHIP_CONFLICT" and r["cap"]:
                    d["exposure"] = max(d["exposure"] or 0, r["cap"])
                    d["exposure_note"] = "Indicative: your data-protection liability cap towards the client"
                if rule == "SUBPROCESSOR_NOTICE_GAP":
                    d["detail"] = f"You promised {r['pdays']} days' notice; the vendor gives you {r['vdays']}."
            drafts.extend(self._group_by_vendor(list(by_vendor_clause.values())))

        for r in self.q("""
            MATCH (d:Document {is_internal: false})-[:CONTAINS]->(rn:Clause {category: 'AUTO_RENEWAL'})
            OPTIONAL MATCH (d)-[:CONTAINS]->(f:Clause {category: 'FEES'})
            OPTIONAL MATCH (d)-[:CONTAINS]->(pc:Clause {category: 'PRICE_CHANGE'})
            OPTIONAL MATCH (d)-[:CONTAINS]->(lk:Clause {category: 'TERMINATION', stance: 'NO_REFUND_LOCKIN'})
            MATCH (s:Party {role: 'SELF'})-[:SHARES_DATA_WITH]->(v:Party {name: d.counterparty})
            RETURN d.id AS vdoc, d.counterparty AS vendor, s.name AS self, rn.id AS rid, rn.name AS rname,
                   rn.notice_days AS notice, rn.term_months AS term, f.id AS fid, f.name AS fname,
                   f.amount_eur AS annual, pc.id AS pid, pc.name AS pname, pc.percent AS pct,
                   lk.id AS lid, lk.name AS lname
        """):
            annual = r["annual"] or 0.0
            term = r["term"] or 12
            uplift = (r["pct"] or 0.0) / 100
            exposure = round(annual * term / 12 * (1 + uplift), 2)
            notice = r["notice"] or 0
            reasons = []
            if exposure > posture["max_auto_renew_eur"]:
                reasons.append(f"renewal commitment up to €{exposure:,.0f} > your limit €{posture['max_auto_renew_eur']:,.0f}")
            if notice > posture["max_notice_days"]:
                reasons.append(f"{notice}-day cancellation notice > your limit of {posture['max_notice_days']} days")
            if not reasons:
                continue
            chain = [r["self"], r["vendor"], r["rname"]] + [n for n in (r["fname"], r["pname"], r["lname"]) if n]
            drafts.append({"rule": "AUTO_RENEWAL_LOCKIN", "vendor_clause": r["rid"], "vendor_doc": r["vdoc"],
                           "vendor": r["vendor"], "promises": [], "chain": chain, "exposure": exposure,
                           "exposure_note": f"€{annual:,.0f}/yr × {term} months" + (f" + up to {r['pct']:g}% increase" if r["pct"] else ""),
                           "context": [c for c in (r["fid"], r["pid"], r["lid"]) if c],
                           "detail": "; ".join(reasons) + "."})

        drafts.extend(self._watchlist_drafts())
        severity_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        drafts.sort(key=lambda d: (severity_rank[(d.get("meta") or self.META[d["rule"]])[0]],
                                   d["rule"] == "WATCHLIST_HIT", -(d.get("exposure") or 0)))
        created = []
        for i, d in enumerate(drafts, 1):
            created.append(self._write_finding(f"F-{i:02d}", d, overrides))
        return created

    def _group_by_vendor(self, drafts: list[dict]) -> list[dict]:
        """One finding per (rule, vendor document): the founder decides "HubSpot can move data outside the EU"
        once. The clause with the strongest evidence leads; the others are attached as supporting clauses."""
        from .schema import transfer_evidence
        quotes = {d["vendor_clause"]: self.q("MATCH (c:Clause {id: $id}) RETURN c.verbatim_quote AS q",
                                             {"id": d["vendor_clause"]})[0]["q"] for d in drafts}
        groups: dict[tuple, list[dict]] = {}
        for d in drafts:
            groups.setdefault((d["rule"], d["vendor_doc"]), []).append(d)
        out = []
        for items in groups.values():
            items.sort(key=lambda d: (-transfer_evidence(quotes[d["vendor_clause"]]), d["vendor_clause"]))
            lead = dict(items[0])
            lead["promises"] = list(dict.fromkeys(p for d in items for p in d["promises"]))
            lead["context"] = list(dict.fromkeys(lead["context"] + [d["vendor_clause"] for d in items[1:]]))
            if any(d.get("exposure") for d in items):
                lead["exposure"] = max(d.get("exposure") or 0 for d in items)
            if len(items) > 1:
                lead["detail"] = ((lead.get("detail") or "") +
                                  f" {len(items) - 1} more clause(s) in this contract point the same way (below).").strip()
            out.append(lead)
        return out

    def _watchlist_drafts(self) -> list[dict]:
        """One finding per watchlist match. Several phrases hitting the same sentence become one finding."""
        rows = self.q("""
            MATCH (d:Document)-[:CONTAINS]->(c:Clause {category: 'WATCHLIST'})
            MATCH (w:WatchPhrase {id: c.watch_id})
            OPTIONAL MATCH (s:Party {role: 'SELF'})
            RETURN d.id AS vdoc, d.counterparty AS vendor, c.id AS cid, c.name AS cname, c.source AS src,
                   c.verbatim_quote AS quote, w.id AS wid, w.phrase AS phrase, w.severity AS sev, w.why AS why,
                   w.source AS wsrc, collect(DISTINCT s.name)[0] AS self ORDER BY cid""")
        by_quote: dict[tuple, dict] = {}
        rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        for r in rows:
            key = (r["vdoc"], normalize(r["quote"]))
            d = by_quote.get(key)
            if d is None:
                d = by_quote[key] = {"rule": "WATCHLIST_HIT", "vendor_clause": r["cid"], "vendor_doc": r["vdoc"],
                                     "vendor": r["vendor"], "promises": [], "exposure": None, "context": [],
                                     "chain": [n for n in (r["self"], r["vendor"], r["cname"]) if n],
                                     "phrases": [], "sev": r["sev"], "why": [], "reworded": True, "watch_ids": []}
            d["phrases"].append(r["phrase"])
            d["why"].append(r["why"])
            d["watch_ids"].append(r["wid"])
            d["reworded"] = d["reworded"] and r["src"] != "watchlist"
            if rank[r["sev"]] < rank[d["sev"]]:
                d["sev"] = r["sev"]
        for d in by_quote.values():
            quoted = ", ".join(f'"{p}"' for p in d["phrases"])
            d["detail"] = f"Matches your watchlist: {quoted}."
            d["watch_id"] = ",".join(d["watch_ids"])
            caveat = ("Flagged because the wording matches a phrase you or the starter list marked as risky, not "
                      "because a rule proved a conflict. Read the clause and decide whether it applies to this deal.")
            if d["reworded"]:
                caveat = ("The AI model judged that this passage has the same effect as your watchlist phrase, "
                          "although the words differ. Check that it really does. ") + caveat
            d["meta"] = (d["sev"], "Watchlist: " + quoted, " ".join(dict.fromkeys(d["why"])), caveat)
        return list(by_quote.values())

    def _write_finding(self, fid: str, d: dict, overrides: dict) -> dict:
        severity, title, summary, caveat = d.get("meta") or self.META[d["rule"]]
        vquote = self.q("MATCH (c:Clause {id: $id}) RETURN c.verbatim_quote AS q", {"id": d["vendor_clause"]})[0]["q"]
        fp = hashlib.sha256((d["rule"] + "|" + normalize(vquote)).encode()).hexdigest()[:16]
        status = "HUMAN_OVERRIDDEN" if fp in overrides else OPEN
        self.q("""CREATE (f:Finding {id: $id, rule: $rule, severity: $sev, title: $title, summary: $summary,
                                     detail: $detail, caveat: $caveat, chain: $chain, exposure_eur: $exp,
                                     exposure_note: $note, vendor: $vendor, vendor_doc: $vdoc,
                                     status: $status, fingerprint: $fp, created_at: $at, watch_id: $watch})""",
               {"id": fid, "rule": d["rule"], "sev": severity, "title": title, "summary": summary,
                "detail": d.get("detail", ""), "caveat": caveat, "chain": d["chain"], "exp": d.get("exposure"),
                "note": d.get("exposure_note", ""), "vendor": d["vendor"], "vdoc": d["vendor_doc"],
                "status": status, "fp": fp, "at": _now(), "watch": d.get("watch_id", "")})
        self.q("MATCH (f:Finding {id: $f}), (c:Clause {id: $c}) CREATE (f)-[:FLAGS {role: 'vendor'}]->(c)",
               {"f": fid, "c": d["vendor_clause"]})
        for p in d["promises"]:
            self.q("""MATCH (f:Finding {id: $f}), (p:Clause {id: $p}), (v:Clause {id: $v})
                      CREATE (f)-[:FLAGS {role: 'promise'}]->(p)
                      MERGE (p)-[e:CONTRADICTS {rule: $rule}]->(v) SET e.severity = $sev, e.reason = $reason""",
                   {"f": fid, "p": p, "v": d["vendor_clause"], "rule": d["rule"], "sev": severity, "reason": summary})
        for c in d["context"]:
            self.q("MATCH (f:Finding {id: $f}), (c:Clause {id: $c}) CREATE (f)-[:FLAGS {role: 'context'}]->(c)",
                   {"f": fid, "c": c})
        if d["rule"] == "AUTO_RENEWAL_LOCKIN":
            self.q("""MATCH (c:Clause {id: $c}), (t:RiskThreshold {id: 'active'})
                      MERGE (c)-[e:BREACHES]->(t) SET e.reason = $r""", {"c": d["vendor_clause"], "r": d["detail"]})
        if status == "HUMAN_OVERRIDDEN":
            self._record_decision(fid, "HUMAN_OVERRIDDEN",
                                  "Carried over from an earlier audit: " + overrides[fp], carried=True)
        return {"id": fid, "rule": d["rule"], "status": status}

    # ------------------------------------------------------------------ human checkpoint

    def decide(self, finding_id: str, action: str, rationale: str = "", decided_by: str = "founder") -> str:
        if action not in ACTIONS:
            raise ValueError(f"action must be one of {list(ACTIONS)}")
        rationale = (rationale or "").strip()
        if action in NEEDS_RATIONALE and len(rationale) < 10:
            raise ValueError("Please write a short reason (at least 10 characters) for accepting or rejecting.")
        status = ACTIONS[action]
        self._record_decision(finding_id, status, rationale, decided_by=decided_by)
        fp = self.q("MATCH (f:Finding {id: $id}) RETURN f.fingerprint AS fp", {"id": finding_id})[0]["fp"]
        was_rejected = bool(self.q("MATCH (o:Override {fingerprint: $fp}) RETURN o.fingerprint AS fp", {"fp": fp}))
        watch = self.q("MATCH (f:Finding {id: $id}) RETURN f.watch_id AS w", {"id": finding_id})[0]["w"] or ""
        if action == "reject":
            self.q("MERGE (o:Override {fingerprint: $fp}) SET o.rationale = $r, o.decided_at = $at",
                   {"fp": fp, "r": rationale, "at": _now()})
        else:   # changing your mind un-remembers an earlier rejection
            self.q("MATCH (o:Override {fingerprint: $fp}) DELETE o", {"fp": fp})
        if watch and (action == "reject") != was_rejected:   # how often each watch phrase turned out harmless
            for wid in watch.split(","):
                self.q("MATCH (w:WatchPhrase {id: $id}) SET w.rejected = coalesce(w.rejected, 0) + $d",
                       {"id": wid, "d": 1 if action == "reject" else -1})
        return status

    def _record_decision(self, fid: str, status: str, rationale: str, decided_by: str = "founder", carried=False):
        n = self.q("MATCH (h:HumanDecision) RETURN count(h) AS n")[0]["n"]
        self.q("""MATCH (f:Finding {id: $f})
                  CREATE (h:HumanDecision {id: $hid, status: $status, rationale: $r, decided_at: $at,
                                           decided_by: $by, carried_over: $carried})
                  CREATE (f)-[:EVALUATED_BY]->(h)
                  SET f.status = $status
                  WITH f, h
                  MATCH (f)-[:FLAGS]->(c:Clause)
                  MERGE (c)-[:EVALUATED_BY]->(h)""",
               {"f": fid, "hid": f"D-{n + 1:03d}", "status": status, "r": rationale, "at": _now(),
                "by": decided_by, "carried": carried})

    def set_plain(self, finding_id: str, r: dict):
        """Store the checked 'In plain words' summary (or why there is none) on a finding."""
        self.q("""MATCH (f:Finding {id: $id}) SET f.plain = $p, f.plain_status = $s, f.plain_note = $n,
                  f.plain_model = $m""",
               {"id": finding_id, "p": r.get("plain", ""), "s": r.get("status", ""), "n": r.get("note", ""),
                "m": r.get("model", "")})

    # ------------------------------------------------------------------ read models

    def findings(self) -> list[dict]:
        out = []
        for r in self.q("MATCH (f:Finding) RETURN properties(f) AS f ORDER BY f.id"):
            f = r["f"]
            for k, default in (("exposure_eur", None), ("exposure_note", ""), ("detail", ""), ("chain", []),
                               ("plain", ""), ("plain_status", ""), ("plain_note", ""), ("plain_model", "")):
                f.setdefault(k, default)   # Relate does not store null properties
            f["clauses"] = self.q("""
                MATCH (fd:Finding {id: $id})-[e:FLAGS]->(c:Clause)<-[:CONTAINS]-(d:Document)
                RETURN e.role AS role, c.id AS id, c.section AS section, c.verbatim_quote AS quote,
                       c.section_text AS full, c.source AS source,
                       c.category AS category, d.name AS doc, d.is_internal AS internal
                ORDER BY role DESC, doc""", {"id": f["id"]})
            f["decisions"] = self.q("""
                MATCH (:Finding {id: $id})-[:EVALUATED_BY]->(h:HumanDecision)
                RETURN properties(h) AS h ORDER BY h.decided_at, h.id""", {"id": f["id"]})
            f["decisions"] = [d["h"] for d in f["decisions"]]
            out.append(f)
        return out

    def what_if(self) -> list[dict]:
        """Minimum-fix query: which single vendor clause, if redlined or the vendor swapped,
        clears the most unresolved findings and exposure?"""
        return self.q("""
            MATCH (f:Finding)-[:FLAGS {role: 'vendor'}]->(c:Clause)<-[:CONTAINS]-(d:Document)
            WHERE NOT f.status IN ['HUMAN_OVERRIDDEN', 'ACCEPTED_RISK']
            RETURN d.counterparty AS vendor, c.name AS clause, count(DISTINCT f) AS findings,
                   sum(coalesce(f.exposure_eur, 0)) AS exposure_eur, collect(f.id) AS finding_ids
            ORDER BY findings DESC, exposure_eur DESC""")

    def vendor_summary(self) -> list[dict]:
        return self.q("""
            MATCH (f:Finding)-[:FLAGS {role: 'vendor'}]->(:Clause)<-[:CONTAINS]-(d:Document)
            WHERE NOT f.status IN ['HUMAN_OVERRIDDEN', 'ACCEPTED_RISK']
            RETURN d.counterparty AS vendor, count(DISTINCT f) AS findings,
                   max(coalesce(f.exposure_eur, 0)) AS max_exposure_eur, collect(DISTINCT f.id) AS finding_ids
            ORDER BY findings DESC, max_exposure_eur DESC""")

    def stats(self) -> dict:
        def one(cy):
            return self.q(cy)[0]["n"]
        return {
            "documents": one("MATCH (d:Document) RETURN count(d) AS n"),
            "clauses": one("MATCH (c:Clause) RETURN count(c) AS n"),
            "parties": one("MATCH (p:Party) RETURN count(p) AS n"),
            "data_flows": one("MATCH ()-[e:SHARES_DATA_WITH]->() RETURN count(e) AS n"),
            "contradictions": one("MATCH ()-[e:CONTRADICTS]->() RETURN count(e) AS n"),
            "findings": one("MATCH (f:Finding) RETURN count(f) AS n"),
            "pending": one(f"MATCH (f:Finding {{status: '{OPEN}'}}) RETURN count(f) AS n"),
        }

    def documents(self) -> list[dict]:
        return self.q("""MATCH (d:Document) OPTIONAL MATCH (d)-[:CONTAINS]->(c:Clause)
                         RETURN d.id AS id, d.name AS name, d.doc_type AS type, d.is_internal AS internal,
                                d.words AS words, count(c) AS clauses ORDER BY internal DESC, name""")

    def subgraph(self, finding_id: str) -> dict:
        """Nodes/edges for drawing one finding's path."""
        f = self.q("MATCH (f:Finding {id: $id}) RETURN f.chain AS chain", {"id": finding_id})[0]
        return {"chain": f["chain"]}
