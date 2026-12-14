# Hidden Clause Finder

**Check a new vendor contract against the promises you already made, before you sign.**

Early-stage founders sign SaaS terms, DPAs and client contracts without a lawyer. The dangerous clauses are rarely inside one document. They are *chains across documents*. Your client contract says "EU-only, no AI training"; a new support tool's DPA quietly shares tickets with a US model lab that trains on them. A CRM's auto-renewal clause names no price, because the €12,000 fee is in a different section.

This agent finds those chains, shows the exact quotes and the path behind each one, and lets the founder decide. It runs on your own laptop with a free open-weight model. No contract leaves your machine, and no paid AI is used.

> Decision support, not legal advice.

## How it works

1. **You set your risk posture first:** max auto-renewal commitment, max cancellation notice, EU-only data, no AI training, client IP ownership.
2. **A local model reads each contract** (Qwen3 via Ollama) and returns structured clauses. Every clause must quote the contract word for word, or it is rejected and the model is asked again.
3. **Relate**, an embedded graph database, maps documents, clauses, parties and who passes data to whom.
4. **Fixed Cypher rules find the traps.** The rules are not AI and not guesses. Each finding is a readable path, e.g. `Halden Retail → Lumora → Quillnote → Meridian Model Labs → Quillnote §4.2`.
   - **In plain words.** For founders who are not lawyers, the local model then explains each flagged clause in one to three everyday sentences. It sees only that clause and its section. Every figure and every non-EU place it writes must appear in the contract text, and it may not reassure ("harmless", "protects you"), or it gets one retry and is otherwise hidden, with the reason shown. The finding page always shows the exact quote below it, and that quote is what you decide on. With the offline rules only, a finding has a button to get the explanation later.
5. **Two safety nets catch what the model and rules miss**, so a costly clause is never dropped silently:
   - **Your watchlist.** Wording you have learned to fear ("may suspend ... without notice"), plus a starter list of common money traps (indemnify, liquidated damages, minimum commitment, non-refundable...). Every contract is checked for it in every audit, whichever reader you use; with the AI reader it also catches reworded versions. It is saved on your laptop and kept across audits, and "Add to my watchlist" on any finding turns a clause that burned you into a check.
   - **Money clauses no rule covered.** Any section that mentions fees, penalties, notice or liability but produced no finding is listed for you to read, and the redline stays locked until you confirm you have.
   If anything was not read (a scanned PDF, a model failure, quotes that could not be found), an **Audit incomplete** banner says so on the overview and results pages.
6. **You decide every finding:** request redline, accept risk, reject as false positive, or escalate to a lawyer. Accepting or rejecting needs a reason. Rejections are remembered on the next audit.
7. **Only then** a redline email draft unlocks, with only the clauses you approved. Nothing is ever sent.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the diagram.

## For judges: test it free in 5 minutes

Everything runs on your own machine at no cost: no account, no API key, no paid service.

- **Quick test, no AI download:** install Python 3.10+ and Git, run the setup below (it skips the model if Ollama is not installed), start the app, pick **Offline rules only** under *Select clause reader*, and press **Run audit**. It takes about one second.
- **Full test with the free local AI model:** also install [Ollama](https://ollama.com). Setup downloads the model (about 5 GB) once; the first audit takes about 9 minutes on a laptop without a graphics card.
- **Try the human checkpoint:** open any finding, read the quotes and the data path, then **Reject**, **Accept risk** (both need a reason), **Escalate** or **Request redline**. The **Redline draft** page stays locked until every finding is decided. Nothing is ever sent.

## Try it (free, about 10 minutes, mostly the model download)

Needs Python 3.10+, Git and [Ollama](https://ollama.com) (all free). 8 GB RAM minimum, 16 GB recommended. Start the Ollama app before running the setup.

```bash
git clone https://github.com/rajeevkumar-05/hidden-clause-finder.git
cd hidden-clause-finder
```

**Windows (PowerShell)**
```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
powershell -ExecutionPolicy Bypass -File start.ps1
```

**macOS / Linux**
```bash
bash setup.sh
bash start.sh
```

The setup script installs three Python packages (`relate-db`, `streamlit`, `pypdf`), downloads the right model for your RAM (`qwen3:8b` ≈ 5 GB, or `qwen3:4b` ≈ 2.5 GB on laptops with less than about 15 GB usable RAM), and runs a pre-flight check that tells you exactly what is missing.

The app opens at http://localhost:8501 with the synthetic **Founder Contract Pack** pre-selected. Press **Run audit**.

**Default reader:** the local model plus an offline-rules safety net. The rules add any clause the model missed, and each quote is labelled with who found it.

**No Ollama, or a small laptop?** In the app, choose **Offline rules only** for a zero-download run, or **Groq free tier** (put a free key in `.env`, synthetic data only).

### Command line

Run these inside the project's Python environment (`.\.venv\Scripts\python.exe` on Windows, `.venv/bin/python` on macOS/Linux, or activate it first).

```bash
python -m trapgraph check                         # pre-flight check
python -m trapgraph audit --extractor hybrid      # or: ollama | groq | rules
python -m trapgraph findings
python -m trapgraph decide F-04 reject "Aggregated stats only, not customer content"
python -m trapgraph redline                       # writes out/redline_draft.md
python -m trapgraph eval --extractor hybrid       # score against data/answer_key.json
python -m unittest discover tests
```

## The benchmark pack

`data/founder_contract_pack/` contains 6 synthetic contracts for a fictional French startup, Lumora Analytics SAS. All companies and figures are fictional.

| Document | Role | Planted trap |
|---|---|---|
| Client_Enterprise_MSA.md | Our promises to a client | EU-only, no AI training, 30-day sub-processor notice, client owns deliverables |
| Startup_Privacy_Policy.md | Our promises to users | EU storage, providers may not train AI |
| Vendor_Stratocast_Hosting_DPA.md | Hosting | Backups replicated to the US |
| Vendor_Quillnote_AI_DPA.md | AI support copilot | Sub-processor trains on customer content (multi-hop); 10-day sub-processor notice |
| Vendor_Pipeloop_CRM_ToS.md | CRM | €12,000/yr auto-renewal, 60-day notice, fee in a different section, no refunds |
| Vendor_Canvasly_Design_ToS.md | Design tool | Perpetual licence over client deliverables, **plus one harmless clause the agent flags anyway** (aggregated usage stats), for the founder to reject |

`data/answer_key.json` is the hand-written ground truth used for scoring.

To audit your own contracts, put them in one folder and enter its path on **Start new audit**. The app reads:

- `.pdf` (text PDFs; a scanned or photographed PDF is listed as skipped, since there is no OCR),
- `.docx` Word files,
- `.html`: a vendor's terms or DPA page saved from the browser with Ctrl+S (menus, footers and scripts are dropped),
- `.txt` and `.md`.

No special formatting is needed: numbered clauses (`5.2 Data Location`), `Section 5` / `Article 5` lines and ALL-CAPS titles become sections. The app guesses who each document is with and whether it holds your promises (client contract, privacy policy) or a vendor's terms; you check and correct the guesses in a table, and your answers are saved as `documents.json` in the folder. A contract you can only read in a browser (a clickwrap page or vendor portal) can be pasted into **Add a contract you can only read in a browser**; Print → Save as PDF also works. Long contracts are sent to the local model in batches that fit its context window.

## Submission documents

- [Architecture](docs/ARCHITECTURE.md)
- [Time-Saved Report](docs/TIME_SAVED.md)
- [Human Judgment](docs/HUMAN_JUDGMENT.md)
- [Responsible AI](docs/RESPONSIBLE_AI.md)
- [AI Disclosure Statement](docs/AI_DISCLOSURE.md)
- [Evaluation](docs/EVALUATION.md)
- [Demo video script](docs/DEMO_SCRIPT.md)

## Project layout

```
app.py                  Streamlit app (posture, review queue, minimum fix, redline, graph)
trapgraph/chunker.py    local loading and section splitting
trapgraph/schema.py     clause schema and quote-grounding validator
trapgraph/extract.py    Hybrid (model + rules) / Ollama / Groq / offline-rules extractors, retries, usage log, cache
trapgraph/graph.py      Relate graph, Cypher trap rules, human decisions, overrides, watchlist
trapgraph/watchlist.py  watchlist matching, starter money-trap list, uncovered money clauses
trapgraph/redline.py    redline draft and lawyer memo (gated)
trapgraph/evaluate.py   scoring against the answer key
trapgraph/preflight.py  setup check
data/                   synthetic pack and answer key
tests/                  unit tests
```

## License

This project is released under the MIT License (see [LICENSE](LICENSE)). Relate and Streamlit are Apache-2.0.
