# Guida Grafana per Smart Thermometer

Istruzioni specifiche per questo progetto e per la configurazione in produzione
(Raspberry Pi 2 a `192.168.1.105`, dati reali dal DHT11). Per la panoramica
generale vedere la sezione "Grafana" nel README principale.

## 1. Architettura

```
DHT11 → acquisizione (systemd) → SQLite → API REST (porta 8000 sul Pi)
                                            ↑
                             Grafana (datasource Infinity, query JSON)
```

Grafana **non** legge SQLite direttamente: interroga l'API REST del Pi, che
restituisce JSON pronto all'uso (spec §9/§10).

### Valori di questa installazione

| Parametro | Valore |
|---|---|
| URL base API | `http://192.168.1.105:8000` |
| Letture storiche | `GET /api/measurements?start=...&end=...&limit=...` |
| Ultima lettura | `GET /api/latest` |
| Autenticazione | Header HTTP `X-API-Key: <chiave>` (obbligatoria su /api/*) |
| Formato risposta | `{"count": N, "data": [{"id":..., "time":"ISO-8601 UTC", "temperature":..., "humidity":...}]}` |

Recuperare la chiave API **dal config sul Pi** (non scriverla mai nei file del
repository):

```bash
sudo awk '/^  api_key:/ {gsub(/"/,"",$2); print $2}' /opt/smart-thermometer/config.yaml
```

Esempio di risposta (verificata in produzione):

```json
{"count":2,"data":[
  {"id":1,"time":"2026-12-12T17:22:21+00:00","temperature":19.0,"humidity":52.0},
  {"id":2,"time":"2026-12-12T17:23:21+00:00","temperature":19.0,"humidity":50.0}]}
```

## 2. Installazione di Grafana

Scegliere l'host in LAN (naturale: lo stesso Proxmox di Home Assistant,
`192.168.1.125`). Due opzioni comuni:

### Opzione A — Docker (consigliata su Proxmox)

```bash
docker run -d --name grafana --restart always -p 3000:3000 \
  -v grafana-storage:/var/lib/grafana grafana/grafana:latest
```

Grafana risponde su `http://192.168.1.125:3000` (login iniziale
`admin`/`admin`, viene chiesto di cambiarla al primo accesso).

### Opzione B — pacchetto Debian/Ubuntu

```bash
sudo apt install -y adduser libfontconfig1 musl
wget https://dl.grafana.com/oss/release/grafana_<versione>_amd64.deb
sudo dpkg -i grafana_<versione>_amd64.deb
sudo systemctl enable --now grafana-server
```

### Installare il datasource Infinity

Il plugin **Infinity** trasforma le risposte JSON dell'API in tabelle/serie:

```bash
grafana-cli plugins install yesoreyeram-infinity-datasource
sudo systemctl restart grafana-server   # o: docker restart grafana
```

(in alternativa: *Administration → Plugins and data sources → Infinity →
Installation* direttamente dall'interfaccia web).

## 3. Configurare il datasource Infinity

*Connections → Data sources → Add data source → Infinity*:

1. **Name**: `Smart Thermometer API`
2. **HTTP Headers** (sezione del datasource, così tutti i pannelli li ereditano):
   - Header: `X-API-Key`
   - Value: la chiave recuperata sopra
3. Salvare e cliccare **Save & Test**

Nota: la chiave viene salvata nel database interno di Grafana — proteggere
l'accesso amministrativo a Grafana e non esporre la porta 3000 su Internet.

## 4. Struttura del dashboard (spec §10)

Creare un dashboard "Smart Thermometer" con questi pannelli.

### Pannello 1–2 — Valori attuali (Stat)

- **Panel type**: Stat
- **Query** (Infinity):
  - Source type: `URL`
  - Format: `Table`
  - URL: `http://192.168.1.105:8000/api/latest`
  - Fields: `temperature` → Number; `humidity` → Number
- **Panel options → Unit**: rispettivamente `Temperature (Celsius)` e `Percent (0-100)`
- Duplicare il pannello per l'umidità (o usare due field nel pannello unico).

### Pannello 3 — Grafico 24 ore (Time series)

- **Panel type**: Time series
- **Query** (Infinity):
  - Source type: `URL`
  - Format: `Time series`
  - URL (le macro seguono l'intervallo temporale del dashboard):

    ```
    http://192.168.1.105:8000/api/measurements?start=${__from:date:iso}&end=${__to:date:iso}&limit=20000
    ```

  - Time field: `time` (ISO 8601, interpretato direttamente)
  - Output fields: `temperature` e `humidity` (Number)
- **Field options**: temperatura asse sinistro; umidità asse destro
  (Override → Axis placement → Right) e unità diverse.
- **Dashboard time range**: *Last 24 hours* (per "ultimi 7 giorni" basta
  cambiare il time range del dashboard: la query lo segue automaticamente).

### Pannello 4 — Min/Max/Media del periodo (Stat)

Stessa query del pannello 3; tre pannelli Stat con *Value options →
Calculation*: `Min`, `Max`, `Average` (sulla serie temperatura e/o umidità).

### Pannello 5 — Tabella ultime letture (Table)

- **Panel type**: Table
- **Query** (Infinity): Source type `URL`, Format `Table`:

  ```
  http://192.168.1.105:8000/api/measurements?limit=60
  ```

- Rinominare le colonne `time`, `temperature`, `humidity` a piacere.

## 5. Verifica e troubleshooting

1. Dal **server Grafana** (non dal Mac) testare la raggiungibilità dell'API:

   ```bash
   curl -H "X-API-Key: <chiave>" http://192.168.1.105:8000/api/latest
   ```

   Se non risponde: controllare i servizi sul Pi
   (`systemctl status smart-thermometer-api`) o la rete.
2. **Dati vuoti ma API raggiungibile**: verificare l'header `X-API-Key` nel
   datasource (senza header l'API risponde 401).
3. **Punti non sul grafico**: verificare che il campo tempo sia `time` e che il
   time field di Infinity sia configurato; i timestamp sono già ISO-8601 UTC.
4. **Buchi nel grafico**: normali se il sensore ha fallito letture in quel
   periodo (spec §5: mai dati inventati; il grafico mostra i vuoti reali).

## 6. Sicurezza

- Non esporre su Internet né Grafana (3000) né l'API (8000): accesso solo in
  LAN o via VPN (spec §11).
- La API key vive in `config.yaml` sul Pi (permessi 640, gruppo `thermometer`)
  e nel datasource Grafana: condividerla solo dove necessario.
- Per gli spettatori del dashboard creare utenti Grafana **viewer** (non admin).

## 7. TODO futuro (opzionale, spec §10)

- Dashboard JSON pronta all'import: esportare il dashboard creato
  (*Dashboard settings → JSON model*) e aggiungerlo al repository come
  `grafana/dashboard.json`.

