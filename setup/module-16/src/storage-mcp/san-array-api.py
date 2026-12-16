import os
from datetime import datetime, timezone
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

API_KEY = os.environ["STORAGE_API_KEY"]

app = FastAPI()

ARRAYS = {
    "cab-7": {
        "name": "cab-7",
        "model": "SANtinel 5000",
        "status": "healthy",
    }
}

POOLS = {
    "gold-01": {
        "name": "gold-01",
        "array": "cab-7",
        "total_tb": 10.0,
        "used_tb": 10.0,
        "status": "full",
    }
}

EVENTS = [
    {
        "timestamp": "2026-12-10T22:41:07Z",
        "severity": "warning",
        "message": "Pool gold-01 reached 100% capacity. Automatic provisioning paused.",
    },
    {
        "timestamp": "2026-12-11T09:02:44Z",
        "severity": "error",
        "message": "Volume provisioning request rejected: insufficient free capacity in pool gold-01.",
    },
]


class CapacityIncrease(BaseModel):
    add_tb: float


def check_key(api_key: str):
    if api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid API key")


def public_pool(pool):
    free_tb = round(pool["total_tb"] - pool["used_tb"], 2)
    status = "healthy" if free_tb > 0 else "full"
    return {**pool, "free_tb": free_tb, "status": status}


def log_event(severity, message):
    EVENTS.insert(
        0,
        {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "severity": severity,
            "message": message,
        },
    )


@app.get("/arrays")
def list_arrays(x_api_key: str = Header()):
    check_key(x_api_key)
    return list(ARRAYS.values())


@app.get("/pools")
def list_pools(x_api_key: str = Header()):
    check_key(x_api_key)
    return [public_pool(pool) for pool in POOLS.values()]


@app.get("/pools/{name}")
def get_pool(name: str, x_api_key: str = Header()):
    check_key(x_api_key)
    if name not in POOLS:
        raise HTTPException(status_code=404, detail="pool not found")
    return public_pool(POOLS[name])


@app.post("/pools/{name}/capacity")
def add_capacity(name: str, increase: CapacityIncrease, x_api_key: str = Header()):
    check_key(x_api_key)
    if name not in POOLS:
        raise HTTPException(status_code=404, detail="pool not found")
    if increase.add_tb <= 0:
        raise HTTPException(status_code=400, detail="add_tb must be positive")
    pool = POOLS[name]
    pool["total_tb"] = round(pool["total_tb"] + increase.add_tb, 2)
    log_event(
        "info",
        f"Capacity of pool {name} expanded by {increase.add_tb} TiB "
        f"(now {pool['total_tb']} TiB total).",
    )
    return public_pool(pool)


@app.get("/events")
def list_events(x_api_key: str = Header()):
    check_key(x_api_key)
    return EVENTS


@app.get("/dashboard-data")
def dashboard_data():
    return {
        "arrays": list(ARRAYS.values()),
        "pools": [public_pool(pool) for pool in POOLS.values()],
        "events": EVENTS,
    }


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Storage arrays</title>
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🗄️</text></svg>">
<style>
  body { font-family: system-ui, sans-serif; margin: 0;
         background: #151515; color: #f0f0f0; }
  main { max-width: 1100px; margin: 0 auto; padding: 32px 24px; }
  h1 { font-size: 20px; font-weight: 600; }
  h2 { font-size: 16px; font-weight: 600; margin: 0 0 8px; }
  .sub { color: #a0a0a0; font-weight: 400; font-size: 13px; }
  p.subtle { color: #a0a0a0; font-size: 13px; }
  .card { background: #1e1e1e; border: 1px solid #2a2a2a;
          border-radius: 8px; padding: 16px 20px; margin-bottom: 16px; }
  .pool .bar { background: #2a2a2a; border-radius: 6px; height: 18px;
               overflow: hidden; }
  .fill { height: 100%; }
  .fill.ok { background: #2e7d32; }
  .fill.full { background: #b71c1c; }
  .row { display: flex; justify-content: space-between; align-items: center;
         margin-top: 8px; font-size: 14px; }
  ul { list-style: none; padding: 0; font-size: 14px; }
  li { padding: 6px 0; border-bottom: 1px solid #2a2a2a; }
  li.empty { color: #a0a0a0; }
  .when { color: #a0a0a0; font-size: 12px; margin: 0 8px; }
  .chip { display: inline-block; padding: 2px 10px; border-radius: 12px;
          font-size: 12px; text-transform: capitalize; }
  .chip.ok { background: #16324f; color: #a8d1ff; }
  .chip.full { background: #5c0f0f; color: #ffb3b3; }
  .chip.evt.warning { background: #4d3a0a; color: #ffe0a3; }
  .chip.evt.error { background: #5c0f0f; color: #ffb3b3; }
  .chip.evt.info { background: #16324f; color: #a8d1ff; }
</style>
</head>
<body>
<main>
  <h1>SAN storage arrays &mdash; pools and capacity</h1>
  <p class="subtle">Updates every 5 seconds without reloading. This page
  is a read-only view of the storage platform; agents manage capacity
  through the storage_add_capacity MCP tool.</p>
  <div id="content"></div>
</main>
<script>
function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
async function refresh() {
  const data = await (await fetch('/dashboard-data')).json();
  let out = '';
  for (const a of data.arrays) {
    out += `<div class='card'><h2>${escapeHtml(a.name)} ` +
      `<span class='sub'>${escapeHtml(a.model)}</span></h2>` +
      `<span class='chip ok'>${escapeHtml(a.status)}</span></div>`;
  }
  for (const p of data.pools) {
    const usedPct = Math.round(p.used_tb / p.total_tb * 100);
    const tone = p.free_tb > 0 ? 'ok' : 'full';
    out += `<div class='card pool'><h2>pool ${escapeHtml(p.name)} ` +
      `<span class='sub'>on ${escapeHtml(p.array)}</span></h2>` +
      `<div class='bar'><div class='fill ${tone}' style='width:${usedPct}%'></div></div>` +
      `<div class='row'><span>${p.used_tb.toFixed(1)} TiB used of ` +
      `${p.total_tb.toFixed(1)} TiB total &mdash; ${p.free_tb.toFixed(1)} TiB free</span>` +
      `<span class='chip ${tone}'>${escapeHtml(p.status)}</span></div></div>`;
  }
  const events = data.events.map(e =>
    `<li><span class='chip evt ${escapeHtml(e.severity)}'>${escapeHtml(e.severity)}</span>` +
    `<span class='when'>${escapeHtml(e.timestamp)}</span>${escapeHtml(e.message)}</li>`
  ).join('') || `<li class='empty'>No events.</li>`;
  out += `<div class='card'><h2>Event log</h2><ul>${events}</ul></div>`;
  document.getElementById('content').innerHTML = out;
}
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>"""
