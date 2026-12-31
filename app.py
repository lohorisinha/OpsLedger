from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import agent
import core

app = FastAPI()
if not core.q("select 1 from sqlite_master where name='escalations'"):
    core.seed()
core.q("delete from proposals")
for row in core.q("select id from orders where status='REFUND_PENDING'"):
    core.escalate(row["id"], "Server stopped during a refund")
core.q("update orders set status='ESCALATED' where status='REFUND_PENDING'")


class Chat(BaseModel):
    session: str = Field(max_length=64)
    message: str = Field(min_length=1, max_length=500)


@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.post("/chat")
def chat(body: Chat):
    return agent.chat(body.session, body.message)


@app.post("/approve")
def approve(body: agent.ExecuteRefund):
    return agent.execute_refund(body.proposal_id, body.chaos)


@app.post("/cancel")
def cancel(body: agent.CancelRefund):
    return agent.cancel_refund(body.proposal_id)


@app.get("/state")
def state():
    orders = core.q(
        "select o.id, a.tier, o.paise, o.status, s.status shipment from orders o "
        "join accounts a on a.id=o.account_id "
        "join shipments s on s.order_id=o.id order by o.id"
    )
    return {
        "orders": orders,
        "refunds": core.q("select * from refunds order by order_id"),
        "escalations": core.q("select * from escalations order by rowid desc"),
    }


@app.post("/reset")
def reset():
    core.seed()
    agent.sessions.clear()
    agent.gateway_ledger.clear()
    agent.attempts.clear()
    return {"ok": True}