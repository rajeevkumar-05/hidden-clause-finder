# Responsible AI

> Hidden Clause Finder is decision support, not legal advice. It flags possible conflicts for a founder to review; it does not decide whether a contract is lawful or should be signed.

## Data used

- **Benchmark:** 6 synthetic contracts written by our team for a fictional startup (`data/founder_contract_pack/`). Every file is marked "SYNTHETIC DOCUMENT". No real company, person or contract was used.
- **Answer key:** written by hand by our team (`data/answer_key.json`).
- **One real, public contract for testing:** HubSpot's Data Processing Agreement, saved from its public web page on 13 Dec 2026, used only as a local test file to check the agent on real wording (results in `docs/EVALUATION.md`). It is not stored in the repository and was not sent to any cloud service.
- **No training or fine-tuning:** we use off-the-shelf open-weight models as they are.

## Privacy

- **Local-first by default:** the Ollama reader, the Relate graph and the app all run on the user's machine. Contracts, extracted clauses and decisions are stored only in local folders (`.trapgraph/`, `.cache/`, `out/`), which are git-ignored.
- **The optional Groq reader sends contract text to Groq's cloud (US).** The app labels it "synthetic or public documents only". Groq states it does not train on API data. Inference data is not kept by default, but logs may be kept up to 30 days for abuse monitoring. Check Groq's current terms before using it with anything real.
- **Founder's own data stays local:** decisions, reasons, the watchlist and the document tags (`documents.json`, saved in the contract folder) never leave the laptop and are git-ignored.
- **No secrets in the repo:** API keys live only in `.env`, which is git-ignored. `.env.example` has no values.
- **No telemetry:** Streamlit usage statistics are switched off in the start scripts. Relate's embedded Python API does not collect telemetry.

## Grounding

- Every clause must contain a quote that exists word for word in the stated section, or it is rejected. The model is told exactly why and asked again, at most twice.
- Every finding shows the quotes from both documents, a link to the full section text, and the graph path that produced it.
- Whether something is a trap is decided by fixed, readable Cypher rules, not by the language model.
- Redline emails are built from templates plus verbatim quotes, with no generated prose.

## Known limitations and failure cases

| Limitation | Effect | Mitigation |
|---|---|---|
| Small local models miss or misclassify clauses | A trap may not be flagged (false negative) | Answer-key evaluation per model; offline rules as a cross-check; a watchlist of money-trap wording matched exactly on every contract; every money or deadline section that no rule covered is listed and must be read before the redline unlocks; an "Audit incomplete" banner for anything not read |
| Only five trap types are checked by graph rules | Other risks (liability, termination, governing law) are not proven by a rule | The watchlist flags common money-trap wording and the founder can add their own; uncovered money sections are listed for reading |
| Watchlist phrases are wording, not meaning | A phrase can match a harmless clause, or miss a reworded one | Each match shows the founder's own reason and says it is "flagged from experience, not proven"; a match count is shown before saving; phrases often rejected are marked "narrow or delete?"; with the AI reader, reworded matches are labelled as the model's judgement |
| Clauses that depend on definitions elsewhere ("as defined in Schedule 3") | Meaning may be lost when a section is read alone | Full section text is shown; whole-document context is sent to the model |
| "In plain words" explanations are written by a small AI model | The wording may simplify or slightly misstate what the clause means | It sees only the flagged clause and its section; any figure or non-EU place not written in that text hides the explanation (after one retry); it is labelled as the AI model's summary and shown above the verbatim quote, which is what the founder decides on; it never decides whether something is a trap |
| Scanned PDFs | No text is extracted | The file is listed as skipped with what to do instead (ask for a text PDF, or Print → Save as PDF), and the audit is marked incomplete |
| English-language contracts only | Prompts and rules assume English | French support would need translated prompts and rule keywords |
| Exposure figures are indicative | They come from stated liability caps or fees, not a legal damages assessment | Each figure is labelled with its source |
| Offline rules were written alongside the synthetic pack | Its scores on that pack are optimistic | Reported separately from model scores; judged on model results |
| Relate is new and experimental (released November 2026) | Possible engine bugs | All graph code is in one module (`trapgraph/graph.py`) |

## Bias

- **Our view of a "trap" is built in.** The rules reflect what we, as a team, consider risky for an EU startup. Another founder's priorities may differ; the risk posture and the reject option exist for that reason.
- **EU/GDPR framing:** "non-EU transfer" is treated as risky by default. That is right for an EU startup with EU clients, but not universal.
- **Model wording bias:** small models may treat soft vendor phrasing ("may", "to improve the Service") as harmless and miss permissions. Showing exact quotes lets the founder judge the wording directly.
- **Synthetic data bias:** we wrote both the contracts and the answer key, so the benchmark reflects our own assumptions. A public, real vendor contract should be added as an external check.
