import sqlite3
from pathlib import Path

class Database:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    temperature REAL NOT NULL,
                    humidity REAL NOT NULL
                )
            """)
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_measurements_timestamp
                ON measurements(timestamp)
            """)

    def connect(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        return con

    def insert(self, timestamp: str, temperature: float, humidity: float):
        with self.connect() as con:
            cur = con.execute(
                "INSERT INTO measurements(timestamp, temperature, humidity) VALUES (?, ?, ?)",
                (timestamp, temperature, humidity),
            )
            return cur.lastrowid
