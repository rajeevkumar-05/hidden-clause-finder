# Time-Saved Report

**Task:** before signing new vendors, check their contracts against the promises the startup has already made to clients and users, and prepare change requests.

**Benchmark:** the 6-document Founder Contract Pack (about 1,150 words: 2 internal documents and 4 vendor contracts, with 7 planted findings).

Every number below is labelled **MEASURED** or **ESTIMATED**. Replace the `TODO` cells with your own stopwatch results before submitting.

**How to measure:** follow [TESTING_PROTOCOL.md](TESTING_PROTOCOL.md). Test A times a manual review; Test B times an outside person using the app unaided.

## Before: manual review

Method: one team member who has not seen the answer key reviews the pack with a stopwatch. They list every conflict between the vendor contracts and the two internal documents, then draft change-request emails.

| Step | Time | Status |
|---|---|---|
| Read 2 internal documents and note every promise | TODO | MEASURED |
| Read 4 vendor contracts | TODO | MEASURED |
| Cross-check each vendor against each promise (4 × 5 checks) | TODO | MEASURED |
| Draft change-request emails | TODO | MEASURED |
| **Total** | **TODO** | MEASURED |
| Traps found out of 7 | TODO | MEASURED |

Reference estimate until measured: **60-90 min** for a careful first pass, plus 20-30 min for emails. That is **80-120 min** in total (ESTIMATED). Reading 1,150 words takes only about 6 min at 200 words per minute. The time goes on cross-referencing: 4 vendors × 5 promise types = 20 checks, several of which need two sections or two documents read together. The Pipeloop fee and its renewal clause are an example.

## After: agent plus founder review

| Step | Time | Status |
|---|---|---|
| Set risk posture | ~1 min | ESTIMATED |
| Agent run, offline rules reader (i5-12450H laptop, 16 GB RAM, no GPU) | 0.3 s | MEASURED (`out/run_report.json`) |
| Agent run, default hybrid reader (`qwen3:8b` + rules), first read | 541 s ≈ 9 min (model alone: 523–560 s over 3 runs) | MEASURED, same laptop (`docs/EVALUATION.md`) |
| Agent run, any later re-run of the same contracts | a few seconds | MEASURED (saved readings) |
| Founder reviews the findings (10 on the sample pack, 2 of them watchlist matches) and decides | TODO (expect 8-12 min) | MEASURED with stopwatch |
| Edit and send the redline draft | TODO (expect 5 min) | MEASURED with stopwatch |
| **Total** | **TODO** | |

## Result

| | Manual | With agent |
|---|---|---|
| Time | TODO | TODO |
| Traps found | TODO / 7 | TODO / 7 (see EVALUATION.md) |
| Saving | | TODO min (TODO %) |

Projected: if the estimates hold (100 min manual against about 20 min with the agent), that is about 80 minutes saved per vendor-onboarding round. A seed-stage startup typically onboards several new tools each quarter. Label this projection ESTIMATED.

## How to measure the agent time

```bash
python -m trapgraph audit --extractor ollama --no-cache
```

The run report in `out/run_report.json` records time per stage, model calls and tokens.
