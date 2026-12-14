# Evaluation

`python -m trapgraph eval --extractor <hybrid|ollama|groq|rules> --no-cache` scores a clause reader against the hand-written answer key (`data/answer_key.json`: 31 clauses, 7 planted findings). Results are saved in `out/eval_*.json`.

- **Clause precision / recall:** matched on document, section, category and stance.
- **Traps found:** each planted finding must come out of the graph rules with the right rule, vendor and section.

| Clause reader | Clause precision | Clause recall | Traps found | Model calls | Tokens | Run time | Status |
|---|---|---|---|---|---|---|---|
| Offline rules | 100% | 97% (missed Canvasly §2 "cancel at any time") | 7/7 | 0 | 0 | 0.3 s | MEASURED. Optimistic: written alongside this pack |
| Ollama `qwen3:8b` | 76–79% | 81–87% | 5–6/7 | 6–7 (0–1 retry) | 7,950–9,815 | 523–560 s | MEASURED, 3 runs on a CPU-only laptop (i5-12450H, 16 GB RAM), 3 Dec 2026 |
| **Hybrid** `qwen3:8b` + offline rules (default) | 83% | 97% | 7/7 | 6 (0 retries) | 8,536 | 541 s | MEASURED, fresh run, same laptop, 3 Dec 2026 (81% then); 83% after the 13 Dec quote checks below, same saved model output. Rules part is optimistic |
| Ollama `qwen3:4b` | 77% | 87% | 6/7 (missed the US sub-processor, Quillnote §6.1) | 9 (3 retries) | 16,600 | 599 s | MEASURED, fresh run, same laptop, 13 Dec 2026 (`out/eval_ollama_4b.txt`) |
| **Hybrid** `qwen3:4b` + offline rules | 79% | 97% | 7/7 | same readings | same | 599 s first read; 2.6 s re-run | MEASURED, 13 Dec 2026 (`out/eval_hybrid_4b.txt`). The default on laptops with less than ~15 GB usable RAM |
| Groq `openai/gpt-oss-20b` | — | — | — | — | — | — | NOT MEASURED. Optional reader for public or synthetic documents; the team chose to keep the local model as the default and did not run it |

Pick the default model from this table, not by opinion.

**What the 4B result means for small laptops:** the smaller model is *not* faster here. It needed 3 retries (quotes not found word for word), so it made 9 calls and used about twice the tokens of the 8B, for a similar total time. But with the offline rules next to it, the default hybrid reader still finds **7 of 7 traps**, so an 8 GB laptop gets the same findings, just with more retries.

### `qwen3:8b` runs in detail (raw output in `out/eval_ollama_8b*.txt`)

| Run | Prompt change | Precision | Recall | Traps | Notes |
|---|---|---|---|---|---|
| 1 | baseline | 76% | 84% | 5/7 | Missed both Quillnote sub-processor traps |
| 2 | + "one passage can match several categories", + notice-days rule | 78% | 81% | 6/7 | Found the notice gap; two false "non-EU" flags on hosting in Finland and Ireland |
| 3 | + "EU/EEA hosting is EU_ONLY" in the category help | 79% | 87% | 5/7 | False flags gone; notice gap missed again |

What this shows:
- **Small prompt changes swing the result.** With the same prompt, the output repeats exactly: a later fresh run with the run-3 prompt used the same 8,536 tokens and gave the same clauses. But each wording change moved the score between 5 and 6 out of 7. The model alone is fragile, not random.
- **The weak spot is Quillnote §6.1 / §6.2.** The model tends to fold the US sub-processor list (§6.1) and the 10-day notice (§6.2) into one clause. It then files the notice gap under §6.1 (it shows as "UNEXPECTED" at 6.1). It also does not tag §6.1 as a non-EU transfer. The multi-hop AI-training chain through the same sub-processor was found in every run.
- **The human checkpoint is not optional.** It is a necessity. A reviewer reading the queue sees the exact quotes and can catch what the model mislabels.

### Hybrid reader (the default)

Because the model alone is fragile, the default reader combines it with the rules. The model reads each document first. The offline rules then add any clause (same section, category and stance) the model did not return. Every clause carries a `source`:
- `model`
- `model+rules`: both agree
- `rules`: the model missed it

The review queue shows this under each quote. Rules-only quotes say so and ask the reviewer to check them carefully.

Be honest about what this proves:
- **On this pack, the 7/7 comes partly from rules written alongside it.** It shows the safety net works. It does not show general accuracy.
- **The duplicate notice-gap finding at Quillnote §6.1 is gone** (13 Dec): the model had attached "10 days" to §6.1, whose quote contains no number. Every figure must now be written in its quote (see below).
- **A real public contract is the honest test** (below).

### Figures must be written in the quote (added 13 Dec)

On the synthetic pack the model read "The Growth Plan costs EUR 12,000 per year" as **€144,000** (it multiplied a yearly fee by 12), and the Pipeloop renewal exposure came out at €156,960 instead of €13,080. The offline rules had read it correctly, but the hybrid merge kept the model's number. Now every `amount_eur`, `notice_days`, `term_months` and `percent` must be a number written in its own quote (a yearly figure may be 12 × a stated monthly price). If not, the model is told and asked again, and the figure is corrected from the quote (days and months only from a number written next to "days"/"months") or removed. A removed figure puts its section on the founder's "read these yourself" list, and the run is marked "Audit incomplete" with the list of corrections. Saved model readings are re-checked the same way.

## External check: a real vendor DPA (13 Dec)

The synthetic pack was written alongside the rules, so we also ran the agent on a real, public contract: HubSpot's Data Processing Agreement, saved from its public web page (legal.hubspot.com/dpa, about 8,200 words), checked against the synthetic startup's own promises (the client MSA promising EU-only processing, and the privacy policy). The page was used only as a local test file and is not in the repository.

What it taught us, and what we changed:

| Problem on the real page | Fix |
|---|---|
| The page has one web heading, then numbered paragraphs; it was read as one 8,400-word section | Long sections are split again on numbered lines (`3.5`, `5. SUB-PROCESSORS`, `Annex 3`): 64 sections |
| Page title taken from the logo's SVG `<title>`; "HUBSPOT OBLIGATIONS AS" guessed as the company | Title only from the page `<head>`; ALL-CAPS headings are not company names |
| Header-less files were filed under "Our company", so the client → startup → vendor chain broke and nothing was flagged | The founder's company is guessed once per folder (the company named in most files) and used for every document |
| Offline rules flagged 7 "data leaves the EU" findings; 6 were noise: definitions, "California Personal Information", HubSpot's US address | A place only counts when data goes there ("stored in Oregon, United States"); definitions and law names never count |

**Offline rules** after the fixes: **1 finding, and it is real**: §6, HubSpot "may access and Process Customer Personal Data on a global basis", which conflicts with the client's EU-only promise. The 30-day sub-processor objection window matched the startup's own 30-day promise, so no notice gap. The money safety net listed §11.2 (fees, liability, termination) for the founder to read. The synthetic-pack scores did not change (7/7 traps, 100% clause precision).

**Hybrid reader (`qwen3:8b` + rules), measured 13 Dec on the same CPU-only laptop:** 7 model calls (1 retry), 22,670 tokens, **26 minutes** for the 8,200-word DPA (6 batches; the two synthetic documents came from saved readings).

| | Before the 13 Dec quote checks | After |
|---|---|---|
| Findings for HubSpot | 15: 14 "data can leave the EU" + 1 notice gap | **1 "data can leave the EU"**, led by §6 ("on a global basis"), with 6 supporting clauses (Standard Contractual Clauses §11.2, Data Privacy Framework §11.1, the transfer annex, HubSpot Inc.'s US address as data importer, and one weak CCPA clause §9.4) |
| Clauses with no evidence of a transfer (HTTPS encryption, access controls, logging, CCPA scope) | 7 filed as transfers | dropped, and counted in the "Audit incomplete" banner |
| Sub-processor notice | a 0-day "notice gap" from §11.2 (the quote has no number) | figure removed; §5 and §11.2 put on the founder's reading list |
| Run marked incomplete | no | yes: 8 clauses dropped, 3 figures removed |

What we take from this:
- **On a real 8,000-word contract the 8B model over-flags heavily.** About half its "data leaves the EU" clauses had no evidence in the quote. Requiring the quote to show the claim (as we already required it to exist word for word) removed them without losing the real one.
- **One decision per vendor and conflict.** The founder now decides "HubSpot can process data outside the EU" once, with all the evidence on one card, instead of 14 times.
- **It is slow on a CPU:** 26 minutes for one long DPA. Fine for a contract you are about to sign; for many long contracts a laptop with a GPU, or the Groq option for public terms, is the practical route.
- **The real finding is a business question, not a bug:** HubSpot's DPA does allow processing outside the EU (under Standard Contractual Clauses and the Data Privacy Framework). Whether that breaks an "EU-only" promise to a client is exactly the call the founder must make, and the card gives them the clauses to make it.

## Automated tests

`python -m unittest discover tests`, 34 tests, all passing:
- the hybrid merge fills gaps from the rules and tags each clause's source;
- an invented quote is rejected;
- bad section and stance values are rejected;
- the model-retry path recovers from a hallucinated quote (stub model);
- all planted traps are found;
- the multi-hop AI-training chain goes through the sub-processor;
- the gate blocks export, a rationale is required, a rejected finding is left out of the redline and remembered on re-audit;
- the founder's posture switches rules off.
- real-world inputs (`tests/test_formats.py`): numbered plain-text clauses become sections, and the rules reader finds the US-transfer trap in pasted text; a saved web page loses its menus and footer but keeps its clauses; Word headings become sections; a text PDF is read; a scanned PDF, a broken .docx and an empty file are reported and skipped without stopping the audit;
- the founder's tags override the guesses, and a skipped file is left out; a client contract counts as a promise;
- the watchlist (`tests/test_watchlist.py`): phrases with `...` gaps match regardless of case and spacing, whole words only; a founder's phrase becomes a finding with their reason, and survives new audits; rejections are counted per phrase and undone if the founder changes their mind; a deleted starter phrase stays deleted; the AI reader can report a reworded match only with a valid item number and a word-for-word quote;
- every figure must be written in its quote (the €144,000 misreading is corrected to €12,000; a day count with no number in the quote is removed); a "data leaves the EU" clause needs evidence in its quote; several such clauses for one vendor give one finding with supporting clauses;
- money sections no rule covered are listed and must be confirmed before the redline unlocks; the audit-health list names skipped files and reader limits;
- lessons from the real DPA: a one-heading web page with numbered paragraphs is split into clauses; laws, addresses and definitions are not data transfers; a folder without tags uses one company name;
- a long contract is sent in batches that each fit the model's context, a section longer than one batch is split, and a clause found in any batch is kept.

The same six synthetic contracts converted to plain text with no headers, a saved web page and a Word file give the same 7 findings with the offline rules as the original pack (checked by hand, 13 Dec).
