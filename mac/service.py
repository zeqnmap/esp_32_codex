"""Matrix Link transport extended with PET framing and optional speech."""
import argparse
import atexit
import json
import logging
from pathlib import Path
import errno
import queue
import re
import signal
import subprocess
import threading
import time
import zlib

from ai import Speech
from bridge import Link, serve
from memory import Memory, load_object

LOG = logging.getLogger("matrix-pet")
HOME = Path.home() / "Library/Application Support/MatrixPet"
ACTIONS = {"tap", "stroke", "double", "hold", "left", "right", "pet", "dashboard", "menu", "calibrate"}


class Context:
    def __init__(self, path):
        self.path = path
        self.proc = None
        self.last = {}
        self.updated = 0
        self.closing = threading.Event()
        if path.is_file():
            atexit.register(self.close)
            threading.Thread(target=self.run, name="mac-context", daemon=True).start()
        else:
            LOG.warning("No macOS context helper at %s", path)

    def close(self):
        self.closing.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def run(self):
        while not self.closing.is_set():
            try:
                with subprocess.Popen([str(self.path)], stdout=subprocess.PIPE, text=True) as proc:
                    self.proc = proc
                    for line in proc.stdout:
                        self.last = json.loads(line)
                        self.updated = time.monotonic()
            except (OSError, ValueError):
                LOG.warning("macOS context helper interrupted")
            self.closing.wait(2)

    def current(self):
        return self.last if time.monotonic()-self.updated <= 7 else {}


class PetLink(Link):
    def __init__(self, device, memory, context, speech, device_name=None):
        super().__init__(device)
        self.profile = memory
        self.context = context
        self.speech = speech
        self.device_name = device_name
        self.pet = {}
        self.extended = False
        self.actions = queue.Queue(maxsize=8)

    def connected(self, port):
        self.pet = {}
        self.extended = False
        port.write(b"\nPET?\n")
        try:
            for reply in self.receive(port, 2):
                if reply.startswith(b"PET "):
                    self.pet = json.loads(reply[4:])
                    self.extended = self.pet.get("version") == 2
                    break
        except TimeoutError:
            pass
        if self.extended and self.device_name and self.pet.get("name") != self.device_name:
            self.dispatch(port, "name " + self.device_name)
        LOG.info("USB connected (%s, %s)", port.port, "MATRIX PET" if self.extended else "Matrix Link")

    def disconnected(self):
        if self.extended:
            try:
                self.profile.save()
            except OSError as error:
                LOG.warning("Local pet memory unavailable (errno %s)", error.errno or errno.EIO)
        self.extended = False
        self.pet = {}

    def add_action(self, action):
        if not isinstance(action, str) or not (
            action in ACTIONS or re.fullmatch(r"name [A-Z0-9][A-Z0-9 -]{0,13}", action)
        ):
            return 400
        if not self.extended:
            return 503
        try:
            self.actions.put_nowait(action)
            return 202
        except queue.Full:
            return 429

    def dispatch(self, port, action):
        port.write(("\nLOCAL " + action + "\n").encode("ascii"))
        for line in self.receive(port, 3):
            if line.startswith(b"PET "):
                self.pet = json.loads(line[4:])
                return

    def send_sample(self, port, sample):
        if not self.extended:
            return super().send_sample(port, sample)
        try:
            action = self.actions.get_nowait()
        except queue.Empty:
            action = None
        if action:
            self.dispatch(port, action)
        self.profile.observe(self.pet)
        profile = self.profile.profile()
        sample.update(self.context.current())
        sample.update({"petAge": profile["ageDays"], "friendship": profile["friendship"]})
        sample.update(self.speech.frame(self.pet, profile))
        payload = json.dumps(sample, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()
        packet = b"\nPET %08x " % (zlib.crc32(payload) & 0xFFFFFFFF) + payload + b"\n"
        if len(packet) >= 1870:
            raise ValueError("telemetry frame too large")
        # Pace writes across TFT transfers. The ESP can explicitly reject a
        # corrupted frame, in which case sending the same sample is safe.
        for attempt in range(2):
            for offset in range(0, len(packet), 40):
                port.write(packet[offset:offset+40])
                time.sleep(.017)
            for line in self.receive(port):
                if line.startswith(b"ACK "):
                    answer = json.loads(line[4:])
                    if answer.get("sample") == sample["sample"] and isinstance(answer.get("pet"), dict):
                        self.pet = answer["pet"]
                        return {**sample, **answer}
                elif line.startswith(b"ERR "):
                    if attempt:
                        raise ValueError("ESP32 rejected telemetry frame twice")
                    break
        raise TimeoutError("ESP32 did not acknowledge telemetry")

    def state(self):
        return {**super().state(), "pet": self.pet or None, "profile": self.profile.profile(),
                "aiMode": self.speech.mode, "aiThinking": self.speech.task is not None}


def stop_service(signum, frame):
    raise SystemExit(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=HOME)
    parser.add_argument("--helper", type=Path)
    parser.add_argument("--device")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--mode", choices=("offline", "ollama", "openai"))
    parser.add_argument("--model")
    args = parser.parse_args()
    args.home.mkdir(parents=True, mode=0o700, exist_ok=True)
    prefs = load_object(args.home / "config.json")
    mode = args.mode or prefs.get("mode") or "offline"
    if mode not in ("offline", "ollama", "openai"):
        parser.error("Unknown mode in config.json")
    name = prefs.get("name")
    if name and (not isinstance(name, str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9 -]{0,13}", name)):
        parser.error("Name must have 1–14 uppercase Latin letters, digits, spaces or hyphens")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    memory = Memory(args.home)
    helper = args.helper or args.home / "bin/context"
    context = Context(helper)
    link = PetLink(args.device or prefs.get("device"), memory, context,
                   Speech(mode, args.model or prefs.get("model")), name)
    signal.signal(signal.SIGTERM, stop_service)
    try:
        serve(link, args.port)
    finally:
        context.close()


if __name__ == "__main__":
    main()
