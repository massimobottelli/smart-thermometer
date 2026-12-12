import hmac
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query
from app.common import load_config
from app.database import Database

cfg = load_config()
db = Database(cfg["database"]["path"])
API_KEY = cfg["api"]["api_key"]

app = FastAPI(title="Smart Thermometer API", version="1.0.0")

def check_key(x_api_key: Optional[str]):
    if not x_api_key or not hmac.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="API key non valida")

@app.get("/health")
def health(x_api_key: Optional[str] = Header(default=None)):
    check_key(x_api_key)
    return {"status": "ok"}

@app.get("/api/latest")
def latest(x_api_key: Optional[str] = Header(default=None)):
    check_key(x_api_key)
    with db.connect() as con:
        row = con.execute("""
            SELECT id, timestamp, temperature, humidity
            FROM measurements ORDER BY id DESC LIMIT 1
        """).fetchone()
    return {"data": dict(row) if row else None}

@app.get("/api/measurements")
def measurements(
    start: Optional[datetime] = Query(default=None, description="Inizio intervallo ISO-8601"),
    end: Optional[datetime] = Query(default=None, description="Fine intervallo ISO-8601"),
    limit: int = Query(default=5000, ge=1, le=20000),
    x_api_key: Optional[str] = Header(default=None),
):
    check_key(x_api_key)
    clauses = []
    params = []
    if start:
        clauses.append("timestamp >= ?")
        params.append(start.astimezone().astimezone(__import__("datetime").timezone.utc).isoformat(timespec="seconds"))
    if end:
        clauses.append("timestamp <= ?")
        params.append(end.astimezone().astimezone(__import__("datetime").timezone.utc).isoformat(timespec="seconds"))

    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)

    with db.connect() as con:
        rows = con.execute(
            f"""SELECT id, timestamp AS time, temperature, humidity
                FROM measurements{where}
                ORDER BY timestamp ASC LIMIT ?""",
            params,
        ).fetchall()

    return {"data": [dict(row) for row in rows], "count": len(rows)}
