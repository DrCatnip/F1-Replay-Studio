import sys
import argparse


def main():
    parser = argparse.ArgumentParser(description="F1 Replay Studio")
    parser.add_argument("--year", type=int)
    parser.add_argument("--event", help="Grand Prix name or location")
    parser.add_argument("--session", type=str.upper, choices=["R", "Q", "S", "SQ", "SS", "FP1", "FP2", "FP3"], help="Session code")
    parser.add_argument("--paused", action="store_true", help="Pause once the session has loaded")
    parser.add_argument("--progress", type=float, default=0.0, help="Initial replay fraction between 0 and 1")
    parser.add_argument("--stream", nargs="?", const=9876, type=int, help="Enable localhost JSON streaming (default port 9876)")
    parser.add_argument("--live", action="store_true", help="Connect to current live timing")
    parser.add_argument("--live-provider", choices=["direct", "openf1"], default="direct", help="Direct free/partial feed or authenticated OpenF1")
    args = parser.parse_args()
    supplied = (args.year is not None, args.event is not None, args.session is not None)
    if args.live and (any(supplied) or args.stream is not None):
        parser.error("Use --live separately from replay session arguments and --stream")
    if any(supplied) and not all(supplied):
        parser.error("--year, --event and --session must be provided together")
    if not 0 <= args.progress <= 1:
        parser.error("--progress must be between 0 and 1")
    if args.stream is not None and not 0 <= args.stream <= 65535:
        parser.error("--stream port must be between 0 and 65535")
    from app.application import F1ReplayApplication
    from ui.windows.main_window import MainWindow
    app = F1ReplayApplication(
        sys.argv
    )

    window = MainWindow((args.year, args.event, args.session) if all(supplied) else None,
                        args.progress, args.paused)

    window.show()
    if args.live:
        index = window.workspace.live_panel.provider.findData(args.live_provider)
        window.workspace.live_panel.provider.setCurrentIndex(index)
        window.workspace.tabs.setCurrentWidget(window.workspace.live_panel)
        window.workspace.live_panel.connect_live()
    if args.stream is not None:
        window.workspace.stream_port = args.stream
        window.workspace.controls.stream_toggle.setChecked(True)

    sys.exit(
        app.exec()
    )


if __name__ == "__main__":

    main()
