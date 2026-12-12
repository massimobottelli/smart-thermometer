"""Test del Sensor Manager con driver mockato (spec §15.8 — nessun hardware richiesto)."""

import importlib
import sys
import types

import pytest


def _make_fake_driver(temperature=21.0, humidity=54.0, fail=False):
    fake_board = types.ModuleType("board")
    fake_board.D4 = "pin-D4"

    class FakeDHT11:
        def __init__(self, pin, use_pulseio=False):
            self.pin = pin
            self.use_pulseio = use_pulseio
            self.read_calls = 0

        @property
        def temperature(self):
            self.read_calls += 1
            if fail:
                raise RuntimeError("Checksum error")
            return temperature

        @property
        def humidity(self):
            if fail:
                raise RuntimeError("Checksum error")
            return humidity

        def exit(self):
            pass

    fake_dht = types.ModuleType("adafruit_dht")
    fake_dht.DHT11 = FakeDHT11
    return fake_board, fake_dht


def _reload_sensor(monkeypatch, fake_board, fake_dht):
    """Ricarica app.sensor con i moduli driver finti installati in sys.modules."""
    monkeypatch.setitem(sys.modules, "board", fake_board)
    monkeypatch.setitem(sys.modules, "adafruit_dht", fake_dht)
    import app.sensor as sensor_module
    return importlib.reload(sensor_module)


def test_lettura_valida(monkeypatch):
    board, dht = _make_fake_driver(temperature=21.0, humidity=54.0)
    sensor = _reload_sensor(monkeypatch, board, dht)
    s = sensor.DHT11Sensor("D4")
    assert s.read(retries=3, retry_delay=0) == (21.0, 54.0)
    s.close()


def test_valori_fuori_range_rifiutati(monkeypatch):
    board, dht = _make_fake_driver(temperature=70.0, humidity=54.0)
    sensor = _reload_sensor(monkeypatch, board, dht)
    monkeypatch.setattr(sensor.time, "sleep", lambda s: None)
    s = sensor.DHT11Sensor("D4")
    with pytest.raises(RuntimeError):
        s.read(retries=2, retry_delay=0)


def test_sensore_non_disponibile_nessun_dato_inventato(monkeypatch):
    """Spec §15.8 e §5: letture fallite → errore, mai valori inventati."""
    board, dht = _make_fake_driver(fail=True)
    sensor = _reload_sensor(monkeypatch, board, dht)
    sleeps = []
    monkeypatch.setattr(sensor.time, "sleep", sleeps.append)
    s = sensor.DHT11Sensor("D4")
    with pytest.raises(RuntimeError) as excinfo:
        s.read(retries=3, retry_delay=2.0)
    assert "3 tentativi" in str(excinfo.value)
    assert s.device.read_calls == 3  # un tentativo per retry configurato
    assert sleeps == [2.0, 2.0]  # pausa tra i tentativi, non dopo l'ultimo
    s.close()


def test_valore_nullo_rifiutato(monkeypatch):
    board, dht = _make_fake_driver(temperature=None, humidity=54.0)
    sensor = _reload_sensor(monkeypatch, board, dht)
    monkeypatch.setattr(sensor.time, "sleep", lambda s: None)
    s = sensor.DHT11Sensor("D4")
    with pytest.raises(RuntimeError):
        s.read(retries=2, retry_delay=0)


def test_driver_hardware_assente(monkeypatch):
    """Ambiente senza board/adafruit_dht: errore chiaro, niente import fallito."""
    monkeypatch.delitem(sys.modules, "board", raising=False)
    monkeypatch.delitem(sys.modules, "adafruit_dht", raising=False)
    import app.sensor as sensor_module
    sensor = importlib.reload(sensor_module)
    assert sensor._DRIVER_AVAILABLE is False
    with pytest.raises(RuntimeError):
        sensor.DHT11Sensor("D4")
