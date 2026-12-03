"""Public, unauthenticated F1 SignalR Core connection; no access-denial workaround."""
import json
from urllib.parse import quote
import requests
from websockets.sync.client import connect
from websockets.exceptions import InvalidStatus
from services.live_service import LiveFeedError


class DirectLiveClient:
    TOPICS = ("Heartbeat", "SessionInfo", "SessionStatus", "DriverList", "TimingData", "TimingAppData",
              "TrackStatus", "WeatherData", "RaceControlMessages", "CarData.z", "Position.z")

    def __init__(self):
        self.http = requests.Session()
        self.socket = None
        self.buffer = ""

    def start(self):
        response = self.http.post("https://livetiming.formula1.com/signalrcore/negotiate",
                                  params={"negotiateVersion": 1}, timeout=(3, 5))
        if response.status_code in (401, 403):
            raise LiveFeedError("Direct feed requires authentication; free access is unavailable", fatal=True)
        response.raise_for_status()
        token = response.json()["connectionToken"]
        cookies = "; ".join(f"{key}={value}" for key, value in self.http.cookies.items())
        try:
            self.socket = connect("wss://livetiming.formula1.com/signalrcore?id=" + quote(token, safe=""),
                                  additional_headers={"Cookie": cookies} if cookies else {},
                                  open_timeout=5, close_timeout=2, max_size=2**21)
        except InvalidStatus as error:
            if error.response.status_code in (401, 403):
                raise LiveFeedError("Direct feed requires authentication; free access is unavailable", fatal=True) from None
            raise
        self._send({"protocol": "json", "version": 1})
        messages = self.receive(timeout=5)
        for message in messages:
            if message.get("error"):
                raise LiveFeedError("Direct feed handshake denied; free access is unavailable", fatal=True)
        self._send({"type": 1, "invocationId": "1", "target": "Subscribe", "arguments": [list(self.TOPICS)]})

    def _send(self, value):
        self.socket.send(json.dumps(value) + "\x1e")

    def receive(self, timeout=1):
        raw = self.socket.recv(timeout=timeout)
        self.buffer += raw.decode() if isinstance(raw, bytes) else raw
        if len(self.buffer) > 2**21:
            raise ValueError("Oversized direct feed message")
        parts = self.buffer.split("\x1e")
        self.buffer = parts.pop()
        return [json.loads(part) for part in parts if part]

    @staticmethod
    def events(messages):
        for message in messages:
            if message.get("error"):
                raise LiveFeedError("Direct feed subscription denied; free access is unavailable", fatal=True)
            if message.get("type") == 3 and isinstance(message.get("result"), dict):
                result = message["result"]
                # Session metadata must precede all other topic snapshots.
                ordered = sorted(result, key=lambda topic: topic != "SessionInfo")
                for topic in ordered:
                    yield topic, result[topic], None, True
            elif message.get("type") == 1 and str(message.get("target", "")).lower() == "feed":
                args = message.get("arguments", [])
                if len(args) >= 2:
                    yield args[0], args[1], args[2] if len(args) > 2 else None, False
            elif message.get("type") == 7:
                raise LiveFeedError("Direct feed closed the connection")

    def close(self):
        if self.socket:
            self.socket.close()
            self.socket = None
        self.http.close()
