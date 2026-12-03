import base64
import json
import unittest
import zlib
from datetime import datetime, timezone, timedelta
from core.direct_live_state import DirectLiveState, merge
from services.direct_live_service import DirectLiveClient
from services.live_service import LiveFeedError

NOW = datetime(2026, 10, 13, 12, tzinfo=timezone.utc)


class DirectLiveTests(unittest.TestCase):
    def state(self):
        state = DirectLiveState()
        state.ingest("SessionInfo", {"Key": 1, "Name": "Race", "StartDate": "2026-10-13T19:00:00", "EndDate": "2026-10-13T21:00:00", "GmtOffset": "08:00:00"}, initial=True)
        state.ingest("DriverList", {"1": {"Tla": "VER", "TeamName": "Example", "TeamColour": "123456"}}, initial=True)
        return state

    def test_bootstrap_does_not_invent_fresh_timing_timestamps(self):
        state = self.state()
        state.ingest("TimingData", {"Lines": {"1": {"Position": "1", "NumberOfLaps": 5}}}, initial=True)
        snapshot = state.snapshot(NOW)
        self.assertEqual(snapshot["phase"], "In session")
        self.assertIsNone(snapshot["age_s"])
        self.assertEqual(snapshot["timing"][0]["status"], "STALE")

    def test_sparse_updates_preserve_fields_and_ignore_older_packets(self):
        state = self.state()
        state.ingest("TimingData", {"Lines": {"1": {"Position": "2", "NumberOfLaps": 5, "GapToLeader": "+1.2"}}}, NOW.isoformat())
        state.ingest("TimingData", {"Lines": {"1": {"InPit": True}}}, NOW.isoformat())
        state.ingest("TimingData", {"Lines": {"1": {"Position": "7"}}}, (NOW-timedelta(seconds=1)).isoformat())
        row = state.snapshot(NOW)["timing"][0]
        self.assertEqual(row["position"], 2)
        self.assertEqual(row["lap"], 5)
        self.assertEqual(row["status"], "PIT")

    def test_array_keyframes_merge_with_indexed_deltas(self):
        state = self.state()
        state.ingest("TimingAppData", {"Lines": {"1": {"Stints": [{"Compound": "SOFT"}, {"Compound": "MEDIUM"}]}}})
        state.ingest("TimingAppData", {"Lines": {"1": {"Stints": {"1": {"TotalLaps": 5}}}}})
        self.assertEqual(state.snapshot(NOW)["telemetry"]["VER"]["tyre"], "MEDIUM")

    def test_optional_compressed_telemetry_and_locations_clear_when_stale(self):
        state = self.state()
        payload = {"Entries": [{"Utc": NOW.isoformat(), "Cars": {"1": {"Channels": {"2": 280, "3": 8, "5": 0}}}}]}
        encoder = zlib.compressobj(wbits=-15)
        compressed = encoder.compress(json.dumps(payload).encode()) + encoder.flush()
        state.ingest("CarData.z", base64.b64encode(compressed).decode())
        state.ingest("Position.z", {"Position": [{"Timestamp": NOW.isoformat(), "Entries": {"1": {"X": 10, "Y": 20}}}]})
        snapshot = state.snapshot(NOW)
        self.assertEqual(snapshot["telemetry"]["VER"]["speed"], 280)
        self.assertFalse(snapshot["telemetry"]["VER"]["brake"])
        self.assertEqual(len(snapshot["cars"]), 1)
        snapshot = state.snapshot(NOW+timedelta(seconds=16))
        self.assertNotIn("speed", snapshot["telemetry"]["VER"])
        self.assertEqual(snapshot["cars"], [])

    def test_ended_session_and_heartbeats_never_create_live_freshness(self):
        state = self.state()
        state.ingest("SessionStatus", {"Status": "Finalised"})
        state.ingest("Heartbeat", {"Utc": NOW.isoformat()}, NOW.isoformat())
        snapshot = state.snapshot(NOW)
        self.assertEqual(snapshot["phase"], "Session ended")
        self.assertIsNone(snapshot["age_s"])
        self.assertFalse(snapshot["coverage"]["telemetry"])

    def test_new_session_clears_old_drivers_and_weather(self):
        state = self.state()
        state.ingest("WeatherData", {"Rainfall": "0.0", "AirTemp": "25"})
        self.assertFalse(state.snapshot(NOW)["weather"]["rainfall"])
        state.ingest("SessionInfo", {"Key": 2})
        self.assertEqual(state.snapshot(NOW)["timing"], [])
        self.assertEqual(state.snapshot(NOW)["weather"], {})

    def test_signalr_completion_and_feed_messages_use_the_correct_order(self):
        result = {"TimingData": {}, "SessionInfo": {"Key": 1}, "DriverList": {}}
        events = list(DirectLiveClient.events([{"type": 3, "result": result},
                      {"type": 1, "target": "feed", "arguments": ["TimingData", {}, NOW.isoformat()]}]))
        self.assertEqual(events[0][0], "SessionInfo")
        self.assertTrue(events[0][3])
        self.assertFalse(events[-1][3])
        with self.assertRaises(LiveFeedError) as caught:
            list(DirectLiveClient.events([{"type": 3, "error": "Unauthorized"}]))
        self.assertTrue(caught.exception.fatal)
