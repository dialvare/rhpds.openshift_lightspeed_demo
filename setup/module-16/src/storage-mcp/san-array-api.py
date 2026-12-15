import os
from datetime import datetime, timezone
from fastapi import FastAPI, Header, HTTPException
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
