from datetime import datetime, timezone, timedelta
from unittest.mock import Mock
import unittest
import requests
from core.live_state import LiveState
from services.live_service import OpenF1Client, LivePoller, LiveFeedError

NOW = datetime(2026, 10, 13, 12, tzinfo=timezone.utc)


def session(key=1):
    return {"session_key": key, "date_start": (NOW-timedelta(minutes=10)).isoformat(),
            "date_end": (NOW+timedelta(minutes=50)).isoformat(), "session_name": "Race", "country_name": "Example"}


def packet(seconds=0, key=1, **fields):
    return {"session_key": key, "driver_number": 1, "date": (NOW+timedelta(seconds=seconds)).isoformat(), **fields}


class LiveDataTests(unittest.TestCase):
    def state(self):
        state = LiveState()
        state.ingest("sessions", [session()])
        state.ingest("drivers", [{"session_key": 1, "driver_number": 1, "name_acronym": "VER", "team_colour": "3671C6"}])
        return state

    def test_live_packets_populate_timing_telemetry_and_locations(self):
        state = self.state()
        state.ingest("position", [packet(position=1)])
        state.ingest("car_data", [packet(speed=280, rpm=11000, n_gear=8, throttle=100, brake=0, drs=12)])
        state.ingest("location", [packet(x=10, y=20)])
        state.ingest("weather", [{"session_key": 1, "date": NOW.isoformat(), "air_temperature": 25}])
        snapshot = state.snapshot(NOW)
        self.assertEqual(snapshot["phase"], "In session")
        self.assertEqual(snapshot["timing"][0]["gap"], "LEADER")
        self.assertEqual(snapshot["telemetry"]["VER"]["speed"], 280)
        self.assertFalse(snapshot["telemetry"]["VER"]["brake"])
        self.assertEqual(snapshot["cars"][0]["x"], 10)
        self.assertEqual(snapshot["weather"]["air_temperature"], 25)

    def test_out_of_order_packets_cannot_replace_newer_values(self):
        state = self.state()
        state.ingest("car_data", [packet(speed=280), packet(-5, speed=100)])
        self.assertEqual(state.snapshot(NOW)["telemetry"]["VER"]["speed"], 280)
        state.ingest("position", [packet(position=2), packet(-5, position=5)])
        self.assertEqual(state.snapshot(NOW)["timing"][0]["position"], 2)

    def test_stale_car_data_clears_even_if_weather_is_fresh(self):
        state = self.state()
        state.ingest("car_data", [packet(-20, speed=280)])
        state.ingest("location", [packet(-20, x=1, y=2)])
        state.ingest("position", [packet(-40, position=1)])
        state.ingest("weather", [{"session_key": 1, "date": NOW.isoformat()}])
        snapshot = state.snapshot(NOW)
        self.assertNotIn("speed", snapshot["telemetry"]["VER"])
        self.assertEqual(snapshot["cars"], [])
        self.assertEqual(snapshot["timing"][0]["status"], "STALE")
        self.assertEqual(snapshot["age_s"], 20)

    def test_session_switch_clears_old_data_and_rejects_previous_session_packets(self):
        state = self.state()
        state.ingest("car_data", [packet(speed=280)])
        state.ingest("sessions", [session(2)])
        state.ingest("car_data", [packet(speed=300)])
        self.assertEqual(state.snapshot(NOW)["timing"], [])
        self.assertEqual(state.values, {})

    def test_ended_session_never_displays_live_cars(self):
        state = self.state()
        state.ingest("location", [packet(3601, x=1, y=2)])
        snapshot = state.snapshot(NOW+timedelta(hours=2))
        self.assertEqual(snapshot["phase"], "Session ended")
        self.assertEqual(snapshot["cars"], [])

    def test_duplicate_messages_preserve_simultaneous_distinct_messages(self):
        state = self.state()
        first, second = packet(message="YELLOW FLAG"), packet(message="SAFETY CAR")
        state.ingest("race_control", [first, second, first])
        self.assertEqual(len(state.snapshot(NOW)["messages"]), 2)
        state.ingest("race_control", [packet(10, message="FUTURE")])
        self.assertEqual(len(state.snapshot(NOW)["messages"]), 2)

    def test_poller_pins_session_and_has_one_request_per_tick_with_overlap(self):
        client = Mock()
        client.get.side_effect = lambda endpoint, filters: [session()] if endpoint == "sessions" else [packet(position=1)] if endpoint == "position" else []
        poller = LivePoller(client)
        for index in range(46):
            before = client.get.call_count
            poller.step(now=index*1.3, wall=NOW)
            self.assertLessEqual(client.get.call_count-before, 1)
        self.assertLessEqual(client.get.call_count, 46)
        self.assertGreater(client.get.call_count, 30)
        calls = [call for call in client.get.call_args_list if call.args[0] == "position"]
        self.assertGreater(len(calls), 1)
        self.assertEqual(calls[-1].args[1]["session_key"], 1)
        self.assertEqual(calls[-1].args[1]["date>"], (NOW-timedelta(seconds=5)).isoformat())

    def test_failed_poll_does_not_advance_cursor_or_skip_data(self):
        client = Mock()
        client.get.side_effect = [[session()], LiveFeedError("Temporary"), [packet(position=1)]]
        poller = LivePoller(client)
        poller.step(now=0, wall=NOW)
        with self.assertRaises(LiveFeedError):
            poller.step(now=1.3, wall=NOW)
        self.assertEqual(poller.cursors, {})
        poller.step(now=6, wall=NOW)
        self.assertEqual(client.get.call_args_list[-1].args[0], "position")

    def test_poller_waits_without_requesting_old_session_telemetry(self):
        client = Mock()
        client.get.return_value = [session()]
        poller = LivePoller(client)
        poller.step(now=0, wall=NOW)
        self.assertEqual(poller.step(now=2, wall=NOW+timedelta(days=1))[0], "waiting")
        self.assertEqual(client.get.call_count, 1)

    def test_authentication_refresh_and_secret_safe_errors(self):
        transport = Mock()
        transport.post.return_value.status_code = 200
        transport.post.return_value.json.return_value = {"access_token": "new-token"}
        expired, success = Mock(), Mock()
        expired.status_code, success.status_code = 401, 200
        success.json.return_value = [session()]
        transport.get.side_effect = [expired, success]
        client = OpenF1Client("user", "secret-password", "old-token", transport)
        self.assertEqual(client.get("sessions", {"session_key": "latest"}), [session()])
        self.assertEqual(transport.get.call_args.kwargs["headers"]["Authorization"], "Bearer new-token")
        transport.get.side_effect = requests.ConnectionError("secret-password new-token")
        with self.assertRaises(LiveFeedError) as caught:
            client.get("sessions", {})
        self.assertNotIn("secret-password", str(caught.exception))
        self.assertNotIn("new-token", str(caught.exception))
        client.close()
        self.assertEqual(client.password, "")

    def test_rate_limit_wait_and_no_credentials_are_actionable(self):
        response = Mock(status_code=429, headers={"Retry-After": "42"})
        with self.assertRaises(LiveFeedError) as caught:
            OpenF1Client._check(response)
        self.assertEqual(caught.exception.retry_after, 42)
        with self.assertRaises(LiveFeedError) as caught:
            OpenF1Client().get("sessions", {})
        self.assertTrue(caught.exception.fatal)

    def test_mqtt_revision_order_and_older_session_metadata_are_ignored(self):
        state = self.state()
        state.ingest("car_data", [packet(speed=280, _id=20), packet(speed=100, _id=19)])
        self.assertEqual(state.snapshot(NOW)["telemetry"]["VER"]["speed"], 280)
        previous = session(0)
        previous["date_start"] = (NOW-timedelta(days=1)).isoformat()
        state.ingest("sessions", [previous])
        self.assertEqual(state.session["session_key"], 1)

    def test_openf1_empty_results_do_not_trigger_a_reconnect(self):
        transport = Mock()
        transport.get.return_value.status_code = 404
        client = OpenF1Client(token="valid-token", transport=transport)
        self.assertEqual(client.get("weather", {"session_key": 1}), [])

    def test_mqtt_subscribes_decodes_messages_and_bounds_its_queue(self):
        import json, queue
        from types import SimpleNamespace
        from services.live_push import OpenF1Push
        auth, transport = Mock(), Mock()
        auth.token, auth.username = "token", "user"
        push = OpenF1Push(auth, factory=lambda version: transport)
        push._connect(transport, None, None, SimpleNamespace(is_failure=False), None)
        self.assertTrue(push.connected)
        self.assertTrue(transport.subscribe.called)
        message = SimpleNamespace(topic="v1/car_data", payload=json.dumps(packet(speed=280)).encode())
        push._message(transport, None, message)
        self.assertEqual(list(push.drain())[0][1][0]["speed"], 280)
        push.messages = queue.Queue(maxsize=1)
        push._message(transport, None, message)
        push._message(transport, None, message)
        self.assertTrue(push.dropped)
        self.assertEqual(push.messages.qsize(), 1)
        push._disconnect(transport, None, None, None, None)
        self.assertFalse(push.connected)
        push.close()
        transport.loop_stop.assert_called_once()
