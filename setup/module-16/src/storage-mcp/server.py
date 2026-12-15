import os
import requests
from mcp.server.fastmcp import FastMCP

STORAGE_API = os.environ.get(
    "STORAGE_API", "http://san-array-api.mcp-servers.svc.cluster.local:8080")
API_KEY = os.environ["STORAGE_API_KEY"]

mcp = FastMCP("storage", host="0.0.0.0", port=8080)


def call(method, path, json=None):
    response = requests.request(
        method,
        f"{STORAGE_API}{path}",
        json=json,
        headers={"X-API-Key": API_KEY},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


@mcp.tool()
def list_arrays() -> str:
    """List the storage arrays managed by the storage platform, with health status."""
    arrays = call("GET", "/arrays")
    lines = [f"{a['name']}: {a['model']} ({a['status']})" for a in arrays]
    return "\n".join(lines)


@mcp.tool()
def get_pool(name: str) -> str:
    """Read a storage pool by name: total, used, and free capacity, and status."""
    pool = call("GET", f"/pools/{name}")
    return (f"pool {pool['name']} on array {pool['array']}: "
            f"{pool['used_tb']} TiB used of {pool['total_tb']} TiB total, "
            f"{pool['free_tb']} TiB free, status {pool['status']}")


@mcp.tool()
def list_events() -> str:
    """List the storage platform event log, most recent first."""
    events = call("GET", "/events")
    lines = [f"[{e['timestamp']}] [{e['severity']}] {e['message']}" for e in events]
    return "\n".join(lines) if lines else "No events."


@mcp.tool()
def add_capacity(pool: str, add_tb: float) -> str:
    """Expand a storage pool by adding capacity, in TiB."""
    result = call("POST", f"/pools/{pool}/capacity", json={"add_tb": add_tb})
    return (f"Pool {result['name']} expanded to {result['total_tb']} TiB total; "
            f"{result['free_tb']} TiB free, status {result['status']}")


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
