# F1 Replay Studio

A desktop pit-wall workspace for replaying and analysing Formula 1 sessions using FastF1.

## Web preview

A browser-based replay MVP is included alongside the desktop app. It includes historical
session selection, an animated track replay, playback controls and driver position data.
See the [web app setup and deployment guide](docs/web-app.md) for local development and
the Vercel/Render deployment configuration. Live timing and the desktop analysis panels
are not part of the current web MVP.

## Run

Use Python 3.12. The guided installer works on Windows, macOS and Linux:

```console
python scripts/install.py --launch
```

On Windows, use `py -3.12 scripts/install.py --launch` if Python has multiple versions.
The installer creates `.venv`, installs dependencies and the application, then checks them.
Windows uses the tested lock; other platforms use the supported dependency ranges.
Python and a graphical desktop are required. macOS/Linux execution is configured in CI,
but only Windows has been run locally so far.

Manual Windows setup:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe main.py
```

Select a season, Grand Prix and session. The first load downloads data; later loads reuse `cache/`.
The dependency lock records the tested Windows environment. `requirements.txt` contains the supported dependency ranges.
`pip install .` also installs the `f1-replay` desktop launcher. Build a wheel with
`python -m pip wheel --no-deps . --wheel-dir dist`; its SVG assets are bundled inside the package.

To open a session directly:

```powershell
.\.venv\Scripts\python.exe main.py --year 2023 --event Monaco --session R --paused --progress 0.65
```

![Replay workspace](assets/previews/replay-studio.png)

## Workspace

- **Replay:** full-session position and telemetry, interpolated car movement, native Qt rendering, camera follow, zoom, driver selection and two-driver highlighting. Names and observed DRS activation overlays can be toggled. Track flags and a clearly labelled simulated safety car follow the replay clock.
- **Timing tower:** published positions, leader gaps and intervals from the timing feed. A lap-checkpoint fallback is labelled when that feed is unavailable. Pit state, tyres, current lap and timestamped retirement flags are included. `OUT~` identifies an inferred retirement time.
- **Compare:** choose two drivers and completed laps. Speed, throttle, brake, gear and estimated distance-aligned delta traces share the same lap-distance scale. Official lap differences and three sector times are shown below the charts.
- **Strategy:** tyre-stint timelines and selected-driver lap-time charts, limited to laps reached in the replay. Pit and interrupted laps remain visible.
- **Sectors:** best sectors, theoretical best lap and actual best lap. Purple identifies a session-best sector. The theoretical lap combines sectors from different laps.
- **Control:** timestamped race-control messages, green/yellow/red flags, SC/VSC state, air/track temperatures, wind and rainfall. Click a message to seek to its timestamp.
- **Qualifying:** Q1/Q2/Q3-aware ranking and elimination, including red-flag restarts. Completed laps and timestamped deletion/reinstatement messages are respected.
- **Event navigation:** jump to flags, pit entries/exits, retirements, fastest laps and qualifying phase starts from the timeline.

## Live coverage

Open the **Live** tab, leave **F1 direct (free / partial)** selected and click **Connect live**.
No username or password is needed for this option. It connects to the newer public F1 SignalR Core feed.
The tested connection delivered drivers, timing, tyre data, flags, weather and race-control messages.
It did not deliver car telemetry or GPS positions; those cards and the map remain unavailable.
Available topics and unauthenticated access may change. This is an experimental free timing option,
not a guarantee of full telemetry coverage. The app stops on an authentication denial.

LiveF1's documented older `/signalr/` endpoint returned HTTP 401 during testing.
The app therefore uses the newer `/signalrcore/` protocol supported by
[FastF1's no-auth client](https://github.com/theOehrly/Fast-F1/blob/master/fastf1/livetiming/client.py),
with a dedicated sparse-update adapter. This does not require the LiveF1 package.
Run `python scripts/probe_free_live.py --seconds 15` to check delivered topics.

For OpenF1, select **OpenF1 (sponsor access)** and enter your username/password.
OpenF1 requires sponsor access for real-time data; this app does not purchase access.
Credentials are used only in memory and are not stored in preferences, cache files or logs.
See [OpenF1 access](https://openf1.org/#access) and [authentication](https://openf1.org/auth.html).

For OpenF1, the app subscribes to its authenticated MQTT feed, bootstraps state through REST,
refreshes tokens when username/password are available, and reconnects with backoff.
REST polling is the fallback if MQTT is unavailable; it uses at most one request per 1.3 seconds
apart from authentication/refresh requests. The status shows which transport is active.

The timing tower, driver telemetry, approximate car locations, weather and race-control
messages update from incoming packets. Old/out-of-order updates are ignored, session changes
clear previous data, and missing/stale telemetry and locations disappear after 15 seconds.
Timing rows older than 30 seconds are marked STALE. The LIVE badge requires an active session,
a connected transport and a fresh sample. Ended sessions are explicitly labeled.

The live map shows provider coordinates without an invented track outline or safety-car GPS.
Replay seeking, lap comparison, exports and the local replay stream belong to replay mode;
their controls are disabled while Live is selected. Switching back restores the replay workspace.
Disconnect live coverage with **Disconnect**, or close the app.

For a launcher using environment credentials, set `OPENF1_USERNAME` and `OPENF1_PASSWORD`
locally, then run `python main.py --live --live-provider openf1`. Alternatively use `OPENF1_TOKEN`; a token-only
connection needs a new token when it expires. Do not paste credentials into this chat.
The built-in implementation follows the provider's [MQTT and REST guide](https://openf1.org/auth.html).

`python main.py --live` starts the free direct provider by default.
Live transport/parser behavior is tested with fixtures, public historical packets and a real unauthenticated subscription.
The direct probe received an ended 2026 Singapore session; updates during an active race still need verification.
Authenticated OpenF1 reception during an ongoing session still needs an account and an active session.

## Settings and exports

Use **Settings** to choose cache/export folders, playback speed, name/timeline visibility
and the local stream port. Preferences also remember the active analysis tab, window size,
camera-follow/DRS toggles, last session selection and driver pairs for up to 100 sessions.
The next launch restores the session selectors; press **Load Session** to load data.
Streaming remains opt-in on every launch. Cache changes apply to the next load and do not move files.

Preferences are stored in `cache/preferences.json` relative to the launch folder by default.
`F1_REPLAY_SETTINGS` overrides that path; `F1_REPLAY_CACHE` overrides the saved cache location.
Malformed or unsupported preference files fall back to defaults.

Use **Export** to save the workspace as PNG, Compare/Strategy charts as PNG/PDF/SVG,
completed laps as CSV, the current timing snapshot as CSV or the selected comparison traces as CSV.
Lap/data exports follow the replay clock. Lap exports include completed pit/interrupted/deleted laps;
comparison exports use eligible non-deleted laps. Time fields use seconds (`_s`), speed uses
km/h (`_kmh`), throttle uses percent (`_pct`), and comparison distance uses lap percent.
The comparison delta remains an estimate from integrated speed.

Track labels prioritize selected drivers, use connector lines and hide secondary labels
when there is no room. Zoom in or select a timing row to inspect a crowded pack.
The simulated safety car fades and pulses during deployment/return transitions; these
cosmetic transitions do not represent its actual pit-lane path.

## Extensions

Custom insight panels can register as tabs and receive isolated JSON-safe replay snapshots.
See the [extension API](docs/extensions.md) and run `python examples/custom_insight.py`.
Separate applications can consume the local TCP stream below.

![Driver comparison](assets/previews/comparison.png)

## Controls

| Action | Control |
| --- | --- |
| Play / pause | Space or buttons |
| Back / forward 10 seconds | Left / Right or buttons |
| Restart from session start | R |
| Speed 0.5x / 1x / 2x / 4x | 1 / 2 / 3 / 4 or buttons |
| Increase / decrease speed | Up / Down |
| Driver names | L or Names button |
| Observed DRS usage | D or DRS button |
| Timeline visibility | B |
| Fullscreen | F11 |
| Select / compare driver | Click / Shift-click a car or timing row |
| Camera zoom | Mouse wheel or +/- buttons |

The DRS overlay uses recorded activations on the focused driver's best completed lap. Its tooltip names the driver and lap used.

## Local telemetry API

Enable **Stream** in the playback controls, or launch with `--stream` (default port 9876).
Use `--stream 9877` to choose another port. The server binds to `127.0.0.1` only.
Each UTF-8 line is one JSON snapshot, at up to 10 updates per second. Slow clients receive bounded latest-state updates.

```python
import json
import socket

with socket.create_connection(("127.0.0.1", 9876)) as connection:
    with connection.makefile("r", encoding="utf-8") as stream:
        for line in stream:
            frame = json.loads(line)
            print(frame["time_s"], frame["selected_driver"], frame["telemetry"])
```

Schema version 1 contains `session`, `time_s`, `progress`, `speed`, `paused`, `selected_driver`, `comparison_driver`,
`drivers` (coordinates and per-car telemetry), `timing` (positions, gaps, tyres, pit/retirement status), `telemetry`
(the focused driver) and `context` (flags, weather and recent messages). Unknown numeric values are JSON `null`.
`time_s` is FastF1 session time; the UI displays elapsed time from the actual session start.

## Accuracy and availability

Positions/gaps update when the feed publishes them. Delayed packets can temporarily disagree; the timing tooltip shows source and update age.
Missing or stale car telemetry clears the cards, and positional gaps over two seconds hide the car rather than interpolating across missing data.
If no retirement flag is available, the last recorded lap and final non-finisher status provide a labelled estimate (`OUT~`).
Safety-car coordinates are illustrative, placed approximately 500 metres ahead of the leader on the reference track.
Comparison delta traces use distance derived from speed and are estimates; the separately displayed lap/sector times are provider timing values.
Deleted laps use message timestamps when a matching message is available; otherwise the provider's final deletion flag is used.
Qualifying uses actual session starts, with internal timing splits as a fallback when session-status data is absent.
Metadata-only sessions remain readable even if telemetry is unavailable. Data coverage varies by year/session. This application replays historical data.

FastF1's lower-level timing adapter is isolated in `services/timing_service.py` and constrained to the tested 3.8 series.
Its implementation follows the [FastF1 timing source](https://github.com/theOehrly/Fast-F1/blob/master/fastf1/_api.py).

## Validation

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts\validate_session.py --year 2023 --event Monaco --session R
```

The offline suite covers continuous timing changes, retirement flags and backward seeking, qualifying phases,
lap deletion/reinstatement, simultaneous messages, flags/weather, comparison gaps and incomplete telemetry,
DRS overlays, map/keyboard interactions, camera controls, event jumps and the actual local stream protocol.
The real-session validator saves screenshots and a JSON report in `cache/validation/`.

The validation matrix covers races, qualifying, practice and a sprint across 2023, 2024 and 2026.
Qualifying fixtures include both 20-car and 22-car elimination rules.
Run `python scripts/validate_matrix.py --offline` to repeat all seven checks from an existing cache,
or omit `--offline` to download missing data. Qualifying final order is checked against provider results.
See [validation results](docs/validation.md) for measurements and scope.

Set `F1_REPLAY_CACHE` to override the cache directory, or `F1_REPLAY_DEBUG_PERFORMANCE=1` to print frame profiling information.
