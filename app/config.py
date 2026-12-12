"""Configuration Manager per Smart Thermometer (spec §3, §4).

Responsabilità:
- risoluzione del percorso del file di configurazione (env var, CLI o default);
- caricamento YAML sicuro;
- validazione completa dello schema all'avvio, con errori espliciti che
  nominano il parametro mancante o non valido.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import yaml

log = logging.getLogger("smart-thermometer.config")

#: Variabile d'ambiente per sovrascrivere il percorso del file di configurazione.
ENV_VAR = "SMART_THERMOMETER_CONFIG"

DEFAULT_LOCAL_PATH = Path("config.yaml")
DEFAULT_PRODUCTION_PATH = Path("/opt/smart-thermometer/config.yaml")

#: Pin BCM GPIO esposti sull'header a 40 pin del Raspberry Pi 2.
VALID_GPIO_PINS = {f"D{pin}" for pin in range(2, 28)}

#: Driver di lettura DHT11 (spec §5): stack CircuitPython o libreria legacy.
VALID_DRIVERS = ("circuitpython", "legacy")

#: Valori segnaposto accettati ma segnalati con un warning.
PLACEHOLDER_SECRETS = {"CHANGE_ME", "REPLACE_WITH_A_LONG_RANDOM_SECRET"}


class ConfigError(Exception):
    """Parametro di configurazione mancante o non valido."""


def resolve_config_path(cli_path: str | None = None) -> Path:
    """Risolve il percorso del file di configurazione.

    Priorità: argomento CLI → env var `SMART_THERMOMETER_CONFIG` →
    `./config.yaml` → `/opt/smart-thermometer/config.yaml`.
    """
    if cli_path:
        return Path(cli_path)

    env_path = os.environ.get(ENV_VAR)
    if env_path:
        return Path(env_path)

    if DEFAULT_LOCAL_PATH.is_file():
        return DEFAULT_LOCAL_PATH

    if DEFAULT_PRODUCTION_PATH.is_file():
        return DEFAULT_PRODUCTION_PATH

    raise ConfigError(
        "File di configurazione non trovato. Impostare la variabile d'ambiente "
        f"{ENV_VAR}, passare il percorso come argomento o creare config.yaml "
        "(modello: config.yaml.example)."
    )


def _get_section(cfg: dict, name: str, errors: list) -> dict:
    """Restituisce la sezione `name` oppure registra l'errore e una mappa vuota."""
    if name not in cfg:
        errors.append(f"Sezione obbligatoria mancante: '{name}'")
        return {}
    section = cfg[name]
    if not isinstance(section, dict):
        errors.append(f"Sezione non valida: '{name}' deve essere una mappa YAML")
        return {}
    return section


def _req_str(section: dict, section_name: str, key: str, errors: list):
    """Campo stringa obbligatorio non vuoto; restituisce None in caso di errore."""
    if key not in section:
        errors.append(f"Parametro obbligatorio mancante: {section_name}.{key}")
        return None
    value = section[key]
    if not isinstance(value, str):
        errors.append(
            f"Parametro non valido: {section_name}.{key} deve essere una stringa "
            f"(trovato: {type(value).__name__})"
        )
        return None
    if not value.strip():
        errors.append(f"Parametro non valido: {section_name}.{key} non può essere vuoto")
        return None
    return value


def _req_number(section: dict, section_name: str, key: str, minimum, errors: list):
    """Campo numerico obbligatorio con valore minimo (int o float)."""
    if key not in section:
        errors.append(f"Parametro obbligatorio mancante: {section_name}.{key}")
        return None
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(
            f"Parametro non valido: {section_name}.{key} deve essere un numero "
            f"(trovato: {value!r})"
        )
        return None
    if value < minimum:
        errors.append(
            f"Parametro non valido: {section_name}.{key} deve essere >= {minimum} "
            f"(trovato: {value})"
        )
        return None
    return value


def _req_int(section: dict, section_name: str, key: str, minimum: int, errors: list):
    value = _req_number(section, section_name, key, minimum, errors)
    if value is not None and not isinstance(value, int):
        errors.append(
            f"Parametro non valido: {section_name}.{key} deve essere un intero "
            f"(trovato: {value!r})"
        )
        return None
    return value


def _req_port(section: dict, section_name: str, key: str, default: int, errors: list):
    """Porta TCP opzionale con default; valida l'intervallo 1-65535."""
    value = section.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        errors.append(
            f"Parametro non valido: {section_name}.{key} deve essere una porta TCP "
            f"tra 1 e 65535 (trovato: {value!r})"
        )
        return None
    return value

def _validate_device(cfg: dict, errors: list) -> None:
    section = _get_section(cfg, "device", errors)
    _req_str(section, "device", "name", errors)
    pin = _req_str(section, "device", "gpio_pin", errors)
    if isinstance(pin, str) and pin not in VALID_GPIO_PINS:
        errors.append(
            f"Parametro non valido: device.gpio_pin='{pin}' "
            "(pin validi sull'header del Raspberry Pi 2: D2..D27, es. 'D4')"
        )
    driver = section.get("driver", "circuitpython")
    if driver not in VALID_DRIVERS:
        errors.append(
            f"Parametro non valido: device.driver='{driver}' "
            f"(valori ammessi: {', '.join(VALID_DRIVERS)})"
        )


def _validate_sampling(cfg: dict, errors: list) -> None:
    section = _get_section(cfg, "sampling", errors)
    # 30 s minimo: il DHT11 richiede tempi minimi tra le letture (spec §5).
    _req_int(section, "sampling", "interval_seconds", 30, errors)
    _req_int(section, "sampling", "sensor_retries", 1, errors)
    _req_number(section, "sampling", "retry_delay_seconds", 2, errors)


def _validate_database(cfg: dict, errors: list) -> None:
    section = _get_section(cfg, "database", errors)
    _req_str(section, "database", "path", errors)


def _validate_mqtt(cfg: dict, errors: list) -> None:
    section = _get_section(cfg, "mqtt", errors)
    if not section:
        return
    enabled = section.get("enabled", True)
    if not isinstance(enabled, bool):
        errors.append("Parametro non valido: mqtt.enabled deve essere true o false")
        return
    if not enabled:
        return
    _req_str(section, "mqtt", "host", errors)
    _req_str(section, "mqtt", "username", errors)
    _req_str(section, "mqtt", "password", errors)
    _req_str(section, "mqtt", "client_id", errors)
    _req_str(section, "mqtt", "topic_state", errors)
    _req_str(section, "mqtt", "topic_availability", errors)
    _req_port(section, "mqtt", "port", 8883, errors)
    tls = section.get("tls", True)
    if not isinstance(tls, bool):
        errors.append("Parametro non valido: mqtt.tls deve essere true o false")
    ca_certs = section.get("ca_certs")
    if ca_certs is not None and not isinstance(ca_certs, str):
        errors.append(
            "Parametro non valido: mqtt.ca_certs deve essere un percorso (stringa)"
        )


def _validate_api(cfg: dict, errors: list) -> None:
    section = _get_section(cfg, "api", errors)
    _req_str(section, "api", "host", errors)
    _req_port(section, "api", "port", 8000, errors)
    api_key = _req_str(section, "api", "api_key", errors)
    if isinstance(api_key, str) and api_key in PLACEHOLDER_SECRETS:
        log.warning(
            "Parametro da sostituire: api.api_key contiene il segnaposto '%s': "
            "generare una chiave casuale lunga prima del deployment",
            api_key,
        )


def load_config(path: str | Path | None = None) -> dict:
    """Carica e valida la configurazione.

    Solleva `ConfigError` con un messaggio esplicito (elenco di tutti i
    parametri mancanti o non validi) se la configurazione non è valida.
    """
    errors: list = []
    config_path = Path(path) if path else resolve_config_path()
    if not config_path.is_file():
        raise ConfigError(f"File di configurazione non trovato: {config_path}")

    try:
        with config_path.open("r", encoding="utf-8") as stream:
            cfg = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        raise ConfigError(f"Errore di sintassi YAML in {config_path}: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"Impossibile leggere {config_path}: {exc}") from exc

    if not isinstance(cfg, dict):
        raise ConfigError(
            f"La configurazione {config_path} deve essere una mappa YAML con le "
            "sezioni device, sampling, database, mqtt e api."
        )

    _validate_device(cfg, errors)
    _validate_sampling(cfg, errors)
    _validate_database(cfg, errors)
    _validate_mqtt(cfg, errors)
    _validate_api(cfg, errors)

    if errors:
        raise ConfigError(
            f"Configurazione non valida ({config_path}):\n- " + "\n- ".join(errors)
        )

    log.info("Configurazione caricata e validata: %s", config_path)
    return cfg

