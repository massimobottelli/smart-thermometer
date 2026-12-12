"""Popola il database con misurazioni simulate per i test locali di API/Grafana.

I valori simulano l'uscita di un DHT11 (temperatura e umidità intere) con
variazione sinusoidale giornaliera più rumore. Il database esistente non
viene svuotato: le righe vengono aggiunte in coda.
"""

import argparse
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Rende importabile il pacchetto `app` quando lo script è eseguito da tools/.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.database import Database


def main():
    parser = argparse.ArgumentParser(
        description="Genera misurazioni simulate nel database SQLite locale."
    )
    parser.add_argument(
        "--db", default="./data/measurements.db", help="percorso del database"
    )
    parser.add_argument(
        "--days", type=int, default=7, help="giorni di storico da generare"
    )
    parser.add_argument(
        "--interval", type=int, default=60, help="secondi tra le misurazioni"
    )
    args = parser.parse_args()

    db = Database(args.db)
    rng = random.Random(42)  # generazione riproducibile
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=args.days)

    print(
        f"Genero {args.days} giorni di misurazioni "
        f"(intervallo {args.interval} s) in {args.db}..."
    )

    rows = 0
    ts = start
    while ts <= now:
        day_fraction = ts.hour * 3600 + ts.minute * 60 + ts.second
        # Andamento giornaliero: più caldo nel primo pomeriggio.
        temperature = 21 + 2 * math.sin(2 * math.pi * (day_fraction / 86400) - 2.0)
        temperature += rng.uniform(-0.4, 0.4)
        # Umidità in controfase rispetto alla temperatura.
        humidity = 55 - 5 * math.sin(2 * math.pi * (day_fraction / 86400) - 2.0)
        humidity += rng.uniform(-1.5, 1.5)
        # Il DHT11 restituisce valori interi (range fisico 0-50 °C, 20-80%).
        temperature = float(max(0, min(50, round(temperature))))
        humidity = float(max(20, min(80, round(humidity))))
        db.insert(ts.isoformat(timespec="seconds"), temperature, humidity)
        rows += 1
        ts += timedelta(seconds=args.interval)

    print(f"Fatto: {rows} misurazioni inserite.")


if __name__ == "__main__":
    main()
