"""The founder's watchlist and the money-clause safety net.

Two deterministic checks that run on every audit, whichever reader is used, so a hidden clause
that costs money is never missed just because the AI model skipped it:

1. Watchlist phrases: wording the founder (or the starter list) knows to be dangerous. Every
   sentence that matches becomes a finding, with the founder's own reason attached. When an AI
   reader is used, the phrases are also given to the model so it can catch reworded versions.
2. Money coverage: every section that talks about money, penalties, notice or liability but that
   no finding points at is listed for the founder to read. The redline stays locked until they
   confirm they have.

Nothing here decides a clause is illegal; it only makes sure a human looks at it.
"""
from __future__ import annotations

import hashlib
import re

from .chunker import Document
from .schema import normalize

SEVERITIES = ("HIGH", "MEDIUM", "LOW")

# Wording that commonly costs founders money. Kept deliberately specific: a phrase that matches
# every page is noise, and noise gets ignored.
STARTER = [
    ("indemnify", "HIGH", "You may have to pay the other side's losses, legal fees or fines, often with no upper limit."),
    ("liquidated damages", "HIGH", "A fixed penalty you owe if you breach, whatever the real damage."),
    ("minimum commitment", "HIGH", "You pay for a minimum volume or term even if you use less or leave early."),
    ("minimum annual", "MEDIUM", "A minimum yearly spend you owe even if you use less."),
    ("non-refundable", "MEDIUM", "Money paid up front is lost if you cancel or the service fails."),
    ("early termination fee", "HIGH", "Leaving before the end of the term costs a fee."),
    ("remaining fees", "HIGH", "Cancelling early can make the rest of the term's fees due at once."),
    ("acceleration", "MEDIUM", "All future payments can become due immediately."),
    ("late payment ... interest", "MEDIUM", "Late payment adds interest or fees."),
    ("may change ... prices", "MEDIUM", "The vendor can raise prices during your contract."),
    ("may increase ... fees", "MEDIUM", "The vendor can raise fees during your contract."),
    ("at its sole discretion", "MEDIUM", "The other side can decide alone, with no limit or appeal."),
    ("may modify these terms", "MEDIUM", "The other side can change the contract after you sign."),
    ("unlimited liability", "HIGH", "Your possible loss has no ceiling."),
    ("overage", "MEDIUM", "Usage above your plan is billed extra, sometimes at high rates."),
    ("price per ... in excess of", "MEDIUM", "Usage above a limit is billed extra."),
    ("exclusive ... supplier", "MEDIUM", "You may be forbidden from using competitors."),
    ("personally guarantee", "HIGH", "A founder can become personally liable for the company's debts."),
    ("waive ... right to", "MEDIUM", "You give up a right, such as a refund, a claim or a jury trial."),
    ("set-off", "LOW", "The other side may deduct disputed amounts from what it owes you."),
]

# Words that make a section matter for money or deadlines.
MONEY = re.compile(
    r"(€\s?\d[\d,.]*|\beur\s?\d[\d,.]*|\d[\d,.]*\s?eur\b|[$£]\s?\d[\d,.]*|"
    r"\b(?:fees?|prices?|pricing|payments?|pay|payable|penalt\w*|interest|charges?|invoic\w*|refund\w*|"
    r"liabilit\w*|liable|indemnif\w*|damages|compensat\w*|terminat\w*|renew\w*|notice|minimum)\b)", re.I)
CURRENCY = re.compile(r"[€$£]|\d\s?eur\b|\beur\s?\d", re.I)


def watch_id(phrase: str) -> str:
    return "W-" + hashlib.sha256(normalize(phrase).encode()).hexdigest()[:8]


def phrase_regex(phrase: str) -> re.Pattern:
    """`may change ... prices` -> `may change`, then up to 12 words, then `prices`. Case and spacing don't matter."""
    parts = [p.strip() for p in re.split(r"\.\.\.|…|\*", phrase) if p.strip()]
    if not parts:
        raise ValueError("Type a word or phrase to watch for.")
    words = [r"\W+".join(re.escape(w) for w in re.findall(r"[\w'’-]+", p)) for p in parts]
    if not all(words):
        raise ValueError("Use letters or numbers in the phrase.")
    body = r"\W+(?:[\w'’-]+\W+){0,12}?".join(words)
    return re.compile(rf"(?<![\w-]){body}(?![\w-])", re.I)


def _sentences(text: str) -> list[str]:
    from .extract import _sentences as split   # same sentence splitter as the offline rules reader
    return split(text)


def matches(doc: Document, phrases: list[dict]) -> list[dict]:
    """Clauses for every sentence in the document that matches a watch phrase."""
    out, seen = [], set()
    compiled = []
    for w in phrases:
        try:
            compiled.append((w, phrase_regex(w["phrase"])))
        except ValueError:
            continue
    for s in doc.sections:
        norm_section = normalize(s.text)
        for sent in _sentences(s.text):
            for w, rx in compiled:
                if (s.section, w["id"]) in seen or not rx.search(sent):
                    continue
                if normalize(sent) not in norm_section:      # never quote anything that is not in the contract
                    continue
                seen.add((s.section, w["id"]))
                out.append({"section": s.section, "verbatim_quote": sent, "category": "WATCHLIST",
                            "stance": "FLAGGED", "amount_eur": None, "notice_days": None, "term_months": None,
                            "percent": None, "data_flows": [], "watch_id": w["id"], "source": "watchlist"})
    return out


def count_hits(docs: list[Document], phrase: str) -> tuple[int, list[str]]:
    """How often a phrase would fire in these documents, with up to 3 example sentences."""
    rx = phrase_regex(phrase)
    n, examples = 0, []
    for d in docs:
        for s in d.sections:
            for sent in _sentences(s.text):
                if rx.search(sent):
                    n += 1
                    if len(examples) < 3:
                        examples.append(f"{d.name} §{s.section}: {sent[:180]}")
    return n, examples


def prompt_section(phrases: list[dict]) -> str:
    """Extra instructions for the AI reader, so it also catches reworded versions of watch phrases."""
    if not phrases:
        return ""
    items = "\n".join(f"  {i}. \"{w['phrase']}\" - {w['why']}" for i, w in enumerate(phrases, 1))
    return ("\n\nThe founder's WATCHLIST of wording that has cost them money before:\n" + items + "\n"
            "If a passage has the same effect as a watchlist item, even in different words, also output a clause "
            "with category WATCHLIST, stance FLAGGED and watch_item set to the item number. Copy the quote word "
            "for word as usual.")


def uncovered_money_sections(docs: list[Document], covered: set[tuple[str, str]]) -> list[dict]:
    """Sections of the other side's documents that mention money or deadlines and that no finding covers."""
    out = []
    for d in docs:
        if d.role == "PRIVACY":
            continue
        for s in d.sections:
            if (d.id, s.section) in covered:
                continue
            hits = sorted({m.group(0).lower().strip() for m in MONEY.finditer(s.text)})
            if len(hits) >= 2 or any(CURRENCY.search(h) for h in hits):
                out.append({"doc_id": d.id, "doc": d.name, "counterparty": d.counterparty, "section": s.section,
                            "heading": s.heading, "terms": hits[:6], "text": s.text})
    return out
