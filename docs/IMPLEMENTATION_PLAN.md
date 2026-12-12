# Piano di Implementazione — Smart Thermometer

**Documento di tracciamento avanzamenti**  
**Versione:** 1.0  
**Data creazione:** 2026-12-12  
**Riferimento requisiti:** `docs/PROJECT_SPECS.md`

---

# 0. Decisioni confermate

| # | Decisione | Scelta | Impatto |
|---|---|---|---|
| 1 | Hardware di deployment | **Raspberry Pi 2** | Deviazione dalla specifica (indicava Pi Zero W). Nessuna incompatibilità bloccante: header GPIO a 40 pin identico (GPIO4 = pin fisico 7, logica 3,3 V), ARMv7 con wheel precompilati per tutte le dipendenze, bit-banging DHT11 più affidabile grazie al quad-core. Attenzione: **nessun Wi-Fi onboard** → serve dongle USB Wi-Fi o Ethernet cablato. Aggiornare README e specifica. |
| 2 | Logging | **journald** (rotazione nativa) | Niente `RotatingFileHandler` su SD (riduce usura e scritture). Le unit systemd scrivono già su journald. La sezione §12 della specifica (rotazione file) è soddisfatta dalla rotazione nativa di journald: documentare questa scelta. Nessuna directory `logs/` necessaria. |
| 3 | Endpoint `/health` | **Senza API key** | Cambio richiesto in `app/api.py`: rimuovere `check_key` da `/health` per permettere monitoring leggero (es. da VPN). Tutti gli altri endpoint restano protetti da `X-API-Key`. |

---

# 1. Analisi di gap (stato iniziale)

Stato alla data di creazione del piano. Il progetto è già parzialmente implementato.

## Mancanze

- [x] `app/config.py` — Configuration Manager con validazione all'avvio (spec §3, §4). `app/common.py` carica YAML senza validazione e con percorso hardcoded `/opt/smart-thermometer/config.yaml`. → FASE 1: creato `app/config.py`; `common.py` ora è un shim; validazione completa con errori espliciti.
- [ ] Directory `tests/` e suite di test (spec §15 richiede 12 categorie).
- [x] `.gitignore` — `config.yaml` (conterrà credenziali) è già nella working directory: **rischio di committare segreti, prioritario**. → FASE 0: risolto; il file era già tracciato, rimosso dall'indice con `git rm --cached` e ignorato.
- [x] Directory `data/` con `.gitkeep` (spec §14). → FASE 0: creata con `.gitkeep` tracciato.
- [x] Riconciliazione naming specifica: `PROJECT_SPEC.md` (radice) vs `docs/PROJECT_SPECS.md`. → FASE 0: nota di rimando inserita nel README; la specifica resta in `docs/PROJECT_SPECS.md`.

## Difetti da correggere

- [x] **Bug timezone in `app/api.py`**: `start.astimezone()` su datetime senza timezone lo interpreta nel fuso locale del sistema, non come UTC (spec §9.1). Presente anche l'anti-pattern `__import__("datetime")`. → FASE 6: corretto con `normalize_utc()` (naive → UTC) e rimozione dell'anti-pattern; test dedicato superato.
- [x] `app/api.py` carica config e apre il DB a livello di modulo → non testabile; serve override via env var (es. `SMART_THERMOMETER_CONFIG`). → FASE 6: factory `create_app(cfg, db)` iniettabile + env var gestita in FASE 1.
- [x] Query SQL sparse in `api.py` anziché incapsulate in `Database` (spec §3, modularità). → FASE 2: incapsulate come `get_latest()`/`get_measurements()`.
- [x] Servizio API systemd con `ReadWritePaths=data`: l'API è di sola lettura, adeguare l'hardening. → FASE 6: documentato nel service file — WAL richiede accesso in scrittura ai file `-wal`/`-shm` condivisi, il read-only non è compatibile; l'API comunque non esegue scritture.
- [x] Range di validazione sensore più ampio delle capacità fisiche del DHT11 (0–50 °C, 20–80% RH reale vs −10…60 °C nel codice): accettabile, ma da documentare. → FASE 3: documentato nel codice (`sensor.py`).

---

# 2. Tracciamento fasi

Legenda stato: `⬜ DA FARE` · `🟧 IN CORSO` · `✅ COMPLETATA` · `❌ BLOCCATA`

| Fase | Descrizione | Stato | Esito / Note |
|---|---|---|---|
| FASE 0 | Allineamento specifica e struttura repo | ✅ COMPLETATA | 2026-12-12 — `.gitignore` creato; `config.yaml` (era già committato nel repo) rimosso dal tracciamento con `git rm --cached` e ora ignorato (verificato con `git check-ignore`); `data/.gitkeep` creato; specifica e README aggiornati (Pi 2, journald, `/health` senza key) con nota deviazioni. Verifiche: YAML validi (config, example, HA), nessun residuo "Zero W" fuorviante nei documenti. |
| FASE 1 | Configuration Manager | ✅ COMPLETATA | 2026-12-12 — Creato `app/config.py` (risoluzione percorso: CLI → env var `SMART_THERMOMETER_CONFIG` → `./config.yaml` → `/opt/...`; validazione completa con elenco di tutti gli errori e nome parametro esplicito). `common.py` convertito in shim di compatibilità; `main.py` gestisce `ConfigError` con uscita esplicita. Test: 13/13 passati (`tests/test_config.py`); `config.yaml.example` e `config.yaml` validati; tutti i moduli compilano. |
| FASE 2 | Database Manager | ✅ COMPLETATA | 2026-12-12 — Query incapsulate in `Database` (`get_latest`, `get_measurements`); connessioni con commit/rollback e chiusura garantiti (context manager); WAL e query paramizzate mantenute. Test: 7/7 (`tests/test_database.py`: schema, indice, WAL, insert/latest, storico con range, ordinamento, limite, concorrenza 4 thread). |
| FASE 3 | Sensor Manager | ✅ COMPLETATA | 2026-12-12 — Guardia di import (`_DRIVER_AVAILABLE`) per macchine di sviluppo senza `board`/`adafruit_dht`; `MIN_RETRY_DELAY_SECONDS = 2` a tutela dei tempi del DHT11; range di validazione documentato. Test: 5/5 (`tests/test_sensor_mock.py`, driver mockato, nessun dato inventato). |
| FASE 4 | Scheduler e logging | ✅ COMPLETATA | 2026-12-12 — Integrazione Configuration Manager già eseguita in FASE 1 (`ConfigError` → log + uscita); ciclo monotonic/SIGTERM già conforme; logging su journald via stderr con livelli spec §12; nessuna credenziale nei log (verifica codice). |
| FASE 5 | MQTT Publisher | ✅ COMPLETATA | 2026-12-12 — Documentata in codice la semantica best-effort di `is_connected()` con QoS 0; LWT/TLS/auth/riconnessione confermati; nessuna coda di recupero arretrato. Test: 6/6 (`tests/test_mqtt.py`, client paho mockato: broker assente, ripristino, assenza trasmissioni arretrate, payload, LWT, stop offline). |
| FASE 6 | API REST | ✅ COMPLETATA | 2026-12-12 — Fix bug timezone (naive → UTC, rimossa la funzione `__import__`); `/health` senza API key (decisione #3); factory `create_app(cfg, db)` con config/DB iniettabili; ordinamento cronologico e `count`; commento WAL nell'hardening del service API (read-only non compatibile con WAL). Test: 9/9 (`tests/test_api.py`). |
| FASE 7 | Suite di test automatici | ✅ COMPLETATA | 2026-12-12 — 12 categorie §15 coperte da 5 file di test (config 13, database 7, api 9, sensore 5, mqtt 6) = **40/40 passati** su macOS senza hardware DHT11 né broker reale (tutto mockato). Dipendenze dev in `requirements-dev.txt`. |
| FASE 8 | Configurazione Home Assistant | ✅ COMPLETATA | 2026-12-12 — `mqtt-sensors.yaml` aggiornato al formato availability a lista (documentazione HA corrente, `availability_topic` non più usato con il nuovo formato); topic/payload coerenti con `mqtt_publisher.py` (state/availability, online/offline); YAML validato. |
| FASE 9 | Documentazione Grafana | ✅ COMPLETATA | 2026-12-12 — README esteso: query con finestra temporale dinamica (`${__from:date:iso}`/`${__to:date:iso}`), esempi 24h/7 giorni, struttura dashboard prevista (Stat attuali, Time series, min/max/media, tabella). Dashboard JSON di esempio non realizzata (opzionale, richiede approvazione). |
| FASE 10 | Installazione e deployment Raspberry Pi 2 | 🟧 IN CORSO (quasi completa) | 2026-12-12 — **Pipeline completa in produzione**: DHT11 (driver legacy) → SQLite → API REST → MQTT broker di HA, misure reali registrate ogni 60 s (`mqtt=inviato`). Servizi systemd attivi/enabled; API verificata; broker MQTT connesso su 1883 senza TLS (LAN-only, autenticazione `mqtt`), topic `availability=online` e `state` con payload verificati via subscribe. Rete: dongle USB Wi-Fi. **Restano**: verifica entità in Home Assistant (integrazione MQTT + `home-assistant/mqtt-sensors.yaml`), test finale di riavvio, eventuale VPN per API/SSH. |

> Aggiornare la tabella a ogni fase completata, indicando data, esito (test superati / problemi rilevati) e ogni deviazione dalla specifica.

---

# 3. Dettaglio attività per fase

## FASE 0 — Allineamento specifica e struttura repo

- [x] Creare `.gitignore` (`config.yaml`, `data/`, `__pycache__/`, `.venv/`, `*.db`, `*.db-wal`, `*.db-shm`) — **prima attività, protegge i segreti**.
- [x] Creare `data/.gitkeep`.
- [x] Aggiornare `docs/PROJECT_SPECS.md` e `README.md`: target hardware Raspberry Pi 2 (rete via Ethernet o dongle USB Wi-Fi), scelta logging journald, `/health` pubblico su VPN.
- [x] Registrare nel README la nota di naming su `PROJECT_SPECS.md`.

**Criterio di accettazione:** `git status` non mostra file sensibili non tracciati in pericolo; documenti coerenti con le decisioni.

## FASE 1 — Configuration Manager (`app/config.py`)

- [x] Nuovo modulo `config.py`: caricamento YAML + validazione schema completa (tipi, campi obbligatori, range: `interval_seconds` >= 30, `sensor_retries` >= 1, `retry_delay_seconds` >= 2, porta API/MQTT valida, `gpio_pin` tra i pin validi board `D`).
- [x] Errori espliciti nei log con nome del parametro mancante/invalido (spec §4). Tutti gli errori vengono raccolti e riportati insieme.
- [x] Percorso config risolvibile: env var `SMART_THERMOMETER_CONFIG` → argomento CLI → default `./config.yaml`, fallback produzione `/opt/smart-thermometer/config.yaml`.
- [x] Refactor di `common.py` (mantenere compatibilità o sostituire le chiamate in `main.py`/`api.py`). → `common.py` è ora uno shim che riesporta `load_config`; `main.py` gestisce `ConfigError` all'avvio con uscita non nulla.

**Criterio di accettazione:** config invalido → errore chiaro e uscita; config valido → dict pronto all'uso.

## FASE 2 — Database Manager (`app/database.py`)

- [x] Incapsulare le query in `Database`: `get_latest()`, `get_measurements(start=None, end=None, limit=5000)`.
- [x] Mantenere WAL, `synchronous=NORMAL`, connessioni per-operazione, query parametrizzate (già corretti).
- [x] `api.py` consuma solo i metodi del manager.

**Criterio di accettazione:** test di creazione schema, insert, ultima lettura, storico con range e concorrenza superati.

## FASE 3 — Sensor Manager (`app/sensor.py`)

- [x] Revisione: guardia di import per eseguibilità su macchine di sviluppo senza `board`/`adafruit_dht` (i moduli non esistono su macOS; servono per i test FASE 7).
- [x] Rispetto del tempo minimo tra letture (>= 2 s tra tentativi, già garantito da `retry_delay_seconds`). → `MIN_RETRY_DELAY_SECONDS` come salvaguardia nel codice.
- [x] Nessun dato inventato in caso di fallimento dopo tutti i retry (già conforme: eccezione → ciclo successivo).

**Criterio di accettazione:** test con mock del driver (lettura valida, valori fuori range, errore persistente) superati.

## FASE 4 — Scheduler e logging (`app/main.py`)

- [x] Integrazione con il nuovo Configuration Manager e con la env var del percorso config. → Completata in FASE 1 (`ConfigError` gestito all'avvio).
- [x] Conferma logging su journald: livelli INFO/WARNING/ERROR/DEBUG come da spec §12; nessuna password/API key nei log.
- [x] Mantenere ciclo monotonic con gestione ritardi e SIGTERM (già conforme).

**Criterio di accettazione:** servizio risponde a SIGTERM con arresto pulito; nessuna credenziale nei log.

## FASE 5 — MQTT Publisher (`app/mqtt_publisher.py`)

- [x] Revisione: `is_connected()` può restituire stato non aggiornato — accettabile con QoS 0, documentare nel codice.
- [x] Conferma LWT su availability, riconnessione automatica, TLS, username/password, client id stabile (già conformi).
- [x] Assenza totale di code di recupero arretrato (già conforme — requisito architetturale inviolabile).

**Criterio di accettazione:** test con broker mock: broker assente, ripristino connessione, verifica assenza di trasmissioni arretrate.

## FASE 6 — API REST (`app/api.py`)

- [x] **Fix bug timezone**: datetime senza timezone → interpretato come UTC (spec §9.1); rimozione `__import__("datetime")`.
- [x] **`/health` senza API key** (decisione #3); tutti gli altri endpoint restano protetti con confronto sicuro `hmac.compare_digest`.
- [x] Config e DB iniettabili (env var) per testabilità; binding su host configurabile.
- [x] Ordinamento cronologico garantito su `/api/measurements`; campo `count` coerente.
- [x] Adeguare l'hardening del service API (accesso read-only al DB dove possibile). → Documentato: WAL richiede scrittura su `-wal`/`-shm`; l'API non esegue scritture applicative.

**Criterio di accettazione:** test di auth valida/errata, parametri invalidi, timezone naive, ultimo record, storico ordinato superati.

## FASE 7 — Suite di test automatici (`tests/`)

Dipendenze: `pytest`, `httpx` (per TestClient FastAPI) in `requirements-dev.txt`.

Categorie obbligatorie (spec §15) — una o più `test_*.py` ciascuna:

- [x] `test_config.py`: 1) validazione parametri (valido/invalido/mancante). → Anticipato in FASE 1: `tests/test_config.py` con 13 test superati.
- [x] `test_database.py`: 2) creazione database, 3) inserimento, 4) lettura ultima misurazione, 5) storico con intervallo temporale, 12) funzionamento concorrente API/database. → 7 test superati.
- [x] `test_api.py`: 6) auth valida, 7) auth errata (401), 8) parametri query (limit/zone), timezone naive → UTC. → 9 test superati.
- [x] `test_sensor_mock.py`: 9) sensore non disponibile (mock driver, nessun dato inventato). → 5 test superati.
- [x] `test_mqtt.py`: 10) broker non disponibile, 11) ripristino connessione, 12) verifica assenza di trasmissioni arretrate. → 6 test superati.

**Criterio di accettazione:** `pytest` verde su macchina di sviluppo senza hardware DHT11 né broker reale (mock come da spec §15).

## FASE 8 — Configurazione Home Assistant

- [x] Verifica `home-assistant/mqtt-sensors.yaml` contro la documentazione HA corrente (mqtt sensor, availability, value_template). → Aggiornato al formato `availability` a lista (quello documentato attualmente da home-assistant.io).
- [x] Verifica coerenza topic/payload con `mqtt_publisher.py`. → state/availability topic e payload online/offline coincidono; YAML validato.

**Criterio di accettazione:** sintassi YAML valida; entità `sensor.raspberry01_temperature` / `sensor.raspberry01_humidity` correttamente definite.

## FASE 9 — Documentazione Grafana

- [x] Estendere la sezione Grafana del README: datasource Infinity, query backend (chiave non esposta al browser), esempi di query 24h e 7 giorni, mappatura campi `time`/`temperature`/`humidity`.
- [ ] Opzionale (previa approvazione): dashboard JSON di esempio in `docs/grafana-dashboard.json`. → Non realizzata: la dashboard si configura nel README; richiede approvazione esplicita.

**Criterio di accettazione:** istruzioni riproducibili sul server Grafana remoto via VPN.

## FASE 10 — Installazione e deployment Raspberry Pi 2

- [x] README aggiornato per **Raspberry Pi 2**: installazione pacchetti, venv, utente di sistema `thermometer`, gruppo `gpio`. → FASE 0 + note TLS/MQTT del deployment.
- [x] Rete: Ethernet onboard **oppure** dongle USB Wi-Fi (il Pi 2 non ha Wi-Fi integrato) — istruzioni `wpa_supplicant` solo nel caso dongle. → Attivo via dongle USB Wi-Fi (wlan0).
- [ ] Firewall: API 8000 e SSH raggiungibili solo via VPN (WireGuard/Tailscale); broker MQTT con TLS e autenticazione (già richiesto dalla spec §11). → Broker in LAN con autenticazione e senza TLS (decisione operativa, eccezione LAN documentata in spec §11); VPN per API/SSH da valutare.
- [ ] Verifica finale: `systemctl enable --now` dei due servizi, riavvio e controllo autoripartenza, prova end-to-end (lettura → SQLite → MQTT → API → Grafana). → Servizi attivi, pipeline lettura → SQLite → MQTT verificata in produzione; restano riavvio e controllo entità HA/Grafana.

**Criterio di accettazione:** criteri di completamento della specifica (§17) tutti soddisfatti.

---

# 4. Rischi tecnici aperti

## 4.1 Sensore DHT11 — fattori di rischio

1. **Protocollo single-wire timing-critical su Linux non-realtime:** letture bit-bang falliscono frequentemente (errori checksum), specie sotto carico CPU. Adafruit segnala l'inaffidabilità su Raspberry Pi in generale (mitigata dal quad-core del Pi 2). Mitigazione: retry configurabile con backoff (già in `sensor.py`).
2. **Specifiche limitate:** accuratezza ±2 °C / ±5% RH, risoluzione 1 °C / 1% → i payload avranno sempre valori interi (gli esempi `21.5` della specifica non sono producibili da un DHT11). Range fisico 0–50 °C e 20–80% RH.
3. **Frequenza di lettura:** max ~1 lettura/s, consigliati >= 2 s. `interval_seconds: 60` e `retry_delay_seconds: 2` sono sicuri.
4. **Cablaggio:** pull-up 4,7–10 kΩ necessario se assente sul modulo (varianti 3/4 pin sul mercato, pinout non standard); mai 5 V sul DATA; niente hot-plug.
5. **Impatto:** letture fallite ripetute → buchi nello storico (per design: nessun dato inventato). Monitorare il tasso di fallimento nei log.
6. **Evoluzione consigliata:** SHT31/BME280 via I2C o microcontrollore dedicato — nessun intervento ora, design modulare già compatibile.

## 4.2 Raspberry Pi 2 — note di compatibilità

- Nessuna incompatibilità bloccante. GPIO/pinout identico allo Zero W per DHT11 su GPIO4.
- ARMv7: wheel precompilati per tutte le dipendenze (pip non compila da sorgente).
- **Wi-Fi assente**: prevedere Ethernet o dongle USB prima del deployment.
- Raspberry Pi OS attuale supporta il Pi 2 (32-bit); monitorare le future release per il supporto ARMv7.

---

# 5. Registro modifiche piano

| Data | Versione | Modifica |
|---|---|---|
| 2026-12-12 | 1.0 | Creazione piano. Decisioni confermate: Raspberry Pi 2, logging journald, `/health` senza API key. |
| 2026-12-12 | 1.1 | **FASE 0 completata.** Creato `.gitignore`; `config.yaml` scoperto già committato e rimosso dal tracciamento (`git rm --cached`); creato `data/.gitkeep`; specifica e README aggiornati con le tre decisioni approvate. Verifiche superate: `git check-ignore`, validità YAML, assenza residui "Zero W". Modifiche pronte per il commit (non ancora committate). |
| 2026-12-12 | 1.2 | **FASE 1 completata.** Creato `app/config.py` (Configuration Manager con validazione completa), `conftest.py`, `requirements-dev.txt`, `tests/test_config.py`. `common.py` → shim di compatibilità; `main.py` gestisce `ConfigError`. Test: 13/13 passati; integrazione verificata su `config.yaml.example` e `config.yaml`. Categoria test §15.5 (validazione parametri) soddisfatta in anticipo. |
| 2026-12-12 | 1.3 | **FASE 2–9 completate.** Database Manager incapsulato con connessioni chiuse correttamente; guardia import sensore; review MQTT/scheduler; API REST riscritta (fix timezone naive→UTC, `/health` senza key, factory iniettabile); suite test completa 40/40 (12 categorie §15); configurazione HA aggiornata al formato availability a lista; documentazione Grafana estesa (macro `${__from}`/`${__to}`). Unica attività non svolta: dashboard JSON Grafana (opzionale, previa approvazione). Rimane FASE 10 (deployment su Raspberry Pi 2). |
| 2026-12-12 | 1.4 | **Correzione post-fase emersa dal test locale.** Con `SMART_THERMOMETER_CONFIG` puntato a un file inesistente, uvicorn partiva comunque (app=None) e rispondeva 500 a ogni richiesta. Fix: avvio fail-fast con `uvicorn --factory app.api:create_app` (config invalida → uvicorn non parte, errore esplicito) — aggiornato service systemd e README. Aggiunto `tools/seed_db.py` (7 giorni di misurazioni simulate DHT11) e sezione "Test locale" nel README. Verificato end-to-end su macOS: `/health`, `/api/latest`, `/api/measurements`, fail-fast. |
| 2026-12-12 | 1.5 | **Tool di gestione locale.** Creato `manage.sh` (avvio API in background con PID file e log, `status`, `health`, `clean-db` con conferma `YES` e blocco se l'API è attiva, `stop` con SIGKILL di riserva). Verificato end-to-end: start → health OK, rifiuto clean-db con API attiva, annullamento con risposta errata, cancellazione con YES, riavvio con DB re-seedato. Documentato nel README (sezione "Script di gestione"). |
| 2026-12-12 | 1.6 | **Comando `latest` in `manage.sh`.** Mostra l'ultima lettura di temperatura e umidità: se l'API è attiva interroga `/api/latest` con la chiave letta da `config.yaml` (verifica autenticazione e stack completo), altrimenti legge direttamente dal database SQLite (WAL: nessun conflitto). Verificati entrambi i percorsi con API attiva e ferma. |
| 2026-12-12 | 1.7 | **FASE 10 in corso (deployment su Pi 2 via SSH).** Completati: ambiente (utente, venv, permessi), config di produzione validato, servizi systemd attivi, API verificata end-to-end sul Pi. Scoperte sul campo: binding `gpiod` necessario su Raspberry Pi OS (aggiunto a requirements.txt); host broker MQTT era l'IP del Pi stesso → corretto in hostname+`/etc/hosts` per il TLS. In sospeso: rinnovo certificato Let's Encrypt scaduto (lato Proxmox), sensore DHT11 non responsivo (contatto fisico), test riavvio finale. |
| 2026-12-12 | 1.8 | **Driver legacy DHT11 (sensore riportato in funzione).** Sul Pi 2 la stack CircuitPython/gpiod non riesce a leggere gli impulsi del DHT11 ("A full buffer was not returned"): il sensore risultava quindi muto con il driver moderno ma funziona perfettamente con la libreria C legacy `Adafruit_Python_DHT` (accesso diretto ai registri GPIO, verificata come utente `thermometer` senza sudo). Introdotto `device.driver: "circuitpython"\|"legacy"` in config (validato), doppio driver in `sensor.py` con fallback automatico all'altro driver installato quando i retry si esauriscono, installazione della libreria legacy nel venv del Pi. Test: 46/46 (4 nuovi su sensore, 2 su config). Aggiornati README, spec §5 e config.yaml.example. |
| 2026-12-12 | 1.9 | **Broker MQTT in LAN senza TLS (decisione operativa).** Il broker Mosquitto di Home Assistant è raggiungibile solo in rete locale e senza certificato valido: configurato `mqtt.tls: false` con porta 1883, mantenendo l'autenticazione. Documentata l'eccezione LAN in spec §11 (il TLS resta obbligatorio per transiti su reti non fidate). Il codice supportava già `tls: false`; nessuna modifica software, solo config e documentazione. Dati di temperatura/umidità già in produzione sul Pi (DB → API verificati). |
| 2026-12-12 | 1.10 | **MQTT collegato: pipeline completa in produzione.** Individuate le credenziali corrette del broker (le logins dell'addon Mosquitto di HA: utente `mqtt`) dopo vari tentativi rifiutati ("Not authorized"). Il servizio ora pubblica regolarmente: log "Connesso al broker MQTT" e misure con `mqtt=inviato`; verificati via subscribe i topic `availability` ("online", retained) e `state` (payload JSON con timestamp UTC, temperatura e umidità reali). Restano: verifica entità in Home Assistant e test finale di riavvio. |
| 2026-12-12 | 1.11 | **Comando `history` in `manage.sh`.** Mostra le ultime N letture (default 20) in formato tabellare timestamp/temperatura/umidità, in ordine cronologico. Legge direttamente da SQLite (`ORDER BY id DESC LIMIT n` invertito in visualizzazione; WAL: sicuro anche con i servizi attivi). Argomento opzionale N con validazione (intero). Verificato con DB seedato (20 e 5 righe, limite e ordine corretti) e rifiuto input non valido. |
| 2026-12-12 | 1.12 | **Lettura del database da parte di altri utenti (gruppo `thermometer`).** WAL richiede scrittura sui file `-wal`/`-shm` anche per leggere: aggiunto `UMask=0007` ai due service systemd (file creati rw per il gruppo) e documentato in README che basta `usermod -aG thermometer UTENTE` + nuovo login perché `./manage.sh history` funzioni direttamente. Applicato sul Pi (utente `massimo` nel gruppo, service reinstallati): verificata lettura diretta. Nota di sicurezza: il gruppo legge anche `config.yaml` (chiavi). |
| 2026-12-12 | 1.13 | **Guida Grafana specifica dell'installazione (`docs/GRAFANA.md`).** Istruzioni end-to-end con i valori reali di produzione: URL API del Pi (`192.168.1.105:8000`), forma verificata della risposta JSON (`count`/`data` con `id`/`time`/`temperature`/`humidity`), recupero della API key da config (mai committarla), installazione Grafana (Docker su Proxmox o pacchetto Debian), plugin Infinity, header `X-API-Key` a livello datasource, struttura dashboard spec §10 (Stat attuali, Time series con macro `${__from}`/`${__to}`, min/max/media, tabella), troubleshooting e sicurezza. Aggancio dal README principale. |
| 2026-12-12 | 1.14 | **Incidente post-riavvio risolto: doppio avvio dell'API.** Dopo il reboot del Pi i servizi systemd erano partiti regolarmente; l'utente, non vedendo dati (sensore DHT11 in fase di warm-up: prime letture fallite, recupero spontaneo), ha eseguito `./manage.sh start` sul Pi: il secondo uvicorn è morto sul bind della porta ma ha ricreato i file `-wal`/`-shm` come utente `massimo` (0644), rendendo il DB "readonly" per il servizio (`attempt to write a readonly database`). Fix: rimossi i file inquinati (vuoti: nessuna perdita), servizi riavviati, dati ripresi. Prevenzione: `manage.sh` rifiuta ora `start` se l'unità systemd `smart-thermometer-api` esiste sull'host; warning nel README. Nota: warm-up del DHT11 dopo reboot gestito dai retry di progetto (nessun dato inventato). |
| 2026-12-12 | 1.15 | **Fix strutturale proprietà file WAL.** Con connessioni per-operazione i file `-wal`/`-shm` vengono ricreati da chiunque tocca il DB quando nessuna connessione è aperta: se l'utente non è `thermometer`, il servizio perde l'accesso in scrittura. Fix: bit **setgid sulla directory `data`** sul Pi (nuovi file ereditano il gruppo `thermometer`) + `umask 0007` in `manage.sh` (come già nei service): qualunque utente del gruppo ricrei i WAL, restano scrivibili dal gruppo e il servizio non si rompe più. Verificato sul Pi: rimozione file inquinati, setgid applicato, servizio re-inserito (`Misura id=37`), guardia `manage.sh start` attiva. |
| 2026-12-12 | 1.16 | **Completamento fix WAL: permessi del file DB.** Scoperto che SQLite crea i file `-wal`/`-shm` con gli stessi permosti del file database (non con l'umask): il DB era 0644 e anche con setgid+umask i WAL creati da altri utenti restavano group-read-only. Fix definitivo: `chmod g+w measurements.db` (DB 0664) → ogni WAL futuro eredita permessi scrivibili dal gruppo. Verificato sul Pi con test deterministico (processo killato come `massimo` con connessione aperta) + ciclo servizio regolare successivo (`Misura id=43`, `mqtt=inviato`). Setup documentato nel README. |
| 2026-12-12 | 1.17 | **Visualizzazione ora locale in `manage.sh`.** L'utente segnalava "orario indietro di un'ora": era il timestamp UTC del DB (by design, spec §6.2/§16) mostrato da `history`/`latest`. Il Pi ha fuso `Europe/Rome` e NTP corretti (verificato). Fix UX: `history` e `latest` convertono in ora locale per la visualizzazione (formattazione `%Y-%m-%d %H:%M:%S`, `astimezone()`); storage DB, API e MQTT restano rigorosamente UTC. Verificato su Mac e Pi. |



