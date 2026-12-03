"""Authenticated OpenF1 polling with bounded requests and in-memory credentials."""
from datetime import datetime, timezone, timedelta
from time import monotonic
import requests


class LiveFeedError(Exception):
    def __init__(self, message, retry_after=5, fatal=False):
        super().__init__(message)
        self.retry_after, self.fatal = retry_after, fatal


class OpenF1Client:
    def __init__(self, username="", password="", token="", transport=None):
        self.username, self.password, self.token = username, password, token
        self.transport = transport or requests.Session()
        self.expires = monotonic() + 3300 if token else 0

    def _authenticate(self):
        if self.token and monotonic() < self.expires:
            return
        if not self.username or not self.password:
            raise LiveFeedError("Enter OpenF1 credentials or set OPENF1_TOKEN. Live access requires sponsor membership.", fatal=True)
        response = self.transport.post("https://api.openf1.org/token", data={"username": self.username, "password": self.password}, timeout=(3, 5))
        self._check(response)
        try:
            self.token = response.json()["access_token"]
        except (ValueError, KeyError, TypeError):
            raise LiveFeedError("OpenF1 returned an invalid authentication response", fatal=True) from None
        self.expires = monotonic() + 3300

    @staticmethod
    def _check(response):
        if response.status_code in (401, 403):
            raise LiveFeedError("OpenF1 access denied. Check credentials and active live-data membership.", fatal=True)
        if response.status_code == 429:
            try:
                delay = max(5, min(120, float(response.headers.get("Retry-After", 30))))
            except ValueError:
                delay = 30
            raise LiveFeedError("OpenF1 rate limit reached; waiting before retry", retry_after=delay)
        if response.status_code >= 400:
            raise LiveFeedError(f"OpenF1 temporarily unavailable (HTTP {response.status_code})")

    def get(self, endpoint, filters):
        try:
            self._authenticate()
            response = self.transport.get("https://api.openf1.org/v1/" + endpoint, params=filters,
                                          headers={"Authorization": "Bearer " + self.token}, timeout=(3, 5))
            if response.status_code == 401 and self.username and self.password:
                self.token = ""
                self._authenticate()
                response = self.transport.get("https://api.openf1.org/v1/" + endpoint, params=filters,
                                              headers={"Authorization": "Bearer " + self.token}, timeout=(3, 5))
            if response.status_code == 404:
                return []  # OpenF1 uses 404 when a valid filtered query has no rows.
            self._check(response)
            data = response.json()
            if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
                raise LiveFeedError("OpenF1 returned an unexpected data format")
            return data
        except (requests.RequestException, ValueError):
            # Do not surface exception URLs, server bodies, passwords or tokens.
            raise LiveFeedError("Connection interrupted; retrying OpenF1") from None

    def close(self):
        self.transport.close()
        self.password = self.token = ""


class LivePoller:
    """One request per tick; endpoint cursors advance only after successful reads."""
    PERIODS = {"position": 5.2, "car_data": 5.2, "location": 5.2, "intervals": 10.4,
               "race_control": 15, "laps": 20, "stints": 30, "weather": 60, "drivers": 60}

    def __init__(self, client):
        self.client = client
        self.session = None
        self.checked_at = -float("inf")
        self.due, self.cursors = {}, {}

    def step(self, now=None, wall=None):
        now = monotonic() if now is None else now
        wall = datetime.now(timezone.utc) if wall is None else wall
        if now - self.checked_at >= 60 or self.session is None:
            sessions = self.client.get("sessions", {"session_key": "latest"})
            self.checked_at = now
            if not sessions:
                return "sessions", []
            session = sessions[-1]
            if self.session is None or session.get("session_key") != self.session.get("session_key"):
                self.due, self.cursors = {}, {}
            self.session = session
            return "sessions", [session]
        end = datetime.fromisoformat(self.session["date_end"].replace("Z", "+00:00"))
        start = datetime.fromisoformat(self.session["date_start"].replace("Z", "+00:00"))
        if not start - timedelta(minutes=30) <= wall <= end + timedelta(minutes=30):
            return "waiting", []
        endpoint = min(self.PERIODS, key=lambda name: self.due.get(name, -float("inf")))
        if self.due.get(endpoint, 0) > now:
            return "idle", []
        filters = {"session_key": self.session["session_key"]}
        if endpoint in {"car_data", "location", "intervals"} or (endpoint in {"position", "race_control", "weather"} and endpoint in self.cursors):
            since = self.cursors.get(endpoint, wall - timedelta(seconds=30)) - timedelta(seconds=5)
            # requests inserts '='; key 'date>' produces the documented date>=value.
            filters["date>"] = since.isoformat()
        rows = self.client.get(endpoint, filters)
        self.due[endpoint] = now + self.PERIODS[endpoint]
        dates = [datetime.fromisoformat(row["date"].replace("Z", "+00:00")) for row in rows if row.get("date")]
        if dates:
            self.cursors[endpoint] = max(dates)
        return endpoint, rows
