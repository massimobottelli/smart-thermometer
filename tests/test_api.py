"""Test dell'API REST (spec §15: 6, 7, 8)."""

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.database import Database

API_KEY = "test-api-key-lunga-e-casuale"


def _make_cfg(tmp_path):
    return {
        "device": {"name": "raspberry01", "gpio_pin": "D4"},
        "sampling": {"interval_seconds": 60, "sensor_retries": 3, "retry_delay_seconds": 2},
        "database": {"path": str(tmp_path / "measurements.db")},
        "mqtt": {"enabled": False},
        "api": {"host": "127.0.0.1", "port": 8000, "api_key": API_KEY},
    }


@pytest.fixture()
def client(tmp_path):
    db = Database(str(tmp_path / "measurements.db"))
    db.insert("2026-12-12T14:00:00+00:00", 21.2, 53.0)
    db.insert("2026-12-12T14:01:00+00:00", 21.5, 54.0)
    app = create_app(cfg=_make_cfg(tmp_path), db=db)
    return TestClient(app)


def test_health_senza_api_key(client):
    """Decisione approvata: /health accessibile senza autenticazione."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_api_con_autenticazione_valida(client):
    """Spec §15.6."""
    resp = client.get("/api/latest", headers={"X-API-Key": API_KEY})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["temperature"] == 21.5
    assert data["timestamp"] == "2026-12-12T14:01:00+00:00"


def test_api_con_autenticazione_errata(client):
    """Spec §15.7."""
    resp = client.get("/api/latest", headers={"X-API-Key": "sbagliata"})
    assert resp.status_code == 401


def test_api_con_autenticazione_mancante(client):
    resp = client.get("/api/latest")
    assert resp.status_code == 401


def test_storico_completo_ordinato_con_count(client):
    resp = client.get("/api/measurements", headers={"X-API-Key": API_KEY})
    body = resp.json()
    assert body["count"] == 2
    assert [row["time"] for row in body["data"]] == [
        "2026-12-12T14:00:00+00:00",
        "2026-12-12T14:01:00+00:00",
    ]


def test_timestamp_naive_interpretato_come_utc(client):
    """Spec §9.1: timestamp senza timezone interpretati come UTC."""
    resp = client.get(
        "/api/measurements",
        params={"start": "2026-12-12T14:00:30", "end": "2026-12-12T15:00:00"},
        headers={"X-API-Key": API_KEY},
    )
    body = resp.json()
    assert body["count"] == 1
    assert body["data"][0]["time"] == "2026-12-12T14:01:00+00:00"


def test_timestamp_con_timezone_convertito_in_utc(client):
    resp = client.get(
        "/api/measurements",
        params={"end": "2026-12-12T16:00:00+02:00"},  # = 14:00 UTC
        headers={"X-API-Key": API_KEY},
    )
    body = resp.json()
    assert body["count"] == 1
    assert body["data"][0]["time"] == "2026-12-12T14:00:00+00:00"


def test_parametro_limit_invalido_rifiutato(client):
    resp = client.get(
        "/api/measurements", params={"limit": 0}, headers={"X-API-Key": API_KEY}
    )
    assert resp.status_code == 422


def test_latest_con_database_vuoto(tmp_path):
    db = Database(str(tmp_path / "empty.db"))
    app = create_app(cfg=_make_cfg(tmp_path), db=db)
    resp = TestClient(app).get("/api/latest", headers={"X-API-Key": API_KEY})
    assert resp.status_code == 200
    assert resp.json()["data"] is None
