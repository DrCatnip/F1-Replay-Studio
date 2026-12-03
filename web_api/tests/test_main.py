from __future__ import annotations

import unittest
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException

from web_api.main import (
    _load_openf1_replay,
    _sample_openf1_position_data,
    _schedule_events,
    replay,
)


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
        positions = [
            {"date": "2024-05-26T13:00:02+00:00", "x": 20, "y": 2},
            {"date": "2024-05-26T13:00:01+00:00", "x": 10, "y": 1},
            {"date": "2024-05-26T13:00:02+00:00", "x": 21, "y": 3},
        ]

        self.assertEqual(
            _sample_openf1_position_data(positions, max_points=2),
            [
                (1716728401.0, 10.0, 1.0),
                (1716728402.0, 21.0, 3.0),
            ],
        )

    def test_sampling_skips_invalid_records_and_handles_empty_data(self) -> None:
        self.assertEqual(_sample_openf1_position_data([]), [])
        self.assertEqual(
            _sample_openf1_position_data(
                [{"date": "not-a-date", "x": 1, "y": 2}, {"date": "2024-05-26T13:00:00Z", "x": None, "y": 2}]
            ),
            [],
        )


class ReplayEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        _load_openf1_replay.cache_clear()

    def tearDown(self) -> None:
        _load_openf1_replay.cache_clear()

    def test_replay_maps_openf1_positions_into_existing_response_shape(self) -> None:
        schedule = pd.DataFrame(
            [{"RoundNumber": 8, "EventName": "Monaco Grand Prix"}]
        )
        responses = {
            "meetings": [
                {"meeting_key": 1236, "meeting_name": "Monaco Grand Prix"}
            ],
            "sessions": [{"session_key": 9523, "session_name": "Race"}],
            "drivers": [
                {
                    "driver_number": 16,
                    "name_acronym": "LEC",
                    "team_name": "Ferrari",
                    "team_colour": "E80020",
                }
            ],
            "location": [
                {"date": "2024-05-26T13:00:00+00:00", "x": 10, "y": 20},
                {"date": "2024-05-26T13:00:01+00:00", "x": 11, "y": 21},
            ],
        }

        def fake_openf1_get(
            endpoint: str, params: dict[str, object]
        ) -> list[dict[str, object]]:
            if endpoint == "meetings":
                self.assertEqual(params, {"year": 2024})
            elif endpoint == "sessions":
                self.assertEqual(
                    params, {"meeting_key": 1236, "session_name": "Race"}
                )
            elif endpoint == "drivers":
                self.assertEqual(params, {"session_key": 9523})
            else:
                self.assertEqual(
                    params, {"session_key": 9523, "driver_number": "16"}
                )
            return responses[endpoint]

        with (
            patch("web_api.main.fastf1.get_event_schedule", return_value=schedule),
            patch("web_api.main._openf1_get", side_effect=fake_openf1_get),
        ):
            result = replay(2024, 8, "r")

        self.assertEqual(result["event"], "Monaco Grand Prix")
        self.assertEqual(result["session_name"], "Race")
        self.assertEqual(result["start_time_s"], 0.0)
        self.assertEqual(result["end_time_s"], 1.0)
        self.assertEqual(result["track"], [[10.0, 20.0], [11.0, 21.0]])
        self.assertEqual(result["drivers"][0]["abbreviation"], "LEC")
        self.assertEqual(result["drivers"][0]["color"], "#E80020")
        self.assertEqual(result["drivers"][0]["positions"], [[0.0, 10.0, 20.0], [1.0, 11.0, 21.0]])

    def test_replay_returns_not_found_when_openf1_has_no_matching_meeting(self) -> None:
        schedule = pd.DataFrame(
            [{"RoundNumber": 8, "EventName": "Monaco Grand Prix"}]
        )
        with (
            patch("web_api.main.fastf1.get_event_schedule", return_value=schedule),
            patch("web_api.main._openf1_get", return_value=[]),
            self.assertRaises(HTTPException) as raised,
        ):
            replay(2024, 8, "R")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertIn("OpenF1 historical archive", raised.exception.detail)


if __name__ == "__main__":
    unittest.main()
