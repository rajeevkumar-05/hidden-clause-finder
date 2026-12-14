# Demo video script (target 2:55, max 3:00)

## Before recording

1. **Start Ollama** (the Ollama app, or `ollama serve`) and check: `python -m trapgraph check` must end with "All readers work".
2. **Use a separate demo database** so the founder's real decisions are untouched and every decision is made live. In the same PowerShell window, for every command below:
   ```powershell
   $env:TRAPGRAPH_STORE = "$PWD\.trapgraph\demo"
   ```
3. **Warm the saved readings and plain-words summaries** so nothing on camera waits for the model (a first read takes ~10–16 minutes for the sample pack and ~26 minutes for the HubSpot DPA on a CPU-only laptop). Use `audit`, not `eval`: `eval` skips the plain-words step.
   ```powershell
   .\.venv\Scripts\python.exe -m trapgraph audit --extractor hybrid --pack "<HubSpot folder>"
   .\.venv\Scripts\python.exe -m trapgraph audit --extractor hybrid
   ```
   Then delete `.trapgraph\demo` and start the app: `.\.venv\Scripts\python.exe -m streamlit run app.py`. Delete `.trapgraph\demo` again before each take. The starter watchlist is added automatically.
4. **Real-contract folder** (prepare it before step 3): HubSpot's public DPA saved from the browser (Ctrl+S on legal.hubspot.com/dpa) as `HubSpot_DPA.html`, plus copies of the two sample promise documents (`Client_Enterprise_MSA.md`, `Startup_Privacy_Policy.md`). Keep it outside the repository. On screen, show short quotes only.
5. **Run one audit at a time,** and close any other copy of the app, so two models never load at once (16 GB of RAM is not enough for both).
6. **Check:** no API key, e-mail address or personal folder name visible (browser bookmarks, terminal, file paths).

## Script

| Time | Screen | Voice-over |
|---|---|---|
| 0:00–0:15 | Client MSA §7.1–7.2 and §9 on screen | "Lumora promised its biggest client: EU-only data, no AI training. This week it signs up for four SaaS tools. Nobody reads their fine print against those promises." |
| 0:15–0:35 | **Start new audit**: folder, the tagging table (two rows marked *guess*), risk posture €1,500 / 30 days, reader "Local model + offline rules safety net", **Run audit**; the *Audit running* progress page for a second | "Drop in the contracts: PDF, Word, a saved web page, or pasted text. The app guesses who each one is with; the founder checks. A free model on this laptop reads them, with offline rules as a safety net. Nothing leaves the machine." |
| 0:35–0:50 | **Audit results**: the yellow *Audit incomplete* banner, then the findings table | "It says plainly what it is unsure of. Here the model read *EUR 12,000 per year* as 144,000. Every figure must be written in the quoted text, so it was corrected, and flagged for a human." |
| 0:50–1:12 | **F-02** Quillnote: chain Halden → Lumora → Quillnote → Meridian Model Labs → §6.1, the two quotes side by side | "The graph follows the data. Client data goes to the support tool, then to a US sub-processor. That chain crosses two documents; reading either alone would miss it." |
| 1:12–1:30 | **F-05** Pipeloop: the **In plain words** box, then €13,080 exposure, clauses §3.2 → §7 → §3.3 → §3.1 | "First, in plain words, for founders who are not lawyers; every figure in it is checked against the contract. The renewal clause names no price. The graph joins it to the fee, the 9% increase and the no-refund clause: €13,080 locked in unless you cancel 60 days ahead." |
| 1:30–1:47 | **F-04** Canvasly: open "Read all of §4.2", type a reason, **Reject** | "This one is a false positive: the full section says the statistics never include customer content. She rejects it and says why. It is remembered on the next audit." |
| 1:47–2:07 | **F-10** "non-refundable" (starter watchlist), then **My watchlist**: type `may suspend ... without notice`, the match preview, a reason, **Add** | "Founders learn traps the hard way. The watchlist starts with common money traps and grows with your own experience. It is checked on every contract in every audit, and it is remembered." |
| 2:07–2:30 | Start audit on the **HubSpot** folder (saved readings, seconds), results: one finding, §6 "on a global basis" with six supporting clauses; the *Money clauses no rule covered* card (§5, §11.2) | "And a real contract: HubSpot's public DPA. One decision instead of fourteen: data may be processed globally, with the clauses that show it. What no rule covered but mentions fees or notice, it hands back to you to read." |
| 2:30–2:48 | **Redline draft**: locked; decide the rest; confirm the money clauses; the unlocked draft and the "not included" list | "The draft unlocks only when every finding is decided and every uncovered money clause is read. It holds only what she approved, and it is never sent automatically." |
| 2:48–2:58 | **Overview** | "By hand, our own teammate took 26 minutes and found 2 of these 7 traps. Here: 7 of 7, a free model on one laptop, and every decision stays with the founder." |

## If something goes wrong on camera

- **Model not reachable:** the app says so before running; switch the reader to "Offline rules only" and say the safety net still runs.
- **"Writing plain-words summaries" on the progress page:** the summaries were not warmed (step 3). Cut the wait, or re-warm and retake.
- **A long pause:** cut it. Say the real time in the voice-over ("a first read takes about nine minutes on a laptop CPU").
