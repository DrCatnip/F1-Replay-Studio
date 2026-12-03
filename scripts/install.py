"""Create a local environment, install the app and optionally launch it."""
import argparse
from pathlib import Path
import subprocess
import sys
import venv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()
    if not (3, 12) <= sys.version_info[:2] < (3, 14):
        parser.error("Use Python 3.12 or 3.13 (3.12 is the tested version)")
    root = Path(__file__).resolve().parent.parent
    environment = root / ".venv"
    python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(environment)
    requirements = root / ("requirements-lock.txt" if sys.platform == "win32" else "requirements.txt")
    subprocess.run([str(python), "-m", "pip", "install", "-r", str(requirements)], cwd=root, check=True)
    subprocess.run([str(python), "-m", "pip", "install", "--no-deps", str(root)], cwd=root, check=True)
    subprocess.run([str(python), "-m", "pip", "check"], cwd=root, check=True)
    print(f"Installed. Launch with: {python} {root / 'main.py'}", flush=True)
    if args.launch:
        subprocess.run([str(python), str(root / "main.py")], cwd=root, check=True)


if __name__ == "__main__":
    main()
