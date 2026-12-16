"""Prepare a local VICE//NULL environment; never launch a cloud workload."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]


def run(python, *args):
    subprocess.run([str(python), "-B", *args], cwd=ROOT, check=True)


def prepare():
    env = ROOT / ".venv"
    if env.is_symlink() or env.resolve() != env:
        raise RuntimeError("Refusing a redirected .venv directory")
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if env.exists():
        if not (env / "pyvenv.cfg").is_file() or not python.is_file():
            raise RuntimeError("Existing .venv is incomplete or not a virtual environment; move it aside manually")
    else:
        print("Creating local .venv (no package downloads)", flush=True)
        venv.EnvBuilder(with_pip=True).create(env)
    run(python, "-c", "import sys; assert sys.version_info >= (3, 11) and sys.prefix != sys.base_prefix; print(sys.version)")
    return python


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", action="store_true", help="Install Windows launcher/player dependencies from PyPI")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 or newer is required; Python 3.12 x64 is recommended")
    if args.client and os.name != "nt":
        parser.error("The client setup currently targets Windows")
    try:
        python = prepare()
        print("Running offline validation", flush=True)
        run(python, "-m", "unittest", "discover", "-s", "tests", "-v")
        run(python, "benchmarks/check_readback.py")
        run(python, "scripts/runtime_sources.py", "--list")
        if args.client:
            print("Installing pinned client dependencies (network access required)", flush=True)
            run(python, "-m", "pip", "--isolated", "--disable-pip-version-check", "install", "--index-url", "https://pypi.org/simple", "--only-binary=:all:", "-r", "requirements.txt")
            run(python, "-m", "pip", "check")
            run(python, "-c", "import modal, av, numpy, sounddevice; from PyQt6 import QtWidgets; from PIL import Image; print('Client dependency imports OK')")
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Setup failed: {exc}", file=sys.stderr)
        return 1
    print("Local setup complete. No cloud jobs, account login, runtime downloads or game launch performed.")
    print(f"Environment interpreter: {python.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
