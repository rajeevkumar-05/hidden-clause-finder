# Human Judgment

The agent does the tedious cross-referencing. The founder makes every decision that has consequences.

| Step | The agent does | The founder decides | Why it is the founder's call |
|---|---|---|---|
| Before the scan | Offers default limits | Max auto-renewal €, max notice days, EU-only, no AI training, IP ownership | Risk appetite is a business choice. A €12,000 commitment is fine for one startup and fatal for another. |
| Reading | Extracts clauses with exact quotes; rejects any quote it cannot find in the contract | Nothing yet | Mechanical work, and grounding makes it checkable |
| Finding traps | Runs fixed graph rules, shows the path, quotes from both sides, money at stake, and *how this could be a false positive* | Nothing yet | The agent flags; it never concludes "this is illegal" or "do not sign". The "In plain words" explanation is told not to advise whether to sign |
| Watchlist | Checks every contract for the founder's own risky wording and a starter list of money traps; shows match counts and how often each phrase was rejected | Which phrases to watch for, how risky each is, and why. Can delete any, including starter phrases | Experience of what has cost money before is the founder's, not the model's |
| Uncovered money clauses | Lists every section that mentions money, penalties, notice or liability but that no rule flagged | Reads them and confirms with a note | No reader is perfect; a person reads what the rules did not cover |
| **Checkpoint** | Locks the redline until every finding has a decision and the uncovered money clauses are confirmed as read | **Request redline · Accept risk · Reject as false positive · Escalate to lawyer** | Only the founder knows the context: whether client data really reaches that tool, whether a discount is worth the lock-in, whether to spend on a lawyer |
| Accept / reject | Requires a written reason (≥ 10 characters) and stores it with a timestamp | The reason | Forces a deliberate choice and leaves an audit trail |
| Re-audit | Remembers rejected false positives by clause fingerprint and shows them as overridden, with the earlier reason | Can reopen any of them | The founder is not asked the same question twice, but nothing is hidden |
| Output | Drafts emails from templates and verbatim quotes, only for approved findings; writes a memo for escalated ones | Edits and sends, or does not | The agent never sends anything |

## Designed-in false positive

The benchmark pack contains a clause the agent flags on purpose: Canvasly §4.2 uses "aggregated, de-identified usage statistics… to improve… AI-assisted layout features". A keyword or graph rule sees "AI" + "improve". A human reading the full section sees "These statistics never include Customer Content", and rejects the finding. The demo shows this. The card offers "Read all of §4.2", and the caveat explicitly asks: *does this cover customer content, or only aggregated statistics?*

## What the agent will not do

- Give a verdict on legality or tell the founder to sign or not sign.
- Send or schedule any message.
- Hide a finding because of a model's confidence. Only a human rejection removes it from the redline.
