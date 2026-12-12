import json
import logging
import ssl
import paho.mqtt.client as mqtt

log = logging.getLogger(__name__)

class MqttPublisher:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.client = None
        if not cfg.get("enabled", True):
            return

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=cfg["client_id"],
            protocol=mqtt.MQTTv311,
            clean_session=True,
        )
        self.client.username_pw_set(cfg["username"], cfg["password"])
        self.client.will_set(
            cfg["topic_availability"], payload="offline", qos=0, retain=True
        )

        if cfg.get("tls", True):
            self.client.tls_set(
                ca_certs=cfg.get("ca_certs"),
                cert_reqs=ssl.CERT_REQUIRED,
                tls_version=ssl.PROTOCOL_TLS_CLIENT,
            )

        self.client.reconnect_delay_set(min_delay=2, max_delay=60)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            log.info("Connesso al broker MQTT")
            client.publish(self.cfg["topic_availability"], "online", qos=0, retain=True)
        else:
            log.warning("Connessione MQTT rifiutata: %s", reason_code)

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        log.warning("Disconnessione MQTT: %s", reason_code)

    def start(self):
        if not self.client:
            return
        self.client.connect_async(
            self.cfg["host"], int(self.cfg["port"]), keepalive=30
        )
        self.client.loop_start()

    def publish(self, timestamp: str, temperature: float, humidity: float):
        # NOTA (spec §7.4): is_connected() riflette l'ultimo stato noto del
        # network loop e può essere non aggiornato; con QoS 0 l'esito resta
        # best-effort e comunque non viene mai creata una coda di messaggi.
        if not self.client or not self.client.is_connected():
            return False

        payload = json.dumps({
            "timestamp": timestamp,
            "temperature": temperature,
            "humidity": humidity,
        }, separators=(",", ":"))

        # QoS 0: best effort, nessuna coda applicativa di letture arretrate.
        info = self.client.publish(
            self.cfg["topic_state"], payload=payload, qos=0, retain=True
        )
        return info.rc == mqtt.MQTT_ERR_SUCCESS

    def stop(self):
        if self.client:
            try:
                if self.client.is_connected():
                    self.client.publish(
                        self.cfg["topic_availability"], "offline", qos=0, retain=True
                    )
                    self.client.disconnect()
            finally:
                self.client.loop_stop()
