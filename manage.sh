#!/usr/bin/env bash
#
# manage.sh — gestione locale del sistema Smart Thermometer (macchina di sviluppo).
#
# Su Raspberry Pi i servizi sono gestiti da systemd (systemctl): questo script
# serve per avviare/fermare l'API REST sulla macchina di sviluppo.

set -euo pipefail

# Qualsiasi file creato da questo script (inclusi i WAL di SQLite quando
# legge il DB di produzione come utente del gruppo thermometer) resta
# accessibile in lettura/scrittura al gruppo: evita di rompere il servizio
# che gira come utente 'thermometer'.
umask 0007

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$PROJECT_DIR/.venv"
PID_FILE="${SMART_THERMOMETER_PID_FILE:-/tmp/smart-thermometer-api.pid}"
LOG_FILE="${SMART_THERMOMETER_LOG_FILE:-/tmp/smart-thermometer-api.log}"
API_HOST="${SMART_THERMOMETER_API_HOST:-127.0.0.1}"
API_PORT="${SMART_THERMOMETER_API_PORT:-8000}"

die() { echo "ERRORE: $*" >&2; exit 1; }

usage() {
    cat <<'EOF'
manage.sh — gestione locale del sistema Smart Thermometer

Uso: ./manage.sh COMANDO

Comandi:
  start      avvia l'API REST in background
  stop       ferma l'API
  status     mostra lo stato del processo API
  health     verifica l'endpoint /health
  latest     mostra l'ultima lettura di temperatura e umidità
  history    mostra le ultime letture dal database (default 20; es. history 50)
  clean-db   cancella il database (chiede conferma: digitare YES)
  help       mostra questo aiuto

Variabili d'ambiente opzionali:
  SMART_THERMOMETER_CONFIG      percorso del file di configurazione
  SMART_THERMOMETER_API_HOST    host dell'API (default 127.0.0.1)
  SMART_THERMOMETER_API_PORT    porta dell'API (default 8000)

Nota: su Raspberry Pi usare systemctl; qui gira solo l'API REST,
il ciclo di acquisizione richiede l'hardware DHT11.
EOF
}

config_file() {
    echo "${SMART_THERMOMETER_CONFIG:-$PROJECT_DIR/config.yaml}"
}

# PID del processo API se attivo, altrimenti exit code non nullo.
api_pid() {
    if [[ ! -f "$PID_FILE" ]]; then return 1; fi
    local pid
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        echo "$pid"
    else
        return 1
    fi
}

# Percorso del database letto da config.yaml (o default), assoluto.
db_path() {
    local cfg db=""
    cfg="$(config_file)"
    if [[ -f "$cfg" && -x "$VENV/bin/python" ]]; then
        db="$("$VENV/bin/python" -c \
            'import sys, yaml; print(yaml.safe_load(open(sys.argv[1]))["database"]["path"])' \
            "$cfg" 2>/dev/null || true)"
    fi
    if [[ -z "$db" ]]; then db="./data/measurements.db"; fi
    case "$db" in
        /*) printf '%s\n' "$db" ;;
        *)  printf '%s/%s\n' "$PROJECT_DIR" "$db" ;;
    esac
}

cmd_start() {
    # Guardia systemd: se l'host gestisce il servizio via systemd (es. Raspberry
    # Pi in produzione), un secondo processo uvicorn confligge sulla porta e
    # inquina i file WAL del database aprendolo come utente sbagliato.
    if command -v systemctl >/dev/null 2>&1 \
        && systemctl list-unit-files smart-thermometer-api.service 2>/dev/null | grep -q "smart-thermometer"; then
        die "su questa macchina il servizio API è gestito da systemd: usare 'sudo systemctl start/restart smart-thermometer-api' (mai ./manage.sh start)"
    fi
    [[ -d "$VENV" ]] || die "venv non trovato ($VENV): creare con 'python3 -m venv .venv'"
    [[ -x "$VENV/bin/uvicorn" ]] || die "uvicorn non installato: .venv/bin/pip install uvicorn"
    local pid
    if pid="$(api_pid)"; then
        die "l'API è già in esecuzione (PID $pid): usare './manage.sh stop' prima di riavviare"
    fi
    echo "Avvio API su http://$API_HOST:$API_PORT ..."
    cd "$PROJECT_DIR"
    nohup "$VENV/bin/uvicorn" --factory app.api:create_app \
        --host "$API_HOST" --port "$API_PORT" > "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 2
    if pid="$(api_pid)"; then
        echo "API avviata (PID $pid). Log: $LOG_FILE"
        if ! cmd_health; then
            echo "AVVISO: /health non risponde ancora — l'avvio può richiedere qualche secondo." >&2
        fi
    else
        rm -f "$PID_FILE"
        die "l'API non è rimasta attiva: controllare il log $LOG_FILE (config valida?)"
    fi
}

cmd_stop() {
    local pid
    if ! pid="$(api_pid)"; then
        rm -f "$PID_FILE"
        echo "L'API non è in esecuzione."
        return 0
    fi
    echo "Arresto API (PID $pid)..."
    kill "$pid" 2>/dev/null || true
    local _ 
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        if ! kill -0 "$pid" 2>/dev/null; then break; fi
        sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
        echo "Il processo non è uscito: forzo con SIGKILL." >&2
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
    echo "API arrestata."
}

cmd_status() {
    local pid
    if pid="$(api_pid)"; then
        echo "API in esecuzione: PID $pid (http://$API_HOST:$API_PORT)"
    else
        echo "API non in esecuzione."
        return 1
    fi
}

cmd_health() {
    local url="http://$API_HOST:$API_PORT/health" body
    if body="$(curl -fsS --max-time 5 "$url" 2>/dev/null)"; then
        echo "OK $url → $body"
    else
        echo "ERRORE: nessuna risposta da $url (API avviata? './manage.sh status')" >&2
        return 1
    fi
}

# Chiave API letta da config.yaml (serve per /api/latest via API).
api_key_from_config() {
    local cfg
    cfg="$(config_file)"
    if [[ ! -x "$VENV/bin/python" ]]; then return 1; fi
    "$VENV/bin/python" -c \
        'import sys, yaml; print(yaml.safe_load(open(sys.argv[1]))["api"]["api_key"])' \
        "$cfg" 2>/dev/null
}

cmd_latest() {
    local pid db key
    if pid="$(api_pid)"; then
        # API attiva: interroga l'endpoint (verifica anche autenticazione e DB).
        key="$(api_key_from_config)" || die "impossibile leggere api.api_key da $(config_file)"
        curl -fsS --max-time 5 -H "X-API-Key: $key" \
            "http://$API_HOST:$API_PORT/api/latest" 2>/dev/null \
            | "$VENV/bin/python" -c '
import json, sys

def local(utc_timestamp):
    from datetime import datetime
    return datetime.fromisoformat(utc_timestamp).astimezone().strftime("%Y-%m-%d %H:%M:%S")

data = json.load(sys.stdin)["data"]
if data is None:
    print("Nessuna misurazione presente nel database.")
else:
    print("Ultima lettura (%s, ora locale): temperatura %s °C, umidità %s %%" % (
        local(data["timestamp"]), data["temperature"], data["humidity"]))
' || die "l'API non ha risposto (PID $pid): verificare con './manage.sh health'"
    else
        # API ferma: lettura diretta dal database SQLite (WAL: nessun conflitto).
        db="$(db_path)"
        if [[ ! -f "$db" ]]; then
            echo "Nessuna misurazione presente (database $db inesistente)."
            return 0
        fi
        (cd "$PROJECT_DIR" && "$VENV/bin/python" -c '
import sys
from datetime import datetime

from app.database import Database

row = Database(sys.argv[1]).get_latest()
if row is None:
    print("Nessuna misurazione presente nel database.")
else:
    ora_locale = datetime.fromisoformat(row["timestamp"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    print("Ultima lettura (%s, ora locale): temperatura %s °C, umidità %s %%" % (
        ora_locale, row["temperature"], row["humidity"]))
' "$db")
    fi
}

# Ultime N letture dal database, in formato tabellare (lettura diretta SQLite;
# WAL: sicura anche con il servizio/servizi attivi).
cmd_history() {
    local db count="${1:-20}"
    [[ "$count" =~ ^[0-9]+$ ]] || die "numero di letture non valido: '$count' (usare un intero)"
    db="$(db_path)"
    if [[ ! -f "$db" ]]; then
        echo "Nessuna misurazione presente (database $db inesistente)."
        return 0
    fi
    (cd "$PROJECT_DIR" && "$VENV/bin/python" -c '
import sqlite3
import sys

db, count = sys.argv[1], int(sys.argv[2])
try:
    con = sqlite3.connect(db)
    rows = con.execute(
        "SELECT timestamp, temperature, humidity FROM measurements "
        "ORDER BY id DESC LIMIT ?",
        (count,),
    ).fetchall()
    con.close()
except sqlite3.Error as exc:
    print("ERRORE: impossibile leggere il database (%s)." % exc)
    print("Su Raspberry Pi il database appartiene al servizio (utente thermometer):")
    print("  sudo -u thermometer ./manage.sh history")
    print("oppure aggiungere il proprio utente al gruppo thermometer (vedere README).")
    sys.exit(1)
rows.reverse()  # mostra in ordine cronologico (dalla più vecchia)

def _local(utc_timestamp):
    # Il DB archivia in UTC (spec §6.2): per la visualizzazione converte in ora locale.
    from datetime import datetime

    dt = datetime.fromisoformat(utc_timestamp)
    return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")


if not rows:
    print("Nessuna misurazione presente nel database.")
else:
    print("Ultime %d letture (dal più vecchio al più recente, ora locale):" % len(rows))
    print("%-20s%10s%13s" % ("Timestamp", "Temp (°C)", "Umidità (%)"))
    print("-" * 43)
    for timestamp, temperature, humidity in rows:
        print("%-20s%10s%13s" % (_local(timestamp), temperature, humidity))
' "$db" "$count")
}

cmd_clean_db() {
    local db answer size pid
    if pid="$(api_pid)"; then
        die "l'API è in esecuzione (PID $pid): fermarla prima con './manage.sh stop'."
    fi
    db="$(db_path)"
    if [[ ! -f "$db" ]]; then
        echo "Nessun database da cancellare: $db non esiste."
        return 0
    fi
    size="$(du -h "$db" | cut -f1)"
    echo "Database: $db ($size su disco)"
    echo "ATTENZIONE: tutte le misurazioni salvate verranno eliminate definitivamente."
    printf 'Digitare YES per confermare: '
    read -r answer
    if [[ "$answer" != "YES" ]]; then
        echo "Operazione annullata."
        return 1
    fi
    rm -f "$db" "$db-wal" "$db-shm"
    echo "Database eliminato."
}

main() {
    local cmd="${1:-help}"
    case "$cmd" in
        start)    cmd_start ;;
        stop)     cmd_stop ;;
        status)   cmd_status ;;
        health)   cmd_health ;;
        latest)   cmd_latest ;;
        history)  shift; cmd_history "${1:-20}" ;;
        clean-db) cmd_clean_db ;;
        help|-h|--help) usage ;;
        *) usage >&2; exit 1 ;;
    esac
}

main "$@"
