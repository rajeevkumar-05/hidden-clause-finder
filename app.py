"""Hidden Clause Finder - Streamlit front end.  Run:  streamlit run app.py

Multi-page layout (Overview, Start audit, Audit results, Finding detail, Redline draft,
Data-flow graph, Contracts, Run report) following the Stitch design in a light theme.

Relate connections are thread-affine and Streamlit reruns on worker threads, so the graph is
opened and closed inside every rerun (`with TrapGraph() as g:`)."""
from __future__ import annotations

import html
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

from trapgraph.chunker import ROLES, SUPPORTED, guess_self, load_pack, read_tags, save_tags, scan_folder
from trapgraph.graph import OPEN, GraphBusy, TrapGraph
from trapgraph.pipeline import DEFAULT_PACK, OUT, report_path, run_audit
from trapgraph.redline import ASKS, GateClosed, build_redline
from trapgraph.watchlist import SEVERITIES, count_hits

st.set_page_config(page_title="Hidden Clause Finder", page_icon="🛡️", layout="wide")

# ----------------------------------------------------------------------------- vocabulary

STATUS = {  # status -> (label, css class)
    OPEN: ("Waiting", "wait"),
    "ACCEPTED_RISK": ("Risk accepted", "ok"),
    "HUMAN_OVERRIDDEN": ("Rejected (false positive)", "muted"),
    "REDLINE_APPROVED": ("Redline requested", "ok"),
    "ESCALATED_TO_LAWYER": ("Escalated to lawyer", "esc"),
}
EXTRACTORS = {  # key -> (title, caption)
    "hybrid": ("Local model + offline rules safety net", "Private · Recommended"),
    "ollama": ("Local model only, via Ollama", "Private · On-device AI"),
    "groq": ("Groq free tier", "Cloud · Public or synthetic documents only"),
    "rules": ("Offline rules only", "Zero AI · Deterministic rules"),
}
SOURCE_LABEL = {
    "model": "Found by the AI model",
    "model+rules": "AI model and offline rules agree",
    "rules": "Found by an offline keyword rule only (the AI model missed it): check this quote carefully",
    "watchlist": "Found by an exact match with your watchlist",
}
ABROAD = ("United States", "USA", "India", "China", "Singapore", "Canada", "Australia", "Brazil", "United Kingdom")
MONO = "'Source Code Pro', Consolas, monospace"

# ----------------------------------------------------------------------------- style

st.markdown(f"""
<style>
:root {{ --p:#006B5F; --pc:#14B8A6; --s:#B90538; --sc:#DC2C4F; --warn:#F59E0B; --ok:#10B981;
        --bg:#F7F9FF; --card:#FFFFFF; --low:#F0F4FB; --mid:#EAEEF5; --on:#171C21; --onv:#3C4947;
        --out:#6C7A77; --outv:#BBCAC6; }}
.block-container {{padding-top:2.2rem; max-width:1180px;}}
header[data-testid="stHeader"] {{background:transparent;}}
h1, h2, h3 {{letter-spacing:-.4px;}}
section[data-testid="stSidebar"] {{border-right:1px solid var(--outv);}}
section[data-testid="stSidebar"] [data-testid="stSidebarNav"] {{display:none;}}

/* buttons */
button[kind="primary"], button[kind="primaryFormSubmit"] {{background:var(--p) !important; color:#fff !important;
    border:none !important; font-weight:600 !important;}}
button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover {{opacity:.9;}}
button[kind="secondary"], button[kind="secondaryFormSubmit"] {{background:#fff !important;
    border:1px solid var(--outv) !important; font-weight:600 !important; color:var(--on) !important;}}

/* sidebar */
.brand {{display:flex; align-items:center; gap:.55rem; margin:.2rem 0 1rem;}}
.brand .logo {{width:32px; height:32px; border-radius:6px; background:var(--p); color:#fff; display:flex;
              align-items:center; justify-content:center; font-size:1rem;}}
.brand .name {{font-weight:600; font-size:1rem;}}
section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] {{border-radius:6px; padding:.35rem .6rem;}}
section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"][aria-current="page"] {{background:var(--low);}}
section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"][aria-current="page"] span {{color:var(--p); font-weight:600;}}
.privacy {{background:var(--low); border-radius:10px; padding:.8rem .9rem; margin-top:2rem;}}
.privacy b {{font-size:.8rem;}} .privacy div {{font-size:.8rem; color:var(--onv);}}

/* generic */
.sub {{color:var(--onv); font-size:.95rem; margin:-.4rem 0 1.2rem;}}
.card {{background:var(--card); border:1px solid var(--outv); border-radius:10px; padding:1.1rem 1.3rem;
       box-shadow:0 1px 2px rgba(0,0,0,.04);}}
div[class*="st-key-card-"] {{background:var(--card); border:1px solid var(--outv); border-radius:10px;
       padding:1.1rem 1.3rem; box-shadow:0 1px 2px rgba(0,0,0,.04);}}
.stat .lbl {{display:flex; justify-content:space-between; font-size:.75rem; font-weight:600; color:var(--onv);}}
.stat .val {{font-family:'Wix Madefor Display',sans-serif; font-size:2.2rem; font-weight:700; margin-top:.6rem;
            font-variant-numeric:tabular-nums;}}
.stat .val.red {{color:var(--s);}} .stat .note {{font-size:.8rem; color:var(--onv);}}
.mono {{font-family:{MONO}; font-size:.78rem; color:var(--onv);}}
.pill {{display:inline-block; font-size:.7rem; font-weight:600; padding:.12rem .55rem; border-radius:999px;}}
.pill.HIGH {{background:var(--sc); color:#fff;}} .pill.MEDIUM {{background:var(--warn); color:#261600;}}
.pill.LOW {{background:var(--ok); color:#002114;}} .pill.done {{background:var(--ok); color:#002114;}}
.pill.todo {{background:#FDECC8; color:#7A4A00;}}
.st-wait {{color:#9B4426; font-weight:600;}} .st-ok {{color:var(--p); font-weight:600;}}
.st-muted {{color:var(--out); font-weight:600;}} .st-esc {{color:#7A4A00; font-weight:600;}}
.h2 {{font-family:'Wix Madefor Display',sans-serif; font-size:1.25rem; font-weight:600; margin-bottom:.8rem;}}
.row {{background:var(--low); border-radius:8px; padding:.85rem 1rem; display:flex; justify-content:space-between;
      align-items:center; margin-bottom:.6rem;}}
.row .t {{font-weight:600;}} .row .v {{font-size:.82rem; color:var(--onv);}}
.row .e {{color:var(--s); font-weight:600; font-variant-numeric:tabular-nums;}}
.prog {{height:6px; background:var(--mid); border-radius:99px; overflow:hidden; margin-top:.4rem;}}
.prog > div {{height:100%; background:var(--p);}}

/* finding table */
div.st-key-thead {{background:var(--low); border-top:1px solid var(--outv); border-bottom:1px solid var(--outv);
        padding:.5rem .3rem; margin-top:.6rem;}}
div[class*="st-key-frow-"] {{border-bottom:1px solid var(--mid); padding:.15rem 0;}}
div[class*="st-key-frow-"] button {{font-weight:600 !important; color:var(--on) !important; padding:0 !important;
    text-align:left;}}
div[class*="st-key-frow-"] button:hover {{color:var(--p) !important; text-decoration:underline;}}

/* finding detail */
.expo {{display:inline-block; background:#fff; border:1px solid var(--outv); border-radius:10px; padding:.8rem 1.1rem;
       text-align:right; margin:.4rem 0 1rem;}}
.expo .k {{font-size:.72rem; font-weight:600; color:var(--onv);}}
.expo .v {{font-family:'Wix Madefor Display',sans-serif; font-size:1.8rem; font-weight:700; color:var(--s);}}
.expo .n {{font-size:.75rem; color:var(--onv);}}
.chain {{display:flex; flex-wrap:wrap; align-items:center; gap:.55rem;}}
.node {{background:var(--low); border:1px solid var(--outv); border-radius:6px; padding:.4rem .7rem; font-size:.8rem;
       font-weight:600;}}
.node.abroad {{background:var(--sc); color:#fff; border-color:var(--sc);}}
.node.clause {{background:#fff; border-color:#F38764; color:#9B4426; font-family:{MONO}; font-weight:500;}}
.arrow {{color:var(--out);}}
.quote {{border-radius:10px; padding:1rem 1.15rem; background:#fff; height:100%; font-size:.92rem; line-height:1.6;}}
.quote.promise {{border:1px solid var(--outv);}} .quote.vendor {{border:1.5px solid var(--sc);}}
.quote.limit {{border:1px solid var(--outv);}}
.quote .qh {{font-weight:600; margin-bottom:.5rem;}}
.quote.promise .qh, .quote.limit .qh {{color:var(--p);}} .quote.vendor .qh {{color:var(--s);}}
.quote .src {{border-top:1px solid var(--mid); margin-top:.8rem; padding-top:.55rem; font-family:{MONO};
             font-size:.74rem; color:var(--onv);}}
.quote.vendor .src {{color:var(--s);}}
.quote .who {{font-size:.75rem; color:var(--onv); margin-top:.35rem;}} .quote .who.warn {{color:#9B4426; font-weight:600;}}
.soft {{background:var(--low); border-radius:10px; padding:1rem 1.15rem; height:100%; font-size:.88rem; color:var(--onv);}}
.soft .qh {{font-weight:600; color:var(--on); margin-bottom:.35rem;}} .soft.fix .qh {{color:var(--p);}}
.soft.plain {{border-left:4px solid var(--p); font-size:.98rem; color:var(--on); margin:.3rem 0 .9rem; height:auto;}}
.soft.plain .qh {{color:var(--p);}} .soft.plain .src {{font-size:.75rem; color:var(--onv); margin-top:.5rem;}}

/* start audit */
.step {{display:flex; align-items:center; gap:.6rem; font-family:'Wix Madefor Display',sans-serif; font-size:1.2rem;
       font-weight:600; margin-bottom:.6rem;}}
.step .n {{width:24px; height:24px; border-radius:99px; background:var(--p); color:#fff; font-size:.75rem;
          display:flex; align-items:center; justify-content:center;}}
div[class*="st-key-reader"] [role="radiogroup"] {{display:grid; grid-template-columns:1fr 1fr; gap:.6rem;}}
div[class*="st-key-reader"] [role="radiogroup"] > div {{border:1px solid var(--outv);
    border-radius:8px; padding:.75rem .85rem; background:#fff; margin:0;}}
div[class*="st-key-reader"] [role="radiogroup"] > div[data-selected="true"] {{
    border-color:var(--p); background:#E9F7F4;}}

/* flows page */
.flow {{display:flex; align-items:stretch; gap:.6rem; flex-wrap:wrap; margin:.4rem 0 1.1rem;}}
.box {{background:var(--low); border:1px solid var(--outv); border-radius:8px; padding:.6rem .8rem; min-width:150px;
      font-size:.8rem;}}
.box .r {{color:var(--onv); font-size:.72rem;}} .box .nm {{font-weight:600;}} .box .c {{color:var(--p); font-size:.75rem;}}
.box.abroad {{background:var(--sc); border-color:var(--sc); color:#fff;}}
.box.abroad .r, .box.abroad .c {{color:#FFE0E3;}}
.flowarrow {{align-self:center; color:var(--onv);}}
.ftitle {{font-size:.8rem; font-weight:600; color:var(--s);}}

/* report */
.bar {{height:10px; border-radius:99px; overflow:hidden; display:flex; background:var(--mid);}}
.legend {{font-size:.78rem; color:var(--onv); display:flex; gap:1rem; margin-top:.45rem;}}
.dot {{display:inline-block; width:8px; height:8px; border-radius:99px; margin-right:.3rem;}}
.vbar {{margin-bottom:.7rem;}} .vbar .top {{display:flex; justify-content:space-between; font-size:.8rem; font-weight:600;}}
.vbar .top span:last-child {{font-family:{MONO}; color:#9B4426; font-weight:500;}}
.ev {{border-bottom:1px solid var(--mid); padding:.7rem 0;}} .ev .t {{font-weight:600;}}

table.lib {{width:100%; border-collapse:collapse; font-size:.85rem; background:#fff;}}
table.lib th {{text-align:left; background:var(--low); font-size:.75rem; color:var(--onv); padding:.6rem .8rem;}}
table.lib td {{padding:.75rem .8rem; border-top:1px solid var(--mid);}}
</style>""", unsafe_allow_html=True)


# ----------------------------------------------------------------------------- helpers

def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def money(v) -> str:
    return f"€{v:,.0f}" if v else "—"


def is_abroad(name: str, country: str | None = None) -> bool:
    return any(k in f"{name} {country or ''}" for k in ABROAD)


def load() -> dict:
    with TrapGraph() as g:
        data = {"stats": g.stats(), "findings": g.findings(), "posture": g.posture(),
                "vendors": g.vendor_summary(),
                "docs": g.q("""MATCH (d:Document) OPTIONAL MATCH (d)-[:CONTAINS]->(c:Clause)
                               RETURN d.id AS id, d.name AS name, d.doc_type AS type, d.is_internal AS internal,
                                      d.counterparty AS counterparty, d.words AS words, count(c) AS clauses
                               ORDER BY internal DESC, name"""),
                "parties": {r["n"]: r for r in g.q("MATCH (p:Party) RETURN p.name AS n, p.country AS country, p.role AS role")},
                "flows": g.q("""MATCH (a:Party)-[e:SHARES_DATA_WITH]->(b:Party)
                                RETURN a.name AS a, b.name AS b, b.country AS country"""),
                "money": g.money_sections(), "money_ack": g.money_review(), "watch": g.watchlist()}
    report = st.session_state.get("report")
    if report is None and report_path().exists():
        report = json.loads(report_path().read_text(encoding="utf-8"))
    data["report"] = report
    return data


def page_title(title: str, sub: str = "", pill: str = ""):
    st.markdown(f"<h1 style='margin-bottom:.4rem'>{esc(title)} {pill}</h1>", unsafe_allow_html=True)
    if sub:
        st.markdown(f'<div class="sub">{sub}</div>', unsafe_allow_html=True)


def stat_card(label: str, value, icon: str, red: bool = False, note: str = "") -> str:
    return (f'<div class="card stat"><div class="lbl"><span>{label}</span><span>{icon}</span></div>'
            f'<div class="val{" red" if red else ""}">{value}</div>'
            + (f'<div class="note">{note}</div>' if note else "") + "</div>")


def pack_name(report: dict | None) -> str:
    if not report:
        return "Contract audit"
    return Path(report["pack"]).name.replace("_", " ").title()


def reader_name(report: dict | None) -> str:
    if not report:
        return ""
    ex = report["extractor"]
    names = {"hybrid": "Hybrid AI + offline rules", "ollama": "Local AI model", "groq": "Groq free tier",
             "rules": "Offline rules"}
    model = f" ({ex['model']})" if ex["backend"] != "rules" else ""
    return names.get(ex["backend"], ex["backend"]) + model


def when(report: dict | None) -> str:
    if not report:
        return ""
    t = datetime.fromisoformat(report["run_at"]).astimezone()
    return f"{t:%b} {t.day}, {t:%Y} at {t:%H:%M}"


def health_banner(d: dict):
    """Say loudly when the audit is incomplete or something still needs a human read."""
    rep = d["report"] or {}
    problems = list(rep.get("health", []))
    if d["money"] and not d["money_ack"]:
        problems.append(f"{len(d['money'])} section(s) mention money, penalties or deadlines but no rule covered them: "
                        "read them under 'Money clauses no rule covered' on the Audit results page.")
    if problems:
        st.warning("**Audit incomplete: check these before relying on it.**\n\n" +
                   "\n".join(f"- {p}" for p in problems), icon=":material/report:")


def open_finding(fid: str):
    st.session_state["sel"] = fid
    st.switch_page(P_DETAIL)


@st.cache_data(ttl=20, show_spinner=False)
def model_status() -> tuple[bool, str, str]:
    """(ready, model name, plain-language status) for the local AI model."""
    from trapgraph.extract import make_backend
    b = make_backend("hybrid")
    if b.available():
        return True, b.model, f"The local AI model ({b.model}) is ready."
    try:
        import urllib.request
        urllib.request.urlopen(b.host + "/api/tags", timeout=2)
        return False, b.model, (f"Ollama is running, but the model {b.model} is not downloaded yet. "
                                f"In a terminal, run: ollama pull {b.model}")
    except Exception:
        return False, b.model, "The local AI model is not available: Ollama is not running or not installed."


def welcome_guide(expanded: bool):
    """A founder should be able to use the app without help from the team."""
    ok, model, msg = model_status()
    reader = ("**Local model + offline rules safety net** (recommended; the model is ready)" if ok else
              "**Offline rules only** for now. " + msg + " Start the Ollama app, then reload, to use the AI reader.")
    with st.expander("New here? How to run your first check (2 minutes)", expanded=expanded,
                     icon=":material/school:"):
        st.markdown(f"""
1. **Start new audit → pick a folder.** The sample *Founder Contract Pack* is already selected, so you can try it now.
   For your own contracts, put your client contracts, privacy policy and vendor terms (PDF, Word, a saved web page
   or pasted text) in one folder.
2. **Check who each document is with.** The app guesses; fix any row marked *guess*. Your own promises (client
   contracts, privacy policy) are what vendor terms are checked against.
3. **Set your limits and pick a reader.** Use {reader}. A first read takes a few minutes per contract on a laptop;
   re-runs take seconds.
4. **Decide every finding.** Each card shows the exact quotes from both contracts, the data path, the money at
   stake and how it could be a false positive. Choose *Request redline*, *Accept risk*, *Reject* or *Escalate to
   lawyer*; accepting or rejecting needs a short reason.
5. **Read what no rule covered.** If the app lists money clauses it could not check, read them and confirm.
   Then the redline email draft unlocks. Nothing is ever sent for you.

The yellow **Audit incomplete** banner means something was not read or a figure was corrected: it tells you what
to check. This is decision support, not legal advice.
""")
        if st.button("Start my first audit", type="primary", icon=":material/play_arrow:", key="guide-start"):
            st.switch_page(P_START)


def no_audit_yet():
    st.info("No audit yet. Start one to see results here.")
    if st.button("Start new audit", type="primary", icon=":material/add_circle:"):
        st.switch_page(P_START)
    st.stop()


def chain_html(chain: list[str], parties: dict) -> str:
    parts = []
    for i, node in enumerate(chain):
        if "§" in node:
            cls, label = "node clause", node
        else:
            country = (parties.get(node) or {}).get("country")
            cls = "node abroad" if is_abroad(node, country) else "node"
            label = node + (f" ({country}, non-EU)" if country and is_abroad(node, country) else "")
        parts.append(f'<span class="{cls}">{esc(label)}</span>')
        if i < len(chain) - 1:
            parts.append('<span class="arrow">→</span>')
    return f'<div class="chain">{"".join(parts)}</div>'


def quote_html(c: dict, kind: str, heading: str) -> str:
    src = c.get("source")
    who = (f'<div class="who{" warn" if src == "rules" else ""}">{ {"rules": "📏", "watchlist": "👁"}.get(src, "🤖")} {SOURCE_LABEL[src]}</div>'
           if src in SOURCE_LABEL else "")
    return (f'<div class="quote {kind}"><div class="qh">{heading}</div>{esc(c["quote"])}'
            f'<div class="src">{esc(c["doc"])}, §{esc(c["section"])}</div>{who}</div>')


def plain_words_card(f: dict):
    """The AI model's short explanation of the flagged clause, checked against the contract; or why there is none."""
    if f.get("plain_status") == "ok" and f.get("plain"):
        st.markdown(f'<div class="soft plain"><div class="qh">In plain words</div>{esc(f["plain"])}'
                    f'<div class="src">🤖 Written by the AI model ({esc(f.get("plain_model"))}) from the quoted clause only. '
                    'Its figures and places were checked against the contract; the quote below is what counts.</div></div>',
                    unsafe_allow_html=True)
        return
    if f.get("plain_note"):
        st.caption(f["plain_note"])
    ready, _, _ = model_status()
    if not ready:
        st.caption("A plain-words explanation of this clause needs the local AI model. Start the Ollama app to get one.")
        return
    with st.container(key=f"plain-ask-{f['id']}"):
        if st.button("Explain this clause in plain words", icon=":material/translate:", type="secondary",
                     help="The local AI model reads only this clause and its section (about 30-60 seconds). "
                          "Nothing leaves your computer."):
            from trapgraph.explain import explain_finding, founder_company, local_backend
            from trapgraph.extract import Usage
            b = local_backend()
            if b is None:
                st.warning("The local AI model stopped answering. Start the Ollama app, then try again.")
                return
            with TrapGraph() as g:          # closed again before the model call, so other pages are not blocked
                us = founder_company(g)
            with st.spinner("The local AI model is reading this clause…"):
                r = explain_finding(f, b, Usage(backend="ollama", model=b.model), us=us)
            with TrapGraph() as g:
                g.set_plain(f["id"], r)
            st.rerun()


def read_more(c: dict):
    full = (c.get("full") or "").replace("**", "").strip()
    if full and " ".join(full.split()) != " ".join(c["quote"].split()):
        with st.expander(f"Read all of §{c['section']}"):
            st.write(full)


# ----------------------------------------------------------------------------- pages

def page_overview():
    d = load()
    health_banner(d)
    s, findings = d["stats"], d["findings"]
    hour = datetime.now().hour
    greet = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    left, right = st.columns([4, 1], vertical_alignment="center")
    with left:
        page_title(f"{greet}. Let's keep your contracts safe.",
                   "Review vendor commitments against your client promises before you sign.")
    if right.button("Start new audit", type="primary", icon=":material/add_circle:", width="stretch"):
        st.switch_page(P_START)
    first_time = not findings and not s["documents"]
    welcome_guide(expanded=first_time)
    if first_time:
        st.stop()

    open_f = [f for f in findings if f["status"] == OPEN]
    high_docs = {f["vendor_doc"] for f in findings
                 if f["severity"] == "HIGH" and f["status"] not in ("HUMAN_OVERRIDDEN", "ACCEPTED_RISK")}
    for col, html_ in zip(st.columns(4), [
            stat_card("Contracts analysed", s["documents"], "📄"),
            stat_card("Findings", s["findings"], "🚩"),
            stat_card("High-risk contracts", len(high_docs), "🛡️", red=True),
            stat_card("Pending decisions", s["pending"], "⏳")]):
        col.markdown(html_, unsafe_allow_html=True)
    st.write("")

    a, b = st.columns(2, gap="large")
    with a, st.container(key="card-hp"):
        top = sorted([f for f in findings if f["severity"] == "HIGH"], key=lambda f: -(f["exposure_eur"] or 0))[:3]
        h_l, h_r = st.columns([3, 1], vertical_alignment="center")
        h_l.markdown('<div class="h2">High-priority findings</div>', unsafe_allow_html=True)
        if h_r.button(f"View all {len(findings)}", type="tertiary"):
            st.switch_page(P_RESULTS)
        for f in top:
            r_l, r_r = st.columns([4, 1.3], vertical_alignment="center")
            r_l.markdown(f'<span class="mono">{f["id"]}</span> <span class="pill HIGH">High</span>'
                         f'<div style="font-weight:600;margin-top:.2rem">{esc(f["title"])}</div>'
                         f'<div style="font-size:.82rem;color:#3C4947">{esc(f["vendor"])}</div>', unsafe_allow_html=True)
            if r_r.button(money(f["exposure_eur"]), key=f"ov-{f['id']}", width="stretch"):
                open_finding(f["id"])
    with b:
        rep = d["report"]
        with st.container(key="card-recent"):
            done = s["pending"] == 0
            st.markdown(f'<div class="h2">Latest audit <span class="pill {"done" if done else "todo"}" '
                        f'style="float:right">{"All decided" if done else f"{s["pending"]} waiting"}</span></div>'
                        f'<div style="font-weight:600">{esc(pack_name(rep))}</div>'
                        f'<div style="font-size:.82rem;color:#3C4947">{s["documents"]} documents · {s["clauses"]} clauses · '
                        f'{s["data_flows"]} data flows · {esc(reader_name(rep))}</div>', unsafe_allow_html=True)
            st.write("")
            c1, c2 = st.columns([3, 1], vertical_alignment="center")
            c1.markdown(f'<div style="font-size:.85rem;font-weight:600">Pending human approvals</div>'
                        f'<div style="font-size:.82rem;color:#3C4947">{len(open_f)} finding(s) waiting for '
                        f'Accept risk, Reject, Escalate or Request redline</div>', unsafe_allow_html=True)
            if c2.button("Review", key="ov-review", width="stretch"):
                st.switch_page(P_RESULTS)
        st.write("")
        with st.container(key="card-activity"):
            st.markdown('<div class="h2">Audit activity</div>', unsafe_allow_html=True)
            if rep:
                t = rep["timings_measured"]
                ex = rep["extractor"]
                lines = [(f"{reader_name(rep)} scan finished", when(rep)),
                         (f"{ex['calls']} model call(s), {ex['total_tokens']:,} tokens, {ex.get('rules_added', 0)} clause(s) added by rules", ""),
                         (f"Graph built and {s['findings']} finding(s) raised in {t['total_s']:.1f} s", "")]
                for txt, tm in lines:
                    st.markdown(f'<div style="display:flex;justify-content:space-between;font-size:.88rem;margin:.25rem 0">'
                                f'<span>{esc(txt)}</span><span class="mono">{esc(tm)}</span></div>', unsafe_allow_html=True)


def save_founder_tags(folder: Path, me: str, infos: list, edited: list[dict]):
    """Save only what the founder changed, so a folder whose files already say who they are stays untouched."""
    by_label = {v[3]: k for k, v in ROLES.items()}
    tags = read_tags(folder)
    before = {i.file: i for i in infos}
    changed = False
    for row in edited:
        i = before[row["File"]]
        new = {"role": by_label[row["What it is"]], "counterparty": (row["Other party"] or "").strip(),
               "data_shared": (row["Data shared"] or "").strip()}
        if (new["role"], new["counterparty"], new["data_shared"]) != (i.role, i.counterparty, i.data_shared) \
                or i.origin == "guess":
            tags["documents"][i.file] = {**tags["documents"].get(i.file, {}), **new}
            changed = True
    if me and me != guess_self(folder):
        changed = True
    if changed:
        save_tags(folder, me or tags["self"], tags["documents"])


# ----------------------------------------------------------------------------- background audit

@st.cache_resource
def audit_job() -> dict:
    """One audit at a time for this app. It runs on its own thread, so clicking around, changing page or
    refreshing does not stop it, and a second 'Run audit' is refused instead of fighting over the database."""
    return {"thread": None, "id": 0, "progress": None, "report": None, "error": None, "started": 0.0,
            "shown": True}


def audit_running(job: dict) -> bool:
    return job["thread"] is not None and job["thread"].is_alive()


def start_audit(job: dict, folder, extractor: str, posture: dict, use_cache: bool):
    def progress(i, n, name, stage="reading"):
        job["progress"] = (i, n, name, stage)

    def work():
        try:
            with TrapGraph() as g:          # opened on this thread: Relate connections are thread-bound
                job["report"] = run_audit(g, folder, extractor, posture, use_cache=use_cache, progress=progress)
        except Exception as e:              # shown plainly on the Start page; never a stack trace
            job["error"] = str(e)

    job.update(id=job["id"] + 1, progress=None, report=None, error=None, started=time.time(), shown=False)
    job["thread"] = threading.Thread(target=work, name="audit", daemon=True)
    job["thread"].start()


def audit_progress_text(job: dict) -> tuple[float, str]:
    p = job["progress"]
    mins, secs = divmod(int(time.time() - job["started"]), 60)
    took = f"{mins} min {secs:02d} s" if mins else f"{secs} s"
    if not p:
        return 0.0, f"Starting… ({took})"
    i, n, name, stage = p
    what = f"Writing plain-words summaries: {name}" if stage == "explaining" else f"Reading {name}"
    return i / max(n, 1), f"{what} ({i + 1}/{n}) · {took} so far"


@st.fragment(run_every=1.5)
def audit_progress_live():
    """Refreshes only the progress bar; when the audit ends, reruns the page so its results open."""
    job = audit_job()
    if not audit_running(job):
        st.rerun(scope="app")
    frac, text = audit_progress_text(job)
    st.progress(frac, text=text)


def page_start():
    job = audit_job()
    if audit_running(job):
        page_title("Audit running", "The AI model is reading your contracts on this computer.")
        audit_progress_live()
        st.info("You can open other pages while it runs; it keeps going. Results open here when it is done. "
                "A first read with the local model takes about 1.5 minutes per document; saved readings take seconds.",
                icon=":material/hourglass_top:")
        st.stop()                           # nothing else on this page until the audit is done
    if not job["shown"]:                    # an audit just finished: show its result once
        job["shown"] = True
        if job["error"]:
            st.error(f"Audit could not run: {job['error']}")
        else:
            st.session_state["report"] = job["report"]
            st.session_state.pop("sel", None)
            st.switch_page(P_RESULTS)
    with TrapGraph() as g:
        saved = g.posture()
    if st.button("Back to overview", type="tertiary", icon=":material/arrow_back:"):
        st.switch_page(P_OVERVIEW)
    page_title("Start new audit", "Configure your contract folder, business rules and privacy mode in four simple steps.")

    with st.container(key="card-s1"):
        st.markdown('<div class="step"><span class="n">1</span>Select and tag your contracts</div>', unsafe_allow_html=True)
        pack = st.text_input("Folder containing your client agreements and vendor contracts", value=str(DEFAULT_PACK),
                             help="Defaults to the synthetic Founder Contract Pack. Reads .pdf, .docx, .html (a page "
                                  "saved with Ctrl+S), .txt and .md. Files never leave this machine unless you choose "
                                  "the Groq option.")
        folder = Path(pack.strip().strip('"'))
        infos, me, edited = [], "", None
        if not folder.is_dir():
            st.error("This folder does not exist. Paste the full path of the folder that holds your contracts.")
        else:
            me = st.text_input("Your company's legal name", value=guess_self(folder),
                               placeholder="e.g. Lumora Analytics SAS",
                               help="Used to tell your own promises apart from the other side's, and so it is never "
                                    "mistaken for a vendor.")
            infos = scan_folder(folder, me)
            readable = [i for i in infos if not i.problem]
            if readable:
                st.markdown("**Who is each document with?** We guessed from each file: check the rows marked "
                            "*guess*. Your answers are saved as `documents.json` in this folder.")
                labels = {k: v[3] for k, v in ROLES.items()}
                edited = st.data_editor(
                    [{"File": i.file, "What it is": labels[i.role], "Other party": i.counterparty,
                      "Data shared": i.data_shared, "Set by": i.origin} for i in readable],
                    key=f"tags-{folder}-{len(readable)}", hide_index=True, width="stretch",
                    disabled=["File", "Set by"],
                    column_config={
                        "What it is": st.column_config.SelectboxColumn(options=list(labels.values()), required=True,
                                                                       width="medium"),
                        "Other party": st.column_config.TextColumn(help="The client, the vendor, or End users"),
                        "Data shared": st.column_config.TextColumn(help="What data goes to or comes from them")})
            elif not infos:
                st.warning("No contracts found in this folder. Supported files: "
                           + ", ".join(sorted(SUPPORTED)) + ".")
            for i in infos:
                if i.problem:
                    st.warning(f"**{i.file}** will be skipped: {i.problem}", icon=":material/warning:")
            just_saved = st.session_state.pop("pasted", None)
            if just_saved:
                st.success(f"Saved **{just_saved}** to the folder. It is in the table above.", icon=":material/check:")
            with st.expander("Add a contract you can only read in a browser", icon=":material/content_paste:"):
                st.caption("Open the terms or DPA page, select all (Ctrl+A), copy, and paste it here. It is saved as a "
                           "text file in the folder above. A page saved with Ctrl+S (.html) or printed to PDF also works.")
                with st.form("paste", clear_on_submit=False, border=False):
                    c1, c2 = st.columns(2)
                    p_name = c1.text_input("Short name", placeholder="e.g. Acme Analytics DPA")
                    p_party = c2.text_input("Other party", placeholder="e.g. Acme Analytics Inc.")
                    p_role = st.radio("What it is", list(ROLES)[:3], format_func=lambda k: ROLES[k][3], index=2,
                                      horizontal=True)
                    p_text = st.text_area("Contract text", height=220)
                    if st.form_submit_button("Save to folder", icon=":material/save:"):
                        if len(p_text.split()) < 50 or not p_name.strip():
                            st.error("Give it a short name and paste the full contract text (at least 50 words).")
                        else:
                            stem = re.sub(r"[^\w\-]+", "_", p_name.strip())[:60].strip("_") or "pasted_contract"
                            target = folder / f"{stem}.txt"
                            n = 2
                            while target.exists():
                                target, n = folder / f"{stem}_{n}.txt", n + 1
                            target.write_text(p_text.replace("\r\n", "\n"), encoding="utf-8")
                            tags = read_tags(folder)
                            tags["documents"][target.name] = {"role": p_role, "name": p_name.strip(),
                                                              "counterparty": p_party.strip()}
                            save_tags(folder, me or tags["self"], tags["documents"])
                            st.session_state["pasted"] = target.name
                            st.rerun()
    st.write("")
    with st.container(key="card-s2"):
        st.markdown('<div class="step"><span class="n">2</span>Configure risk posture</div>', unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        max_renew = c1.number_input("Maximum auto-renewal commitment (€)", min_value=0.0, step=100.0,
                                    value=float(saved["max_auto_renew_eur"]))
        max_notice = c2.number_input("Maximum cancellation notice (days)", min_value=0, step=5,
                                     value=int(saved["max_notice_days"]))
        eu = st.checkbox("Data must stay in the EU", value=bool(saved["require_eu_residency"]))
        ai = st.checkbox("No AI training on our data", value=bool(saved["forbid_ai_training"]))
        ip = st.checkbox("Clients must own their deliverables", value=bool(saved["require_ip_ownership"]))
    st.write("")
    with st.container(key="card-s3"):
        st.markdown('<div class="step"><span class="n">3</span>Select clause reader</div>', unsafe_allow_html=True)
        with st.container(key="reader"):
            ok, model, msg = model_status()
            extractor = st.radio("Clause reader", list(EXTRACTORS), format_func=lambda k: EXTRACTORS[k][0],
                                 captions=[EXTRACTORS[k][1] for k in EXTRACTORS], label_visibility="collapsed",
                                 index=0 if ok else list(EXTRACTORS).index("rules"))
        if ok:
            st.caption(f"✅ {msg}")
        else:
            st.warning(f"{msg} The AI readers will not work until it is; **Offline rules only** is selected so you "
                       f"can still run a check now. To use the AI model: install Ollama (free, ollama.com), start it, "
                       f"run `ollama pull {model}`, then reload this page.", icon=":material/info:")
    st.write("")
    with st.container(key="card-s4"):
        st.markdown('<div class="step"><span class="n">4</span>Review and run</div>', unsafe_allow_html=True)
        fresh = st.checkbox("Ignore cached extractions (re-read every document with the model)", value=False)
        n_docs = sum(1 for r in (edited or []) if r["What it is"] != ROLES["SKIP"][3])
        st.caption(f"{n_docs} document{'s' if n_docs != 1 else ''} to read. A local model reads about one document "
                   "per 1.5 minutes on a CPU-only laptop; cached runs take seconds. "
                   "Nothing is sent or signed: every finding waits for your decision.")
        run = st.button("Run audit", type="primary", icon=":material/play_arrow:")

    if run:
        posture = {"max_auto_renew_eur": max_renew, "max_notice_days": max_notice,
                   "require_eu_residency": eu, "forbid_ai_training": ai, "require_ip_ownership": ip}
        job = audit_job()
        if audit_running(job):              # e.g. a second click, or another browser tab
            st.warning("An audit is already running. Wait for it to finish; its progress shows on this page.")
            st.stop()
        try:
            if edited is not None:
                save_founder_tags(folder, me, infos, edited)
        except Exception as e:
            st.error(f"Could not save the document tags: {e}")
            st.stop()
        start_audit(job, folder, extractor, posture, use_cache=not fresh)
        st.rerun()


def page_results():
    d = load()
    s, findings, rep = d["stats"], d["findings"], d["report"]
    if not findings and not s["documents"]:
        no_audit_yet()
    health_banner(d)
    decided = s["findings"] - s["pending"]
    with st.container(key="card-head"):
        l, r1, r2 = st.columns([4, 1.1, 1.1], vertical_alignment="center")
        l.markdown(f'<div class="h2" style="font-size:1.6rem;margin:0">{esc(pack_name(rep))} '
                   f'<span class="pill done">Completed</span></div>'
                   f'<div style="font-size:.85rem;color:#3C4947">Scanned {esc(when(rep))} · {s["documents"]} documents analysed · '
                   f'{s["findings"]} findings · {esc(reader_name(rep))}</div>', unsafe_allow_html=True)
        if r1.button("Data-flow graph", width="stretch"):
            st.switch_page(P_FLOWS)
        if r2.button("Redline draft", type="primary", width="stretch"):
            st.switch_page(P_REDLINE)
        pct = decided / max(s["findings"], 1)
        st.markdown(f'<div style="display:flex;justify-content:space-between;font-size:.8rem;font-weight:600;margin-top:.8rem">'
                    f'<span>Decision progress: {decided} of {s["findings"]} findings decided (redline draft unlocks at 100%'
                    f'{" and after you read the money clauses below" if d["money"] and not d["money_ack"] else ""})</span>'
                    f'<span style="color:#006B5F">{pct:.0%}</span></div><div class="prog"><div style="width:{pct*100:.0f}%"></div></div>',
                    unsafe_allow_html=True)
    st.write("")
    with st.container(key="card-table"):
        l, r = st.columns([2, 2], vertical_alignment="center")
        l.markdown('<div class="h2" style="margin:0">Findings</div>', unsafe_allow_html=True)
        n_wait = s["pending"]
        opts = [f"All ({len(findings)})", f"Waiting ({n_wait})", f"Decided ({len(findings) - n_wait})"]
        show = r.segmented_control("Show", opts, default=opts[0], label_visibility="collapsed") or opts[0]
        show = show.split(" ")[0]
        widths = [.8, .9, 3.2, 1.8, 1.2, 1.5]
        with st.container(key="thead"):
            for col, h in zip(st.columns(widths), ["Finding ID", "Risk", "Description", "Vendor", "Exposure", "Decision"]):
                col.markdown(f'<div style="font-size:.75rem;font-weight:600;color:#3C4947">{h}</div>', unsafe_allow_html=True)
        for f in findings:
            if show == "Waiting" and f["status"] != OPEN or show == "Decided" and f["status"] == OPEN:
                continue
            label, cls = STATUS[f["status"]]
            with st.container(key=f"frow-{f['id']}"):
                c = st.columns(widths, vertical_alignment="center")
                c[0].markdown(f'<span class="mono" style="color:#006B5F">{f["id"]}</span>', unsafe_allow_html=True)
                c[1].markdown(f'<span class="pill {f["severity"]}">{f["severity"].title()}</span>', unsafe_allow_html=True)
                if c[2].button(f["title"], key=f"open-{f['id']}", type="tertiary"):
                    open_finding(f["id"])
                c[3].markdown(f'<span style="font-size:.85rem;color:#3C4947">{esc(f["vendor"])}</span>', unsafe_allow_html=True)
                c[4].markdown(f'<span class="mono">{money(f["exposure_eur"])}</span>', unsafe_allow_html=True)
                c[5].markdown(f'<span class="st-{cls}" style="font-size:.82rem">{label}</span>', unsafe_allow_html=True)
    money_review_card(d)


def money_review_card(d: dict):
    """Safety net: money and deadline clauses that no reader or rule turned into a finding."""
    if not d["money"]:
        return
    st.write("")
    with st.container(key="card-money"):
        ack = d["money_ack"]
        st.markdown(f'<div class="h2" style="margin-bottom:.2rem">Money clauses no rule covered '
                    f'<span class="pill {"done" if ack else "todo"}">{"Reviewed" if ack else "To read"}</span></div>'
                    f'<div style="font-size:.88rem;color:#3C4947;margin-bottom:.7rem">These sections mention money, '
                    f'penalties, notice or liability, but no rule or watchlist phrase flagged them. Hidden costs often '
                    f'sit in exactly these places, so read them yourself.</div>', unsafe_allow_html=True)
        for m in d["money"]:
            with st.expander(f'{m["counterparty"]} · §{m["section"]} {m["heading"][:60]}  —  {", ".join(m["terms"])}'):
                st.markdown(f'<div class="quote vendor" style="border-width:1px">{esc(m["text"])}'
                            f'<div class="src">{esc(m["doc"])} §{esc(m["section"])}</div></div>', unsafe_allow_html=True)
        if ack:
            st.caption(f"Reviewed {ack['decided_at'][:16].replace('T', ' ')}: {ack['note']}")
        else:
            with st.form("money-ack", border=False):
                note = st.text_input("What did you check? (required)",
                                     placeholder="e.g. Read all 4: standard fees, no penalties or minimums")
                if st.form_submit_button("I have read these sections", type="primary"):
                    try:
                        with TrapGraph() as g:
                            g.ack_money_sections(note)
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))


def page_detail():
    d = load()
    findings, parties = d["findings"], d["parties"]
    if not findings:
        no_audit_yet()
    ids = [f["id"] for f in findings]
    if st.session_state.get("sel") not in ids:
        st.session_state["sel"] = next((f["id"] for f in findings if f["status"] == OPEN), ids[0])

    nav_l, nav_r = st.columns([3, 2], vertical_alignment="center")
    if nav_l.button("Back to audit results", type="tertiary", icon=":material/arrow_back:"):
        st.switch_page(P_RESULTS)
    pick = nav_r.selectbox("Finding", ids, index=ids.index(st.session_state["sel"]), label_visibility="collapsed",
                           format_func=lambda i: f"{i} · {next(x['title'] for x in findings if x['id'] == i)}")
    st.session_state["sel"] = pick
    f = next(x for x in findings if x["id"] == pick)

    sev_word = {"HIGH": "High risk", "MEDIUM": "Medium risk", "LOW": "Low risk"}.get(f["severity"], f["severity"])
    st.markdown(f'<span class="mono" style="color:#006B5F">{f["id"]}</span> <span class="pill {f["severity"]}">{sev_word}</span> '
                f'<span style="font-size:.85rem;font-weight:600;color:#3C4947">{esc(f["vendor"])}</span>', unsafe_allow_html=True)
    st.markdown(f'<h1 style="margin:.3rem 0 .2rem">{esc(f["title"])}</h1>'
                f'<div class="sub" style="margin:0 0 .4rem">{esc(f["summary"])} {esc(f["detail"])}</div>', unsafe_allow_html=True)
    plain_words_card(f)
    if f["exposure_eur"]:
        st.markdown(f'<div class="expo"><div class="k">Financial exposure</div><div class="v">{money(f["exposure_eur"])}</div>'
                    f'<div class="n">{esc(f["exposure_note"])}</div></div>', unsafe_allow_html=True)

    with st.container(key="card-chain"):
        l, r = st.columns([4, 1], vertical_alignment="center")
        chain_lbl = {"AUTO_RENEWAL_LOCKIN": "Clauses involved", "WATCHLIST_HIT": "Where it appears"}.get(
            f["rule"], "Data-flow chain")
        l.markdown(f'<div style="font-weight:600;margin-bottom:.6rem">{chain_lbl}</div>', unsafe_allow_html=True)
        if r.button("Open full graph", type="tertiary", key="full-graph"):
            st.switch_page(P_FLOWS)
        st.markdown(chain_html(f["chain"], parties), unsafe_allow_html=True)
    st.write("")

    promises = [c for c in f["clauses"] if c["role"] == "promise"]
    vendor_cl = [c for c in f["clauses"] if c["role"] == "vendor"]
    context = [c for c in f["clauses"] if c["role"] == "context"]
    q_l, q_r = st.columns(2, gap="medium")
    with q_l:
        if promises:
            for c in promises:
                st.markdown(quote_html(c, "promise", "What you promised"), unsafe_allow_html=True)
                read_more(c)
        elif f["rule"] == "WATCHLIST_HIT":
            st.markdown(f'<div class="quote limit"><div class="qh">Your watchlist</div>{esc(f["detail"])}<br><br>'
                        f'{esc(f["summary"])}<div class="src">My watchlist page</div></div>', unsafe_allow_html=True)
        else:
            p = d["posture"]
            st.markdown(f'<div class="quote limit"><div class="qh">Your limit</div>Maximum auto-renewal commitment '
                        f'{money(p["max_auto_renew_eur"])}; maximum cancellation notice {p["max_notice_days"]} days.'
                        f'<div class="src">Your risk posture (Start new audit, step 2)</div></div>', unsafe_allow_html=True)
    with q_r:
        for i, c in enumerate(vendor_cl + context):
            first = "What the contract says" if f["rule"] == "WATCHLIST_HIT" else "What the vendor contract says"
            st.markdown(quote_html(c, "vendor", first if i == 0 else "Related clause"),
                        unsafe_allow_html=True)
            read_more(c)
        add_to_watchlist_box(f, vendor_cl)
    st.write("")

    s_l, s_r = st.columns(2, gap="medium")
    s_l.markdown(f'<div class="soft"><div class="qh">Could this be a false positive?</div>{esc(f["caveat"])}</div>',
                 unsafe_allow_html=True)
    ask = ASKS.get(f["rule"], "").replace("{why}", f.get("summary", ""))
    s_r.markdown(f'<div class="soft fix"><div class="qh">What the redline would ask for</div>{esc(ask)}</div>',
                 unsafe_allow_html=True)
    st.write("")

    with st.container(key="card-decide"):
        label, cls = STATUS[f["status"]]
        vsrc = next((c.get("source") for c in vendor_cl), None)
        src_txt = SOURCE_LABEL.get(vsrc, "").split(":")[0]
        st.markdown(f'<div style="display:flex;justify-content:space-between;font-size:.85rem;margin-bottom:.5rem">'
                    f'<span style="color:#3C4947">{esc(src_txt) + " · " if src_txt else ""}The final decision is yours</span>'
                    f'<span class="st-{cls}">{label}</span></div>', unsafe_allow_html=True)
        for dec in f["decisions"]:
            st.markdown(f'<div class="mono">{esc(dec["decided_at"])} · {esc(dec["status"])} · '
                        f'{esc(dec.get("rationale") or "(no note)")}</div>', unsafe_allow_html=True)
        with st.form(f"decide-{f['id']}", clear_on_submit=True, border=False):
            note = st.text_input("Your reason (required to accept or reject)", key=f"n-{f['id']}",
                                 placeholder="e.g. Backups are encrypted, but the client MSA forbids any copy outside the EU")
            b = st.columns([1, 1, 1.3, 1.4])
            clicked = None
            if b[0].form_submit_button("Reject", width="stretch"):
                clicked = "reject"
            if b[1].form_submit_button("Accept risk", width="stretch"):
                clicked = "accept"
            if b[2].form_submit_button("Escalate to lawyer", width="stretch"):
                clicked = "escalate"
            if b[3].form_submit_button("Request redline", type="primary", width="stretch"):
                clicked = "redline"
            if clicked:
                try:
                    with TrapGraph() as g:
                        g.decide(f["id"], clicked, note)
                    nxt = [x["id"] for x in findings if x["status"] == OPEN and x["id"] != f["id"]]
                    if nxt:
                        st.session_state["sel"] = nxt[0]
                        st.toast(f"Saved. Next: {nxt[0]}", icon="✅")
                    else:
                        st.toast("All findings decided: the redline draft is unlocked.", icon="🔓")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


def add_to_watchlist_box(f: dict, vendor_cl: list[dict]):
    """One click from a clause that burned you to a rule that checks every future contract."""
    quote = vendor_cl[0]["quote"] if vendor_cl else ""
    with st.expander("Add wording from this clause to my watchlist", icon=":material/playlist_add:"):
        st.caption("Copy the few words that make this clause dangerous. Use ... for a gap, e.g. "
                   "\"may increase ... fees\". Every future audit checks all contracts for it.")
        with st.form(f"watch-{f['id']}", border=False):
            phrase = st.text_input("Words to watch for", value=" ".join(quote.split()[:6]))
            c1, c2 = st.columns([1, 3])
            sev = c1.selectbox("Risk", SEVERITIES, index=1)
            why = c2.text_input("Why it is dangerous (shown on every match)",
                                placeholder="e.g. A vendor raised our price 20% mid-contract with this clause")
            if st.form_submit_button("Add to my watchlist", icon=":material/add:"):
                try:
                    with TrapGraph() as g:
                        g.add_watch(phrase, sev, why)
                    st.success("Added. It will be checked in every audit from now on.")
                except ValueError as e:
                    st.error(str(e))


def page_watchlist():
    d = load()
    rep = d["report"] or {}
    page_title("My watchlist", "Wording you have learned to fear. Every contract in every audit is checked for it, "
                               "whichever reader you choose. Saved on this laptop and kept across audits.")
    folder = Path(rep.get("pack") or DEFAULT_PACK)
    try:
        docs = load_pack(folder)
    except Exception:
        docs = []
    with st.container(key="card-wadd"):
        st.markdown('<div class="h2">Add a phrase</div>', unsafe_allow_html=True)
        st.caption("Use ... for a gap of up to 12 words, e.g. \"terminate ... for any reason\". Case and punctuation "
                   "do not matter. With the AI reader, your phrases are also shown to the model so it can catch "
                   "reworded versions.")
        c1, c2 = st.columns([3, 1])
        phrase = c1.text_input("Words to watch for", key="w-phrase", placeholder="e.g. may suspend ... without notice")
        sev = c2.selectbox("Risk", SEVERITIES, index=1, key="w-sev")
        why = st.text_input("Why it is dangerous (shown on every match)", key="w-why",
                            placeholder="e.g. Our CRM was suspended for a week over a disputed invoice")
        if phrase.strip() and docs:
            try:
                n, ex = count_hits(docs, phrase)
                msg = f"Matches **{n}** sentence(s) in the last audited folder ({folder.name})."
                if n > 15:
                    st.warning(msg + " That is a lot: a narrower phrase keeps findings useful.", icon=":material/warning:")
                else:
                    st.caption(msg)
                for e in ex:
                    st.markdown(f'<div class="mono">{esc(e)}</div>', unsafe_allow_html=True)
            except ValueError as e:
                st.error(str(e))
        if st.button("Add to my watchlist", type="primary", icon=":material/add:"):
            try:
                with TrapGraph() as g:
                    g.add_watch(phrase, sev, why)
                for k in ("w-phrase", "w-why"):
                    st.session_state.pop(k, None)
                st.toast("Added. It is checked from the next audit on.", icon="✅")
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    st.write("")
    for title, src in (("Your phrases", "you"), ("Starter list: common money traps", "starter")):
        rows = [w for w in d["watch"] if (w.get("source") or "you") == src]
        if not rows and src == "you":
            continue
        with st.container(key=f"card-wl-{src}"):
            st.markdown(f'<div class="h2">{title} ({len(rows)})</div>', unsafe_allow_html=True)
            for w in rows:
                c = st.columns([2.2, .8, 4, 1.4, .8], vertical_alignment="center")
                c[0].markdown(f'<span style="font-weight:600">“{esc(w["phrase"])}”</span>', unsafe_allow_html=True)
                c[1].markdown(f'<span class="pill {w["severity"]}">{w["severity"].title()}</span>', unsafe_allow_html=True)
                c[2].markdown(f'<span style="font-size:.85rem;color:#3C4947">{esc(w["why"])}</span>', unsafe_allow_html=True)
                note = ("not checked yet" if w.get("hits") is None else f'{w["hits"]} match(es) last audit')
                if w.get("rejected", 0) >= 3:
                    note += f' · <span style="color:#9B4426;font-weight:600">rejected {w["rejected"]}×: narrow or delete?</span>'
                elif w.get("rejected"):
                    note += f' · rejected {w["rejected"]}×'
                c[3].markdown(f'<span class="mono">{note}</span>', unsafe_allow_html=True)
                if c[4].button("Delete", key=f"del-{w['id']}", type="tertiary", icon=":material/delete:"):
                    with TrapGraph() as g:
                        g.delete_watch(w["id"])
                    st.rerun()
        st.write("")


def page_redline():
    d = load()
    if not d["findings"]:
        no_audit_yet()
    try:
        with TrapGraph() as g:
            draft = build_redline(g)
    except GateClosed as e:
        page_title("Redline draft", "Built only from findings you decided to push back on.")
        with st.container(key="card-lock"):
            st.markdown(f'<div class="h2">🔒 Locked</div><div style="color:#3C4947">{esc(str(e).rstrip("."))}. Nothing '
                        f'is drafted until every finding is decided and every uncovered money clause is read.</div>',
                        unsafe_allow_html=True)
            if st.button("Go to the findings", type="primary"):
                st.switch_page(P_RESULTS)
        return
    OUT.mkdir(exist_ok=True)
    (OUT / "redline_draft.md").write_text(draft, encoding="utf-8")
    l, r = st.columns([4, 1.3], vertical_alignment="center")
    with l:
        page_title("Redline draft", "Draft only: nothing is sent. Built from your decisions and verbatim contract text.")
    r.download_button("Download draft (.md)", draft, file_name="redline_draft.md", type="primary",
                      icon=":material/download:", width="stretch")
    with st.container(key="card-draft"):
        st.markdown(draft)


def page_flows():
    d = load()
    findings, parties = d["findings"], d["parties"]
    if not d["flows"]:
        no_audit_yet()
    non_eu = sum(1 for r in d["flows"] if is_abroad(r["b"], r.get("country")))
    l, r = st.columns([3, 1.4], vertical_alignment="center")
    with l:
        page_title("Data-flow graph", f"{len(d['flows'])} mapped data transfers across your client agreements and vendor sub-processors.")
    r.markdown(f'<span class="pill" style="background:#E6F6EF;color:#006B5F">● EU</span> '
               f'<span class="pill HIGH">● Non-EU transfer ({non_eu})</span>', unsafe_allow_html=True)

    role_lbl = {"SELF": "You", "CLIENT": "Client", "VENDOR": "Vendor", "SUBPROCESSOR": "Sub-processor"}
    with st.container(key="card-chains"):
        shown = 0
        for f in findings:
            if f["rule"] == "AUTO_RENEWAL_LOCKIN":
                continue
            nodes = [n for n in f["chain"] if "§" not in n]
            if len(nodes) < 2:
                continue
            shown += 1
            boxes = []
            for i, n in enumerate(nodes):
                p = parties.get(n) or {}
                abroad = is_abroad(n, p.get("country"))
                role = "Location" if n not in parties else role_lbl.get(p.get("role"), (p.get("role") or "").title())
                ctry = p.get("country") or ""
                boxes.append(f'<div class="box{" abroad" if abroad else ""}"><div class="r">{esc(role)}</div>'
                             f'<div class="nm">{esc(n)}</div><div class="c">{esc(ctry + (" (non-EU)" if abroad else ""))}</div></div>')
                if i < len(nodes) - 1:
                    boxes.append('<div class="flowarrow">→</div>')
            h_l, h_r = st.columns([4, 1], vertical_alignment="center")
            h_l.markdown(f'<div class="ftitle">{f["id"]} · {esc(f["title"])} ({esc(f["vendor"])})</div>', unsafe_allow_html=True)
            if h_r.button(f"Inspect {f['id']}", key=f"insp-{f['id']}", type="tertiary"):
                open_finding(f["id"])
            st.markdown(f'<div class="flow">{"".join(boxes)}</div>', unsafe_allow_html=True)
        if not shown:
            st.write("No cross-document data chains were flagged.")
    st.write("")
    with st.expander("All mapped data flows (full graph)"):
        lines = ["digraph G {", 'bgcolor="transparent"; rankdir=LR;',
                 'node [shape=box, style="rounded,filled", fillcolor="#F0F4FB", color="#BBCAC6", fontcolor="#171C21", fontname="Helvetica"];',
                 'edge [color="#6C7A77"];']
        for r_ in d["flows"]:
            label = r_["b"] + (f"\\n({r_['country']})" if r_.get("country") else "")
            abroad = is_abroad(r_["b"], r_.get("country"))
            lines.append(f'"{r_["b"]}" [label="{label}", fillcolor="{"#DC2C4F" if abroad else "#F0F4FB"}", '
                         f'fontcolor="{"#FFFFFF" if abroad else "#171C21"}"];')
            lines.append(f'"{r_["a"]}" -> "{r_["b"]}";')
        lines.append("}")
        st.graphviz_chart("\n".join(lines), width="stretch")


def page_contracts():
    d = load()
    if not d["docs"]:
        no_audit_yet()
    page_title("Contracts", "The client agreements, policies and vendor contracts in the last audit.")
    by_doc: dict[str, list] = {}
    for f in d["findings"]:
        by_doc.setdefault(f["vendor_doc"], []).append(f)
    rows = []
    for doc in d["docs"]:
        fs = by_doc.get(doc["id"], [])
        sev = "HIGH" if any(f["severity"] == "HIGH" for f in fs) else "MEDIUM" if fs else "LOW"
        kind = "Your promise" if doc["internal"] else "Vendor contract"
        risk = ('<span class="mono">baseline</span>' if doc["internal"]
                else f'<span class="pill {sev}">{sev.title()}</span>')
        rows.append(f'<tr><td style="font-weight:600">{esc(doc["name"])}</td><td>{esc(doc["counterparty"])}</td>'
                    f'<td>{kind}</td><td class="mono">{doc["words"]}</td><td class="mono">{doc["clauses"]}</td>'
                    f'<td>{risk}</td><td class="mono">{len(fs) if not doc["internal"] else "—"}</td></tr>')
    st.markdown('<div class="card" style="padding:0;overflow:hidden"><table class="lib"><tr><th>Document</th>'
                '<th>Counterparty</th><th>Type</th><th>Words</th><th>Clauses read</th><th>Risk</th><th>Findings</th></tr>'
                + "".join(rows) + "</table></div>", unsafe_allow_html=True)
    rep = d["report"]
    if rep:
        for f in rep.get("skipped_files", []):
            st.warning(f"**{f['file']}** was skipped: {f['reason']}", icon=":material/warning:")
        st.caption(f"Folder: {rep['pack']}. To audit other contracts, choose a different folder in Start new audit.")


def page_report():
    d = load()
    s, findings, rep = d["stats"], d["findings"], d["report"]
    if not rep:
        no_audit_yet()
    n_high = sum(f["severity"] == "HIGH" for f in findings)
    n_med = sum(f["severity"] == "MEDIUM" for f in findings)
    pill = '<span class="pill HIGH">High overall risk</span>' if n_high else ""
    l, r = st.columns([4, 1.3], vertical_alignment="center")
    with l:
        page_title("Run report", f"{esc(pack_name(rep))} · Completed {esc(when(rep))} · {esc(reader_name(rep))}", pill)
    r.download_button("Download report (.json)", json.dumps(rep, indent=2), file_name="run_report.json",
                      type="primary", icon=":material/download:", width="stretch")

    largest = max((f["exposure_eur"] or 0 for f in findings), default=0)
    non_eu = [r_ for r_ in d["flows"] if is_abroad(r_["b"], r_.get("country"))]
    for col, html_ in zip(st.columns(4), [
            stat_card("Contracts analysed", s["documents"], "📄", note=f"{s['clauses']} clauses · {s['data_flows']} data flows"),
            stat_card("Total findings", s["findings"], "🚩", note=f"{s['findings'] - s['pending']} decided · {s['pending']} pending"),
            stat_card("Largest exposure", money(largest), "€", red=True, note="Indicative, per finding; not summed"),
            stat_card("Data-flow risk", f"{len(non_eu)} non-EU", "🌍", red=bool(non_eu),
                      note=", ".join(sorted({r_['b'] for r_ in non_eu}))[:60] or "All flows inside the EU")]):
        col.markdown(html_, unsafe_allow_html=True)
    st.write("")

    a, b = st.columns(2, gap="large")
    with a, st.container(key="card-sev"):
        tot = max(len(findings), 1)
        st.markdown(f'<div class="h2">Severity and resolution</div>'
                    f'<div class="bar"><div style="width:{n_high / tot * 100:.0f}%;background:#DC2C4F"></div>'
                    f'<div style="width:{n_med / tot * 100:.0f}%;background:#F59E0B"></div></div>'
                    f'<div class="legend"><span><span class="dot" style="background:#DC2C4F"></span>High: {n_high}</span>'
                    f'<span><span class="dot" style="background:#F59E0B"></span>Medium: {n_med}</span></div>',
                    unsafe_allow_html=True)
        st.write("")
        ex, t = rep["extractor"], rep["timings_measured"]
        st.markdown(f'<div class="soft"><div class="qh">How this run was made (measured)</div>'
                    f'Reader: {esc(reader_name(rep))}. Model calls: {ex["calls"]} (retries {ex["retries"]}, cache hits '
                    f'{ex["cache_hits"]}). Tokens: {ex["total_tokens"]:,}. Clauses added by the rules safety net: '
                    f'{ex.get("rules_added", 0)}. Total time: {t["total_s"]:.1f} s.'
                    + (f' Fallbacks: {esc("; ".join(ex["fallbacks"]))}.' if ex.get("fallbacks") else "")
                    + '</div>', unsafe_allow_html=True)
    with b, st.container(key="card-vend"):
        st.markdown('<div class="h2">Risk by vendor</div>', unsafe_allow_html=True)
        per: dict[str, dict] = {}
        for f in findings:
            v = per.setdefault(f["vendor"], {"n": 0, "exp": 0, "high": 0})
            v["n"] += 1
            v["high"] += f["severity"] == "HIGH"
            v["exp"] = max(v["exp"], f["exposure_eur"] or 0)
        top_n = max((v["n"] for v in per.values()), default=1)
        for name, v in sorted(per.items(), key=lambda kv: (-kv[1]["n"], -kv[1]["exp"])):
            color = "#DC2C4F" if v["high"] else "#F59E0B"
            st.markdown(f'<div class="vbar"><div class="top"><span>{esc(name)}</span>'
                        f'<span>{money(v["exp"])} · {v["n"]} finding(s)</span></div>'
                        f'<div class="bar" style="height:7px;margin-top:.3rem"><div style="width:{v["n"] / top_n * 100:.0f}%;'
                        f'background:{color}"></div></div></div>', unsafe_allow_html=True)
    st.write("")

    with st.container(key="card-evidence"):
        st.markdown('<div class="h2">Key evidence</div>', unsafe_allow_html=True)
        for f in findings:
            vend = next((c for c in f["clauses"] if c["role"] == "vendor"), None)
            prom = next((c for c in f["clauses"] if c["role"] == "promise"), None)
            ref = (f"{vend['doc']}, §{vend['section']}" if vend else "") + (
                f"  vs  {prom['doc']}, §{prom['section']}" if prom else "  vs  your risk posture")
            e_l, e_r = st.columns([5, 1], vertical_alignment="center")
            e_l.markdown(f'<div class="t" style="font-weight:600">{f["id"]} · {esc(f["title"])} '
                         f'<span class="st-{STATUS[f["status"]][1]}" style="font-size:.78rem">({STATUS[f["status"]][0]})</span></div>'
                         f'<div class="mono">{esc(ref)}</div>', unsafe_allow_html=True)
            if e_r.button("Inspect", key=f"ev-{f['id']}", type="tertiary"):
                open_finding(f["id"])
    with st.expander("Raw run report (JSON)"):
        st.json(rep)


# ----------------------------------------------------------------------------- navigation

P_OVERVIEW = st.Page(page_overview, title="Overview", icon=":material/home:", default=True)
P_START = st.Page(page_start, title="Start new audit", icon=":material/tune:", url_path="start")
P_RESULTS = st.Page(page_results, title="Audit results", icon=":material/fact_check:", url_path="results")
P_DETAIL = st.Page(page_detail, title="Findings", icon=":material/warning:", url_path="finding")
P_REDLINE = st.Page(page_redline, title="Redline draft", icon=":material/summarize:", url_path="redline")
P_FLOWS = st.Page(page_flows, title="Data-flow graph", icon=":material/account_tree:", url_path="flows")
P_CONTRACTS = st.Page(page_contracts, title="Contracts", icon=":material/folder_shared:", url_path="contracts")
P_REPORT = st.Page(page_report, title="Run report", icon=":material/monitoring:", url_path="report")
P_WATCH = st.Page(page_watchlist, title="My watchlist", icon=":material/visibility:", url_path="watchlist")
PAGES = [P_OVERVIEW, P_START, P_RESULTS, P_DETAIL, P_REDLINE, P_FLOWS, P_CONTRACTS, P_WATCH, P_REPORT]

nav = st.navigation(PAGES, position="hidden")
with st.sidebar:
    st.markdown('<div class="brand"><div class="logo">🛡️</div><div class="name">Hidden Clause Finder</div></div>',
                unsafe_allow_html=True)
    for p in PAGES:
        st.page_link(p)
    if audit_running(audit_job()):
        st.caption("⏳ " + audit_progress_text(audit_job())[1])
        st.page_link(P_START, label="See audit progress", icon=":material/hourglass_top:")
    st.markdown('<div class="privacy"><b>Local privacy mode</b><div>With a local reader, contracts stay on your '
                'device. Decision support, not legal advice.</div></div>', unsafe_allow_html=True)
try:
    nav.run()
except GraphBusy as e:                      # the database is held elsewhere for too long: say so, no stack trace
    st.warning(str(e), icon=":material/hourglass_top:")
    if st.button("Try again", type="primary"):
        st.rerun()
