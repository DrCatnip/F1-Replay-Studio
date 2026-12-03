from __future__ import annotations

import unittest
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException
from fastf1.exceptions import DataNotLoadedError

from web_api.main import _sample_position_data, _schedule_events, replay


class ScheduleTests(unittest.TestCase):
    def test_schedule_maps_session_names_and_omits_empty_sessions(self) -> None:
        schedule = pd.DataFrame(
            [
                {
                    "RoundNumber": 1,
                    "EventName": "Example Grand Prix",
                    "Location": "Example City",
                    "Country": "Exampleland",
                    "EventDate": pd.Timestamp("2024-03-02"),
                    "Session1": "Practice 1",
                    "Session2": "Qualifying",
                    "Session3": "Race",
                    "Session4": None,
                    "Session5": "Unsupported session",
                }
            ]
        )

        self.assertEqual(
            _schedule_events(schedule),
            [
                {
                    "round": 1,
                    "name": "Example Grand Prix",
                    "location": "Example City",
                    "country": "Exampleland",
                    "date": "2024-03-02T00:00:00",
                    "sessions": [
                        {"name": "Practice 1", "code": "FP1"},
                        {"name": "Qualifying", "code": "Q"},
                        {"name": "Race", "code": "R"},
                    ],
                }
            ],
        )


class PositionDataTests(unittest.TestCase):
    def test_sampling_sorts_deduplicates_and_keeps_final_position(self) -> None:
        positions = pd.DataFrame(
            {
                "SessionTime": pd.to_timedelta(["00:00:02", "00:00:01", "00:00:02"]),
                "X": [20, 10, 21],
                "Y": [2, 1, 3],
            }
        )

        self.assertEqual(
            _sample_position_data(positions, max_points=2),
            [[1.0, 10.0, 1.0], [2.0, 21.0, 3.0]],
        )

    def test_sampling_empty_or_incomplete_data_returns_no_points(self) -> None:
        self.assertEqual(_sample_position_data(None), [])
        self.assertEqual(_sample_position_data(pd.DataFrame({"X": [1], "Y": [2]})), [])


class ReplayEndpointTests(unittest.TestCase):
    def test_unavailable_session_data_returns_service_unavailable(self) -> None:
        class Session:
            def load(self, **kwargs: object) -> None:
                pass

            @property
            def laps(self) -> pd.DataFrame:
                raise DataNotLoadedError("provider data unavailable")

        with patch("web_api.main.fastf1.get_session", return_value=Session()):
            with self.assertRaises(HTTPException) as raised:
                replay(2024, 8, "R")

        self.assertEqual(raised.exception.status_code, 503)
        self.assertIn("Try again later", raised.exception.detail)


if __name__ == "__main__":
    unittest.main()
