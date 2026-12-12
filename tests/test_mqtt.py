"""Test del MQTT Publisher con client mockato (spec §15: 9, 10, 11)."""

import json

import pytest

import app.mqtt_publisher as publisher_module
from app.mqtt_publisher import MqttPublisher


MQTT_CFG = {
    "enabled": True,
    "host": "broker.test",
    "port": 8883,
    "username": "user",
    "password": "pass",
    "tls": True,
    "ca_certs": None,
    "client_id": "raspberry01",
    "topic_state": "home/sensors/raspberry01/state",
    "topic_availability": "home/sensors/raspberry01/availability",
}


class FakeMqttClient:
    """Doppione minimale di paho.mqtt.client.Client per i test automatici."""

    def __init__(self, callback_api=None, client_id=None, protocol=None,
                 clean_session=True):
        self.client_id = client_id
        self.connected = False
        self.published = []
        self.loop_started = False
        self.username_pw = None
        self.will = None
        self.tls_configured = False
        self.on_connect = None
        self.on_disconnect = None

    def username_pw_set(self, username, password):
        self.username_pw = (username, password)

    def will_set(self, topic, payload=None, qos=0, retain=False):
        self.will = {"topic": topic, "payload": payload, "qos": qos, "retain": retain}

    def tls_set(self, ca_certs=None, cert_reqs=None, tls_version=None):
        self.tls_configured = True

    def reconnect_delay_set(self, min_delay=None, max_delay=None):
        pass

    def connect_async(self, host, port, keepalive=60):
        self.connect_call = (host, port, keepalive)

    def loop_start(self):
        self.loop_started = True

    def loop_stop(self):
        self.loop_started = False

    def is_connected(self):
        return self.connected

    def publish(self, topic, payload=None, qos=0, retain=False):
        self.published.append(
            {"topic": topic, "payload": payload, "qos": qos, "retain": retain}
        )

        class Info:
            rc = publisher_module.mqtt.MQTT_ERR_SUCCESS

        return Info()

    def disconnect(self):
        self.connected = False


@pytest.fixture(autouse=True)
def fake_paho(monkeypatch):
    monkeypatch.setattr(publisher_module.mqtt, "Client", FakeMqttClient)


def _make_publisher():
    return MqttPublisher(dict(MQTT_CFG))


def _connect(pub):
    """Simula il callback on_connect del network loop di paho."""
    pub.client.connected = True
    pub.client.on_connect(pub.client, None, None, 0, None)


def test_configurazione_client_lwt_tls_auth():
    """Spec §7.3: client id stabile, LWT, TLS, credenziali."""
    pub = _make_publisher()
    client = pub.client
    assert client.client_id == "raspberry01"
    assert client.username_pw == ("user", "pass")
    assert client.will == {
        "topic": "home/sensors/raspberry01/availability",
        "payload": "offline",
        "qos": 0,
        "retain": True,
    }
    assert client.tls_configured is True


def test_broker_non_disponibile_nessuna_coda():
    """Spec §15.9 e §7.4: broker irraggiungibile → publish fallisce senza accodare."""
    pub = _make_publisher()
    pub.start()
    assert pub.publish("2026-12-12T14:00:00+00:00", 21.0, 54.0) is False
    state_messages = [
        m for m in pub.client.published if m["topic"] == MQTT_CFG["topic_state"]
    ]
    assert state_messages == []


def test_publish_payload_corretto():
    pub = _make_publisher()
    pub.start()
    _connect(pub)
    ts = "2026-12-12T14:30:00+00:00"
    assert pub.publish(ts, 21.5, 54.0) is True
    msg = pub.client.published[-1]
    assert msg["topic"] == MQTT_CFG["topic_state"]
    assert msg["qos"] == 0
    assert msg["retain"] is True
    assert json.loads(msg["payload"]) == {
        "timestamp": ts,
        "temperature": 21.5,
        "humidity": 54.0,
    }


def test_ripristino_connessione_senza_trasmissioni_arretrate():
    """Spec §15.10, §15.11: alla riconnessione solo i valori correnti, mai lo storico."""
    pub = _make_publisher()
    pub.start()
    # Offline: due misurazioni non vengono trasmesse né accodate.
    assert pub.publish("2026-12-12T14:00:00+00:00", 21.0, 53.0) is False
    assert pub.publish("2026-12-12T14:01:00+00:00", 21.1, 53.5) is False
    # Connessione ripristinata: il loop paho invoca on_connect.
    _connect(pub)
    availability = [
        m for m in pub.client.published if m["topic"] == MQTT_CFG["topic_availability"]
    ]
    assert availability == [
        {
            "topic": MQTT_CFG["topic_availability"],
            "payload": "online",
            "qos": 0,
            "retain": True,
        }
    ]
    # Solo la misurazione corrente viene pubblicata, non le precedenti.
    assert pub.publish("2026-12-12T14:02:00+00:00", 21.2, 54.0) is True
    state_messages = [
        m for m in pub.client.published if m["topic"] == MQTT_CFG["topic_state"]
    ]
    assert len(state_messages) == 1
    assert json.loads(state_messages[0]["payload"])["timestamp"] == "2026-12-12T14:02:00+00:00"


def test_stop_pubblica_offline():
    pub = _make_publisher()
    pub.start()
    _connect(pub)
    pub.stop()
    last = pub.client.published[-1]
    assert last["topic"] == MQTT_CFG["topic_availability"]
    assert last["payload"] == "offline"
    assert last["retain"] is True


def test_mqtt_disabilitato():
    pub = MqttPublisher(dict(MQTT_CFG, enabled=False))
    assert pub.client is None
    pub.start()  # nessuna eccezione
    assert pub.publish("2026-12-12T14:00:00+00:00", 21.0, 54.0) is False
    pub.stop()
