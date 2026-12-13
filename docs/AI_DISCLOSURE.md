# AI Disclosure Statement

## 1. Runtime models (what powers the agent)

All runtime options are free. No paid credits, paid plans or subscriptions are used.

| Model | Provider / how it runs | Role in the agent | Plan | Calls per audit of the 6-doc pack | Tokens per audit |
|---|---|---|---|---|---|
| `qwen3:8b` (default from 15 GB reported RAM, i.e. "16 GB" machines) | Alibaba Qwen, open weights (Apache-2.0), run locally with Ollama | Reads each contract and returns structured clauses with exact quotes | Open-weight, free, local | 6 (1 per document) + retries; 0 on a cached re-run. Measured: 6–7 calls, 0–1 retry | Measured over 3 runs: 7,950–9,815 tokens; 523–560 s on a CPU-only i5-12450H laptop |
| `qwen3:4b` (default under 15 GB reported RAM) | Same, smaller | Same | Open-weight, free, local | Same | Same |
| `openai/gpt-oss-20b` (optional) | Groq API | Same, for users without a local model; synthetic or public documents only | Groq free tier | 6 + retries | TODO measured |
| Offline rules (no model) | Our own regex classifier | Safety net in the default **hybrid** reader (adds clauses the model missed, each tagged "rules"); zero-download fallback | n/a | 0 | 0 |

The default reader is **hybrid**: the local model above, plus the offline rules. It makes the same model calls and uses the same tokens as the model alone.

Measured values: run `python -m trapgraph audit --extractor ollama --no-cache` and copy `extractor.calls`, `extractor.retries` and `extractor.total_tokens` from `out/run_report.json`.

Not AI: trap detection (Cypher rules), decisions and redline drafting (templates plus verbatim quotes) use no model.

## 2. Development tools (used to build it, not at runtime)

| Tool | Use |
|---|---|
| Claude Code (Anthropic), model Claude Opus 5.5 | Helped design the architecture, write code, tests, the synthetic contracts and documentation. Every output was reviewed by the team. |
| TODO: list any other AI tools the team used (ChatGPT, Copilot, Cursor…) | |

## 3. Open-source libraries and services

| Library | License | Use |
|---|---|---|
| Relate (`relate-db` 1.5.0), relatedb/relate | Apache-2.0 | Embedded graph database, Cypher rules |
| Streamlit | Apache-2.0 | User interface |
| Ollama | MIT | Local model runtime |
| pypdf (optional) | BSD-3-Clause | PDF text extraction |
| Graphviz rendering via Streamlit | built in | Data-flow graph view |
