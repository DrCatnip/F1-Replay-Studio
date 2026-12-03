# Custom insight panels

Subclass `ui.insight_panel.InsightPanel` and register the instance with
`window.add_insight_panel("Title", panel)`. See [the runnable example](../examples/custom_insight.py).

`set_session(metadata)` runs before the first snapshot of each new session. Metadata
contains `year`, `event` and `type`. Clear any accumulated data here.
`update_snapshot(snapshot)` runs on the GUI thread at up to 10 Hz during playback,
and immediately on explicit seeks or driver changes. Replay timestamps can move backward.
Use timestamps to replace state rather than assuming monotonically increasing updates.

Snapshots use the same version 1 JSON schema as the local TCP stream documented in
[README](../README.md#local-telemetry-api). Missing numeric values are `None`.
Each panel receives an independent copy. An exception disables that panel's callbacks
until the next session load; the replay and other panels continue.

Callbacks should finish quickly. Use a worker for expensive calculations and marshal
results back to the GUI thread. Keep resources parented to the panel, and clean up
external workers/connections when the application closes. Extension tabs are registered
explicitly by your launcher; the app does not automatically execute downloaded code.

For another language or a separate process, consume the localhost newline-delimited
JSON stream instead. It is opt-in, has bounded buffering and is read-only; it does not
provide remote playback control. Slow clients may skip intermediate frames. Restart
your connection if the stream is disabled or the app closes.
