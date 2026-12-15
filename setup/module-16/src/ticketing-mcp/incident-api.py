import os
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

API_KEY = os.environ["INCIDENT_API_KEY"]
app = FastAPI()
tickets = {}


class Ticket(BaseModel):
    summary: str
    description: str = ""
    severity: str = "info"


def check_key(api_key: str):
    if api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid API key")


@app.post("/tickets")
def create_ticket(ticket: Ticket, x_api_key: str = Header()):
    check_key(x_api_key)
    number = len(tickets) + 1
    tickets[number] = {"number": number, **ticket.model_dump(), "status": "open"}
    return tickets[number]


@app.get("/tickets")
def list_tickets(x_api_key: str = Header()):
    check_key(x_api_key)
    return list(tickets.values())


@app.get("/tickets/{number}")
def get_ticket(number: int, x_api_key: str = Header()):
    check_key(x_api_key)
    if number not in tickets:
        raise HTTPException(status_code=404, detail="ticket not found")
    return tickets[number]
