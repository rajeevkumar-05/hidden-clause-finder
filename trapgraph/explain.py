"""'In plain words': a short explanation of each flagged clause, written by the free AI model for founders who
are not lawyers.

The model sees only the flagged clause(s) and their section, never the rest of the pack, and it does not
decide anything: the finding, its figures and its severity come from the rules. Before an explanation is
shown it is checked against the contract text it was given:
  - every figure written in digits must appear in that text (a yearly figure may be 12 x a stated monthly one);
  - every non-EU place it names must appear in that text;
  - it must not reassure ("harmless", "protects you", "nothing to worry about"...);
  - it must be short (at most 90 words).
One retry with the exact problem; if it still fails the explanation is hidden and the page says why.
The verbatim quote, not this summary, is what the founder decides on.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
from pathlib import Path

from .extract import ROOT, Usage, _parse_json, make_backend
from .schema import NON_EU_PLACES, numbers_in

CACHE_DIR = ROOT / ".cache" / "plain"
MAX_WORDS = 90
SECTION_CHARS = 3000

PLAIN_PROMPT = """You explain contract wording to a startup founder who is not a lawyer.
Write 1 to 3 short sentences in plain, everyday English: what the clause lets the other party do, or makes the
founder do, and what that means in practice for the founder's business.
Rules:
- Say "you" for the founder's company and use the other party's name. Contracts may call them "Customer",
  "Supplier", "Client" or "Provider": you are told which company is the founder's, so get the direction right.
- Use only what the given contract text says. Do not add figures, dates, durations, names, countries or facts that
  are not written there, and do not claim what the clause does NOT allow unless the text says so. Copy any figure
  exactly as written.
- Describe; do not reassure or sell. Never say the clause is good, harmless, helpful or protective for the founder.
- Do not judge whether to sign and do not give legal advice.
- No legal jargon; if you must use a legal term, explain it in the same sentence.
- At most 70 words.
Return JSON: {"plain": "<your explanation>"}"""

PLAIN_SCHEMA = {"type": "object", "properties": {"plain": {"type": "string"}}, "required": ["plain"]}

# "US" is a place only in capitals ("us" is a pronoun); the other names are checked case-insensitively.
_US = re.compile(r"\bU\.?S\.?A?\b(?!\w)")
# A flagged clause is described, never sold: wording that tells the founder not to worry is rejected.
_REASSURE = re.compile(r"\b(harmless|no risk|low risk|nothing to worry|no need to worry|don'?t worry|safe for you|"
                       r"good for (?:you|your)|protects? (?:you|your)|benefits? (?:you|your)|in your favou?r|"
                       r"helps? (?:to )?(?:keep|protect|run) (?:you|your))", re.I)
_PLACES = re.compile(NON_EU_PLACES.replace(r"\busa?\b|u\.s\.|", ""), re.I)


def founder_company(g) -> str:
    rows = g.q("MATCH (s:Party {role: 'SELF'}) RETURN s.name AS n")
    return rows[0]["n"] if rows else ""


def source_text(f: dict, us: str = "") -> str:
    """The contract text the model is given for finding f: who is who, its vendor clause(s) and the lead
    clause's section."""
    vendor = [c for c in f["clauses"] if c["role"] in ("vendor", "context")]
    if not vendor:
        return ""
    lead = vendor[0]
    parts = [f'Contract: {lead["doc"]}']
    if us:
        parts.append(f'The founder\'s company ("you"): {us}. The other party: {f.get("vendor") or "the vendor"}.')
    parts.append(f'Clause §{lead["section"]}: "{lead["quote"]}"')
    parts += [f'Related clause §{c["section"]}: "{c["quote"]}"' for c in vendor[1:4]]
    full = " ".join((lead.get("full") or "").replace("**", "").split())
    if full and full != " ".join(lead["quote"].split()):
        parts.append(f'Whole section §{lead["section"]} for context: {full[:SECTION_CHARS]}')
    return "\n".join(parts)


def check_plain(text: str, source: str) -> str | None:
    """None if the explanation only states what the source says; otherwise the problem, in plain words."""
    text = " ".join((text or "").split())
    if not text:
        return "the explanation was empty"
    if len(text.split()) > MAX_WORDS:
        return f"the explanation was longer than {MAX_WORDS} words"
    m = _REASSURE.search(text)
    if m:
        return f'it reassured ("{m.group(0)}") instead of describing what the clause allows'
    seen = numbers_in(source)
    ok = {round(n, 2) for n in seen} | {round(n * 12, 2) for n in seen} | {round(n / 12, 2) for n in seen}
    for n in numbers_in(text, words=False):
        if round(n, 2) not in ok:
            shown = f"{n:,.0f}" if n == int(n) else f"{n:,.2f}"
            return f"it mentioned the figure {shown}, which is not written in the clause"
    low = source.lower()
    for m in _PLACES.finditer(text):
        if m.group(0).lower() not in low:
            return f'it mentioned "{m.group(0)}", which the clause does not name'
    for m in _US.finditer(text):
        if not _US.search(source) and "united states" not in low:
            return f'it mentioned "{m.group(0)}", which the clause does not name'
    return None


def _cache_path(backend, prompt: str) -> Path:
    h = hashlib.sha256((backend.name + backend.model + PLAIN_PROMPT + prompt).encode()).hexdigest()[:16]
    return CACHE_DIR / f"{h}.json"


def explain_finding(f: dict, backend, usage: Usage, use_cache: bool = True, us: str = "") -> dict:
    """{plain, status: ok|hidden|failed, note, model} for one finding. Never raises for model trouble.
    us: the founder's company name, so the model knows which side "you" is."""
    source = source_text(f, us)
    if not source:
        return {"plain": "", "status": "failed", "note": "No contract clause to explain.", "model": backend.model}
    prompt = source + "\n\nExplain the clause above in plain English."
    cache = _cache_path(backend, prompt)
    if use_cache and cache.exists():
        usage.cache_hits += 1
        return json.loads(cache.read_text(encoding="utf-8"))
    backend.schema = PLAIN_SCHEMA
    messages = [{"role": "system", "content": PLAIN_PROMPT}, {"role": "user", "content": prompt}]
    result = None
    for attempt in range(2):
        t0 = time.perf_counter()
        try:
            text, pt, ct = backend.chat(messages)
        except (urllib.error.URLError, TimeoutError, KeyError, OSError) as e:
            usage.fallbacks.append(f"{f['id']}: {type(e).__name__}")
            return {"plain": "", "status": "failed", "model": backend.model,
                    "note": "The AI model did not answer, so there is no plain-words summary. Read the quote below."}
        finally:
            usage.seconds += time.perf_counter() - t0
        usage.calls += 1
        usage.prompt_tokens += pt
        usage.completion_tokens += ct
        try:
            plain = " ".join(str(_parse_json(text).get("plain", "")).split())
            problem = check_plain(plain, source)
        except (json.JSONDecodeError, ValueError, AttributeError):
            plain, problem = "", "the answer was not valid JSON"
        if problem is None:
            result = {"plain": plain, "status": "ok", "note": "", "model": backend.model}
            break
        if attempt == 0:
            usage.retries += 1
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": f"Problem: {problem}. Rewrite it using only what the contract "
                                                     "text says, and return the JSON again."}]
        else:
            usage.dropped_clauses += 1
            result = {"plain": "", "status": "hidden", "model": backend.model,
                      "note": f"The AI model's summary was hidden because {problem}. Read the quote below."}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def local_backend():
    """The local model, or None if it is not ready. On-demand explanations never use a cloud model."""
    b = make_backend("hybrid")
    return b if b.available() else None


def explain_all(g, kind: str, use_cache: bool = True, progress=None) -> Usage | None:
    """Write a plain-words summary on every finding. Skipped (None) for the offline rules or when the
    model is not reachable: findings then simply have no summary."""
    if kind == "rules":
        return None
    backend = make_backend(kind)
    if backend is None or not backend.available():
        return None
    usage = Usage(backend=kind, model=backend.model)
    findings, us = g.findings(), founder_company(g)
    g.release()          # model calls can take minutes: do not hold the database meanwhile
    results = {}
    for i, f in enumerate(findings):
        if progress:
            progress(i, len(findings), f["id"], "explaining")
        results[f["id"]] = explain_finding(f, backend, usage, use_cache, us)
    for fid, r in results.items():
        g.set_plain(fid, r)
    return usage
