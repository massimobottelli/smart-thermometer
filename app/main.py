import logging
import signal
import sys
import time
from datetime import datetime, timezone

from app.common import ConfigError, load_config
from app.database import Database
from app.sensor import DHT11Sensor
from app.mqtt_publisher import MqttPublisher

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("smart-thermometer")
running = True

def stop_handler(signum, frame):
    global running
    running = False

def main():
    global running
    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)

    try:
        cfg = load_config()
    except ConfigError as exc:
        log.error("Configurazione non valida: %s", exc)
        sys.exit(1)

    db = Database(cfg["database"]["path"])
    sensor = DHT11Sensor(
        cfg["device"]["gpio_pin"],
        driver=cfg["device"].get("driver", "circuitpython"),
    )
    mqtt_pub = MqttPublisher(cfg["mqtt"])
    mqtt_pub.start()

    interval = max(10, int(cfg["sampling"]["interval_seconds"]))
    retries = int(cfg["sampling"].get("sensor_retries", 3))
    retry_delay = float(cfg["sampling"].get("retry_delay_seconds", 2))

    log.info("Avvio acquisizione: intervallo=%s secondi", interval)
    next_run = time.monotonic()

    try:
        while running:
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            try:
                temperature, humidity = sensor.read(retries, retry_delay)
                row_id = db.insert(now, temperature, humidity)
                sent = mqtt_pub.publish(now, temperature, humidity)
                log.info(
                    "Misura id=%s temp=%.1f°C umidita=%.1f%% mqtt=%s",
                    row_id, temperature, humidity, "inviato" if sent else "non disponibile",
                )
            except Exception:
                # Se la lettura fallisce, non si inventano dati e non si scrive nel DB.
                log.exception("Ciclo di acquisizione fallito")

            next_run += interval
            delay = next_run - time.monotonic()
            if delay < 0:
                log.warning("Ciclo in ritardo di %.1f secondi", -delay)
                next_run = time.monotonic()
                delay = 0
            while running and delay > 0:
                sleep_for = min(delay, 1.0)
                time.sleep(sleep_for)
                delay -= sleep_for
    finally:
        mqtt_pub.stop()
        sensor.close()
        log.info("Servizio arrestato")

if __name__ == "__main__":
    main()
