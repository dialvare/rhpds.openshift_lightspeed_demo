import os

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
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


@app.get("/dashboard-data")
def dashboard_data():
    return {"tickets": sorted(tickets.values(), key=lambda t: t["number"],
                              reverse=True)}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Incident management</title>
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🎫</text></svg>">
<style>
  body { font-family: system-ui, sans-serif; margin: 0;
         background: #151515; color: #f0f0f0; }
  main { max-width: 1100px; margin: 0 auto; padding: 32px 24px; }
  h1 { font-size: 20px; font-weight: 600; }
  p.subtle { color: #a0a0a0; font-size: 13px; }
  table { border-collapse: collapse; width: 100%; font-size: 14px; }
  th { text-align: left; color: #a0a0a0; font-weight: 500;
       border-bottom: 1px solid #3c3c3c; padding: 8px 12px; }
  td { border-bottom: 1px solid #2a2a2a; padding: 10px 12px;
       vertical-align: top; }
  .desc { color: #c8c8c8; max-width: 480px; }
  .empty { color: #a0a0a0; text-align: center; padding: 32px; }
  .chip { display: inline-block; padding: 2px 10px; border-radius: 12px;
          font-size: 12px; text-transform: capitalize; }
  .chip.high { background: #5c0f0f; color: #ffb3b3; }
  .chip.warning { background: #4d3a0a; color: #ffe0a3; }
  .chip.info, .chip.status { background: #16324f; color: #a8d1ff; }
</style>
</head>
<body>
<main>
  <h1>Incident management &mdash; tickets</h1>
  <p class="subtle">Updates every 5 seconds without reloading. This page
  is a read-only view of the incident platform; agents create tickets
  through the tickets_create MCP tool.</p>
  <div id="content"></div>
</main>
<script>
function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
async function refresh() {
  const data = await (await fetch('/dashboard-data')).json();
  const rows = data.tickets.map(t =>
    `<tr><td>#${t.number}</td><td>${escapeHtml(t.summary)}</td>` +
    `<td><span class='chip ${t.severity}'>${escapeHtml(t.severity)}</span></td>` +
    `<td><span class='chip status'>${escapeHtml(t.status)}</span></td>` +
    `<td class='desc'>${escapeHtml(t.description)}</td></tr>`).join('')
    || `<tr><td colspan='5' class='empty'>No tickets yet.</td></tr>`;
  document.getElementById('content').innerHTML =
    `<table><tr><th></th><th>Summary</th><th>Severity</th>` +
    `<th>Status</th><th>Description</th></tr>${rows}</table>`;
}
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>"""
