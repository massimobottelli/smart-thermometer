"""Database Manager — archivio primario SQLite (spec §6).

- WAL abilitato per l'accesso concorrente tra acquisizione e API;
- connessioni aperte/chiuse correttamente a ogni operazione;
- query parametrizzate;
- timestamp ISO 8601 UTC.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

#: Limite predefinito e massimo per le query di storico (spec §9.1).
DEFAULT_LIMIT = 5000
MAX_LIMIT = 20000


class Database:
    """Accesso al database delle misurazioni."""

    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    temperature REAL NOT NULL,
                    humidity REAL NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_measurements_timestamp
                ON measurements(timestamp)
                """
            )

    @contextmanager
    def connect(self):
        """Connessione con commit/rollback e chiusura garantiti (spec §6.2)."""
        con = sqlite3.connect(self.path, timeout=10)
        try:
            con.row_factory = sqlite3.Row
            # journal_mode non è modificabile dentro una transazione:
            # i PRAGMA vanno eseguiti prima del blocco transazionale.
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            with con:  # transazione: commit automatico, rollback in caso di errore
                yield con
        finally:
            con.close()

    def insert(self, timestamp: str, temperature: float, humidity: float):
        """Inserisce una misurazione valida e restituisce l'id assegnato."""
        with self.connect() as con:
            cur = con.execute(
                "INSERT INTO measurements(timestamp, temperature, humidity) VALUES (?, ?, ?)",
                (timestamp, temperature, humidity),
            )
            return cur.lastrowid

    def get_latest(self):
        """Restituisce l'ultima misurazione come dict, oppure None."""
        with self.connect() as con:
            row = con.execute(
                """
                SELECT id, timestamp, temperature, humidity
                FROM measurements ORDER BY id DESC LIMIT 1
                """
            ).fetchone()
        return dict(row) if row else None

    def get_measurements(self, start=None, end=None, limit=DEFAULT_LIMIT):
        """Storico ordinato cronologicamente, filtrabile per intervallo.

        `start`/`end` sono stringhe ISO 8601 UTC (stesso formato salvato);
        `limit` viene saturato tra 1 e MAX_LIMIT.
        """
        limit = max(1, min(int(limit), MAX_LIMIT))
        clauses = []
        params = []
        if start:
            clauses.append("timestamp >= ?")
            params.append(start)
        if end:
            clauses.append("timestamp <= ?")
            params.append(end)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        with self.connect() as con:
            rows = con.execute(
                f"""
                SELECT id, timestamp AS time, temperature, humidity
                FROM measurements{where}
                ORDER BY timestamp ASC LIMIT ?
                """,
                params,
            ).fetchall()
        return [dict(row) for row in rows]

