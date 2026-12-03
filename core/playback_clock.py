from __future__ import annotations

import pandas as pd
from time import monotonic
import math


class PlaybackClock:
    """Elapsed-time replay clock; reaching the end pauses playback."""

    def __init__(
        self,
        tick_milliseconds: int = 100
    ) -> None:

        self.tick_milliseconds = tick_milliseconds
        self.current_time = pd.Timedelta(seconds=0)
        self.start_time = pd.Timedelta(seconds=0)
        self.end_time = pd.Timedelta(seconds=0)
        self.speed = 1.0
        self.playing = True
        self._last_tick = monotonic()

    def initialize(
        self,
        start_time: pd.Timedelta,
        end_time: pd.Timedelta
    ) -> None:

        self.start_time = start_time
        self.end_time = end_time
        self.current_time = start_time
        self._last_tick = monotonic()

    def play(self) -> None:
        self._last_tick = monotonic()
        self.playing = True

    def pause(self) -> None:
        self.playing = False

    def set_speed(
        self,
        speed: float
    ) -> None:
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("Playback speed must be positive and finite")
        self.speed = speed
        self._last_tick = monotonic()

    def seek_progress(
        self,
        progress: float
    ) -> None:

        bounded_progress = max(
            0.0,
            min(
                1.0,
                progress
            )
        )

        duration = self.end_time - self.start_time

        self.current_time = (
            self.start_time
            + duration * bounded_progress
        )
        self._last_tick = monotonic()

    def advance(self, elapsed_milliseconds: float | None = None) -> None:
        now = monotonic()
        elapsed = (now - self._last_tick) * 1000 if elapsed_milliseconds is None else elapsed_milliseconds
        self._last_tick = now
        if not self.playing:
            return

        self.current_time += pd.Timedelta(
            milliseconds=max(0.0, elapsed) * self.speed
        )

        if self.current_time >= self.end_time:
            self.current_time = self.end_time
            self.playing = False
