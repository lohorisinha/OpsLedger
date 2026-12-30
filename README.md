# OpsLedger

The model picks the tool. Code writes every answer and does all money maths.

## Run
    pip install -r requirements.txt
    uvicorn app:app --reload

## Evals
    python evals.py
    python evals.py --llm

## Design
- `core.py`: database, seed data, refund rules, keyword search
- `agent.py`: typed tools, router (5 step cap), refund executor with retries
- `app.py`: API
- The executor is never exposed to the model. Only the approval click calls it.
- `customer_notes` is never sent to the model or shown in replies.
- Without `LLM_API_KEY`, or if the model call fails, a regex router is used.

## Limits
- The payment gateway is simulated and held in memory.
- A "defective" claim is taken from the user and must be verified by the approver.
- Chat sessions are in memory and there is no authentication.

## Pass rates

## Post-mortem
