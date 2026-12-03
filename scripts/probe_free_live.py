"""Try public F1 timing once, report delivered topics, and verify the adapter."""
import argparse
from pathlib import Path
import json
import sys
from time import monotonic
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from services.direct_live_service import DirectLiveClient
from core.direct_live_state import DirectLiveState


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=15)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 60:
        parser.error("Use a duration between 1 and 60 seconds")
    state, client = DirectLiveState(), DirectLiveClient()
    report = {"connected": False, "topics": [], "errors": [], "authenticated": False}
    try:
        client.start()
        report["connected"] = True
        stop = monotonic() + args.seconds
        while monotonic() < stop:
            try:
                messages = client.receive(timeout=min(1, stop-monotonic()))
            except TimeoutError:
                continue
            for topic, payload, timestamp, initial in client.events(messages):
                if topic not in report["topics"]:
                    report["topics"].append(topic)
                state.ingest(topic, payload, timestamp, initial)
        snapshot = state.snapshot()
        report.update({"session": snapshot["session"], "phase": snapshot["phase"], "timing_rows": len(snapshot["timing"]),
                       "messages": len(snapshot["messages"]), "coverage": snapshot["coverage"], "sample_age_s": snapshot["age_s"]})
    except Exception as error:
        report["errors"].append(type(error).__name__)
    finally:
        client.close()
    path = ROOT / "cache/free-live-probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["connected"] and report.get("timing_rows", 0) and not report["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
