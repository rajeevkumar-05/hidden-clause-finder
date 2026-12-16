# Devpost page draft: Hidden Clause Finder

Copy each section into the matching Devpost field. Replace every `TODO` before submitting.

---

## Project name

Hidden Clause Finder

## Tagline (one line, max ~200 characters)

Catches vendor terms that break the promises you already made to your clients, before you sign. Runs on your laptop with a free local AI model, and you decide every finding.

## Links

- **Code:** https://github.com/rajeevkumar-05/hidden-clause-finder
- **Video:** TODO (YouTube or Vimeo link, 3 minutes or less)
- **Architecture diagram:** upload `docs/img/architecture.png` to the image gallery
- **Submission documents** (all in the repo under `docs/`): AI Disclosure · Time-Saved Report · Human Judgment · Responsible AI · Evaluation

---

## Inspiration

Early-stage founders sign SaaS terms, data processing agreements and client contracts without a lawyer. The dangerous clauses are rarely inside one document: they are chains across documents. Your enterprise client contract says "EU-only hosting, no AI training on our data". Then a new support tool's DPA quietly passes tickets to a US sub-processor that trains models on them. Or a CRM's renewal clause names no price, because the €12,000 fee sits in a different section. No single summary of either document shows the problem. We wanted a tool that checks a new contract against the promises you have already made.

## What it does

1. **You point it at a folder of contracts**: PDF, Word, a terms page saved from the browser, or text pasted from a portal. It guesses which documents hold your own promises (client contracts, privacy policy) and which are vendor terms; you confirm.
2. **You set your own risk limits**: maximum auto-renewal commitment in €, maximum cancellation notice, EU-only data, no AI training, client ownership of deliverables.
3. **A free local AI model reads every contract** and returns structured clauses. Each clause must quote the contract word for word, every € amount or number of days must be written in that quote, and a "data leaves the EU" claim must be shown in it. Otherwise the clause is rejected or corrected, and the model is asked again.
4. **A graph database maps who passes data to whom**: client → your startup → vendor → sub-processor. Fixed rules (not AI) find five kinds of trap: data leaving the EU, AI training down the data chain, sub-processor notice shorter than you promised, a vendor licence over work your client owns, and auto-renewal above your limit. Each finding shows the path, the quotes from both sides, the money at stake, and how it could be a false positive. On top, an **"In plain words"** box explains the clause in everyday English, written by the local model from that clause only; any figure or non-EU place in it that the contract does not state, or reassuring wording, gets the explanation hidden.
5. **Safety nets so a costly clause never slips through silently:**
   - **Your watchlist**: wording you have learned to fear, plus 20 common money traps ("indemnify", "non-refundable", "minimum commitment"…), checked on every contract in every audit and remembered across audits.
   - **Money clauses no rule covered**: every section that mentions fees, penalties, notice or liability without a finding is listed for you to read.
   - **An "Audit incomplete" banner** for anything that was not read or was corrected.
6. **You decide every finding**: request a redline, accept the risk, reject it as a false positive, or escalate to a lawyer. Accepting or rejecting needs a written reason, and rejections are remembered. Only then does a redline email draft unlock, containing only what you approved. Nothing is ever sent automatically.

## How we built it

- **Python + Streamlit** for the app, in nine pages: Overview, Start audit, Results, Finding detail, Redline, Data-flow graph, Contracts, My watchlist, Run report.
- **Qwen3 8B, open weights, run locally with Ollama**, with JSON-schema-constrained output. Long contracts are sent in batches that fit its context window. Contracts never leave the laptop; an optional Groq free-tier reader exists for public or synthetic documents only.
- **A "hybrid" reader**: deterministic offline rules run next to the model and add any clause it missed. Each quote is labelled with who found it (model, rules, or both).
- **Relate**, an embedded graph database, for documents, clauses, parties, data flows, findings and human decisions. The trap rules are Cypher queries, so every finding is a readable, repeatable path.
- **AI-assisted building, declared:** Claude Code helped write the code, tests and docs; Google Stitch generated the interface designs. Every change was reviewed by the team.
- **A validator** that enforces word-for-word quotes, figures written in the quote, and evidence for data-transfer claims.
- **51 automated tests** and an evaluation script that scores the reader against a hand-written answer key.

![Architecture](https://raw.githubusercontent.com/rajeevkumar-05/hidden-clause-finder/main/docs/img/architecture.png)

## How we tested it

- **Synthetic benchmark:** 6 contracts for a fictional French startup with 7 planted traps, plus one harmless clause the agent flags on purpose so the founder can reject it. The default hybrid reader finds **7 of 7 traps** (clause precision 83%, recall 97%). The model alone found 5–6 of 7 over three runs, which is why the rules safety net is the default. On the smaller `qwen3:4b` that 8 GB laptops get, the model alone found 6 of 7 and the hybrid reader again 7 of 7.
- **A real contract:** HubSpot's public Data Processing Agreement (about 8,200 words), saved from its web page. The model's raw output was noisy: 14 "data can leave the EU" findings for one vendor, half with no evidence. After we required quotes to show the claim and grouped findings per vendor, it became **one finding** (HubSpot "may access and Process Customer Personal Data on a global basis") with six supporting clauses. Two clauses with unconfirmed figures went to the founder's reading list.
- **Against a manual review:** a teammate checked the same six contracts by hand with a stopwatch: 26 minutes measured for reading and cross-checking, and only **2 of 7 traps** found clearly (1 more partly). Every miss was a cross-document trap: a vendor clause that only matters next to a promise in another document. The teammate had seen the app before, so a first-time founder would likely do worse.
- **Time:** a first read of the six-contract pack took 9–16 minutes in our measured runs (about 9 minutes of reading plus about 2 minutes of plain-words summaries; the slowest run took 985 s), and 26 minutes for the HubSpot DPA, on a CPU-only laptop (i5-12450H, 16 GB RAM). The audit runs in the background, and re-runs take seconds.

## Challenges we ran into

- **The model got money wrong.** Qwen read "EUR 12,000 per year" as €144,000, which made a renewal exposure 12× too high. The fix is a hard rule: every figure must be written in its own quote, or it is corrected from the quote or removed, and the section goes to the founder.
- **Real contracts don't look like test data.** HubSpot's DPA is one web heading followed by 60+ numbered paragraphs; our first reader saw a single 8,400-word section. We added plain-text clause detection (`5.2`, `Section 5`, `Annex 3`) and re-split long sections.
- **Small local models are fragile.** Small prompt changes moved the score between 5 and 6 of 7 traps. Rather than over-tune the prompt, we made the design fail loudly: rules next to the model, exact quotes, the watchlist, the money list, and the health banner.
- **The graph database is new** (Relate, November 2026): one writer per store and thread-bound connections, which we had to design the app around.

## Accomplishments that we're proud of

- Multi-hop findings no single-document summary can produce, e.g. Halden Retail → Lumora → Quillnote → Meridian Model Labs (US) → Quillnote §6.1.
- It runs fully offline on an ordinary laptop with free, open-weight models.
- Every finding is grounded in verbatim quotes, and every € figure can be traced to the contract text.
- It was tested on a real public contract, not only on traps we planted ourselves, and we report what went wrong.
- The founder stays in charge: a written reason for every accept or reject, decisions remembered, nothing sent automatically.

## What we learned

- For legal text, "the model said so" is not enough. Requiring evidence in the quote (for words, numbers and claims) did more for accuracy than prompt tuning.
- A real contract is the honest test. Our synthetic pack scored 7/7; the first real DPA exposed four reader bugs and heavy over-flagging.
- The human checkpoint is the product, not a disclaimer. The useful output is a short list of decisions with evidence, not a verdict.

## What's next

- Shared watchlists, so a founder community, accelerator cohort or lawyer can publish a list of traps others import.
- More trap rules: liability caps against client obligations, governing law, and unilateral price or term changes.
- OCR for scanned PDFs, and French-language contracts.
- A faster default for laptops without a graphics card (a smaller model, or reading only the sections that matter).

## Built with

python · streamlit · ollama · qwen3 · relate · cypher · graph-database · pypdf · groq (optional)

## Team

TODO: 2–4 names and roles.

---

### Required sections (link or paste from the repo)

- **AI Disclosure:** `docs/AI_DISCLOSURE.md`. Runtime: Qwen3 open weights via Ollama (free, local), optional Groq free tier, or no model. Built with the help of Claude Code (Anthropic, paid Claude Pro plan, two team members) for code, tests and docs, and Google Stitch (free plan) for the interface design. The paid plan was used only for building: the agent never calls Claude and runs on free models only. The demo video was made with Claude Code and has an AI voice-over (Kokoro-82M, open weights, run locally). TODO: add any other AI tool a teammate used, or delete this TODO.
- **Time-Saved Report:** `docs/TIME_SAVED.md`. Manual review (measured, Test A): 6 min reading + 20 min cross-checking, plus ~20 min estimated for emails, and 2 of 7 traps found clearly, 1 partly. With the app (Test B, one outside first-time user, 14 Dec): **~20 min** for the application-assisted process, reviewing the findings and the redline draft workflow (one combined duration). That is **~26 min saved, about 56.5% less review time** than the 46-min manual baseline (calculated: 46 − 20 = 26; 26 ÷ 46 ≈ 56.5%), from one test on a short pack, not a guarantee.
- **Human Judgment:** `docs/HUMAN_JUDGMENT.md`
- **Responsible AI:** `docs/RESPONSIBLE_AI.md`
- **Architecture diagram:** `docs/img/architecture.png` (also drawn in `docs/ARCHITECTURE.md`)

> Hidden Clause Finder is decision support, not legal advice.
