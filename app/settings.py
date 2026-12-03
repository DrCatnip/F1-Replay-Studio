from dataclasses import dataclass
import os
import json
from pathlib import Path
from dataclasses import asdict, field

from app.constants import CACHE_FOLDER, DEFAULT_EVENT, DEFAULT_SESSION, DEFAULT_YEAR


@dataclass(frozen=True)
class SessionSettings:
    year: int = DEFAULT_YEAR
    event: str = DEFAULT_EVENT
    session_type: str = DEFAULT_SESSION


@dataclass(frozen=True)
class ApplicationSettings:
    cache_folder: str = os.environ.get("F1_REPLAY_CACHE", CACHE_FOLDER)
    default_session: SessionSettings = SessionSettings()
    debug_performance: bool = os.environ.get("F1_REPLAY_DEBUG_PERFORMANCE", "").lower() in {"1", "true", "yes"}


@dataclass
class Preferences:
    cache_folder: str = CACHE_FOLDER
    export_folder: str = "exports"
    speed: float = 1.0
    show_names: bool = True
    show_timeline: bool = True
    show_drs: bool = False
    follow_driver: bool = False
    tab: int = 0
    stream_port: int = 9876
    window_size: list = field(default_factory=lambda: [1500, 920])
    last_session: dict = field(default_factory=dict)
    drivers: dict = field(default_factory=dict)


class PreferencesStore:
    """Versioned local preferences; malformed files fall back to defaults."""

    def __init__(self, path=None, enabled=True):
        self.path = Path(path or os.environ.get("F1_REPLAY_SETTINGS", "cache/preferences.json"))
        self.enabled = enabled
        self.value = Preferences()
        if enabled:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if raw.get("version") == 1:
                    data = raw.get("preferences", {})
                    for name in ("cache_folder", "export_folder"):
                        if isinstance(data.get(name), str) and data[name].strip():
                            setattr(self.value, name, data[name])
                    for name in ("show_names", "show_timeline", "show_drs", "follow_driver"):
                        if isinstance(data.get(name), bool):
                            setattr(self.value, name, data[name])
                    if type(data.get("speed")) in (int, float) and data["speed"] in (.5, 1, 2, 4):
                        self.value.speed = data["speed"]
                    for name, low, high in (("tab", 0, 4), ("stream_port", 1, 65535)):
                        if type(data.get(name)) is int and low <= data[name] <= high:
                            setattr(self.value, name, data[name])
                    size = data.get("window_size")
                    if isinstance(size, list) and len(size) == 2 and all(type(n) is int for n in size):
                        self.value.window_size = [max(1240, min(3840, size[0])), max(820, min(2160, size[1]))]
                    session = data.get("last_session", {})
                    if (isinstance(session, dict) and type(session.get("year")) is int
                            and 2018 <= session["year"] <= 2100 and isinstance(session.get("event"), str)
                            and session.get("type") in {"R", "Q", "S", "SQ", "SS", "FP1", "FP2", "FP3"}):
                        self.value.last_session = session
                    drivers = data.get("drivers", {})
                    if isinstance(drivers, dict):
                        self.value.drivers = {key: value for key, value in drivers.items()
                                              if isinstance(value, list) and len(value) == 2
                                              and all(isinstance(driver, str) for driver in value)}
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        if os.environ.get("F1_REPLAY_CACHE"):
            self.value.cache_folder = os.environ["F1_REPLAY_CACHE"]

    def save(self):
        if not self.enabled:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"version": 1, "preferences": asdict(self.value)}, indent=2), encoding="utf-8")
        temporary.replace(self.path)
