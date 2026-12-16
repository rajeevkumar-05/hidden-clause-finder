# AI Disclosure Statement

## 1. Runtime models (what powers the agent)

All runtime options are free. No paid credits, paid plans or subscriptions are used.

| Model | Provider / how it runs | Role in the agent | Plan | Calls per audit of the 6-doc pack | Tokens per audit |
|---|---|---|---|---|---|
| `qwen3:8b` (default from 15 GB reported RAM, i.e. "16 GB" machines) | Alibaba Qwen, open weights (Apache-2.0), run locally with Ollama | Reads each contract and returns structured clauses with exact quotes | Open-weight, free, local | 6 (1 per document) + retries; 0 on a cached re-run. Measured: 6–7 calls, 0–1 retry | Measured over 3 runs: 7,950–9,815 tokens; 523–560 s on a CPU-only i5-12450H laptop, 16 GB RAM. Real 8,200-word DPA (HubSpot, 13 Dec): 7 calls (6 batches + 1 retry), 22,670 tokens, 26 min. First-time user's fresh run (Test B, 14 Dec): 11 calls, 18,384 tokens, 985 s including plain-words summaries |
| `qwen3:4b` (default under 15 GB reported RAM) | Same, smaller | Same | Open-weight, free, local | 6 + retries; measured 9 (3 retries) | MEASURED (13 Dec, same laptop): 9 calls (3 retries), 16,600 tokens, 599 s for the 6-document pack |
| `openai/gpt-oss-20b` (optional) | Groq API | Same, for users without a local model; synthetic or public documents only | Groq free tier | 6 + retries | ESTIMATED: ~8,000–10,000 tokens per audit (same prompts as the local model), well inside the free tier's daily limits; not yet measured |
| Offline rules (no model) | Our own regex classifier | Safety net in the default **hybrid** reader (adds clauses the model missed, each tagged "rules"); zero-download fallback | n/a | 0 | 0 |

**"In plain words" explanations (same local model).** After the rules have found the traps, the model writes a 1–3 sentence everyday-English explanation of each flagged clause. It sees only that clause and its section. Any figure or non-EU place not written there, or reassuring wording ("harmless", "protects you"), gets one retry and otherwise hides the explanation. It does not decide anything. MEASURED (13 Dec, `qwen3:8b`, same laptop, 10 findings of the sample pack): 10 calls, 0 retries, 10 shown / 0 hidden, 4,235 tokens, 132 s; 0 calls on a cached re-run. With the Groq reader the same step uses Groq; with "Offline rules only" it is skipped, and a button on each finding asks the local model later.

The default reader is **hybrid**: the local model above, plus the offline rules. It makes the same model calls and uses the same tokens as the model alone.

Measured values: run `python -m trapgraph audit --extractor ollama --no-cache` and copy `extractor.calls`, `extractor.retries` and `extractor.total_tokens` from `out/run_report.json`.

Not AI: trap detection (Cypher rules), the watchlist and money-clause checks, decisions and redline drafting (templates plus verbatim quotes) use no model.

Re-runs reuse saved model readings: 0 calls and 0 tokens when the contracts and prompts have not changed.

## 2. Development tools (used to build it, not at runtime)

**Paid AI used for building, declared:** two team members used Claude on the paid Claude Pro plan. It was used only to build the project and its video. The agent itself never calls Claude, and running or testing it needs no paid plan.

| Tool | Plan | Use |
|---|---|---|
| Claude Code (Anthropic), model Claude Opus 5.5 | Claude Pro (paid subscription), two team members | Helped design the architecture, write code, tests, the synthetic contracts and documentation. Every output was reviewed by the team. |
| Google Stitch (Google, AI UI design tool) | Free plan | Generated the screen designs the app's interface follows (layout, colours, page structure). The Streamlit code implementing them was written with Claude Code. |
| Claude Code (Anthropic), for the demo video | Claude Pro (paid subscription) | Wrote the video script with the team, filmed the real app screens on a separate demo database, and wrote the code for the animation, the music and the sound effects (synthesised in Python, no AI music model, no stock media). |
| Kokoro-82M (open weights, Apache-2.0), run locally with `kokoro-onnx` | Open-weight, free, local | The voice-over of the demo video is an AI voice (`af_heart`). |
| Whisper `base.en` (open weights, MIT), run locally with `faster-whisper` | Open-weight, free, local | Checked that the AI voice pronounces the script correctly. |
| TODO: any other AI tool the team used to build, write or present the project (ChatGPT, Gemini, Copilot, Cursor, writing or translation tools, AI video/voice tools…) | free or paid | |

Commits made with Claude Code carry a `Co-Authored-By: Claude` line, so the repository history shows which changes were AI-assisted.

## 3. Open-source libraries and services

| Library | License | Use |
|---|---|---|
| Relate (`relate-db` 1.5.0), relatedb/relate | Apache-2.0 | Embedded graph database, Cypher rules |
| Streamlit | Apache-2.0 | User interface |
| Ollama | MIT | Local model runtime |
| pypdf (optional) | BSD-3-Clause | PDF text extraction |
| Graphviz rendering via Streamlit | built in | Data-flow graph view |
| Mermaid (rendered by GitHub) | MIT | Architecture diagram only; not part of the agent |
