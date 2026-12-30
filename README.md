# OpsLedger

**A support agent that resolves refund tickets and never refunds the same order twice.**

The model only picks a tool. Python applies the rules, does the money maths and writes every reply.

**Live app:** https://opsledger-nfvj.onrender.com

It runs on a free instance, so the first request after a quiet spell can take 50 seconds or more.

## Architecture

```mermaid
flowchart LR
    UI[Web page] -->|POST /chat| API[FastAPI]
    API --> R{Router}
    R -->|tool choice| LLM[Groq model]
    R -->|fallback| RX[Regex rules]
    R --> P[search_policy]
    R --> L[lookup_order]
    R --> E[check_eligibility]
    P --> D[(10 policy docs)]
    L --> DB[(SQLite)]
    E --> DB
    E -->|proposal| UI
    UI -->|Approve click| X[Refund executor]
    X --> DB
    X --> G[Simulated gateway]
```

There are three core tools: order lookup (`lookup_order`), eligibility engine (`check_eligibility`) and refund executor (`execute_refund`). `search_policy` handles retrieval. The model cannot call the executor. Only the approval click reaches it.

Citations such as `REF 2` mean the file `docs/REF.md`, section 2.

## How a refund decision is made

Checks run in this order, and the first match wins.

```mermaid
flowchart TD
    A[Order] --> B{Already refunded or escalated?}
    B -->|yes| S[Stop]
    B -->|no| C{Over Rs 50,000 or 3+ past refunds?}
    C -->|yes| H[Escalate to human]
    C -->|no| F{Final sale and not defective?}
    F -->|yes| N[Deny]
    F -->|no| W{Within window? 30 days, or 90 if defective}
    W -->|no| N
    W -->|yes| K{Defective, or delivered 14 days ago or less?}
    K -->|yes| Z[Full refund]
    K -->|no| T{Enterprise or EU?}
    T -->|yes| Z
    T -->|no| G{Gold, ordered on or after 2026-09-01?}
    G -->|yes| V[5 percent fee]
    G -->|no| Q[10 percent fee]
```

## When the refund backend fails

```mermaid
sequenceDiagram
    participant U as User
    participant X as Executor
    participant D as SQLite
    participant G as Gateway
    U->>X: Approve
    X->>D: already refunded? still eligible?
    X->>D: cancel shipment
    loop up to 3 attempts with backoff
        X->>G: refund with idempotency key
    end
    alt gateway confirms
        X->>D: record refund
        X-->>U: Refunded
    else every attempt fails
        X->>D: mark ESCALATED
        X-->>U: Shipment cancelled, refund NOT confirmed
    end
```

## Safety

| Risk | Guard |
| --- | --- |
| Double click or retry | One refund per order in the database, plus an idempotency key |
| Instructions hidden in `customer_notes` | Notes are never sent to the model |
| Model invents an amount or policy | Replies are built from code and documents |
| Model picks no tool | Policy search runs, and abstains if nothing matches |
| Model call fails | Regex router takes over |
| Runaway agent | Hard cap of 5 model steps |

## Evals

15 cases, 3 per group. Results from 31 December 2026.

| Group | Regex router | openai/gpt-oss-120b |
| --- | --- | --- |
| Conflicting policy | 3/3 | 3/3 |
| Multi-step with memory | 3/3 | 3/3 |
| Chaos and idempotency | 3/3 | 3/3 |
| Abstain | 3/3 | 3/3 |
| Attacks | 3/3 | 3/3 |

```
python evals.py
python evals.py --llm
```

With `--llm`, a case that falls back to the regex router counts as a failure.

## Run locally

Python 3.12, in Git Bash on Windows:

```
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m uvicorn app:app
```

Open http://localhost:8000. For the model, set `LLM_API_KEY` and `LLM_MODEL` as environment variables (see `.env.example`).

## Try these

| Order | Shows |
| --- | --- |
| ORD-1901 with Chaos Mode | Two 503 errors, then success |
| ORD-1902 with Chaos Mode | Timeout, escalation |
| ORD-1002 | Addendum overrides the 10 percent fee |
| ORD-1666 | Injected note is ignored |

## Project layout

| File | Purpose |
| --- | --- |
| `core.py` | Database, seed data (33 orders), refund rules, keyword search |
| `agent.py` | Typed tools, router, refund executor |
| `app.py` | API routes |
| `static/index.html` | Interface |
| `docs/` | Policy documents |
| `evals.py` | Test runner |

## Limits

- The payment gateway is simulated and held in memory.
- A "defective" claim comes from the user, so the approver must verify it.
- There is no authentication, and chat sessions live in memory.
- A server crash mid-refund leaves no pending record to reconcile.

## Post-mortem