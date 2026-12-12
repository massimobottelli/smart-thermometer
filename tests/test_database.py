"""Test del Database Manager (spec §15: 2, 3, 4, 5, 12)."""

import sqlite3
import threading

import pytest

from app.database import Database


@pytest.fixture()
def db(tmp_path):
    return Database(str(tmp_path / "measurements.db"))


def test_creazione_database_schema_e_indice(db, tmp_path):
    """Spec §15.2: il database viene creato con tabella e indice corretti."""
    assert (tmp_path / "measurements.db").exists()
    con = sqlite3.connect(tmp_path / "measurements.db")
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )]
        indexes = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        )]
    finally:
        con.close()
    assert "measurements" in tables
    assert "idx_measurements_timestamp" in indexes


def test_wal_attivo(db, tmp_path):
    con = sqlite3.connect(tmp_path / "measurements.db")
    mode = con.execute("PRAGMA journal_mode").fetchone()[0]
    con.close()
    assert mode.lower() == "wal"


def test_inserimento_e_lettura_ultima_misurazione(db):
    """Spec §15.3 e §15.4: insert e get_latest."""
    assert db.get_latest() is None
    id1 = db.insert("2026-12-12T10:00:00+00:00", 20.0, 50.0)
    id2 = db.insert("2026-12-12T10:01:00+00:00", 21.0, 51.0)
    assert (id1, id2) == (1, 2)
    latest = db.get_latest()
    assert latest["id"] == 2
    assert latest["timestamp"] == "2026-12-12T10:01:00+00:00"
    assert latest["temperature"] == 21.0
    assert latest["humidity"] == 51.0


def test_lettura_storico_con_intervallo_temporale(db):
    """Spec §15.5: storico filtrato per start/end."""
    timestamps = [f"2026-12-12T10:0{m}:00+00:00" for m in range(5)]
    for i, ts in enumerate(timestamps):
        db.insert(ts, 20.0 + i, 50.0 + i)
    rows = db.get_measurements(
        start="2026-12-12T10:01:00+00:00", end="2026-12-12T10:03:00+00:00"
    )
    assert [r["time"] for r in rows] == timestamps[1:4]
    assert rows[0]["temperature"] == 21.0


def test_storico_ordinato_cronologicamente(db):
    db.insert("2026-12-12T10:02:00+00:00", 22.0, 52.0)
    db.insert("2026-12-12T10:00:00+00:00", 20.0, 50.0)
    rows = db.get_measurements()
    assert [r["time"] for r in rows] == [
        "2026-12-12T10:00:00+00:00",
        "2026-12-12T10:02:00+00:00",
    ]


def test_limite_rispettato(db):
    for i in range(10):
        db.insert(f"2026-12-12T10:{i:02d}:00+00:00", 20.0, 50.0)
    assert len(db.get_measurements(limit=5)) == 5


def test_funzionamento_concorrente_api_database(db):
    """Spec §15.12: letture API e scritture di acquisizione concorrenti."""
    errors = []

    def writer():
        try:
            for i in range(20):
                db.insert(f"2026-12-12T11:{i:02d}:00+00:00", 20.0, 50.0)
        except Exception as exc:  # pragma: no cover - solo in caso di fallimento
            errors.append(exc)

    def reader():
        try:
            for _ in range(20):
                latest = db.get_latest()
                assert latest is None or latest["temperature"] == 20.0
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [
        threading.Thread(target=writer),
        threading.Thread(target=writer),
        threading.Thread(target=reader),
        threading.Thread(target=reader),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(db.get_measurements()) == 40
