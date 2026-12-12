"""Sensor Manager — lettura DHT11 (spec §5).

Due driver supportati:
- "circuitpython" (default): adafruit-circuitpython-dht, stack moderno;
- "legacy": Adafruit_Python_DHT, libreria C storica con accesso diretto ai
  registri GPIO. Sul Raspberry Pi 2 la stack CircuitPython/gpiod non sempre
  riesce a leggere gli impulsi del DHT11 in tempo utile (errore tipico:
  "A full buffer was not returned"): la libreria legacy è più affidabile.

Se il driver attivo esaurisce i retry e l'altro driver è installato, si
passa automaticamente all'altro driver (fallback).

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

try:
    import Adafruit_DHT as _legacy_dht

    _LEGACY_DRIVER_AVAILABLE = True
except ImportError:  # libreria legacy opzionale (Adafruit_Python_DHT)
    _LEGACY_DRIVER_AVAILABLE = False

log = logging.getLogger("smart-thermometer.sensor")

# Il DHT11 richiede almeno ~2 s tra le letture (specifiche produttore, spec §5).
MIN_RETRY_DELAY_SECONDS = 2.0

VALID_DRIVERS = ("circuitpython", "legacy")


class DHT11Sensor:
    """Lettura DHT11 con retry, validazione e doppio driver (spec §5)."""

    def __init__(self, gpio_pin: str, driver: str = "circuitpython"):
        if driver not in VALID_DRIVERS:
            raise ValueError(
                f"Driver non valido: {driver!r} "
                f"(valori ammessi: {', '.join(VALID_DRIVERS)})"
            )
        self._gpio_pin = gpio_pin
        # "D4" → 4: il driver legacy usa il numero GPIO BCM.
        self._bcm_pin = int(str(gpio_pin)[1:])
        self._configured_driver = driver
        self.device = None
        self._activate(driver)

    def _activate(self, driver: str):
        """Attiva il driver richiesto; solleva RuntimeError se non installato."""
        if driver == "legacy":
            if not _LEGACY_DRIVER_AVAILABLE:
                raise RuntimeError(
                    "Libreria legacy Adafruit_DHT non installata: installare "
                    "Adafruit_Python_DHT nel venv (vedere README)."
                )
            if self.device is not None:
                self.close()
            self._driver = "legacy"
        else:
            if not _DRIVER_AVAILABLE:
                raise RuntimeError(
                    "Librerie hardware non disponibili (board/adafruit_dht): "
                    "installare i requisiti sul Raspberry Pi."
                )
            # use_pulseio=False è il percorso normalmente usato su Linux/Raspberry Pi.
            self.device = adafruit_dht.DHT11(
                getattr(board, self._gpio_pin), use_pulseio=False
            )
            self._driver = "circuitpython"

    def _read_once(self):
        """Una singola lettura con validazione (spec §5); mai valori inventati."""
        if self._driver == "legacy":
            humidity, temperature = _legacy_dht.read(_legacy_dht.DHT11, self._bcm_pin)
        else:
            temperature = self.device.temperature
            humidity = self.device.humidity
        if temperature is None or humidity is None:
            raise RuntimeError("Il sensore non ha restituito entrambi i valori")
        temperature = float(temperature)
        humidity = float(humidity)
        # Intervallo di validazione più ampio del range fisico del DHT11
        # (0-50 °C, 20-80% RH): tollera letture marginali fuori specifica.
        if not (-10 <= temperature <= 60):
            raise ValueError(f"Temperatura fuori intervallo: {temperature}")
        if not (0 <= humidity <= 100):
            raise ValueError(f"Umidità fuori intervallo: {humidity}")
        return temperature, humidity

    def _read_loop(self, retries: int, retry_delay: float):
        last_error = None
        for attempt in range(retries):
            try:
                return self._read_once()
            except (RuntimeError, ValueError) as exc:
                last_error = exc
                log.warning("Tentativo %s/%s fallito: %s", attempt + 1, retries, exc)
                if attempt < retries - 1:
                    time.sleep(retry_delay)
        raise RuntimeError(
            f"Lettura DHT11 fallita dopo {retries} tentativi: {last_error}"
        )

    def read(self, retries: int = 3, retry_delay: float = 2.0):
        retry_delay = max(float(retry_delay), MIN_RETRY_DELAY_SECONDS)
        try:
            return self._read_loop(retries, retry_delay)
        except RuntimeError as primary_error:
            # Fallback: se l'altro driver è installato, tenta il recupero
            # (il cambio permane finché il nuovo driver funziona).
            other = "legacy" if self._driver == "circuitpython" else "circuitpython"
            available = (
                _LEGACY_DRIVER_AVAILABLE if other == "legacy" else _DRIVER_AVAILABLE
            )
            if not available:
                raise
            log.warning(
                "Driver '%s' senza risposta (%s): passaggio al driver '%s'",
                self._driver,
                primary_error,
                other,
            )
            self._activate(other)
            try:
                return self._read_loop(retries, retry_delay)
            except RuntimeError as fallback_error:
                # Ripristina il driver configurato per il prossimo ciclo.
                self._activate(self._configured_driver)
                raise RuntimeError(
                    f"Lettura DHT11 fallita con entrambi i driver: {fallback_error}"
                ) from primary_error

    def close(self):
        if self.device is not None:
            try:
                self.device.exit()
            except Exception:
                pass
            self.device = None

