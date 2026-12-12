"""API REST per Grafana (spec §9).

- /health: stato del servizio, senza autenticazione (decisione approvata);
- /api/latest, /api/measurements: protetti da header X-API-Key con confronto
  sicuro (hmac.compare_digest);
- i timestamp senza timezone sono interpretati come UTC (spec §9.1).
"""

from __future__ import annotations

import hmac
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query

from app.common import ConfigError, load_config
from app.database import DEFAULT_LIMIT, MAX_LIMIT, Database

log = logging.getLogger("smart-thermometer.api")


def normalize_utc(dt: datetime) -> str:
    """Datetime → stringa ISO 8601 UTC nel formato salvato nel database.

    I datetime senza timezone sono interpretati come UTC (spec §9.1).
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def create_app(cfg: dict | None = None, db: Database | None = None) -> FastAPI:
    """Crea l'applicazione API.

    `cfg` e `db` sono iniettabili per i test automatici; in produzione
    vengono caricati dalla configurazione risolta da `app.config`.
    """
    if cfg is None:
        cfg = load_config()
    if db is None:
        db = Database(cfg["database"]["path"])
    api_key = cfg["api"]["api_key"]

    app = FastAPI(title="Smart Thermometer API", version="1.0.0")

    def check_key(x_api_key: Optional[str]):
        if not x_api_key or not hmac.compare_digest(x_api_key, api_key):
            raise HTTPException(status_code=401, detail="API key non valida")

    @app.get("/health")
    def health():
        """Stato del servizio: nessuna API key richiesta (decisione approvata)."""
        return {"status": "ok"}

    @app.get("/api/latest")
    def latest(x_api_key: Optional[str] = Header(default=None)):
        check_key(x_api_key)
        return {"data": db.get_latest()}

    @app.get("/api/measurements")
    def measurements(
        start: Optional[datetime] = Query(
            default=None, description="Inizio intervallo ISO-8601 (naive → UTC)"
        ),
        end: Optional[datetime] = Query(
            default=None, description="Fine intervallo ISO-8601 (naive → UTC)"
        ),
        limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
        x_api_key: Optional[str] = Header(default=None),
    ):
        check_key(x_api_key)
        rows = db.get_measurements(
            start=normalize_utc(start) if start else None,
            end=normalize_utc(end) if end else None,
            limit=limit,
        )
        return {"count": len(rows), "data": rows}

    return app


# Applicazione di livello modulo per compatibilità (`uvicorn app.api:app`).
# AVVIO RACCOMANDATO: `uvicorn --factory app.api:create_app` → con config
# assente/invalida uvicorn NON parte e riporta l'errore del Configuration
# Manager (fail-fast), invece di avviarsi e rispondere 500 a ogni richiesta.
try:
    app = create_app()
except (ConfigError, OSError) as exc:
    log.error("Impossibile inizializzare l'API: %s", exc)
    app = None

