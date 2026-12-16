import os
import requests
from mcp.server.fastmcp import FastMCP

INCIDENT_API = os.environ.get(
    "INCIDENT_API_URL", "http://incident-api.mcp-servers.svc.cluster.local:8080")
API_KEY = os.environ["INCIDENT_API_KEY"]

mcp = FastMCP("ticketing", host="0.0.0.0", port=8080)


@mcp.tool()
def create(summary: str, description: str = "", severity: str = "info") -> str:
    """Open a new ticket in the incident management system."""
    response = requests.post(
        f"{INCIDENT_API}/tickets",
        json={"summary": summary, "description": description, "severity": severity},
        headers={"X-API-Key": API_KEY},
        timeout=10,
    )
    response.raise_for_status()
    ticket = response.json()
    return (f"Ticket #{ticket['number']} created: {ticket['summary']} "
            f"(severity {ticket['severity']}, status {ticket['status']})")


@mcp.tool()
def get(number: int) -> str:
    """Read a ticket by number from the incident management system."""
    response = requests.get(
        f"{INCIDENT_API}/tickets/{number}", headers={"X-API-Key": API_KEY}, timeout=10)
    response.raise_for_status()
    ticket = response.json()
    return (f"#{ticket['number']} [{ticket['status']}/{ticket['severity']}] "
            f"{ticket['summary']}\n{ticket['description']}")


@mcp.tool()
def list() -> str:
    """List all tickets in the incident management system."""
    response = requests.get(f"{INCIDENT_API}/tickets",
                            headers={"X-API-Key": API_KEY}, timeout=10)
    response.raise_for_status()
    lines = [f"#{t['number']} [{t['status']}/{t['severity']}] {t['summary']}"
             for t in response.json()]
    return "\n".join(lines) if lines else "No tickets."


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
