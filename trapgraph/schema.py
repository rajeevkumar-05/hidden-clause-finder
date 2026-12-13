"""The clause schema every extractor must satisfy, plus a dependency-free validator.

Validation is strict on purpose: a clause whose verbatim_quote is not found in the
source section is rejected, so every finding shown to the founder is grounded in text
that really exists in the contract.
"""
from __future__ import annotations

import re

STANCES: dict[str, list[str]] = {
    "DATA_RESIDENCY": ["EU_ONLY", "NON_EU_TRANSFER"],
    "AI_TRAINING": ["FORBIDDEN", "PERMITTED"],
    "SUBPROCESSOR": ["NOTICE_PERIOD"],
    "AUTO_RENEWAL": ["AUTO_RENEWS"],
    "FEES": ["RECURRING_FEE"],
    "PRICE_CHANGE": ["INCREASE_ALLOWED"],
    "TERMINATION": ["NO_REFUND_LOCKIN", "CANCEL_ANYTIME"],
    "IP_OWNERSHIP": ["CUSTOMER_OWNS", "VENDOR_LICENSE"],
    "LIABILITY": ["CAP"],
}
CATEGORIES = list(STANCES)

CATEGORY_HELP = {
    "DATA_RESIDENCY": "where data is stored/replicated/transferred. EU_ONLY = a promise or rule that data stays in the EU; NON_EU_TRANSFER = data is (or may be) stored, replicated, transferred to or processed by an entity located outside the EU (e.g. the United States). Hosting inside an EU/EEA country (France, Germany, Ireland, Finland...) is EU_ONLY, not a transfer.",
    "AI_TRAINING": "use of data to train/fine-tune/improve AI or ML models. FORBIDDEN = it is prohibited; PERMITTED = it is allowed or happens (even with opt-out).",
    "SUBPROCESSOR": "notice before adding sub-processors. Put the number of days in notice_days.",
    "AUTO_RENEWAL": "contract renews automatically. notice_days = days of notice needed to stop renewal; term_months = renewal term length.",
    "FEES": "recurring price. amount_eur = ANNUAL amount in EUR (multiply monthly by 12). Use per-seat price if seats unknown.",
    "PRICE_CHANGE": "vendor may raise prices. percent = maximum increase.",
    "TERMINATION": "NO_REFUND_LOCKIN = fees owed for the rest of the term even after cancelling; CANCEL_ANYTIME = can cancel without penalty.",
    "IP_OWNERSHIP": "CUSTOMER_OWNS = the customer/client owns content or deliverables; VENDOR_LICENSE = the vendor gets a broad licence (perpetual/irrevocable/marketing) over customer content or outputs.",
    "LIABILITY": "liability cap. amount_eur = the cap in EUR if a fixed amount is stated, else null.",
}

CLAUSE_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "clauses": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "section": {"type": "string"},
                    "verbatim_quote": {"type": "string"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "stance": {"type": "string"},
                    "amount_eur": {"type": ["number", "null"]},
                    "notice_days": {"type": ["integer", "null"]},
                    "term_months": {"type": ["integer", "null"]},
                    "percent": {"type": ["number", "null"]},
                    "data_flows": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "recipient": {"type": "string"},
                                "country": {"type": ["string", "null"]},
                                "purpose": {"type": ["string", "null"]},
                            },
                            "required": ["recipient"],
                        },
                    },
                },
                "required": ["section", "verbatim_quote", "category", "stance"],
            },
        }
    },
    "required": ["clauses"],
}

NUMERIC = ("amount_eur", "notice_days", "term_months", "percent")


def clause_schema(watch_items: int = 0) -> dict:
    """The JSON schema for the model; with a watchlist it may also return WATCHLIST clauses."""
    if not watch_items:
        return CLAUSE_JSON_SCHEMA
    import copy
    sch = copy.deepcopy(CLAUSE_JSON_SCHEMA)
    item = sch["properties"]["clauses"]["items"]
    item["properties"]["category"]["enum"] = CATEGORIES + ["WATCHLIST"]
    item["properties"]["watch_item"] = {"type": ["integer", "null"]}
    return sch


def normalize(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("**", "")
    return re.sub(r"\s+", " ", text).strip().lower()


WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "fifteen": 15, "eighteen": 18, "twenty": 20,
                "twenty-four": 24, "thirty": 30, "thirty-six": 36, "forty-five": 45, "sixty": 60, "ninety": 90,
                "hundred": 100, "one hundred twenty": 120, "one hundred eighty": 180}


def numbers_in(text: str, words: bool = True) -> list[float]:
    """Every number written in the text: `EUR 12,000`, `1.5 million`, `9%`, `thirty (30) days`, `sixty days`.
    words=False skips numbers spelled as words (for checking text we generate, where "one" is rarely a figure)."""
    out = []
    for m in re.finditer(r"(\d{1,3}(?:[ ,.]\d{3})+|\d+)(?:[.,](\d{1,2}))?(\s*(?:million|m\b|k\b))?", text, re.I):
        whole = float(re.sub(r"[ ,.]", "", m.group(1)))
        if m.group(2):
            whole += float("0." + m.group(2))
        unit = (m.group(3) or "").strip().lower()
        out.append(whole * (1e6 if unit in ("million", "m") else 1e3 if unit == "k" else 1))
    if not words:
        return out
    low = text.lower()
    out += [v for w, v in WORD_NUMBERS.items() if re.search(rf"\b{w}\b", low)]
    return out


def number_problem(field: str, value, quote: str) -> str | None:
    """None if the value is written in the quote (yearly = 12 x a stated monthly amount), else the reason."""
    if value is None:
        return None
    seen = numbers_in(quote)
    ok = {round(n, 2) for n in seen}
    if field == "amount_eur" and re.search(r"per month|monthly|/\s?month|a month", quote, re.I):
        ok |= {round(n * 12, 2) for n in seen}
    if round(float(value), 2) in ok:
        return None
    shown = ", ".join(f"{n:g}" for n in seen[:6]) or "none"
    return (f"{field} = {value:g} is not a number written in the quote (numbers in the quote: {shown}). Use the "
            f"number exactly as written; only multiply by 12 when the quote states a monthly amount.")


NON_EU_PLACES = r"united states|\busa?\b|u\.s\.|america|virginia|oregon|california(?!\s+(?:personal|consumer|privacy|civil))|texas|new york|massachusetts|" \
                r"\bindia\b|china|singapore|canada|australia|brazil|japan|united kingdom|\bu\.?k\.?\b|switzerland"


def transfer_evidence(quote: str) -> int:
    """How strongly a quote shows that data leaves the EU: 3 names a non-EU place, 2 says global/outside the EU,
    1 names a transfer mechanism, 0 shows nothing (the clause is about something else)."""
    low = re.sub(r"\b(ccpa|california consumer privacy act)\b", " ", quote.lower())
    if re.search(NON_EU_PLACES, low):
        return 3
    if re.search(r"global|worldwide|international|outside (?:of )?(?:the )?(?:eu|eea|european)|third countr|"
                 r"any country|other countries|cross-border", low):
        return 2
    if re.search(r"transfer|data privacy framework|standard contractual clauses|\bsccs?\b|adequacy|"
                 r"sub-?processors? (?:located|based) in|data importer", low):
        return 1
    return 0


def ground_numbers(clause: dict) -> list[str]:
    """Fix the clause's numbers so each one is written in its quote: correct from the quote when it holds exactly
    one candidate, otherwise set it to null. Returns a note per change (shown in the run report)."""
    notes = []
    for k in NUMERIC:
        if number_problem(k, clause.get(k), clause.get("verbatim_quote", "")) is None:
            continue
        old = clause[k]
        seen = numbers_in(clause["verbatim_quote"])
        if k == "percent":
            cands = [n for n in numbers_in(" ".join(re.findall(r"[\d.,]+\s?%|\w+ per ?cent", clause["verbatim_quote"])))]
        elif k == "amount_eur":
            cands = [n for n in numbers_in(" ".join(re.findall(r"(?:€|eur)\s?[\d.,]+(?:\s*million)?|[\d.,]+(?:\s*million)?\s?(?:€|eur\\b|euros?)",
                                                              clause["verbatim_quote"], re.I)))]
            if cands and re.search(r"per month|monthly|a month", clause["verbatim_quote"], re.I) \
                    and not re.search(r"per year|annually|per annum|a year", clause["verbatim_quote"], re.I):
                cands = [c * 12 for c in cands]
        else:   # only a number written right before "days" / "months" counts
            unit = "days?" if k == "notice_days" else "months?"
            near = re.findall(rf"((?:\d+|[a-z-]+)(?:\s*\(\d+\))?)[\s-]*(?:calendar\s+|business\s+|working\s+)?{unit}\b",
                              clause["verbatim_quote"], re.I)
            cands = [n for n in numbers_in(" ".join(near)) if n == int(n)]
        new = cands[0] if len(set(cands)) == 1 else None
        if k in ("notice_days", "term_months") and new is not None:
            new = int(new)
        clause[k] = new
        notes.append(f"§{clause['section']} {k}: {old:g} is not in the quote, "
                     + (f"corrected to {new:g}" if new is not None else "removed"))
    return notes


def validate_clauses(payload, sections: dict[str, str], watch_items: int = 0) -> tuple[list[dict], list[str]]:
    """Validate extractor output against the document's sections ({section number: text}).

    Return (valid clauses, error messages). Invalid clauses are dropped, never repaired silently.
    """
    errors: list[str] = []
    if not isinstance(payload, dict) or not isinstance(payload.get("clauses"), list):
        return [], ["Top-level object must be {\"clauses\": [...]}"]
    normalized = {k: normalize(v) for k, v in sections.items()}
    valid = []
    for i, c in enumerate(payload["clauses"]):
        if not isinstance(c, dict):
            errors.append(f"clause {i}: not an object")
            continue
        sec = str(c.get("section", "")).strip().rstrip(".")
        if sec not in normalized:
            errors.append(f"clause {i}: section {sec!r} does not exist; use one of {list(sections)}")
            continue
        source = normalized[sec]
        cat, stance = c.get("category"), c.get("stance")
        watch_item = None
        if cat == "WATCHLIST" and watch_items:
            watch_item = c.get("watch_item")
            if isinstance(watch_item, bool) or not isinstance(watch_item, int) or not 1 <= watch_item <= watch_items:
                errors.append(f"clause {i}: watch_item must be a watchlist item number from 1 to {watch_items}")
                continue
            stance = "FLAGGED"
        elif cat not in STANCES:
            errors.append(f"clause {i}: category {cat!r} not in {CATEGORIES}")
            continue
        if watch_item is None and stance not in STANCES[cat]:
            errors.append(f"clause {i}: stance {stance!r} invalid for {cat}; use one of {STANCES[cat]}")
            continue
        quote = c.get("verbatim_quote")
        if not isinstance(quote, str) or len(quote.strip()) < 15:
            errors.append(f"clause {i}: verbatim_quote missing or too short")
            continue
        if normalize(quote) not in source:
            errors.append(f"clause {i}: verbatim_quote is not an exact substring of section {sec}; copy it word for word")
            continue
        out = {"section": sec, "verbatim_quote": quote.strip(), "category": cat, "stance": stance}
        if watch_item is not None:
            out["watch_item"] = watch_item
        bad = False
        for k in NUMERIC:
            v = c.get(k)
            if v is None:
                out[k] = None
            elif isinstance(v, bool) or not isinstance(v, (int, float)):
                errors.append(f"clause {i}: {k} must be a number or null")
                bad = True
            else:
                out[k] = int(v) if k in ("notice_days", "term_months") else float(v)
        if bad:
            continue
        if cat == "DATA_RESIDENCY" and stance == "NON_EU_TRANSFER" and not transfer_evidence(out["verbatim_quote"]):
            errors.append(f"clause {i}: NON_EU_TRANSFER needs a quote that shows data leaving the EU (a non-EU place, "
                          f"'global', 'outside the EEA', 'transfer', 'Standard Contractual Clauses'...). Quote that "
                          f"sentence instead, or drop the clause if the section does not say so")
            continue
        wrong = [e for e in (number_problem(k, out[k], out["verbatim_quote"]) for k in NUMERIC) if e]
        if wrong:   # every figure must be traceable to the contract: tell the model, and keep the clause corrected
            errors += [f"clause {i}: {e}" for e in wrong]
            ground_numbers(out)
        flows = []
        for f in c.get("data_flows") or []:
            if isinstance(f, dict) and isinstance(f.get("recipient"), str) and f["recipient"].strip():
                flows.append({"recipient": f["recipient"].strip(),
                              "country": f.get("country") or None,
                              "purpose": f.get("purpose") or None})
        out["data_flows"] = flows
        valid.append(out)
    return valid, errors
