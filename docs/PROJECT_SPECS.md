# Smart Thermometer
## Specifica tecnica per sviluppo con VSCode e Cline

**Versione:** 1.0  
**Piattaforma:** Raspberry Pi 2  
**Linguaggio:** Python 3  
**Sensore:** DHT11  
**Database:** SQLite  
**Protocollo comunicazione:** MQTT  
**Visualizzazione storico:** Grafana tramite API REST

> **Deviazioni approvate (2026-12-12):**
> - Hardware target **Raspberry Pi 2** al posto di Pi Zero W (pinout GPIO identico, nessuna incompatibilità bloccante; il Pi 2 non ha Wi-Fi onboard → Ethernet cablato o dongle USB).
> - Logging gestito da **journald** (rotazione nativa): nessun file di log scritto sulla scheda SD; la directory `logs/` della struttura §14 non è necessaria.
> - Endpoint **`/health` senza autenticazione** per il monitoring via VPN.
>
> Dettagli e tracciamento in `docs/IMPLEMENTATION_PLAN.md`.

---

# 1. Obiettivo del progetto

Realizzare un sistema autonomo di monitoraggio della temperatura e dell'umidità ambientale basato su Raspberry Pi 2.

Il sistema deve:

1. Acquisire temperatura e umidità tramite sensore DHT11.
2. Effettuare acquisizioni a intervalli configurabili.
3. Salvare tutte le misurazioni in un database SQLite locale.
4. Pubblicare i dati correnti tramite MQTT verso Home Assistant quando la connessione è disponibile.
5. Non trasmettere le misurazioni arretrate quando la connessione viene ripristinata.
6. Esporre lo storico completo attraverso un'API REST.
7. Consentire a Grafana, installato su un server remoto, di interrogare l'API e visualizzare lo storico.

Il database locale del Raspberry è l'archivio primario e permanente delle misurazioni.

# 2. Hardware

## 2.1 Componenti

- Raspberry Pi 2 (rete: Ethernet onboard o dongle USB Wi-Fi)
- Scheda microSD
- Sensore DHT11
- Alimentatore Raspberry Pi
- Eventuale resistenza pull-up 4,7–10 kΩ

## 2.2 Collegamento DHT11

| DHT11 | Raspberry Pi 2 |
|---|---|
| VCC | 3.3V, pin fisico 1 |
| DATA | GPIO4, pin fisico 7 |
| GND | GND, pin fisico 6 |

Utilizzare GPIO in modalità BCM.

Non applicare tensioni superiori a 3,3 V ai GPIO del Raspberry Pi.

Verificare se il modulo DHT11 dispone già della resistenza pull-up.

# 3. Architettura software

Il software deve essere organizzato in moduli indipendenti.

Componenti:

- Sensor Manager
- Acquisition Scheduler
- Database Manager
- MQTT Publisher
- REST API Server
- Configuration Manager
- Logging Manager

## 3.1 Flusso operativo

A ogni intervallo:

1. Leggere il sensore.
2. Validare temperatura e umidità.
3. Generare timestamp UTC.
4. Salvare la misurazione in SQLite.
5. Verificare la disponibilità MQTT.
6. Se MQTT è disponibile, pubblicare la misurazione corrente.
7. Se MQTT non è disponibile, terminare il ciclo senza accodare il messaggio.

IMPORTANTE:

Il salvataggio SQLite deve avvenire indipendentemente dalla connessione di rete.

Non implementare alcuna coda di recupero MQTT.

Al ripristino della connessione, pubblicare solamente la nuova misurazione acquisita.

# 4. Configurazione

Tutti i parametri modificabili devono essere definiti in un file YAML.

File: `config.yaml`

Esempio:

```yaml
device:
  name: raspberry01
  gpio_pin: D4

sampling:
  interval_seconds: 60
  sensor_retries: 3
  retry_delay_seconds: 2

database:
  path: ./data/measurements.db

mqtt:
  enabled: true
  host: mqtt.example.net
  port: 8883
  username: smart_thermometer
  password: CHANGE_ME
  tls: true
  client_id: raspberry01
  topic_state: home/sensors/raspberry01/state
  topic_availability: home/sensors/raspberry01/availability
  qos: 0
  retain: true

api:
  host: 0.0.0.0
  port: 8000
  api_key: CHANGE_ME
```

Il software deve validare la configurazione all'avvio.

Se un parametro obbligatorio manca o non è valido, deve generare un errore esplicito nei log.

Le credenziali non devono essere inserite nel codice sorgente.

Prevedere un file `config.yaml.example` senza credenziali reali.

# 5. Acquisizione sensore

Utilizzare la libreria:

`adafruit-circuitpython-dht`

Driver alternativo consentito: libreria legacy `Adafruit_Python_DHT` (opzione di configurazione `device.driver: "legacy"`), necessaria quando la stack CircuitPython non riesce a rispettare il timing del DHT11 (es. Raspberry Pi 2). In ogni caso il modulo `sensor.py` mantiene retry, validazione e la regola di non inventare mai valori.

Il modulo `sensor.py` deve implementare una classe DHT11Sensor.

Funzioni richieste:

- Inizializzazione GPIO.
- Lettura temperatura.
- Lettura umidità.
- Gestione errori.
- Retry configurabile.
- Validazione valori.
- Chiusura risorse.

Se la lettura fallisce dopo tutti i tentativi:

- Non salvare valori inventati.
- Non pubblicare messaggi MQTT.
- Registrare l'errore nel log.
- Proseguire con il ciclo successivo.

Non effettuare letture DHT11 con frequenza eccessiva. Il sensore deve essere utilizzato rispettando i tempi minimi previsti dal produttore.

# 6. Database SQLite

SQLite rappresenta l'archivio primario.

File predefinito:

`data/measurements.db`

## 6.1 Tabella measurements

```sql
CREATE TABLE IF NOT EXISTS measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    temperature REAL NOT NULL,
    humidity REAL NOT NULL
);
```

Creare un indice sul timestamp:

```sql
CREATE INDEX IF NOT EXISTS idx_measurements_timestamp
ON measurements(timestamp);
```

## 6.2 Requisiti database

- Utilizzare timestamp UTC in formato ISO 8601.
- Salvare ogni lettura valida.
- Non cancellare automaticamente le misurazioni.
- Non modificare le misurazioni precedenti.
- Utilizzare query parametrizzate.
- Abilitare WAL.
- Gestire correttamente apertura e chiusura delle connessioni.
- Gestire eventuali errori SQLite.
- Evitare accessi concorrenti non sicuri.

Il database deve continuare a funzionare anche quando il Raspberry non è collegato alla rete.

# 7. MQTT Publisher

Utilizzare Paho MQTT Python.

Il Raspberry deve connettersi al broker MQTT configurato.

## 7.1 Topic

Topic principale:

`home/sensors/raspberry01/state`

Topic disponibilità:

`home/sensors/raspberry01/availability`

## 7.2 Payload

Pubblicare un singolo messaggio JSON:

```json
{
  "timestamp": "2026-12-12T14:30:00Z",
  "temperature": 21.5,
  "humidity": 54.0
}
```

## 7.3 Parametri

- QoS: 0.
- Retain: true per il topic state.
- Client ID stabile.
- Riconnessione automatica.
- Last Will sul topic availability.
- Autenticazione username/password.
- TLS quando configurato.

## 7.4 Comportamento offline

Se il broker non è raggiungibile:

- Non bloccare l'acquisizione.
- Non bloccare il salvataggio SQLite.
- Non creare una coda applicativa.
- Non ritrasmettere dati precedenti.

Il publisher deve essere asincrono rispetto al ciclo di acquisizione.

La disponibilità MQTT deve essere verificata senza attendere timeout lunghi nel thread principale.

# 8. Home Assistant

Creare due entità MQTT:

- `sensor.raspberry01_temperature`
- `sensor.raspberry01_humidity`

Configurazione concettuale:

```yaml
mqtt:
  sensor:
    - name: "Raspberry01 Temperature"
      unique_id: raspberry01_temperature
      state_topic: "home/sensors/raspberry01/state"
      value_template: "{{ value_json.temperature }}"
      unit_of_measurement: "°C"
      device_class: temperature
      state_class: measurement
      availability_topic: "home/sensors/raspberry01/availability"

    - name: "Raspberry01 Humidity"
      unique_id: raspberry01_humidity
      state_topic: "home/sensors/raspberry01/state"
      value_template: "{{ value_json.humidity }}"
      unit_of_measurement: "%"
      device_class: humidity
      state_class: measurement
      availability_topic: "home/sensors/raspberry01/availability"
```

Home Assistant deve ricevere solamente i dati correnti.

Non è richiesto il recupero dello storico MQTT.

# 9. API REST

Utilizzare FastAPI e Uvicorn.

L'API deve permettere a Grafana di interrogare il database SQLite senza accedere direttamente al file.

## 9.1 Endpoint

### GET /health

Restituisce lo stato del servizio.

Risposta:

```json
{
  "status": "ok"
}
```

### GET /api/latest

Restituisce l'ultima misurazione.

Risposta:

```json
{
  "data": {
    "id": 123,
    "timestamp": "2026-12-12T14:30:00Z",
    "temperature": 21.5,
    "humidity": 54.0
  }
}
```

### GET /api/measurements

Restituisce le misurazioni storiche.

Parametri:

- `start`: timestamp iniziale ISO 8601.
- `end`: timestamp finale ISO 8601.
- `limit`: numero massimo di risultati.

Esempio:

`/api/measurements?start=2026-12-12T00:00:00Z&end=2026-12-13T00:00:00Z&limit=5000`

Risposta:

```json
{
  "count": 2,
  "data": [
    {
      "id": 1,
      "time": "2026-12-12T14:00:00Z",
      "temperature": 21.2,
      "humidity": 53.0
    },
    {
      "id": 2,
      "time": "2026-12-12T14:01:00Z",
      "temperature": 21.5,
      "humidity": 54.0
    }
  ]
}
```

I risultati devono essere ordinati cronologicamente.

Gestire correttamente timestamp con timezone esplicito e timestamp senza timezone, interpretando questi ultimi come UTC.

## 9.2 Sicurezza API

Tutte le API devono richiedere autenticazione, con l'eccezione approvata dell'endpoint `/health`, accessibile senza API key per il monitoring via VPN.

Utilizzare header:

`X-API-Key`

La chiave deve essere configurabile.

Utilizzare confronto sicuro delle chiavi.

Non esporre l'API direttamente su Internet pubblico.

L'accesso deve avvenire attraverso VPN.

# 10. Grafana

Grafana è installato su un server remoto.

Il server deve poter raggiungere il Raspberry attraverso VPN.

Utilizzare il datasource Infinity o un altro datasource JSON/API compatibile.

Endpoint:

`http://IP_VPN_RASPBERRY:8000/api/measurements`

Header:

`X-API-Key: SECRET`

La query deve essere eseguita lato backend Grafana, evitando di esporre la chiave API al browser.

Campi da configurare:

- `time`: timestamp.
- `temperature`: valore numerico.
- `humidity`: valore numerico.

Dashboard prevista:

1. Temperatura attuale.
2. Umidità attuale.
3. Grafico temperatura ultime 24 ore.
4. Grafico umidità ultime 24 ore.
5. Grafico temperatura ultimi 7 giorni.
6. Grafico umidità ultimi 7 giorni.
7. Minimo, massimo e media.
8. Tabella delle misurazioni.

# 11. Rete e VPN

Il Raspberry e il server Grafana si trovano su reti diverse.

Prevedere connettività privata attraverso WireGuard o Tailscale.

Non esporre direttamente:

- API REST.
- SSH senza protezioni.
- Broker MQTT senza autenticazione e TLS.

Eccezione LAN consentita: un broker raggiungibile **solo** in rete locale con autenticazione (senza TLS: `mqtt.tls: false`, porta 1883) è accettabile, purché mai esposto su Internet; il TLS resta obbligatorio quando il transito attraversa reti non fidate (spec §7.3).

L'indirizzo MQTT deve essere raggiungibile dal Raspberry.

Se MQTT e API utilizzano reti differenti, gestire separatamente i rispettivi indirizzi.

La perdita di VPN o Wi-Fi non deve interrompere l'acquisizione.

# 12. Logging

Utilizzare il modulo logging standard Python.

Livelli:

- INFO: avvio, letture, pubblicazioni MQTT.
- WARNING: problemi temporanei.
- ERROR: errori di acquisizione o database.
- DEBUG: dettagli diagnostici.

Non registrare password, API key o credenziali.

La rotazione dei log è gestita da journald (rotazione nativa di systemd): nessun file di log scritto sulla scheda SD (scelta approvata).

# 13. Avvio automatico

Utilizzare systemd.

Creare due servizi:

- `smart-thermometer.service`
- `smart-thermometer-api.service`

Entrambi devono:

- Avviarsi automaticamente.
- Ripartire in caso di crash.
- Utilizzare un utente di sistema dedicato.
- Avere permessi minimi necessari.
- Scrivere i log su journald.

Il servizio API deve poter leggere il database senza interferire con il processo di acquisizione.

# 14. Struttura repository

```text
smart-thermometer/
│
├── config.yaml.example
├── requirements.txt
├── README.md
├── PROJECT_SPEC.md
├── .gitignore
│
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── api.py
│   ├── common.py
│   ├── sensor.py
│   ├── database.py
│   ├── mqtt_publisher.py
│   └── config.py
│
├── data/
│   └── .gitkeep
│
├── logs/
│   └── .gitkeep
│
├── systemd/
│   ├── smart-thermometer.service
│   └── smart-thermometer-api.service
│
├── home-assistant/
│   └── mqtt-sensors.yaml
│
└── tests/
    ├── test_database.py
    ├── test_api.py
    ├── test_mqtt.py
    └── test_config.py
```

# 15. Test obbligatori

Cline deve implementare test automatici per:

1. Creazione database.
2. Inserimento misurazioni.
3. Lettura ultima misurazione.
4. Lettura storico con intervallo temporale.
5. Validazione parametri.
6. API con autenticazione valida.
7. API con autenticazione errata.
8. Sensore non disponibile.
9. Broker MQTT non disponibile.
10. Ripristino connessione MQTT.
11. Verifica assenza di trasmissione arretrata.
12. Funzionamento concorrente API/database.

Utilizzare mock per i test hardware e MQTT.

Non richiedere un DHT11 fisico per eseguire i test automatici.

# 16. Requisiti di qualità

Il sistema deve rispettare queste condizioni:

- La mancata connessione di rete non deve interrompere l'acquisizione.
- Il database deve contenere tutte le letture valide.
- MQTT non deve bloccare il processo di acquisizione.
- Nessun recupero delle misurazioni arretrate.
- L'API deve essere indipendente dal publisher MQTT.
- Le date devono essere gestite in UTC.
- Il sistema deve ripartire automaticamente dopo un riavvio.
- Il codice deve essere modulare e documentato.
- Le dipendenze devono essere dichiarate.
- Non inserire credenziali reali nel repository.

# 17. Istruzioni operative per Cline

Cline deve comportarsi come sviluppatore software incaricato di implementare questo progetto.

Seguire queste istruzioni:

1. Analizzare integralmente PROJECT_SPEC.md.
2. Verificare la struttura del repository.
3. Proporre un piano di implementazione prima di modificare i file.
4. Implementare un modulo alla volta.
5. Creare test automatici per ogni modulo.
6. Eseguire i test dopo ogni modifica significativa.
7. Non introdurre funzionalità non richieste senza approvazione.
8. Non modificare i requisiti architetturali senza segnalarlo.
9. Non utilizzare database esterni al posto di SQLite.
10. Non implementare code MQTT di recupero storico.
11. Non esporre credenziali nel codice.
12. Documentare tutte le procedure di installazione.

## Priorità di sviluppo

FASE 1: Configurazione e struttura progetto.

FASE 2: Database SQLite.

FASE 3: Acquisizione DHT11.

FASE 4: Scheduler e logging.

FASE 5: MQTT Publisher.

FASE 6: API REST.

FASE 7: Test automatici.

FASE 8: Configurazione Home Assistant.

FASE 9: Documentazione Grafana.

FASE 10: Installazione e deployment Raspberry Pi.

## Criterio di completamento

Il progetto è considerato completato quando:

- Il Raspberry acquisisce i dati secondo l'intervallo configurato.
- Tutte le letture valide vengono salvate in SQLite.
- Home Assistant riceve i valori correnti quando MQTT è disponibile.
- Le interruzioni di rete non causano perdita delle misurazioni locali.
- Il ripristino della rete non provoca invio di dati arretrati.
- Grafana può interrogare l'intero storico attraverso API REST.
- I test automatici risultano superati.
- I servizi si avviano automaticamente dopo il riavvio del Raspberry.
