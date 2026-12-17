"""Install MATRIX PET as a per-user macOS LaunchAgent."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import venv

LABEL = "local.matrixpet.service"
ROOT = Path(__file__).resolve().parent.parent
DEST = Path.home() / "Library/Application Support/MatrixPet"
LOGS = Path.home() / "Library/Logs/MatrixPet"
AGENT = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
DOMAIN = f"gui/{os.getuid()}"


def launch(*args, check=True):
    return subprocess.run(["/bin/launchctl", *args], check=check)


def installed():
    return subprocess.run(["/bin/launchctl", "print", f"{DOMAIN}/{LABEL}"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def start():
    if not installed():
        launch("bootstrap", DOMAIN, str(AGENT))


def stop():
    if installed():
        launch("bootout", f"{DOMAIN}/{LABEL}")


def install(device, port, no_start):
    stop()
    for path in (DEST, LOGS, AGENT.parent, DEST / "bin"):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = DEST / "venv"
    python = env / "bin/python"
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(env)
    subprocess.run([str(python), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")], check=True)
    with tempfile.TemporaryDirectory(dir=DEST) as temp:
        staging = Path(temp)
        for folder in ("mac", "firmware", "tools"):
            shutil.copytree(ROOT / folder, staging / folder, ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run(["/usr/bin/xcrun", "swiftc", "-O", str(staging / "mac/context.swift"),
                        "-o", str(staging / "context")], check=True)
        for folder in ("mac", "firmware", "tools"):
            shutil.copytree(staging / folder, DEST / "app" / folder, dirs_exist_ok=True)
        os.replace(staging / "context", DEST / "bin/context")
    program = [str(python), "-u", str(DEST / "app/mac/service.py"), "--port", str(port)]
    if device:
        program += ["--device", device]
    options = {
        "Label": LABEL, "ProgramArguments": program,
        "EnvironmentVariables": {"PYTHONPATH": str(DEST / "app/firmware"), "PYTHONDONTWRITEBYTECODE": "1"},
        "WorkingDirectory": str(DEST), "RunAtLoad": True, "KeepAlive": True,
        "ThrottleInterval": 5,
        "StandardOutPath": str(LOGS / "service.log"), "StandardErrorPath": str(LOGS / "service.err"),
    }
    with open(AGENT, "wb") as file:
        plistlib.dump(options, file)
    print(f"LaunchAgent: {AGENT}")
    if not no_start:
        start()


def main():
    if sys.platform != "darwin" or os.getuid() == 0:
        raise SystemExit("Run as your macOS user, without sudo.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("install", "start", "stop", "restart", "status"),
                        default="install")
    parser.add_argument("--device")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-start", action="store_true")
    args = parser.parse_args()
    if args.command == "install":
        install(args.device, args.port, args.no_start)
    elif args.command == "start":
        start()
    elif args.command == "stop":
        stop()
    elif args.command == "restart":
        if installed():
            launch("kickstart", "-k", f"{DOMAIN}/{LABEL}")
        else:
            start()
    else:
        launch("print", f"{DOMAIN}/{LABEL}")


if __name__ == "__main__":
    main()
