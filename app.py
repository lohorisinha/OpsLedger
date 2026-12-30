from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
import core, agent

app = FastAPI()
core.seed()

class Chat(BaseModel):
    session: str = Field(max_length=64)
    message: str = Field(min_length=1, max_length=500)

class Approve(BaseModel):
    proposal_id: str = Field(max_length=64)
    chaos: bool = False

@app.get("/")
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")

@app.post("/chat")
def chat(body: Chat):
    return agent.chat(body.session, body.message)

@app.post("/approve")
def approve(body: Approve):
    return agent.execute_refund(body.proposal_id, body.chaos)

@app.get("/state")
def state():
    return {"orders": core.q("select o.id, a.tier, o.paise, o.status, s.status shipment from orders o join accounts a on a.id=o.account_id join shipments s on s.order_id=o.id order by o.id"),
            "refunds": core.q("select * from refunds order by order_id")}

@app.post("/reset")
def reset():
    core.seed()
    agent.sessions.clear()
    agent.gateway_ledger.clear()
    agent.attempts.clear()
    return {"ok": True}
