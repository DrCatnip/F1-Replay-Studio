# Validation

Validated on 2026-10-13 with Python 3.12, FastF1 3.8.3, PyQt6 6.11.0 and the Windows dependency lock.

## Automated checks

74 tests pass, including Qt mouse/keyboard interaction and real localhost TCP communication.
Coverage includes missing-data fallbacks, backward seeking, published timing, retirement timestamps,
lap deletion/reinstatement, 20/22-car qualifying elimination, settings recovery/persistence,
replay-bounded CSV exports, actual PNG/PDF/SVG chart files, crowded-label placement, deterministic safety-car transitions and extension fault isolation.

## Real session checks

All seven cached sessions passed the final matrix run. Each check loads actual FastF1 data,
seeks forward/backward, renders all five tabs, checks message timestamps and validates CSV/chart exports.
Qualifying final order is compared with provider classification. Safety-car deployment is checked
where the session contains an SC interval. Compact layouts are captured too.

| Session | Drivers | Position samples | Track status codes |
| --- | --- | --- | --- |
| 2023 Monaco R | 20 | 817,180 | 1, 2 |
| 2023 Monaco Q | 20 | 400,180 | 1, 2, 5 |
| 2023 Belgium S | 20 | 545,060 | 1, 2, 4 |
| 2024 Monaco R | 20 | 930,760 | 1, 2, 4, 5 |
| 2026 Japan FP1 | 22 | 418,242 | 1, 2, 6, 7 |
| 2026 Britain R | 22 | 759,550 | 1, 2, 4, 6, 7 |
| 2026 Azerbaijan Q | 22 | 405,526 | 1, 2 |

Track status: 1 green, 2 yellow, 4 safety car, 5 red, 6 VSC, 7 VSC ending.
This matrix covers three seasons, five circuits, practice, races, qualifying and a sprint.
Monaco 2023 and the Belgian sprint include wet conditions; Monaco 2024 exercises race interruption.

The 22-car qualifying fix uses six eliminations per phase, as specified in the
[FIA sporting regulations](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_b_sporting_-_iss_06_-_2026-04-28.pdf).

## Rendering measurements

Final measurements with collision-aware labels and safety-car transitions enabled:

| Session | Replay FPS | Median seek render/paint | 95th percentile |
| --- | --- | --- | --- |
| 2023 Monaco R | 55 | 7.22 ms | 13.49 ms |
| 2023 Monaco Q | 56 | 5.18 ms | 9.42 ms |
| 2023 Belgium S | 62 | 2.25 ms | 3.63 ms |
| 2024 Monaco R | 62 | 4.82 ms | 8.95 ms |
| 2026 Japan FP1 | 62 | 6.78 ms | 16.16 ms |
| 2026 Britain R | 59 | 11.18 ms | 17.05 ms |
| 2026 Azerbaijan Q | 63 | 5.65 ms | 7.76 ms |

These are short offscreen measurements on this Windows workstation, not a guarantee for every device.
The 100-frame render benchmark includes large time jumps, which force a fresh label layout;
continuous playback reuses label offsets between layout passes. FPS is measured over a three-second timer run.
The original Matplotlib map measured about 9 FPS for Monaco and 14 FPS for the Belgian sprint.
The earlier native Qt build without collision-aware labels measured 63 FPS in those sessions.
The final build adds label placement and connector lines, with session-dependent performance shown above.

## Live coverage validation

The public direct-feed probe connected without credentials, completed its subscription and
delivered SessionInfo, SessionStatus, DriverList, TimingData, TimingAppData, TrackStatus,
WeatherData and RaceControlMessages (plus heartbeat). The adapter produced 22 timing rows
and 100 displayed messages for the ended 2026 Singapore race. CarData.z and Position.z were
not delivered. The UI explicitly reports these missing channels and never labels ended data LIVE.
LiveF1's documented legacy endpoint returned HTTP 401; the app uses the newer SignalR Core endpoint.
Run `python scripts/probe_free_live.py --seconds 15` to repeat the check.
Seven additional tests cover sparse/indexed updates, bootstrap timestamp honesty,
optional compressed telemetry, stale data, session rollover and subscription/access-denial handling.
An ongoing-session test has not yet been performed.

Live-feed tests cover authentication refresh, secret-safe errors, rate-limit backoff,
MQTT subscription/decoding and bounded queues, old packet/revision rejection, session rollover,
stale telemetry/location clearing, duplicate race-control messages and live/replay UI isolation.
The public OpenF1 API check loaded session 9158 (2023 Singapore Practice 1), 20 driver records,
40 car-data samples and 35 position-coordinate samples. These are historical packets used
to verify the adapter format, not a test of live reception during a race.
The actual API check caught and fixed requests' operator-key encoding and OpenF1's 404-for-empty-results behavior.
Run `python scripts/validate_live.py` to repeat it. Authenticated ongoing-session reception
has not been verified because no live credentials were supplied and the latest published
session was already ended at the time of the check.

## Installation and portability

The installable wheel was built, installed into the project virtual environment and imported from
outside the source directory. The desktop entry point and bundled SVG asset were verified; pip check passed.
Windows, Ubuntu and macOS CI jobs are configured to install the package and run the offline suite.
Remote CI and execution on macOS/Linux have not been run in this workspace.
The app still requires Python and a graphical desktop; this wheel is not a standalone executable.

## Reproduce

```console
python -m unittest discover -s tests -v
python scripts/validate_matrix.py --offline
```

Omit --offline to download missing sessions. Reports, screenshots and exported examples are written
to cache/validation-matrix/. Per-session checks are available through scripts/validate_session.py.
Safety-car positions/transitions and inferred retirement times remain explicitly labeled estimates.
No direct performance benchmark against Tom Shaw's Arcade renderer has been performed.
