# Testing protocol: measuring the time saved and the user experience

Two short tests turn our estimates into measurements. Each needs one person who has **not** seen
`data/answer_key.json`, the evaluation results or the demo. Write down what really happened, including
mistakes and confusion: an honest small number beats a flattering guess, and judges can ask for evidence.

Results go into `docs/TIME_SAVED.md` (Test A and B) and the Devpost page.

---

## Test A: manual review, the "before" (about 1.5–2 hours)

**Tester:** a team member or friend who has not read the answer key. Ideally someone who has signed SaaS
contracts before.

**Materials:** the six files in `data/founder_contract_pack/` (open them in any text viewer or print them), a
stopwatch (phone), paper or a blank document. No AI tools, no search engine.

**Instructions to read to the tester:**

> You are the founder of Lumora Analytics. You made promises to your biggest client (Client_Enterprise_MSA.md) and
> to your users (Startup_Privacy_Policy.md). You are about to sign up for four tools (the four Vendor_ files).
> Find every place where a vendor contract could make you break a promise, or commits you to more than
> €1,500 a year or more than 30 days' cancellation notice. For each one, note the vendor, the section and why.
> Then write the emails you would send to vendors asking for changes. Work as you normally would. Say "done"
> when you would be comfortable signing or pushing back.

**Timekeeper records** (start the stopwatch when they open the first file; use lap times):

| Step | Time (min) |
|---|---|
| Reading the two internal documents and noting promises | |
| Reading the four vendor contracts | |
| Cross-checking vendors against promises | |
| Writing the change-request emails | |
| **Total** | |

**Scoring, afterwards, by someone else:** compare the tester's list with `data/answer_key.json` → `findings`.

| | |
|---|---|
| Planted traps found (out of 7) | |
| Things flagged that are not traps | |
| Traps missed (which) | |

---

## Test B: unaided use of the app, the "after" and the user experience (about 30 minutes)

**Tester:** someone outside the team, ideally a founder or non-technical person. Not the person from Test A
(they would already know the traps).

**Setup by the team before the tester arrives:** the app installed and running (`powershell -ExecutionPolicy Bypass -File start.ps1`), Ollama
running, the sample pack's model readings already saved (run one audit beforehand), and a **fresh demo
database** so the tester sees a first-time screen:

```powershell
$env:TRAPGRAPH_STORE = "$PWD\.trapgraph\usertest"; .\.venv\Scripts\python.exe -m streamlit run app.py
```

**Instructions to read to the tester (nothing else):**

> This app checks vendor contracts against promises your startup already made. Using only what you see on
> screen, check the sample contracts, decide what to do about each finding, and produce the email draft.
> Think out loud. We will not help unless you are completely stuck.

**Observer records** (do not help; if they are stuck for more than 2 minutes, give the smallest possible hint
and write it down):

| | |
|---|---|
| Time from start to the first audit result | |
| Time to decide every finding | |
| Time until the redline draft unlocked | |
| **Total time** | |
| Hints given (what, when) | |
| Places they hesitated or misunderstood | |
| Findings they rejected, and their reasons | |
| One sentence in their own words about the tool (quote, with permission) | |

**Afterwards:** fix anything that confused them, and note in `docs/TIME_SAVED.md` how many hints were needed.

---

## Filling in the Time-Saved Report

- **Before** = Test A total. **After** = Test B total (this includes the founder's own reading and
  decisions, which is the honest comparison), plus the model's first-read time if the readings were not
  saved in advance (about 9 minutes on a CPU-only laptop).
- **Saving** = Before − After, in minutes and in %.
- Report traps found in both tests. If the manual reviewer found fewer traps, say so: that is part of the
  value, not only the time.
- Label every number **MEASURED** (from these tests) or **ESTIMATED**. One tester per test is a small sample;
  say so.
