# Time-Saved Report

**Task:** before signing new vendors, check their contracts against the promises the startup has already made to clients and users, and prepare change requests.

**Benchmark:** the 6-document Founder Contract Pack (about 1,150 words: 2 internal documents and 4 vendor contracts, with 7 planted findings).

Every number below is labelled **MEASURED**, **ESTIMATED** or **CALCULATED**.

**How to measure:** follow [TESTING_PROTOCOL.md](TESTING_PROTOCOL.md). Test A times a manual review; Test B times an outside person using the app unaided.

## Before: manual review

Method: one team member reviewed the pack with a stopwatch (14 Dec), with no AI tools, cross-checking every vendor contract against the two internal documents. **Caveat:** the tester is on the team and had already seen the app during development, so knew roughly where the traps were. A founder seeing these contracts for the first time would likely be slower.

| Step | Time | Status |
|---|---|---|
| Read 2 internal documents and 4 vendor contracts (timed together) | **6 min** | MEASURED (14 Dec, Test A) |
| Cross-check each vendor against each promise (4 × 5 checks) | **20 min** | MEASURED (14 Dec, Test A) |
| Draft change-request emails to the vendors | ~20 min or more | ESTIMATED by the tester after the cross-check, not timed |
| **Total** | **26 min measured + ~20 min estimated ≈ 46 min** | MIXED: reading and cross-check MEASURED, emails ESTIMATED |
| Traps found out of 7 | **2 clearly, 1 partly** | MEASURED, scored against `data/answer_key.json` (see below) |

Our estimate before measuring was 80-120 min; the measured review was faster, so we use the measured figure. As expected, reading was the small part (6 min) and cross-referencing the large part (20 min): 4 vendors × 5 promise types = 20 checks, several of which need two sections or two documents read together (the Pipeloop fee and its renewal clause, for example).

### What the manual review found

Scored from the tester's own account straight after the review (no written list was kept; the tester said they also noticed "some more" issues that were not named, so these are not counted).

| Planted trap (answer key) | Manual review |
|---|---|
| Quillnote §4.2: client data used to train Meridian's models | Found |
| Pipeloop §3.2: auto-renewal, 60 days' notice, above the €1,500 limit | Found the 60-day notice, but recalled the amount as about €60,000; the contract says EUR 12,000 a year (the app's exposure is €13,080 with the 9% increase) |
| Stratocast §5.2: backups in the US, against the EU-only promise | Partly: "some issues" noticed, but not named |
| Quillnote §6.1: US sub-processor, against the EU-only promise | Missed |
| Quillnote §6.2: 10 days' sub-processor notice, against the 30 days promised to the client | Missed |
| Canvasly §4.1: licence over content, against the client owning deliverables | Missed |
| Canvasly §4.2: usage data used for AI features, against the no-AI-training promise | Missed |

The misses are the cross-document ones, where a vendor clause only matters next to a promise in another document. That is the part the graph rules do.

## Test B: a first-time user installs and uses the app (14 Dec)

Tester: someone outside the team, who had never seen the app, following only the README guide on their own laptop.
They had only the step-by-step guide (install, clone, setup, start, run an audit) and no other help.

| Step | Result | Status |
|---|---|---|
| Install check, clone, setup (model already downloaded), start the app | **~15 min** | MEASURED by the tester |
| First audit of the sample pack, fresh read, default hybrid reader (`qwen3:8b` + rules) including plain-words summaries | **985 s ≈ 16 min**, 11 model calls, 18,384 tokens, 10 findings | MEASURED by the app (*Audit activity* on the Overview page) |
| Hints needed | 2 (below) | MEASURED |

Where the tester got stuck, and what we changed:

| Problem | Cause | Fix |
|---|---|---|
| `.\start.ps1` refused: "running scripts is disabled on this system" | Windows blocks PowerShell scripts by default; setup worked only because it was started with `-ExecutionPolicy Bypass` | README, the setup's closing message and the test guide now use `powershell -ExecutionPolicy Bypass -File start.ps1` |
| Red "storage locked" error while the audit was running | The audit held the database for the whole AI read, so any click during it crashed the page | The audit now runs in the background with a progress page; the database is only held for the seconds it takes to save; a busy database shows a plain message with "Try again" |

### Test B: application-assisted review

After setup, the same tester used the app to review the findings and work through the redline draft.

| Step | Result | Status |
|---|---|---|
| Application-assisted process: reviewing the findings and the redline draft workflow, timed as one block | **~20 min** | MEASURED (approximate, one combined duration) |

**What the ~20 min includes:** the overall application-assisted process, including reviewing the findings and the redline draft workflow. **What it does not include:** the one-off setup (~15 min above), which a founder does once, not for every vendor round.

**Not recorded separately:** only the combined duration was captured. The individual phases of the Test B protocol (time to decide every finding, time until the redline draft unlocked, time to edit and send the draft) were not timed on their own, so they are not reported. Whether the tester's ~20 min overlaps the 16-minute first AI read above, which runs unattended in the background, was also not recorded. If the two were added end to end, the "after" time would be about 36 min and the saving about 10 min (≈ 22%); we report the recorded ~20 min as the result and note this here.

Not recorded: a quote from the tester.

## After: agent plus founder review

| Step | Time | Status |
|---|---|---|
| Set risk posture | ~1 min | ESTIMATED |
| Agent run, offline rules reader (i5-12450H laptop, 16 GB RAM, no GPU) | 0.3 s | MEASURED (`out/run_report.json`) |
| Agent run, default hybrid reader (`qwen3:8b` + rules), first read | 541 s ≈ 9 min (model alone: 523–560 s over 3 runs) | MEASURED, same laptop (`docs/EVALUATION.md`) |
| Agent run, first read during Test B, with plain-words summaries | 985 s ≈ 16 min (11 calls, 18,384 tokens) | MEASURED, 14 Dec, same kind of laptop (runs in the background) |
| Agent run, any later re-run of the same contracts | a few seconds | MEASURED (saved readings) |
| Founder reviews the findings (10 on the sample pack, 2 of them watchlist matches), decides, and works through the redline draft | **~20 min**, one combined duration (phases not timed separately) | MEASURED (Test B, 14 Dec) |
| **Total, application-assisted process** | **~20 min** | MEASURED (Test B) |

## Result

| | Manual | With agent |
|---|---|---|
| Time | ≈ 46 min (26 measured + ~20 estimated) | ~20 min (MEASURED, Test B, combined duration) |
| Traps found | 2 clearly + 1 partly / 7 | 7 / 7 with the default hybrid reader (EVALUATION.md) |
| Saving | | **~26 min (≈ 56.5%)**: CALCULATED, 46 − 20 = 26; 26 ÷ 46 × 100 ≈ 56.5% |

**How to read this result:** it comes from one completed test on this short pack, not a guaranteed saving for every user. One tester per test is a small sample, and the two tests had different testers (Test A: a team member who had seen the app; Test B: an outside first-time user). The 46-min baseline is itself partly estimated (26 min measured + ~20 min estimated for the emails), so the saving inherits that estimate. The app does not guarantee legal correctness: the founder still reviews and decides every finding.

Projected (ESTIMATED): the saving should grow with contract length, because most of the manual time is cross-referencing: the pack is about 1,150 words, while one real data processing agreement (HubSpot, see EVALUATION.md) is 8,200 words on its own, which the agent reads unattended.

## How to measure the agent time

```bash
python -m trapgraph audit --extractor ollama --no-cache
```

The run report in `out/run_report.json` records time per stage, model calls and tokens.
