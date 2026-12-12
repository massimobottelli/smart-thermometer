"""Test del Configuration Manager (FASE 1 — app.config, spec §4 e §15.5)."""

import copy

import pytest
import yaml

import app.config as config_module
from app.config import ENV_VAR, ConfigError, load_config, resolve_config_path


def _valid_config():
    return {
        "device": {"name": "raspberry01", "gpio_pin": "D4"},
        "sampling": {
            "interval_seconds": 60,
            "sensor_retries": 3,
            "retry_delay_seconds": 2,
        },
        "database": {"path": "/tmp/measurements.db"},
        "mqtt": {
            "enabled": True,
            "host": "mqtt.example.net",
            "port": 8883,
            "username": "user",
            "password": "pass",
            "tls": True,
            "client_id": "raspberry01",
            "topic_state": "home/sensors/raspberry01/state",
            "topic_availability": "home/sensors/raspberry01/availability",
        },
        "api": {"host": "0.0.0.0", "port": 8000, "api_key": "segreta-lunga-e-casuale"},
    }


def _write(tmp_path, data, name="config.yaml"):
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_config_valida(tmp_path):
    cfg = load_config(_write(tmp_path, _valid_config()))
    assert cfg["device"]["gpio_pin"] == "D4"
    assert cfg["sampling"]["interval_seconds"] == 60


def test_sezione_mancante(tmp_path):
    data = _valid_config()
    del data["database"]
    with pytest.raises(ConfigError) as excinfo:
        load_config(_write(tmp_path, data))
    assert "database" in str(excinfo.value)


def test_parametro_mancante(tmp_path):
    data = _valid_config()
    del data["api"]["api_key"]
    with pytest.raises(ConfigError) as excinfo:
        load_config(_write(tmp_path, data))
    assert "api.api_key" in str(excinfo.value)


def test_intervallo_troppo_basso(tmp_path):
    data = _valid_config()
    data["sampling"]["interval_seconds"] = 10
    with pytest.raises(ConfigError) as excinfo:
        load_config(_write(tmp_path, data))
    assert "interval_seconds" in str(excinfo.value)
    assert ">= 30" in str(excinfo.value)


def test_gpio_pin_non_valido(tmp_path):
    data = _valid_config()
    data["device"]["gpio_pin"] = "X99"
    with pytest.raises(ConfigError) as excinfo:
        load_config(_write(tmp_path, data))
    assert "gpio_pin" in str(excinfo.value)


def test_driver_sensore_valido(tmp_path):
    data = _valid_config()
    data["device"]["driver"] = "legacy"
    cfg = load_config(_write(tmp_path, data))
    assert cfg["device"]["driver"] == "legacy"


def test_driver_sensore_non_valido(tmp_path):
    data = _valid_config()
    data["device"]["driver"] = "bitbang-puro"
    with pytest.raises(ConfigError) as excinfo:
        load_config(_write(tmp_path, data))
    assert "device.driver" in str(excinfo.value)
    assert "legacy" in str(excinfo.value)


def test_porta_api_non_valida(tmp_path):
    data = _valid_config()
    data["api"]["port"] = 99999
    with pytest.raises(ConfigError) as excinfo:
        load_config(_write(tmp_path, data))
    assert "api.port" in str(excinfo.value)


def test_yaml_malformato(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("device: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError) as excinfo:
        load_config(path)
    assert "YAML" in str(excinfo.value)


def test_mqtt_disabilitato_campi_broker_non_richiesti(tmp_path):
    data = _valid_config()
    data["mqtt"] = {"enabled": False}
    cfg = load_config(_write(tmp_path, data))
    assert cfg["mqtt"]["enabled"] is False


def test_api_key_segnaposto_genera_warning(tmp_path, caplog):
    data = _valid_config()
    data["api"]["api_key"] = "REPLACE_WITH_A_LONG_RANDOM_SECRET"
    with caplog.at_level("WARNING", logger="smart-thermometer.config"):
        load_config(_write(tmp_path, data))
    assert any("segnaposto" in rec.message for rec in caplog.records)


def test_percorso_via_env_var(monkeypatch, tmp_path):
    path = _write(tmp_path, _valid_config())
    monkeypatch.setenv(ENV_VAR, str(path))
    assert resolve_config_path() == path


def test_percorso_cli_ha_priorita_su_env_var(monkeypatch, tmp_path):
    env_path = _write(tmp_path, _valid_config(), name="env.yaml")
    cli_path = _write(tmp_path, _valid_config(), name="cli.yaml")
    monkeypatch.setenv(ENV_VAR, str(env_path))
    assert resolve_config_path(cli_path=str(cli_path)) == cli_path


def test_nessun_file_trovato(monkeypatch, tmp_path):
    monkeypatch.delenv(ENV_VAR, raising=False)
    monkeypatch.setattr(
        config_module, "DEFAULT_LOCAL_PATH", tmp_path / "inesistente.yaml"
    )
    monkeypatch.setattr(
        config_module, "DEFAULT_PRODUCTION_PATH", tmp_path / "opt-inesistente.yaml"
    )
    with pytest.raises(ConfigError) as excinfo:
        resolve_config_path()
    assert ENV_VAR in str(excinfo.value)


def test_errori_multipli_riportati_tutti(tmp_path):
    data = _valid_config()
    del data["api"]["api_key"]
    del data["device"]["name"]
    with pytest.raises(ConfigError) as excinfo:
        load_config(_write(tmp_path, data))
    messaggio = str(excinfo.value)
    assert "device.name" in messaggio
    assert "api.api_key" in messaggio
