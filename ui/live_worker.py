from PyQt6.QtCore import QThread, pyqtSignal
from core.live_state import LiveState
from services.live_service import LivePoller, LiveFeedError
from services.live_push import OpenF1Push
from time import monotonic
from core.direct_live_state import DirectLiveState
from services.direct_live_service import DirectLiveClient


class LiveWorker(QThread):
    snapshot_ready = pyqtSignal(object)
    status_changed = pyqtSignal(str)

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client

    def run(self):
        poller, state, failures = LivePoller(self.client), LiveState(), 0
        push = None
        next_poll = 0
        try:
            while not self.isInterruptionRequested():
                delay = .25
                try:
                    if push is None or push.token != self.client.token or monotonic() >= self.client.expires:
                        if push:
                            push.close()
                        try:
                            push = OpenF1Push(self.client)
                        except (OSError, RuntimeError):
                            push = None
                    endpoint = "idle"
                    # REST bootstraps current state and remains a fallback when
                    # MQTT is unavailable. Never exceed one poll per 1.3 seconds.
                    bootstrap = any(name not in poller.due for name in poller.PERIODS)
                    if monotonic() >= next_poll and (push is None or not push.connected or bootstrap
                                                     or monotonic()-poller.checked_at >= 60):
                        try:
                            endpoint, rows = poller.step()
                            state.ingest(endpoint, rows)
                            next_poll = monotonic() + 1.3
                        except LiveFeedError as error:
                            if error.fatal or not (push and push.connected):
                                raise
                            # A REST bootstrap outage must not stop pushed updates.
                            next_poll = monotonic() + error.retry_after
                    if push:
                        for topic, rows in push.drain():
                            state.ingest(topic, rows)
                        if push.dropped:
                            poller.due.clear()
                            push.dropped = False
                    snapshot = state.snapshot()
                    self.snapshot_ready.emit(snapshot)
                    mode = "MQTT" if push and push.connected else "REST fallback"
                    self.status_changed.emit("Waiting for an active session" if endpoint == "waiting" else f"Connected ({mode}) / " + snapshot["phase"])
                    failures = 0
                except LiveFeedError as error:
                    self.status_changed.emit(str(error))
                    self.snapshot_ready.emit(state.snapshot())
                    if error.fatal:
                        return
                    failures += 1
                    delay = max(error.retry_after, min(60, 2 ** min(failures, 6)))
                except Exception:
                    self.status_changed.emit("Feed format unavailable; reconnecting")
                    failures += 1
                    delay = min(60, 2 ** min(failures, 6))
                for _ in range(max(1, int(delay * 10))):
                    if self.isInterruptionRequested():
                        return
                    self.msleep(100)
        finally:
            if push:
                push.close()
            self.client.close()


class DirectLiveWorker(QThread):
    snapshot_ready = pyqtSignal(object)
    status_changed = pyqtSignal(str)

    def run(self):
        client, state, failures = None, DirectLiveState(), 0
        try:
            while not self.isInterruptionRequested():
                try:
                    if client is None:
                        self.status_changed.emit("Connecting to F1 direct / no credentials")
                        client = DirectLiveClient()
                        client.start()
                        state = DirectLiveState()
                    try:
                        messages = client.receive(timeout=.5)
                    except TimeoutError:
                        messages = []
                    for topic, payload, timestamp, initial in client.events(messages):
                        state.ingest(topic, payload, timestamp, initial)
                    snapshot = state.snapshot()
                    self.snapshot_ready.emit(snapshot)
                    self.status_changed.emit("Connected (F1 direct) / " + snapshot["phase"])
                    failures = 0
                except Exception as error:
                    if client:
                        client.close()
                        client = None
                    self.snapshot_ready.emit(state.snapshot())
                    if isinstance(error, LiveFeedError) and error.fatal:
                        self.status_changed.emit(str(error))
                        return
                    self.status_changed.emit("Direct feed interrupted / retrying")
                    failures += 1
                    for _ in range(min(60, 2**min(failures, 6))*10):
                        if self.isInterruptionRequested():
                            return
                        self.msleep(100)
        finally:
            if client:
                client.close()
