"""OpenF1's documented authenticated MQTT transport with a bounded input queue."""
import json
import queue
import ssl
import paho.mqtt.client as mqtt


class OpenF1Push:
    TOPICS = ("sessions", "drivers", "position", "intervals", "car_data", "location", "laps", "stints", "weather", "race_control")

    def __init__(self, auth, factory=None):
        auth._authenticate()
        self.token = auth.token
        self.connected = False
        self.denied = False
        self.dropped = False
        self.messages = queue.Queue(maxsize=4096)
        self.client = (factory or mqtt.Client)(mqtt.CallbackAPIVersion.VERSION2)
        self.client.connect_timeout = 5
        self.client.username_pw_set(auth.username or "replay-studio", auth.token)
        self.client.tls_set(cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS_CLIENT)
        self.client.reconnect_delay_set(min_delay=2, max_delay=60)
        self.client.on_connect = self._connect
        self.client.on_disconnect = self._disconnect
        self.client.on_message = self._message
        self.client.connect_async("mqtt.openf1.org", 8883, 30)
        self.client.loop_start()

    def _connect(self, client, userdata, flags, reason_code, properties):
        self.connected = not reason_code.is_failure
        self.denied = reason_code.is_failure
        if self.connected:
            client.subscribe([("v1/" + topic, 0) for topic in self.TOPICS])

    def _disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False

    def _message(self, client, userdata, message):
        endpoint = message.topic.removeprefix("v1/")
        if endpoint not in self.TOPICS:
            return
        try:
            data = json.loads(message.payload)
            rows = data if isinstance(data, list) else [data]
            if not all(isinstance(row, dict) for row in rows):
                return
            self.messages.put_nowait((endpoint, rows))
        except (ValueError, TypeError, queue.Full):
            self.dropped = True

    def drain(self):
        for _ in range(4096):
            try:
                yield self.messages.get_nowait()
            except queue.Empty:
                return

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()
        self.connected = False
