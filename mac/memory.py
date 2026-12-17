import json
import os
import tempfile
import time
from pathlib import Path


def load_object(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class Memory:
    def __init__(self, directory):
        self.path = Path(directory) / "memory.json"
        saved = load_object(self.path)
        birthday = saved.get("born")
        self.birthday = birthday if type(birthday) in (float, int) and 0 < birthday <= time.time() else time.time()
        self.data = {"born": self.birthday, "name": "GLITCH", "mood": "OFFLINE",
                     "interactions": 0, "preferences": {}}
        self.data.update({key: saved[key] for key in ("name", "mood", "interactions", "preferences") if key in saved})
        if type(self.data["interactions"]) is not int or self.data["interactions"] < 0:
            self.data["interactions"] = 0
        self.saved_at = float("-inf")
        self.dirty = True

    def observe(self, pet):
        if not pet:
            return
        current = {
            "name": pet.get("name", "GLITCH"),
            "mood": pet.get("emotion", "OFFLINE"),
            "interactions": max(self.data["interactions"], pet.get("interactions", 0)),
            "preferences": {k: pet.get(k) for k in ("theme", "effects", "brightness")},
        }
        if any(self.data[key] != value for key, value in current.items()):
            self.data.update(current)
            self.dirty = True
        if self.dirty and time.monotonic() - self.saved_at >= 10:
            self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False) as file:
            staging = Path(file.name)
            json.dump(self.profile(), file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        try:
            os.replace(staging, self.path)
        finally:
            staging.unlink(missing_ok=True)
        self.dirty = False
        self.saved_at = time.monotonic()

    def profile(self):
        interactions = self.data["interactions"]
        days = max(0, int((time.time() - self.birthday)/86400))
        friendship = min(100, 8 + int(interactions ** .5 * 6) + days)
        return {**self.data, "ageDays": days, "friendship": friendship}
