"""Sensor Manager — lettura DHT11 (spec §5).

Le letture fallite dopo tutti i retry non producono valori inventati:
il chiamante salta il ciclo corrente (nessun salvataggio, nessun MQTT).
"""

import logging
import time

try:
    import adafruit_dht
    import board

    _DRIVER_AVAILABLE = True
except ImportError:  # ambiente di sviluppo: le librerie esistono solo sul Pi
    _DRIVER_AVAILABLE = False

log = logging.getLogger("smart-thermometer.sensor")

# Il DHT11 richiede almeno ~2 s tra le letture (specifiche produttore, spec §5).
MIN_RETRY_DELAY_SECONDS = 2.0


class DHT11Sensor:
    """Wrapper del driver adafruit-circuitpython-dht con retry e validazione."""

    def __init__(self, gpio_pin: str):
        if not _DRIVER_AVAILABLE:
            raise RuntimeError(
                "Librerie hardware non disponibili (board/adafruit_dht): "
                "installare i requisiti sul Raspberry Pi."
            )
        pin = getattr(board, gpio_pin)
        # use_pulseio=False è il percorso normalmente usato su Linux/Raspberry Pi.
        self.device = adafruit_dht.DHT11(pin, use_pulseio=False)

    def read(self, retries: int = 3, retry_delay: float = 2.0):
        retry_delay = max(float(retry_delay), MIN_RETRY_DELAY_SECONDS)
        last_error = None
        for attempt in range(retries):
            try:
                temperature = self.device.temperature
                humidity = self.device.humidity
                if temperature is None or humidity is None:
                    raise RuntimeError("Il sensore non ha restituito entrambi i valori")
                # Intervallo di validazione più ampio del range fisico del DHT11
                # (0-50 °C, 20-80% RH): tollera letture marginali fuori specifica.
                if not (-10 <= float(temperature) <= 60):
                    raise ValueError(f"Temperatura fuori intervallo: {temperature}")
                if not (0 <= float(humidity) <= 100):
                    raise ValueError(f"Umidità fuori intervallo: {humidity}")
                return float(temperature), float(humidity)
            except (RuntimeError, ValueError) as exc:
                last_error = exc
                log.warning("Tentativo %s/%s fallito: %s", attempt + 1, retries, exc)
                if attempt < retries - 1:
                    time.sleep(retry_delay)
        raise RuntimeError(f"Lettura DHT11 fallita dopo {retries} tentativi: {last_error}")

    def close(self):
        try:
            self.device.exit()
        except Exception:
            pass

