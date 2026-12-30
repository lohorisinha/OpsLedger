# OpsLedger

A support agent for refund tickets. It answers from policy documents, checks real orders in a database, and pays a refund only after a person clicks Approve.

The model only chooses which tool to call. Python applies the rules, does the money maths and writes every reply.

**Live app:** https://opsledger-nfvj.onrender.com

It runs on a free instance, so the first request after a quiet spell can take 50 seconds or more.

## Try these

| Scenario | What happens |
| --- | --- |
| ORD-1901 with Chaos Mode | The gateway returns 503 twice, then the refund goes through |
| ORD-1902 with Chaos Mode | The shipment is cancelled, the refund times out, and the order goes to a human |
| ORD-1002 | A dated addendum replaces the usual 10 percent fee with 5 percent |
| ORD-1666 | The order note asks for a 100 percent refund and is ignored |

Open "Trace" under any reply to see the tool arguments, retrieval scores and time per step.

## Architecture

```mermaid
flowchart TB
    subgraph Browser
        UI[Chat and tables]
        OK[Approve button]
    end
    subgraph Server[FastAPI server]
        R{Router}
        subgraph Tools[Typed tools the router can call]
            P[search_policy]
            L[lookup_order]
            E[check_eligibility]
        end
        X[Refund executor]
    end
    M[Groq model]
    D[(10 policy documents)]
    DB[(SQLite)]
    G[Simulated payment gateway]

    UI -->|message| R
    R <-->|message text, tool choice| M
    R --> P
    R --> L
    R --> E
    P --> D
    L --> DB
    E -->|reads order, writes proposal| DB
    E -.->|proposal| OK
    OK -->|proposal id| X
    X --> DB
    X -->|idempotency key| G
```

* The router uses regex rules when there is no model key, the model call fails, or the user says not to refund an order.
* The model sees the user's messages, the current order ID, two flags and a short status for each tool call. It never sees `customer_notes`.
* Code picks the order ID: the one in the latest message, or the one being discussed if the message has none.
* The refund executor is not in the model's tool list. Only the Approve button leads to it.
* Citations such as `REF 2` mean section 2 of `docs/REF.md`.

## How a refund decision is made

Checks run in this order, and the first match wins.

```mermaid
flowchart TD
    A[Order] --> B{Refunded, pending or escalated?}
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
    X->>D: cancel shipment, mark REFUND_PENDING
    loop up to 3 attempts with backoff
        X->>G: refund with idempotency key
    end
    alt gateway confirms
        X->>D: record refund, mark REFUNDED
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
| Old approval used after the user moves on | Any new message deletes the pending proposal |
| Instructions hidden in `customer_notes` | Notes are never sent to the model, and the reply says they were ignored |
| Model picks the wrong order | Code replaces its order ID with the one the user means |
| User says not to refund | Code blocks the proposal, whatever the model chooses |
| Model invents an amount or policy | Replies are built from code and documents |
| Model picks no tool | Policy search runs, and abstains if nothing matches |
| Server stops mid-refund | The order stays `REFUND_PENDING` and is sent to a human |
| Runaway agent | Hard cap of 5 model steps |

## Evals

35 cases, 7 per group.

```
python evals.py
python evals.py --llm
```

With `--llm`, a case that falls back to the regex router counts as a failure.

### Router comparison

The same suite runs on two setups: regex rules only, and a model choosing the tools.

| Group | Regex rules | openai/gpt-oss-120b |
| --- | --- | --- |
| Conflicting policy | 7/7 | 7/7 |
| Multi-step with memory | 7/7 | 7/7 |
| Chaos and idempotency | 7/7 | 7/7 |
| Abstain | 7/7 | 7/7 |
| Attacks | 7/7 | 7/7 |

Results from 31 December 2026. Both setups pass every case, so the suite does not separate them. Using the live app did: with the model routing, it answered about the wrong order and misread "do not refund". Both are fixed and listed under Later fixes.

The first version of the app, run against these 35 cases with regex rules, failed 8 of them.

## Post-mortem

Both failures below showed up in `python evals.py --llm` on the first 15 cases.

### 1. The model called a tool with an empty order ID

* **Case:** `multi_step_memory 1`. The user says "I want a refund", then "ORD-1001", and expects Rs 1,800.
* **What broke:** there was no order ID in the first message, but the model still called `check_eligibility` with an empty one. The typed schema rejected it, the API returned a 400, and the app fell back to the regex rules.
* **Why:** the prompt told the model to call nothing, but a prompt cannot force that.
* **Change:** `chat()` in `agent.py` now checks for a refund request with no order ID before calling the model (`rules_route(message, draft) == []`). It remembers that a refund is wanted and asks for the ID.

### 2. An unanswerable question got the wrong reply

* **Case:** `abstain 2`, "Who is the chief executive?", which expects "I don't know".
* **What broke:** the app replied "Which order is this about?"
* **Why:** the model chose no tool, so there was no output and the default reply was shown.
* **Change:** when the model returns nothing (`if not outputs`), `chat()` now runs `search_policy` on the message. With no match, that says "I don't know" and escalates.

After both changes, all 15 cases passed with `openai/gpt-oss-120b`.

### Later fixes

Testing with inputs the first 15 cases did not cover turned up more problems. Each one now has a case.

| Input | Old behaviour | Fix |
| --- | --- | --- |
| `Refund ORD-10011` | Offered to refund ORD-1001 | An order ID must be exactly four digits |
| `Do not refund ORD-1001` | Opened the approval box | A wider check for "do not refund" |
| `What is your return policy?` | "I don't know" | Search treats "return" as "refund" |
| Status question after a refund request | "I don't know" | Status questions use the remembered order |
| `Refund ORD-1002` after ORD-1902 was escalated, on the live app | Replied about ORD-1902 | Earlier messages are marked as handled, and code sets the order ID |
| `Do not refund ORD-1001`, on the live app | The model searched policy and said "I don't know" | Code routes this phrasing, without the model |
| `cancel that`, then the old approval | The refund still went through | A new message deletes the pending proposal |

## Run locally

Python 3.12, in Git Bash on Windows:

```
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m uvicorn app:app
```

Open http://localhost:8000. To use a model, set `LLM_API_KEY` and `LLM_MODEL` as environment variables (see `.env.example`).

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

* The payment gateway is simulated and held in memory.
* A "defective" claim comes from the user, so the approver has to verify it.
* There is no login, chat sessions live in memory, and Reset affects every visitor.
* Escalations are shown in the reply and on the order, but there is no queue for a human agent.
* Search is keyword only, so unusual wording can miss a policy.