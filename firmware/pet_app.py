import gc
import json
import os
import select
import sys
import time
from binascii import b2a_base64, crc32
from machine import WDT
from pet_logic import Behavior, clamp
from pet_touch import Touch, Gestures, DEFAULT_MAP, determinant, coordinates
from pet_view import PetView, THEMES

STATE = "pet-settings.json"
LIMIT = 1870
DEFAULTS = {"theme": 0, "brightness": 70, "effects": True, "interactions": 0, "name": "GLITCH"}
NUMBER_KEYS = (
    "cpu", "gpu", "ramPercent", "battery", "cpuTemp", "gpuTemp", "watts",
    "ramUsed", "ramTotal", "cores", "idleSeconds", "wakeCount", "petAge", "friendship",
)


def config():
    result = DEFAULTS.copy()
    for path in (STATE, STATE + ".tmp"):
        try:
            with open(path) as file:
                source = json.load(file)
            if isinstance(source, dict):
                result.update(source)
                break
        except (OSError, ValueError):
            pass
    for field, low, high in (("theme", 0, 3), ("brightness", 10, 100), ("interactions", 0, 2147483647)):
        value = result[field]
        result[field] = clamp(value, low, high) if type(value) is int else DEFAULTS[field]
    result["effects"] = result["effects"] is not False
    if not valid_name(result["name"]):
        result["name"] = DEFAULTS["name"]
    mapping = result.get("touch")
    if (not isinstance(mapping, (list, tuple)) or len(mapping) != 3 or
            not all(isinstance(point, (list, tuple)) and len(point) == 2 and
                    all(type(v) is int and 0 <= v <= 4095 for v in point) for point in mapping) or
            abs(determinant(mapping)) < 250000):
        result.pop("touch", None)
    return result


def valid_name(value):
    return isinstance(value, str) and 1 <= len(value) <= 14 and all(
        c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -" for c in value)


def checked(sample):
    if not isinstance(sample, dict) or type(sample.get("sample")) is not int:
        raise ValueError("sample")
    for field in NUMBER_KEYS:
        value = sample.get(field)
        if value is not None and (type(value) not in (int, float) or not -250 <= value <= 1e9):
            raise ValueError(field)
    for field, limit in (("activeApp", 80), ("clock", 8), ("powerState", 20), ("chip", 32)):
        value = sample.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > limit):
            raise ValueError(field)
    return sample


class Pet:
    def __init__(self):
        self.settings = config()
        self.behavior = Behavior(interactions=self.settings["interactions"])
        self.view = PetView(self.settings)
        self.touch = Touch()
        self.gestures = Gestures()
        self.clock = time.ticks_ms()
        self.now = 0.0
        self.sample_seq = 0
        self.mode = "pet"
        self.last_online = False
        self.last_draw_seq = -1
        self.last_anim = 0.0
        self.last_touch = 0.0
        self.touch_samples = 0
        self.raw = None
        self.calibration = []
        self.cal_lift = True
        self.cal_reads = []
        self.cal_timeout = 0.0
        self.save_at = None
        self.line = bytearray()
        self.bad_line = False
        self.line_at = 0
        self.poll = select.poll()
        self.poll.register(sys.stdin, select.POLLIN)

    def persistence(self):
        self.settings["interactions"] = self.behavior.interactions
        try:
            with open(STATE + ".tmp", "w") as file:
                json.dump(self.settings, file)
            os.rename(STATE + ".tmp", STATE)
        except OSError as error:
            print("MATRIX WARN save", error)

    def schedule_save(self, delay=1):
        due = self.now + delay
        self.save_at = due if self.save_at is None else min(self.save_at, due)

    def show(self, mode):
        self.mode = mode
        self.view.brightness()
        if mode == "dashboard":
            self.view.sample = self.behavior.sample
            self.view.stale = not self.behavior.online(self.now)
        if mode == "calibration":
            self.calibration = []
            self.cal_lift = False
            self.cal_reads = []
            self.cal_timeout = self.now + 75
        self.view.layout(mode)

    def calibrate(self, raw):
        if self.now >= self.cal_timeout:
            self.show("menu")
        elif raw:
            if not self.cal_lift:
                return
            self.cal_reads.append(raw[:2])
            if len(self.cal_reads) < 5:
                return
            point = tuple(sorted(items)[2] for items in zip(*self.cal_reads))
            self.calibration.append(point)
            self.cal_lift = False
            self.cal_reads = []
            if len(self.calibration) == 3:
                if abs(determinant(self.calibration)) >= 250000:
                    self.settings["touch"] = self.calibration
                    self.schedule_save()
                    self.show("menu")
                else:
                    self.show("calibration")
            else:
                self.view.layout("calibration", len(self.calibration))
        else:
            self.cal_lift = True
            self.cal_reads = []

    def gesture(self, gesture, x=0, y=0):
        if self.mode == "menu":
            if gesture == "hold" or gesture in ("left", "right"):
                self.show("pet")
            elif gesture == "tap" and 47 <= y < 217:
                item = (y-47)//34
                if item == 0:
                    self.settings["brightness"] = clamp(self.settings["brightness"] + (10 if x >= 160 else -10), 10, 100)
                elif item == 1:
                    self.settings["theme"] = (self.settings["theme"]+1) % len(THEMES)
                    self.view.apply_theme()
                elif item == 2:
                    self.settings["effects"] = not self.settings["effects"]
                elif item == 3:
                    self.show("calibration")
                    return
                else:
                    self.show("pet")
                    return
                self.schedule_save()
                self.show("menu")
            return
        if gesture == "hold":
            self.show("menu")
        elif gesture == "left" and self.mode != "dashboard":
            self.show("dashboard")
        elif gesture == "right" and self.mode != "pet":
            self.show("pet")
        elif gesture in ("tap", "stroke", "double"):
            self.behavior.touch(gesture, self.now)
            self.schedule_save(9)

    def read_touch(self):
        raw = self.touch.raw()
        if raw:
            self.raw = raw
            self.touch_samples += 1
        if self.mode == "calibration":
            self.calibrate(raw)
        else:
            mapping = self.settings.get("touch", DEFAULT_MAP)
            pos = coordinates(raw[0], raw[1], mapping) if raw else None
            event = self.gestures.update(pos, self.now)
            if event:
                self.gesture(*event)

    def status(self):
        return {
            "version": 2, "mode": self.mode, "emotion": self.behavior.mood,
            "event": self.behavior.last_event, "eventSeq": self.behavior.event_number,
            "interactions": self.behavior.interactions, "theme": self.settings["theme"],
            "effects": self.settings["effects"], "brightness": self.settings["brightness"],
            "name": self.settings["name"], "calibrated": "touch" in self.settings,
            "touchReads": self.touch_samples, "lcdId": self.view.panel_id.hex(),
            "madctl": self.view.madctl, "inverted": self.view.inverted,
        }

    def send_panel(self):
        with open("panel.html", "rb") as file:
            while True:
                chunk = file.read(192)
                if not chunk:
                    break
                print("MATRIX UI " + b2a_base64(chunk).decode().strip())
        print("MATRIX END")

    def esp_status(self):
        return {
            "chip": "ESP32-D0WD-V3", "seq": self.sample_seq, "heap": gc.mem_free(),
            "screen": self.view.driver, "lcdId": self.view.panel_id.hex(),
            "madctl": self.view.madctl, "pixelFormat": self.view.pixel_format,
            "inverted": self.view.inverted,
        }

    def put(self, payload, legacy=False):
        sample = checked(json.loads(payload))
        self.behavior.update(sample, self.now)
        self.behavior.tick(self.now)
        self.sample_seq += 1
        response = dict(sample) if legacy else {"sample": sample["sample"]}
        response["esp"] = self.esp_status()
        response["pet"] = self.status()
        print(("MATRIX DATA " if legacy else "MATRIX ACK ") + json.dumps(response))

    def command(self):
        line = bytes(self.line)
        if line == b"PANEL":
            self.send_panel()
        elif line == b"PET?":
            print("MATRIX PET " + json.dumps(self.status()))
        elif line.startswith(b"PET "):
            try:
                signature, payload = line[4:].split(b" ", 1)
                if len(signature) != 8 or int(signature, 16) != crc32(payload) & 0xFFFFFFFF:
                    raise ValueError("CRC")
                self.put(payload)
            except (ValueError, TypeError):
                print("MATRIX ERR invalid PET frame")
        elif line.startswith(b"PUT "):
            try:
                self.put(line[4:], legacy=True)
            except (ValueError, TypeError):
                print("MATRIX ERR invalid sample")
        elif line.startswith(b"LOCAL "):
            # Fixed USB-only diagnostics/actions. There is no code evaluation.
            action = line[6:].decode()
            if action in ("tap", "stroke", "double", "hold", "left", "right"):
                self.gesture(action)
            elif action == "calibrate":
                self.show("calibration")
            elif action in ("pet", "dashboard", "menu"):
                self.show(action)
            elif action.startswith("name ") and valid_name(action[5:]):
                self.settings["name"] = action[5:]
                self.schedule_save()
                self.show(self.mode if self.mode != "calibration" else "menu")
            elif action == "raw":
                print("MATRIX RAW " + json.dumps({"last": self.raw, "irq": self.touch.irq()}))
            print("MATRIX PET " + json.dumps(self.status()))

    def accept(self, char):
        if char in ("\r", "\n"):
            if not self.bad_line and self.line:
                self.command()
            self.line = bytearray()
            self.bad_line = False
        elif len(self.line) < LIMIT and not self.bad_line and len(char) == 1 and 32 <= ord(char) <= 126:
            self.line.append(ord(char))
        else:
            self.bad_line = True
        self.line_at = self.now

    def run(self, watchdog=True):
        wdt = WDT(timeout=9000) if watchdog else None
        print("MATRIX READY 2")
        while True:
            tick = time.ticks_ms()
            self.now += time.ticks_diff(tick, self.clock) / 1000
            self.clock = tick
            if wdt:
                wdt.feed()
            for _ in range(120):
                if not self.poll.poll(0):
                    break
                self.accept(sys.stdin.read(1))
            if self.now - self.last_touch >= .024:
                self.read_touch()
                self.last_touch = self.now
            if (self.line or self.bad_line) and self.now - self.line_at > .8:
                self.line = bytearray()
                self.bad_line = False
            if not self.line and not self.bad_line:
                online = self.behavior.online(self.now)
                self.behavior.tick(self.now)
                if self.mode == "pet":
                    self.view.draw_face(self.behavior, self.now)
                elif self.mode == "dashboard":
                    if self.sample_seq != self.last_draw_seq or online != self.last_online:
                        self.view.dashboard(self.behavior.sample, online)
                        self.last_draw_seq = self.sample_seq
                        self.last_online = online
                    elif self.now - self.last_anim > .2:
                        self.view.animate()
                        self.last_anim = self.now
            if self.save_at is not None and self.now >= self.save_at:
                self.persistence()
                self.save_at = None
            time.sleep_ms(2)
