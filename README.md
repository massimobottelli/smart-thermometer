# Smart Thermometer — Raspberry Pi 2

## Hardware

DHT11:
- VCC -> 3V3 (pin fisico 1)
- DATA -> GPIO4 (pin fisico 7)
- GND -> GND (pin fisico 6)
- Pull-up 4.7k–10k tra DATA e 3V3, se non già presente sul modulo.

Non collegare DATA a 5 V: i GPIO del Raspberry Pi lavorano a 3,3 V.

## Rete

Il **Raspberry Pi 2 non ha Wi-Fi integrato**: usare la porta Ethernet onboard oppure una dongle USB Wi-Fi (in tal caso configurare `wpa_supplicant` su Raspberry Pi OS).

## Installazione

Testato come struttura per Raspberry Pi OS Lite. La libreria Adafruit segnala possibili letture non affidabili sul Raspberry Pi: fare prove prolungate prima di considerare il sistema definitivo.

```bash
sudo apt update
sudo apt install -y python3-venv python3-dev build-essential libgpiod-dev
sudo mkdir -p /opt/smart-thermometer
sudo cp -r . /opt/smart-thermometer/
sudo useradd --system --home /opt/smart-thermometer --shell /usr/sbin/nologin thermometer
sudo usermod -aG gpio thermometer
sudo chown -R thermometer:thermometer /opt/smart-thermometer
cd /opt/smart-thermometer
sudo -u thermometer python3 -m venv .venv
sudo -u thermometer .venv/bin/pip install --upgrade pip
sudo -u thermometer .venv/bin/pip install -r requirements.txt
sudo cp config.yaml.example config.yaml
sudo nano config.yaml
```

Compilare host, porta, credenziali MQTT, API key e intervallo. Non lasciare le credenziali di esempio.

## Avvio

```bash
sudo cp systemd/*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now smart-thermometer.service
sudo systemctl enable --now smart-thermometer-api.service
```

Log:
```bash
sudo journalctl -u smart-thermometer -f
sudo journalctl -u smart-thermometer-api -f
```

Verifica API dalla rete VPN:
```bash
curl http://IP_VPN_RASPBERRY:8000/health
curl -H "X-API-Key: LA_TUA_API_KEY" http://IP_VPN_RASPBERRY:8000/api/latest
curl -H "X-API-Key: LA_TUA_API_KEY" "http://IP_VPN_RASPBERRY:8000/api/measurements?limit=100"
```

## API

- `GET /health` (nessuna API key richiesta)
- `GET /api/latest`
- `GET /api/measurements?start=2026-12-01T00:00:00Z&end=2026-12-02T00:00:00Z&limit=5000`

Le date sono ISO-8601. Le risposte sono JSON con array `data`, adatto a un datasource Grafana compatibile con JSON/Infinity.

## Test locale (macchina di sviluppo)

Su una macchina senza DHT11 il ciclo di acquisizione non parte, ma API e database si provano così:

```bash
python3 -m venv .venv
.venv/bin/pip install uvicorn fastapi paho-mqtt PyYAML httpx pytest
.venv/bin/python tools/seed_db.py   # popola ./data/measurements.db con 7 giorni simulati
.venv/bin/uvicorn --factory app.api:create_app --port 8000
```

Con `--factory`, se la configurazione è assente o invalida uvicorn **non parte** e stampa l'errore del Configuration Manager (fail-fast), invece di avviarsi e rispondere 500 a ogni richiesta.

Verifica con `curl` come nella sezione precedente (`/health` senza chiave, gli altri endpoint con la `api_key` di `config.yaml`). Per i test automatici: `.venv/bin/pytest tests/`.

### Script di gestione

```bash
./manage.sh start     # avvia l'API in background (PID e log in /tmp)
./manage.sh status    # stato del processo
./manage.sh health    # verifica /health
./manage.sh latest    # ultima lettura di temperatura e umidità (via API o DB)
./manage.sh history  # ultime 20 letture dal database (o history 50 per più righe)
./manage.sh clean-db  # cancella il database (chiede conferma: digitare YES)
./manage.sh stop      # ferma l'API
./manage.sh help      # guida completa
```

Il percorso del database è letto da `config.yaml`; `clean-db` si rifiuta di procedere se l'API è in esecuzione e chiede conferma digitando `YES`.

⚠️ **Sul Raspberry Pi in produzione non usare `./manage.sh start`**: i servizi sono gestiti da systemd (`sudo systemctl start/restart smart-thermometer-api`). Lo script lo rileva da solo e rifiuta l'avvio — un secondo processo uvicorn confligge sulla porta e apre il database come utente sbagliato, corrompendo i permessi dei file WAL (diagnostica completa nel piano, v1.14).

**Setup directory dati su Pi (una tantum)**: `sudo chmod g+s /opt/smart-thermometer/data` e `sudo chmod g+w /opt/smart-thermometer/data/measurements.db` — il bit setgid fa ereditare il gruppo `thermometer` a ogni file creato, e SQLite crea i file WAL con gli stessi permessi del file DB (per questo il DB stesso deve essere scrivibile dal gruppo); insieme all'`umask 0007` di `manage.sh` e dei service, i file WAL restano sempre scrivibili dal gruppo, chiunque li (ri)crei (piano v1.15-1.16).

## Grafana

> **Guida completa e specifica dell'installazione in produzione** (IP reali, installazione, pannelli passo-passo, troubleshooting): `docs/GRAFANA.md`.

Installare il datasource **Infinity** sul server Grafana. Configurare una query JSON/API verso:

`http://IP_VPN_RASPBERRY:8000/api/measurements`

Aggiungere l'header HTTP:
`X-API-Key: LA_TUA_API_KEY`

Impostare il parser JSON e il root selector `data`. Mappare:
- `time` come campo temporale
- `temperature` come numerico
- `humidity` come numerico

La query deve essere eseguita dal backend Grafana, non dal browser, così la chiave API non viene esposta al client.

### Finestra temporale dinamica

Per far seguire alla query l'intervallo temporale del pannello, usare le macro di Grafana come parametri URL:

`http://IP_VPN_RASPBERRY:8000/api/measurements?start=${__from:date:iso}&end=${__to:date:iso}&limit=20000`

Grafana sostituisce `${__from}`/`${__to}` con gli estremi del time range del dashboard (per i pannelli "ultime 24 ore" o "ultimi 7 giorni" basta impostare il time range del pannello).

Esempi di query statiche equivalenti:

- Ultime 24 ore: `/api/measurements?start=2026-12-12T00:00:00Z&end=2026-12-13T00:00:00Z`
- Ultimi 7 giorni: `/api/measurements?start=2026-12-06T00:00:00Z&end=2026-12-13T00:00:00Z&limit=20000`

### Dashboard prevista (spec §10)

1. **Temperatura attuale** e **umidità attuale**: pannelli Stat con query verso `/api/latest` (root selector `data`, campi `temperature`/`humidity`).
2. **Grafici 24 ore e 7 giorni**: pannelli Time series con la query dinamica sopra.
3. **Minimo, massimo e media**: pannelli Stat sul grafico, usando le riduzioni di Grafana (`Min`/`Max`/`Mean`) sul campo `temperature` o `humidity`.
4. **Tabella misurazioni**: pannello Table sulla stessa query JSON.


## Note operative

- MQTT usa QoS 0 e retained state: vengono pubblicati solo i valori correnti mentre il broker è connesso.
- Il topic availability è retained e usa Last Will `offline`.
- Il database non viene mai svuotato automaticamente.
- Il DHT11 ha risoluzione e accuratezza limitate; per misure più stabili valutare in futuro un sensore SHT31 o BME280.
- La libreria Adafruit segnala esplicitamente che le letture sul Pi Zero possono essere inaffidabili. Se i test evidenziano errori frequenti, conviene passare a un sensore più moderno o a un microcontrollore dedicato per la lettura.
- Sul Raspberry Pi 2 la stack gpiod/CircuitPython può mancare il timing degli impulsi del DHT11 (errore "A full buffer was not returned"): impostare `device.driver: "legacy"` e installare nel venv la libreria C `Adafruit_Python_DHT` (repo archiviato `adafruit/Adafruit_Python_DHT`). In caso di fallimenti ripetuti il fallback prova automaticamente l'altro driver installato.
- Per consentire ad altri utenti del Pi la lettura diretta del database (script di gestione): aggiungerli al gruppo `thermometer` (`sudo usermod -aG thermometer UTENTE`) e rieseguire il login. I service usano `UMask=0007` affinché database e file WAL siano scrivibili dal gruppo (la modalità WAL richiede scrittura anche per leggere). Nota: il gruppo legge anche `config.yaml` (chiavi API/MQTT).
- Non esporre la porta API 8000 su Internet pubblico. Consentire l'accesso solo tramite VPN e firewall.
- I log sono gestiti da journald (`journalctl -u smart-thermometer -f`): rotazione nativa, nessun file di log scritto sulla SD.
- La specifica tecnica è in `docs/PROJECT_SPECS.md`; il piano di implementazione con avanzamenti ed esiti è in `docs/IMPLEMENTATION_PLAN.md`.
- Se il broker MQTT usa un certificato emesso per un hostname (es. Let's Encrypt), impostare `mqtt.host` sull'hostname e non sull'IP: se il DNS pubblico non punta al server locale, aggiungere una voce in `/etc/hosts` sul Pi (es. `192.168.1.125 proxmox.example.it`).
