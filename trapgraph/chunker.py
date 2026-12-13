"""Local document loading and section chunking. Nothing leaves the machine here.

Supported inputs, all read with the standard library (PDF needs the optional, free `pypdf`):
  .md / .txt   - with an optional `---` front-matter block
  .html / .htm - a terms or DPA page saved from the browser (Ctrl+S)
  .docx        - Word documents
  .pdf         - text layer only; scanned (image-only) PDFs are reported, not guessed at

Who each document is with, and which side of the deal it sits on, comes from (later wins):
  1. a guess from the file name and text, 2. the file's own front matter,
  3. the founder's tags, saved as `documents.json` next to the documents.
"""
from __future__ import annotations

import json
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
SECTION_NO = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.*)$")
# Plain-text headings, used only when a document has no markdown headings at all.
WORD_HEADING = re.compile(r"^(?:section|article|clause)\s+(\d+(?:\.\d+)*)\s*[.:\-–—]?\s*(.*)$", re.I)
ANNEX = re.compile(r"^((?:annex|schedule|appendix|exhibit)\s+[0-9A-Z]{1,4}(?:\s?\([A-Za-z0-9]{1,3}\))?)\s*[.:\-–—]?\s*(.*)$", re.I)
PLAIN_NO = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})(\.|\))?\s+(\S.*)$")

SUPPORTED = {".md", ".txt", ".pdf", ".html", ".htm", ".docx"}
TAGS_FILE = "documents.json"

# role -> (doc_type, is_internal, counterparty_role, label shown to the founder)
ROLES = {
    "CLIENT": ("CLIENT_MSA", True, "CLIENT", "Our contract with a client (our promises)"),
    "PRIVACY": ("PRIVACY_POLICY", True, "DATA_SUBJECT", "Our privacy policy (our promises)"),
    "VENDOR": ("VENDOR_TERMS", False, "VENDOR", "A vendor's terms or DPA"),
    "SKIP": ("SKIP", False, "VENDOR", "Not a contract: skip it"),
}


class UnreadableDocument(Exception):
    """A file we can open but cannot read text from (e.g. a scanned PDF). The message says what to do."""


@dataclass
class Section:
    section: str          # e.g. "7.1"
    heading: str          # e.g. "Data Residency"
    text: str             # body text, verbatim


@dataclass
class Document:
    id: str
    name: str
    doc_type: str
    is_internal: bool
    self_party: str
    counterparty: str
    counterparty_role: str
    data_shared: str
    path: str
    sections: list[Section] = field(default_factory=list)
    role: str = "VENDOR"

    @property
    def word_count(self) -> int:
        return sum(len(s.text.split()) for s in self.sections)


# ----------------------------------------------------------------------------- reading files

def _front_matter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        return {}, raw
    end = raw.find("\n---", 3)
    if end == -1:
        return {}, raw
    meta = {}
    for line in raw[3:end].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, raw[end + 4:]


class _PageText(HTMLParser):
    """Turns a saved web page into markdown-ish text: <h1>-<h4> become `#` headings, page chrome is dropped."""
    SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form", "button", "template"}
    BLOCK = {"p", "div", "li", "tr", "br", "section", "article", "table", "ul", "ol", "dd", "dt", "blockquote", "main"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title" and not self.title and not self.skip:
            self._in_title = True
        elif not self.skip and re.fullmatch(r"h[1-4]", tag):
            self.out.append("\n" + "#" * int(tag[1]) + " ")
        elif not self.skip and tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self._in_title = False
        elif not self.skip and (tag in self.BLOCK or re.fullmatch(r"h[1-6]", tag)):
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.out.append(re.sub(r"\s+", " ", data))

    def text(self) -> str:
        lines = [ln.strip() for ln in "".join(self.out).splitlines()]
        return "\n".join(ln for ln in lines if ln and ln != "#")


def html_to_text(raw: str) -> tuple[str, str]:
    p = _PageText()
    p.feed(raw)
    return p.text(), p.title.strip()


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_to_text(path: Path) -> str:
    """Word paragraphs, with Heading 1-4 / Title styles turned into `#` headings."""
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    lines = []
    for p in root.iter(_W + "p"):
        text = "".join(t.text or "" if t.tag == _W + "t" else "\t" if t.tag == _W + "tab" else ""
                       for t in p.iter() if t.tag in (_W + "t", _W + "tab")).strip()
        if not text:
            continue
        style = p.find(f"{_W}pPr/{_W}pStyle")
        level = 0
        if style is not None:
            m = re.match(r"(?i)(heading|title)\s*(\d?)", style.get(_W + "val", ""))
            if m:
                level = int(m.group(2) or 1) if m.group(1).lower() == "heading" else 1
        lines.append(("#" * min(level, 4) + " " + text) if level else text)
    return "\n".join(lines)


def _read_text(path: Path) -> tuple[str, str]:
    """Returns (text, title hint)."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            from pypdf import PdfReader  # optional dependency
        except ImportError as e:  # pragma: no cover
            raise UnreadableDocument("PDF input needs `pip install pypdf` (free, local).") from e
        pages = PdfReader(str(path)).pages
        text = "\n".join(p.extract_text() or "" for p in pages)
        if len(text.split()) < 30 * max(1, len(pages)) and len(text.split()) < 200:
            raise UnreadableDocument(
                "this PDF has no readable text (it is probably a scan or photo). We do not run OCR. "
                "Ask the vendor for a text PDF, or open it in a browser and use Print -> Save as PDF.")
        return text, ""
    if ext in (".html", ".htm"):
        return html_to_text(path.read_text(encoding="utf-8", errors="replace"))
    if ext == ".docx":
        try:
            return docx_to_text(path), ""
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
            raise UnreadableDocument("this .docx file could not be opened. Re-save it from Word.") from e
    return path.read_text(encoding="utf-8", errors="replace"), ""


# ----------------------------------------------------------------------------- sections

def _plain_heading(line: str) -> tuple[str, str, str] | None:
    """`5.2 Data Location`, `Section 5 - Fees`, `Article 7: Term`, `DATA PROTECTION` -> (no, heading, rest)."""
    s = line.strip()
    if not s:
        return None
    a = ANNEX.match(s)
    if a and len(a.group(2).split()) <= 12:
        return a.group(1).title(), (a.group(2) or a.group(1)).strip(" -–—"), ""
    m = WORD_HEADING.match(s)
    if m:
        no, rest = m.group(1), m.group(2).strip()
    else:
        m = PLAIN_NO.match(s)
        if m:
            no, rest = m.group(1), m.group(3).strip()
            # "1. something" with a lowercase start is a list item, not a clause.
            if "." not in no and not rest[:1].isupper():
                return None
        elif s.isupper() and 1 <= len(s.split()) <= 10 and re.search(r"[A-Z]{3}", s):
            return s.title(), s.title(), ""
        else:
            return None
    words = rest.split()
    if len(words) <= 10 and not rest.endswith((".", ";", ",")):
        return no, rest or f"Section {no}", ""                      # a title on its own line
    title = re.match(r"^([A-Z][^.;:]{2,80})[.:]\s+(\S.*)$", rest)    # "Data Location. The Provider shall..."
    if title and len(title.group(1).split()) <= 8:
        return no, title.group(1).strip(), rest
    return no, " ".join(words[:6]) + "…", rest                      # clause text starts on the heading line


LONG_SECTION_WORDS = 600


def _split(lines: list[str], markdown: bool) -> list[tuple[str, str, str]]:
    out, cur_no, cur_head, buf = [], "preamble", "Preamble", []

    def flush():
        text = "\n".join(buf).strip()
        if text:
            out.append((cur_no, cur_head, text))

    for line in lines:
        if markdown:
            m = HEADING.match(line)
            hit = None
            if m:
                title = m.group(2).strip()
                n = SECTION_NO.match(title)
                hit = (n.group(1), n.group(2).strip(), "") if n else (title, title, "")
        else:
            hit = _plain_heading(line)
        if hit:
            flush()
            cur_no, cur_head, rest = hit
            buf = [rest] if rest else []
        else:
            buf.append(line)
    flush()
    return out


def split_sections(body: str) -> list[Section]:
    """Split a document into sections.

    Markdown documents split on `#` headings; a numbered heading ("7.1 Data Residency") becomes a
    section, and text under an un-numbered heading is a section named after the heading. Parent
    headings with no body of their own are skipped. Documents with no markdown headings (pasted text,
    PDFs, Word files) split on numbered lines, `Section 5` / `Article 5` / `Annex 2` lines and ALL-CAPS
    titles. A very long section under one heading (a web page with a single title, then numbered
    paragraphs) is split again the same way. Every section's text is verbatim from the document, so
    quotes can be checked against it.
    """
    lines = body.splitlines()
    markdown = any(HEADING.match(ln) for ln in lines)
    raw = _split(lines, markdown)
    if markdown:
        again = []
        for no, head, text in raw:
            inner = _split(text.splitlines(), False) if len(text.split()) > LONG_SECTION_WORDS else []
            if len(inner) >= 3:
                again += [(no, head, t) if n == "preamble" else (n, h, t) for n, h, t in inner]
            else:
                again.append((no, head, text))
        raw = again
    sections, seen = [], Counter()
    for no, head, text in raw:
        seen[no] += 1
        sections.append(Section(no if seen[no] == 1 else f"{no}-{seen[no]}", head, text))   # keep ids unique
    return sections


# ----------------------------------------------------------------------------- tags and guesses

COMPANY = re.compile(r"\b((?:[A-Z][\w&'\-]*\.?\s+){0,3}[A-Z][\w&'\-]*),?\s+"
                     r"(SAS|SARL|SA|S\.A\.|GmbH|AG|Ltd|Limited|LLC|Inc\.?|BV|B\.V\.|NV|Oy|AB|ApS|AS|SpA|S\.p\.A\.|"
                     r"S\.r\.l\.|SL|S\.L\.|PLC|plc|Corp\.?|Corporation|Pty Ltd)\b")
_NOT_NAMES = {"the", "this", "each", "any", "our", "your", "such", "and", "between", "by", "of"}


def companies(text: str) -> list[str]:
    """Legal entity names in the text (`Stratocast Cloud BV`), most mentioned first."""
    found = Counter()
    for m in COMPANY.finditer(text[:20000]):
        words = [w for w in m.group(1).split() if w.lower().strip(".") not in _NOT_NAMES]
        if words and not (m.group(1).isupper() and len(m.group(1)) > 5):   # "HUBSPOT OBLIGATIONS AS" is a heading
            found[" ".join(words + [m.group(2)])] += 1
    return [n for n, _ in found.most_common()]


def guess_role(path: Path, text: str) -> str:
    hay = (path.stem.replace("_", " ").replace("-", " ") + " " + text[:600]).lower()
    if "privacy" in hay and ("policy" in hay or "notice" in hay):
        return "PRIVACY"
    if re.search(r"\b(client|customer agreement|msa|master services|statement of work|sow)\b", path.stem.lower()
                 .replace("_", " ").replace("-", " ")):
        return "CLIENT"
    return "VENDOR"


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "doc"


def read_tags(folder: str | Path) -> dict:
    f = Path(folder) / TAGS_FILE
    if f.exists():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            return {"self": data.get("self", ""), "documents": data.get("documents", {})}
        except (json.JSONDecodeError, AttributeError):
            pass
    return {"self": "", "documents": {}}


def save_tags(folder: str | Path, self_party: str, documents: dict) -> Path:
    f = Path(folder) / TAGS_FILE
    f.write_text(json.dumps({"self": self_party, "documents": documents}, indent=2, ensure_ascii=False),
                 encoding="utf-8")
    return f


@dataclass
class FileInfo:
    """What the Start page shows for one file before the audit runs."""
    file: str
    role: str
    name: str
    counterparty: str
    data_shared: str
    origin: str            # "you", "file header" or "guess"
    sections: int = 0
    words: int = 0
    problem: str = ""


def _describe(path: Path, tags: dict, self_override: str = "") -> tuple[dict, str, str, list[Section]]:
    """Effective metadata for one file -> (meta, origin, body, sections). Raises UnreadableDocument."""
    raw, title = _read_text(path)
    meta, body = _front_matter(raw)
    sections = split_sections(body)
    if not sections:
        raise UnreadableDocument("no text was found in this file.")
    tag = tags["documents"].get(path.name)
    self_party = self_override or tags["self"] or meta.get("self") or "Our company"
    if meta.get("counterparty_role"):
        cr = meta["counterparty_role"].upper()
        role = "VENDOR" if cr == "VENDOR" else "PRIVACY" if cr == "DATA_SUBJECT" else "CLIENT"
    else:
        role = guess_role(path, body)
    first_heading = next((s.heading for s in sections if s.section != "preamble"), "")
    # The other side is usually named in the file name or title ("Stratocast_DPA.pdf"); prefer that company.
    hay = (path.stem + " " + title + " " + first_heading).lower().replace("_", " ")
    others = sorted((c for c in companies(body) if c.lower() != self_party.lower()),
                    key=lambda c: c.split()[0].lower() not in hay)
    eff = {
        "role": role,
        "name": meta.get("name") or title or (first_heading if len(first_heading) < 80 else "")
        or path.stem.replace("_", " "),
        "counterparty": meta.get("counterparty") or ("End users" if role == "PRIVACY" else
                                                     others[0] if others else path.stem.split("_")[0]),
        "data_shared": meta.get("data_shared") or ("personal data of our users" if role == "PRIVACY" else
                                                   "data we send to this vendor" if role == "VENDOR" else
                                                   "data our client sends us"),
        "self": self_party,
        "doc_type": meta.get("doc_type"),
        "doc_id": meta.get("doc_id"),
    }
    origin = "file header" if meta.get("counterparty") else "guess"
    if tag:
        eff.update({k: v for k, v in tag.items() if v and k in ("role", "name", "counterparty", "data_shared")})
        if tag.get("role") and tag.get("role") != role:
            eff["doc_type"] = None                   # the founder re-tagged it, so the header's type no longer holds
        origin = "you"
    return eff, origin, body, sections


def scan_folder(folder: str | Path, self_party: str = "") -> list[FileInfo]:
    """Each file's current tags (founder's, file header or guess), or the reason it cannot be read."""
    folder = Path(folder)
    tags = read_tags(folder)
    out = []
    for p in sorted(x for x in folder.iterdir() if x.suffix.lower() in SUPPORTED and x.is_file()):
        try:
            eff, origin, _, sections = _describe(p, tags, self_party)
            out.append(FileInfo(p.name, eff["role"], eff["name"], eff["counterparty"], eff["data_shared"], origin,
                                len(sections), sum(len(s.text.split()) for s in sections)))
        except UnreadableDocument as e:
            out.append(FileInfo(p.name, "SKIP", p.stem, "", "", "guess", problem=str(e)))
        except Exception as e:  # pragma: no cover - a broken file must not stop the others
            out.append(FileInfo(p.name, "SKIP", p.stem, "", "", "guess", problem=f"could not be read ({e})."))
    return out


def guess_self(folder: str | Path) -> str:
    """The founder's own company: the saved tag, else a front-matter `self`, else the company named in
    the most files (your name is in every contract; each vendor is in its own). Empty if unsure."""
    folder = Path(folder)
    tags = read_tags(folder)
    if tags["self"]:
        return tags["self"]
    in_files: Counter = Counter()
    for p in sorted(x for x in folder.iterdir() if x.suffix.lower() in SUPPORTED and x.is_file()):
        try:
            raw, _ = _read_text(p)
        except Exception:
            continue
        meta, body = _front_matter(raw)
        if meta.get("self"):
            return meta["self"]
        in_files.update(set(companies(body)))
    best = in_files.most_common(2)
    if best and best[0][1] >= 2 and (len(best) == 1 or best[0][1] > best[1][1]):
        return best[0][0]
    return ""


def load_document(path: str | Path, tags: dict | None = None) -> Document:
    path = Path(path)
    eff, _, _, sections = _describe(path, tags or {"self": "", "documents": {}})
    doc_type, internal, cp_role, _ = ROLES[eff["role"]]
    return Document(
        id=eff["doc_id"] or _slug(path.stem),
        name=eff["name"],
        doc_type=eff["doc_type"] or doc_type,
        is_internal=internal,
        self_party=eff["self"],
        counterparty=eff["counterparty"],
        counterparty_role=cp_role,
        data_shared=eff["data_shared"],
        path=str(path),
        sections=sections,
        role=eff["role"],
    )


def load_pack(folder: str | Path, skipped: list | None = None) -> list[Document]:
    """Every readable, non-skipped document in the folder. Unreadable files go to `skipped` as (file, reason)."""
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"Folder not found: {folder}")
    tags = read_tags(folder)
    if not tags["self"]:                 # every document must name the same "us", or data chains break
        tags["self"] = guess_self(folder)
    docs, ids = [], Counter()
    for p in sorted(x for x in folder.iterdir() if x.suffix.lower() in SUPPORTED and x.is_file()):
        try:
            d = load_document(p, tags)
        except UnreadableDocument as e:
            if skipped is not None:
                skipped.append((p.name, str(e)))
            continue
        if d.role == "SKIP":
            continue
        ids[d.id] += 1
        if ids[d.id] > 1:
            d.id = f"{d.id}_{ids[d.id]}"
        docs.append(d)
    if not docs:
        raise ValueError(f"No readable contracts in {folder} (supported: {', '.join(sorted(SUPPORTED))}).")
    # Internal documents first so promises exist before vendor clauses are checked.
    return sorted(docs, key=lambda d: (not d.is_internal, d.id))
