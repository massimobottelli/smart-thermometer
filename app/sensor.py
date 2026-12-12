import time
import board
import adafruit_dht

class DHT11Sensor:
    def __init__(self, gpio_pin: str):
        pin = getattr(board, gpio_pin)
        # use_pulseio=False è il percorso normalmente usato su Linux/Raspberry Pi.
        self.device = adafruit_dht.DHT11(pin, use_pulseio=False)

    def read(self, retries: int = 3, retry_delay: float = 2.0):
        last_error = None
        for attempt in range(retries):
            try:
                temperature = self.device.temperature
                humidity = self.device.humidity
                if temperature is None or humidity is None:
                    raise RuntimeError("Il sensore non ha restituito entrambi i valori")
                if not (-10 <= float(temperature) <= 60):
                    raise ValueError(f"Temperatura fuori intervallo: {temperature}")
                if not (0 <= float(humidity) <= 100):
                    raise ValueError(f"Umidità fuori intervallo: {humidity}")
                return float(temperature), float(humidity)
            except (RuntimeError, ValueError) as exc:
                last_error = exc
                if attempt < retries - 1:
                    time.sleep(retry_delay)
        raise RuntimeError(f"Lettura DHT11 fallita dopo {retries} tentativi: {last_error}")

    def close(self):
        try:
            self.device.exit()
        except Exception:
            pass
