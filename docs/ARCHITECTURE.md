# Architecture

Everything runs in one process on the founder's laptop. The only optional network call is the Groq free-tier reader, which is meant for synthetic or public documents.

```mermaid
flowchart TB
    subgraph IN["1 · Input, all on the founder's laptop"]
        D["Contracts<br/>PDF · Word · saved web page<br/>text · pasted text"]
        T["Who each file is with<br/>client · privacy policy · vendor<br/>(guessed, founder checks)"]
        W["My watchlist<br/>founder's risky wording<br/>+ 20 starter money traps"]
        P["Risk posture<br/>max renewal €, notice days,<br/>EU-only, no AI training, IP"]
    end

    subgraph EX["2 · Reading"]
        L["Hybrid reader<br/>Qwen3 via Ollama, in batches<br/>+ offline rules safety net"]
        V(["Validator<br/>quote word for word<br/>figures in the quote<br/>transfer shown in quote"])
        X["Exact watchlist match<br/>on every sentence"]
    end

    subgraph G["3 · Relate graph, embedded"]
        R["Fixed Cypher rules<br/>EU residency · AI-training chain<br/>sub-processor notice · IP<br/>auto-renewal lock-in · watchlist"]
        U["Money safety net<br/>fees, penalties, notice, liability<br/>that no rule covered"]
    end

    subgraph H["4 · Human checkpoint"]
        PW["In plain words<br/>AI explains each flagged clause<br/>figures and places checked<br/>against the contract"]
        Q["Review queue: one card per vendor and conflict<br/>path · quotes · € exposure · how it could be a false positive<br/>+ audit health banner for anything not read"]
        DEC(["Founder decides each finding: redline · accept · reject · escalate<br/>(reason required) and confirms reading the uncovered money clauses"])
    end

    subgraph OUT["5 · Output, never sent automatically"]
        RD["Redline email draft<br/>approved findings only"]
        M["Lawyer memo<br/>escalated findings"]
    end

    D --> L
    T --> L
    W --> X
    L -- "clauses" --> V
    V -. "problems fed back, max 2 retries" .-> L
    V -- "grounded clauses" --> R
    X --> R
    P --> R
    V --> U
    R --> PW
    PW --> Q
    R --> Q
    U --> Q
    Q --> DEC
    DEC -- "unlocks when everything is decided and read" --> RD
    DEC --> M
```

What the founder decides feeds the next audit: rejected findings are remembered (shown as overridden, with the earlier reason), and wording added from a finding goes into the watchlist, which every later audit checks. Nothing leaves the laptop unless the founder picks the optional Groq reader, meant for public or synthetic documents.

## Graph schema (Relate 1.5.0, single `neo4j` namespace)

| Element | Meaning |
|---|---|
| `(:Document)-[:CONTAINS]->(:Clause)` | clause with section, verbatim quote, full section text, category, stance, amount_eur, notice_days |
| `(:Clause)-[:INVOLVES]->(:Party)` | which company the clause binds or names |
| `(:Party)-[:SHARES_DATA_WITH {data_type, restriction}]->(:Party)` | client → startup → vendor → sub-processor |
| `(:Clause)-[:CONTRADICTS {rule, severity, reason}]->(:Clause)` | our promise vs. vendor clause |
| `(:Clause)-[:BREACHES {reason}]->(:RiskThreshold)` | vendor clause vs. founder's own limit |
| `(:Finding)-[:FLAGS {role}]->(:Clause)` | role = promise / vendor / context |
| `Finding.plain`, `plain_status`, `plain_note` | the "In plain words" explanation by the AI model, `ok` / `hidden` (failed the check, with the reason) / `failed` (model did not answer) |
| `(:Finding)-[:EVALUATED_BY]->(:HumanDecision)<-[:EVALUATED_BY]-(:Clause)` | founder's decision, reason and time |
| `(:Override {fingerprint, rationale})` | remembered false positives; kept across audits |
| `(:WatchPhrase {phrase, severity, why, source, hits, rejected})` | the founder's watchlist and the starter list; kept across audits; `rejected` counts how often its matches were judged harmless |
| `(:MoneySection {doc, section, terms, text})` + `(:CoverageAck {note})` | sections that mention money, penalties, notice or liability but that no rule covered; the redline needs the founder's confirmation that they read them |

`Finding` sits between clauses and decisions because one clause can appear in several findings. A finding is one conflict with one vendor: the clause with the strongest evidence is its `vendor` clause, and other clauses in the same contract that point the same way are attached as `context`.

## Fault tolerance: how a costly clause is kept from slipping through

No reader is perfect, so the design is to fail loudly, never silently:

| Layer | What it catches |
|---|---|
| Quote must exist word for word | invented or paraphrased clauses |
| Figures must be written in the quote | misread amounts and days (a real run turned "EUR 12,000 per year" into €144,000); a removed figure sends its section to the founder |
| "Data leaves the EU" must be shown in the quote | clauses filed under the wrong category (HTTPS, logging, access control on a real DPA) |
| Offline rules next to the model (hybrid) | clauses the model skipped |
| "In plain words" figures and places checked against the clause | an AI explanation that states a figure or country the contract does not (one retry, then hidden with the reason; the verbatim quote is always shown) |
| Watchlist, matched exactly on every sentence | known money-trap wording, whatever the model did |
| Uncovered money sections | everything mentioning fees, penalties, notice or liability that no rule covered: listed, and must be confirmed as read |
| Audit health banner | files not read (scans, broken files), model failures, dropped clauses, corrected figures |
| Human checkpoint | the founder decides every finding, with a reason; nothing is sent |

## Example rule (AI-training chain)

```cypher
MATCH (di:Document {is_internal: true})-[:CONTAINS]->(p:Clause {category: 'AI_TRAINING', stance: 'FORBIDDEN'})
MATCH (src:Party {name: di.counterparty})
MATCH path = (src)-[:SHARES_DATA_WITH*1..4]->(x:Party)<-[:INVOLVES]-(v:Clause {category: 'AI_TRAINING', stance: 'PERMITTED'})
MATCH (dv:Document {is_internal: false})-[:CONTAINS]->(v)
RETURN p.id, v.id, [n IN nodes(path) | n.name] AS chain
```

On the benchmark pack this returns `Halden Retail Group → Lumora → Quillnote → Meridian Model Labs → Quillnote §4.2`. That is a three-hop chain across two documents, which no single-document summary can see.

## Relate constraints we design around

- **Single process, one writer:** the app opens and closes the graph on each request, and documents are ingested one at a time. If a page refresh finds the store still locked by the previous one, it waits briefly instead of failing.
- **Single-level transactions:** each document is written in one explicit transaction and rolled back on error.
- **Connections are thread-bound:** Streamlit reruns on worker threads, so a connection is never shared between reruns.
- **Everything lives in one namespace:** no multi-database switching.
