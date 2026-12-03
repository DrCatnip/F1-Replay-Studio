"""Run representative real-session checks, preserving logs and failure reports."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SESSIONS = [(2023, "Monaco", "R"), (2023, "Monaco", "Q"), (2023, "Belgium", "S"),
            (2024, "Monaco", "R"), (2026, "Japan", "FP1"), (2026, "Britain", "R"),
            (2026, "Azerbaijan", "Q")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    results = []
    destination = ROOT / "cache/validation-matrix"
    destination.mkdir(parents=True, exist_ok=True)
    for year, event, session in SESSIONS:
        name = f"{year}-{event.lower()}-{session.lower()}"
        output = destination / name
        command = [sys.executable, str(ROOT / "scripts/validate_session.py"), "--year", str(year),
                   "--event", event, "--session", session, "--output", str(output)]
        if args.offline:
            command.append("--offline")
        print(f"Checking {year} {event} {session}...", flush=True)
        with (destination / (name + ".log")).open("w", encoding="utf-8") as log:
            run = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        result = {"year": year, "event": event, "session": session, "passed": run.returncode == 0,
                  "log": str(destination / (name + ".log"))}
        if run.returncode == 0:
            result.update(json.loads((output / "report.json").read_text(encoding="utf-8")))
        results.append(result)
        print(f"{'PASS' if result['passed'] else 'FAIL'} {name}" + (f" | {result['timer_fps']:.0f} FPS" if result['passed'] else ""), flush=True)
        (destination / "report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0 if all(result["passed"] for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
