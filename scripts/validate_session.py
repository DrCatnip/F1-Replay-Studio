"""Validate a real session and save UI snapshots and measured render timings.

Run from the repository root with the project virtual environment.
This downloads data only if the requested session is not already cached.
"""
import argparse
import json
import logging
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".venv/mpl"))

import numpy as np
import pandas as pd
from PyQt6.QtCore import QEventLoop, QTimer
from app.application import F1ReplayApplication
from ui.windows.main_window import MainWindow
from core.session_loader import SessionLoader
from services.stream_service import json_safe


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=2023)
    parser.add_argument("--event", default="Monaco")
    parser.add_argument("--session", default="R")
    parser.add_argument("--output", default="cache/validation")
    parser.add_argument("--offline", action="store_true", help="Use only already-cached provider data")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    if args.offline:
        import fastf1
        fastf1.Cache.offline_mode(True)
    output = ROOT / args.output
    output.mkdir(parents=True, exist_ok=True)
    loaded = SessionLoader(year=args.year, event=args.event, session_type=args.session).load()
    assert loaded.drivers, "No positional telemetry available"
    clock = loaded.replay_controller.clock
    app = F1ReplayApplication([])
    window = MainWindow(auto_discover=False)
    window.show()
    report = {"year": args.year, "event": args.event, "session": args.session,
              "drivers": len(loaded.drivers), "position_samples": sum(len(d.times_ms) for d in loaded.driver_data.values())}
    try:
        window.workspace._session_loaded(loaded)
        workspace = window.workspace
        workspace.replay.pause()
        # Check forward/backward seeking and source timestamps throughout the session.
        for fraction in (0, .25, .5, .75, 1, .1):
            workspace.replay.seek_progress(fraction)
            rows = loaded.leaderboard_engine.rows_at(clock.current_time)
            assert len(rows) == len(loaded.leaderboard_engine.drivers)
            context = loaded.race_control.state_at(clock.current_time)
            assert all(row["Time"] <= clock.current_time for row in context["messages"])
        workspace.replay.seek_progress(.65)
        for index, name in enumerate(("replay", "comparison", "strategy", "sectors", "control")):
            workspace.tabs.setCurrentIndex(index)
            workspace._tab_changed(index)
            app.processEvents()
            window.grab().save(str(output / f"{name}.png"))
        report["comparison"] = workspace.analysis_panel.note.text()
        report["sector_rows"] = workspace.sector_panel.table.rowCount()
        report["control_rows"] = workspace.race_control_panel.table.rowCount()
        if loaded.analysis and not loaded.analysis.completed(clock.current_time).empty:
            workspace.export_to("laps", output / "laps.csv")
            exported = pd.read_csv(output / "laps.csv")
            assert (exported.Time_s <= clock.current_time.total_seconds()).all()
            report["exported_laps"] = len(exported)
        workspace.export_to("timing", output / "timing.csv")
        if workspace.analysis_panel.lap_a.currentData() is not None and workspace.analysis_panel.lap_b.currentData() is not None:
            try:
                workspace.export_to("comparison", output / "comparison.csv")
                workspace.tabs.setCurrentIndex(1)
                workspace.export_to("chart", output / "comparison.svg")
                report["comparison_export"] = True
            except ValueError as error:
                report["comparison_export"] = str(error)
        workspace.tabs.setCurrentIndex(0)
        workspace.replay.viewport.drs_button.click()
        app.processEvents()
        report["drs_segments"] = len(workspace.replay.renderer._drs_items)
        window.grab().save(str(output / "drs-overlay.png"))
        workspace.replay.viewport.drs_button.click()
        report["retirements"] = {driver: series.until(clock.end_time)[-1] for driver, series in loaded.replay_controller.driver_status.items()
                                 if series.at(clock.end_time).get("Retired") == True}
        report["qualifying_phases"] = loaded.leaderboard_engine.phase_starts
        report["track_status_codes"] = sorted({str(row.get("Status")) for row in loaded.race_control.track.records})
        final_rows = loaded.leaderboard_engine.rows_at(clock.end_time)
        report["final_order"] = [row["driver"] for row in final_rows]
        if loaded.leaderboard_engine.qualifying:
            published = [driver for driver, meta in sorted(loaded.leaderboard_engine.metadata.items(),
                          key=lambda pair: float(pair[1].get("Position", 999))) if driver in loaded.drivers]
            assert report["final_order"] == published, "Qualifying order disagrees with official results"
        # Cosmetic SC deployment is visible during an actual SC interval.
        deployment = next((row for row in loaded.race_control.track.records if str(row.get("Status")) == "4"
                           and clock.start_time <= row["Time"] <= clock.end_time), None)
        if deployment is not None:
            workspace.tabs.setCurrentIndex(0)
            workspace.replay.seek_timestamp(deployment["Time"] + pd.Timedelta(seconds=2))
            workspace.replay._render_current_frame()
            app.processEvents()
            assert workspace.replay.renderer.sc_marker.isVisible(), "Safety car missing during SC deployment"
            window.grab().save(str(output / "safety-car.png"))
        workspace.tabs.setCurrentIndex(0)
        app.processEvents()
        renderer = workspace.replay.renderer
        renderer.view.viewport().repaint()
        times = []
        for index in range(100):
            loaded.replay_controller.seek(clock.start_time + (clock.end_time-clock.start_time) * (.1+index/200))
            frame = loaded.replay_controller.get_current_frame()
            begin = perf_counter()
            renderer.render_frame(frame)
            app.processEvents()
            times.append((perf_counter()-begin)*1000)
        report["render_median_ms"] = float(np.median(times))
        report["render_p95_ms"] = float(np.percentile(times, 95))
        workspace.replay.seek_progress(.4)
        loop = QEventLoop()
        workspace.replay.play()
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
        workspace.replay.pause()
        report["timer_fps"] = workspace.replay.profiler.fps
        report["profile_ms"] = {name: workspace.replay.profiler.average(name)
                                for name in workspace.replay.profiler.sections}
        window.resize(1240, 820)
        app.processEvents()
        assert workspace.telemetry.speed.value.height() >= 62
        window.grab().save(str(output / "compact.png"))
        (output / "report.json").write_text(json.dumps(json_safe(report), indent=2), encoding="utf-8")
        print(json.dumps(json_safe(report), indent=2), flush=True)
    finally:
        window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
