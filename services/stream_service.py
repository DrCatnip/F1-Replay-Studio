"""Opt-in, localhost-only newline JSON telemetry stream."""
from __future__ import annotations
import json
import math
import queue
import socketserver
import threading
import numpy as np
import pandas as pd


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if value is None or value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, pd.Timedelta):
        return value.total_seconds()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


class TelemetryStream:
    def __init__(self, port=9876):
        self._lock = threading.Lock()
        self._clients = set()
        self._closed = threading.Event()
        self._latest = None
        owner = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                messages = queue.Queue(maxsize=1)
                self.request.settimeout(2)
                with owner._lock:
                    owner._clients.add(messages)
                    if owner._latest is not None:
                        messages.put_nowait(owner._latest)
                try:
                    while not owner._closed.is_set():
                        try:
                            self.request.sendall(messages.get(timeout=.2))
                        except queue.Empty:
                            continue
                except (OSError, TimeoutError):
                    pass
                finally:
                    with owner._lock:
                        owner._clients.discard(messages)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.server = Server(("127.0.0.1", port), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .1}, daemon=True)
        self.thread.start()

    def publish(self, snapshot):
        message = (json.dumps(json_safe(snapshot), allow_nan=False, separators=(",", ":")) + "\n").encode()
        with self._lock:
            self._latest = message
            for client in self._clients:
                try:
                    client.get_nowait()
                except queue.Empty:
                    pass
                try:
                    client.put_nowait(message)
                except queue.Full:
                    pass

    def close(self):
        self._closed.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
