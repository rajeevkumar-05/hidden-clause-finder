"""Clause extraction: a free runtime LLM (local Ollama, or Groq free tier) turns each document
into structured clauses. Every clause is schema-validated and quote-grounded; failures are
sent back to the model with the exact errors (max 2 retries). An offline rule-based extractor
is the fallback when no model is reachable.

One model call per document (not per section) keeps a full audit of the 6-document pack at
~6-10 calls, well inside free-tier limits. Results are cached by content hash, so re-running
the same pack costs zero calls.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .chunker import Document
from .schema import CATEGORY_HELP, CLAUSE_JSON_SCHEMA, STANCES, clause_schema, ground_numbers, transfer_evidence, validate_clauses

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache" / "extractions"
MAX_ATTEMPTS = 3


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env reader (keys are never logged or written anywhere)."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Usage:
    backend: str
    model: str
    calls: int = 0
    retries: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hits: int = 0
    seconds: float = 0.0
    dropped_clauses: int = 0
    rules_added: int = 0      # hybrid only: clauses the model missed that the offline rules supplied
    numbers_fixed: list[str] = field(default_factory=list)   # figures not written in their quote, corrected or removed
    fallbacks: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {**self.__dict__, "total_tokens": self.prompt_tokens + self.completion_tokens}


# --------------------------------------------------------------------------- prompts

SYSTEM_PROMPT = """You extract contract clauses into JSON for a founder's risk review.
Return ONLY a JSON object: {"clauses": [...]}.

For every passage that matches one of these categories, output one clause:
""" + "\n".join(f"- {c} (stance: {' | '.join(s)}): {CATEGORY_HELP[c]}" for c, s in STANCES.items()) + """

Rules:
1. "section" must be the section number shown in brackets, e.g. "7.1".
2. "verbatim_quote" must be copied WORD FOR WORD from that section (one or two full sentences). Never paraphrase.
3. Use null for numbers that are not stated. Amounts are in EUR.
4. "data_flows": list third-party organisations named in the clause that receive or use the data (not the contract parties themselves), with their country if stated.
5. One passage can match several categories: output a separate clause for EACH. For example, a list of sub-processors located outside the EU/EEA is both a SUBPROCESSOR clause and a DATA_RESIDENCY clause.
6. Any clause giving a number of days' notice before sub-processors are added or changed is a SUBPROCESSOR clause; record the days.
7. Skip passages that match no category. Do not give legal advice or opinions."""


# A local model's context window (Ollama num_ctx) has to hold the instructions, the contract text,
# the JSON answer and, on a retry, the previous answer plus the list of errors. Long contracts are
# therefore sent in batches of whole sections; a single very long section is cut at paragraph breaks.
NUM_CTX = 8192
BATCH_CHARS = 12000          # ~3,400 tokens of contract text per call, leaving room for the answer


def batch_sections(doc: Document, max_chars: int = BATCH_CHARS) -> list[list[tuple[str, str, str]]]:
    """[(section, heading, text), ...] per model call. Short documents give exactly one batch."""
    pieces = []
    for s in doc.sections:
        if len(s.text) <= max_chars:
            pieces.append((s.section, s.heading, s.text))
            continue
        part = ""
        for para in s.text.split("\n"):
            if part and len(part) + len(para) + 1 > max_chars:
                pieces.append((s.section, s.heading, part))
                part = ""
            part = (part + "\n" + para) if part else para
        if part:
            pieces.append((s.section, s.heading, part))
    batches, cur, size = [], [], 0
    for piece in pieces:
        n = len(piece[2]) + len(piece[1]) + 12
        if cur and size + n > max_chars:
            batches.append(cur)
            cur, size = [], 0
        cur.append(piece)
        size += n
    return batches + ([cur] if cur else [])


def build_user_prompt(doc: Document, batch: list[tuple[str, str, str]] | None = None, part: str = "") -> str:
    parts = [f"Document: {doc.name}" + (f" ({part})" if part else ""), f"Type: {doc.doc_type}",
             f"Parties: {doc.self_party} and {doc.counterparty} ({doc.counterparty_role.lower()})", ""]
    for no, heading, text in batch if batch is not None else [(s.section, s.heading, s.text) for s in doc.sections]:
        parts.append(f"[{no}] {heading}\n{text}\n")
    return "\n".join(parts)


# --------------------------------------------------------------------------- LLM backends

class LLMBackend:
    name = "llm"

    def __init__(self, model: str):
        self.model = model

    def chat(self, messages: list[dict]) -> tuple[str, int, int]:  # text, prompt_tokens, completion_tokens
        raise NotImplementedError

    @staticmethod
    def _post(url: str, body: dict, headers: dict, timeout: int = 600) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", **headers})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())


class OllamaBackend(LLMBackend):
    """Local open-weight model via Ollama. Nothing leaves the machine."""
    name = "ollama"

    def __init__(self, model: str | None = None, host: str | None = None):
        super().__init__(model or os.environ.get("TRAPGRAPH_OLLAMA_MODEL", "qwen3:8b"))
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host

    def available(self) -> bool:
        try:
            with urllib.request.urlopen(self.host + "/api/tags", timeout=3) as r:
                tags = json.loads(r.read().decode())
            names = {m["name"] for m in tags.get("models", [])}
            return self.model in names or f"{self.model}:latest" in names
        except Exception:
            return False

    def chat(self, messages):
        body = {"model": self.model, "messages": messages, "stream": False,
                "format": getattr(self, "schema", CLAUSE_JSON_SCHEMA),   # schema-constrained decoding
                "options": {"temperature": 0, "num_ctx": NUM_CTX}}
        body["think"] = "low" if self.model.startswith("gpt-oss") else False
        r = self._post(self.host + "/api/chat", body, {})
        return r["message"]["content"], r.get("prompt_eval_count", 0), r.get("eval_count", 0)


class GroqBackend(LLMBackend):
    """Groq free tier (OpenAI-compatible). Use with synthetic/public documents only:
    this sends text to a third-party cloud."""
    name = "groq"

    def __init__(self, model: str | None = None):
        super().__init__(model or os.environ.get("TRAPGRAPH_GROQ_MODEL", "openai/gpt-oss-20b"))
        self.key = os.environ.get("GROQ_API_KEY", "")

    def available(self) -> bool:
        return bool(self.key)

    def chat(self, messages):
        body = {"model": self.model, "messages": messages, "temperature": 0,
                "response_format": {"type": "json_object"}}
        r = self._post("https://api.groq.com/openai/v1/chat/completions", body,
                       {"Authorization": f"Bearer {self.key}"}, timeout=120)
        u = r.get("usage", {})
        return r["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0)


def _parse_json(text: str):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"\{.*\}", text, flags=re.S)
    return json.loads(m.group(0) if m else text)


def llm_extract(doc: Document, backend: LLMBackend, usage: Usage, watch: list[dict] | None = None) -> list[dict]:
    """Ask the model for clauses, one batch of sections at a time, retrying with the validator's errors.
    With a watchlist, the model may also return WATCHLIST clauses (reworded matches of the founder's phrases)."""
    from .watchlist import prompt_section
    watch = watch or []
    system = SYSTEM_PROMPT + prompt_section(watch)
    sections = {s.section: s.text for s in doc.sections}
    batches = batch_sections(doc)
    found: list[dict] = []
    for b, batch in enumerate(batches):
        part = f"part {b + 1} of {len(batches)}" if len(batches) > 1 else ""
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": build_user_prompt(doc, batch, part)}]
        best: list[dict] = []
        for attempt in range(MAX_ATTEMPTS):
            t0 = time.perf_counter()
            text, pt, ct = backend.chat(messages)
            usage.seconds += time.perf_counter() - t0
            usage.calls += 1
            usage.prompt_tokens += pt
            usage.completion_tokens += ct
            try:
                payload = _parse_json(text)
                valid, errors = validate_clauses(payload, sections, len(watch))
            except (json.JSONDecodeError, ValueError) as e:
                valid, errors = [], [f"output is not valid JSON: {e}"]
            if len(valid) >= len(best):
                best = valid
            if not errors:
                break
            if attempt < MAX_ATTEMPTS - 1:
                usage.retries += 1
                messages += [{"role": "assistant", "content": text},
                             {"role": "user", "content": "Fix these problems and return the full corrected JSON:\n- "
                                                         + "\n- ".join(errors[:15])}]
            else:
                usage.dropped_clauses += len(errors)
        found += best
    for c in found:                                   # item number -> stable watchlist id
        if c.get("watch_item"):
            c["watch_id"] = watch[c.pop("watch_item") - 1]["id"]
    return found


# --------------------------------------------------------------------------- offline rules

NON_EU = {"united states": "United States", "usa": "United States", "virginia": "United States",
          "california": "United States", "san francisco": "United States", "new york": "United States",
          "india": "India", "china": "China", "singapore": "Singapore", "canada": "Canada",
          "australia": "Australia", "brazil": "Brazil", "united kingdom": "United Kingdom"}
ORG = re.compile(r"\b([A-Z][A-Za-z]+(?:\s[A-Z][A-Za-z]+)*\s(?:Inc\.|Ltd|LLC|GmbH|SAS|BV|Oy|Limited|Corp\.?))")
MONEY = re.compile(r"(?:EUR|€)\s?([\d,]+(?:\.\d+)?)")
DAYS = re.compile(r"(\d+)\s+days")
NEG = re.compile(r"\b(shall not|will not|do not|does not|must not|may not|never|not allow|prohibit\w*|no sub-processor)\b", re.I)


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text.replace("**", "")).strip()
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"])", text) if s]


def _classify(sent: str) -> tuple[str, str, dict] | None:
    low = sent.lower()
    days = DAYS.search(sent)
    money = MONEY.search(sent)
    if re.search(r"automatic(ally)? renew|auto-renew|renews automatically", low):
        term = re.search(r"(\d+)-month", sent)
        return "AUTO_RENEWAL", "AUTO_RENEWS", {"notice_days": int(days.group(1)) if days else None,
                                               "term_months": int(term.group(1)) if term else None}
    if re.search(r"sub-?processor", low) and days:
        return "SUBPROCESSOR", "NOTICE_PERIOD", {"notice_days": int(days.group(1))}
    verb = re.search(r"\b(train\w*|fine-tun\w*|improv\w*)\b", low)
    if verb and re.search(r"\b(artificial intelligence|machine[- ]learning|ai|models?)\b", low):
        neg = NEG.search(low)
        forbidden = bool(neg and neg.start() < verb.start())
        return "AI_TRAINING", "FORBIDDEN" if forbidden else "PERMITTED", {}
    if "liability" in low and "not exceed" in low:
        return "LIABILITY", "CAP", {"amount_eur": float(money.group(1).replace(",", "")) if money else None}
    if re.search(r"increase the fees|price increase", low):
        pct = re.search(r"(\d+(?:\.\d+)?)\s?%", sent)
        return "PRICE_CHANGE", "INCREASE_ALLOWED", {"percent": float(pct.group(1)) if pct else None}
    if money and re.search(r"per (year|month|annum)|annually|monthly", low):
        amount = float(money.group(1).replace(",", ""))
        if re.search(r"per month|monthly", low) and not re.search(r"per year|annually|per annum", low):
            amount *= 12
        return "FEES", "RECURRING_FEE", {"amount_eur": amount}
    if re.search(r"non-refundable|remainder of (that|the) term", low):
        return "TERMINATION", "NO_REFUND_LOCKIN", {}
    if re.search(r"cancel(led)? at any time", low):
        return "TERMINATION", "CANCEL_ANYTIME", {}
    if re.search(r"grants? \w+ a .*licen[cs]e", low) and re.search(r"perpetual|irrevocable", low):
        return "IP_OWNERSHIP", "VENDOR_LICENSE", {}
    if re.search(r"owned exclusively by|vest in|retains ownership|owns all", low):
        return "IP_OWNERSHIP", "CUSTOMER_OWNS", {}
    # A place only counts when the data goes there ("stored in Oregon, United States"), not when a law or
    # an address names it ("California Personal Information", "Cambridge, MA, USA"); definitions never count.
    definition = re.search(r"^\W*[\"“'‘][^\"”’']{2,60}[\"”’']\s+(means|shall mean|has the meaning)", sent, re.I)
    country = next((v for k, v in NON_EU.items()
                    if re.search(rf"(\b(in|to|into|within|outside)\b|\()[^.;:()]{{0,45}}\b{k}\b"
                              rf"(?!\s+(personal|consumer|privacy|civil|law|code|residents?)\b)", low)), None)
    if country and not definition and re.search(r"replicat|transfer|stor|host|process|restore", low):
        return "DATA_RESIDENCY", "NON_EU_TRANSFER", {}
    if "european union" in low and not definition and re.search(r"stor|process|transfer|located", low):
        return "DATA_RESIDENCY", "EU_ONLY", {}
    return None


def rules_extract(doc: Document) -> list[dict]:
    out, seen = [], set()
    excluded = {doc.counterparty.lower(), doc.self_party.lower()}
    for s in doc.sections:
        for sent in _sentences(s.text):
            hit = _classify(sent)
            if not hit:
                continue
            cat, stance, nums = hit
            key = (s.section, cat, stance)
            if key in seen:
                continue
            seen.add(key)
            flows = []
            low = sent.lower()
            for org in dict.fromkeys(ORG.findall(sent)):
                if org.lower() not in excluded:
                    country = next((v for k, v in NON_EU.items() if re.search(rf"\b{k}\b", low)), None)
                    flows.append({"recipient": org, "country": country, "purpose": cat})
            clause = {"section": s.section, "verbatim_quote": sent, "category": cat, "stance": stance,
                      "amount_eur": None, "notice_days": None, "term_months": None, "percent": None,
                      "data_flows": flows}
            clause.update(nums)
            out.append(clause)
    valid, _ = validate_clauses({"clauses": out}, {s.section: s.text for s in doc.sections})
    return valid


# --------------------------------------------------------------------------- orchestration

def merge_hybrid(model_clauses: list[dict], rule_clauses: list[dict]) -> tuple[list[dict], int]:
    """Model reading first; the offline rules fill in any (section, category, stance) the model missed.

    Each clause gets a `source`: "model", "model+rules" (both agree) or "rules" (model missed it),
    so the reviewer can see which findings rest only on a keyword rule."""
    rule_keys = {(c["section"], c["category"], c["stance"]) for c in rule_clauses}
    merged, seen = [], set()
    for c in model_clauses:
        key = (c["section"], c["category"], c["stance"])
        seen.add(key)
        merged.append({**c, "source": "model+rules" if key in rule_keys else "model"})
    added = [{**c, "source": "rules"} for c in rule_clauses
             if (c["section"], c["category"], c["stance"]) not in seen]
    return merged + added, len(added)


def make_backend(kind: str) -> LLMBackend | None:
    load_dotenv()
    if kind in ("ollama", "hybrid"):
        return OllamaBackend()
    if kind == "groq":
        return GroqBackend()
    return None  # "rules"


def _cache_key(doc: Document, backend_name: str, model: str, watch_prompt: str = "") -> Path:
    h = hashlib.sha256((backend_name + model + SYSTEM_PROMPT + watch_prompt + build_user_prompt(doc)).encode()).hexdigest()[:16]
    return CACHE_DIR / f"{doc.id}_{backend_name}_{h}.json"


def extract_documents(docs: list[Document], kind: str = "ollama", use_cache: bool = True,
                      progress=None, watch: list[dict] | None = None) -> tuple[dict[str, list[dict]], Usage]:
    """Extract clauses for every document. Returns ({doc_id: clauses}, usage)."""
    backend = make_backend(kind)
    if backend is not None and not backend.available():
        hint = ("start Ollama and run `ollama pull " + backend.model + "`") if kind in ("ollama", "hybrid") \
            else "set GROQ_API_KEY in .env"
        raise RuntimeError(f"{kind} is not reachable ({hint}), or choose the offline 'rules' extractor.")
    usage = Usage(backend=kind, model=backend.model if backend else "regex-rules-v1")
    results: dict[str, list[dict]] = {}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    from .watchlist import prompt_section
    watch = watch or []
    if backend is not None:
        backend.schema = clause_schema(len(watch))
    for i, doc in enumerate(docs):
        if progress:
            progress(i, len(docs), doc.name)
        if backend is None:
            results[doc.id] = [{**c, "source": "rules"} for c in rules_extract(doc)]
            continue
        cache = _cache_key(doc, backend.name, backend.model, prompt_section(watch))
        if use_cache and cache.exists():
            clauses = json.loads(cache.read_text(encoding="utf-8"))
            usage.cache_hits += 1
        else:
            try:
                clauses = llm_extract(doc, backend, usage, watch)
            except (urllib.error.URLError, TimeoutError, KeyError) as e:
                usage.fallbacks.append(f"{doc.id}: {type(e).__name__}; used offline rules")
                results[doc.id] = [{**c, "source": "rules"} for c in rules_extract(doc)]
                continue
            cache.write_text(json.dumps(clauses, indent=1), encoding="utf-8")
        # Re-check saved readings with today's guards: a "data leaves the EU" clause must show it in its quote,
        # and every figure must be written in its quote.
        before = len(clauses)
        clauses = [c for c in clauses if not (c["category"] == "DATA_RESIDENCY" and c["stance"] == "NON_EU_TRANSFER"
                                              and not transfer_evidence(c["verbatim_quote"]))]
        usage.dropped_clauses += before - len(clauses)
        for c in clauses:
            usage.numbers_fixed += [{"doc": doc.id, "section": c["section"], "note": n} for n in ground_numbers(c)]
        if kind == "hybrid":
            clauses, added = merge_hybrid(clauses, rules_extract(doc))
            usage.rules_added += added
        else:
            clauses = [{**c, "source": "model"} for c in clauses]
        results[doc.id] = clauses
    return results, usage
