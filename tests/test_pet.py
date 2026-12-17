import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "firmware"), str(ROOT / "mac")]
sys.modules.setdefault("machine", types.SimpleNamespace(Pin=object, SPI=object))

from ai import generate, validate
from pet_logic import Behavior, safe_message
from pet_touch import DEFAULT_MAP, Gestures, POINTS, coordinates


def sample(**changes):
    return {"cpu": 25, "cpuTemp": 52, "battery": 60, "powerState": "ON BATTERY",
            "idleSeconds": 0, "activeApp": "Finder", **changes}


class BehaviorTests(unittest.TestCase):
    def test_hot_hysteresis_and_reconnect(self):
        pet = Behavior()
        self.assertEqual(pet.tick(0), "OFFLINE")
        pet.update(sample(), 1)
        self.assertEqual(pet.tick(1), "WAKE")
        for now, temp, expected in ((6, 82, "HOT"), (8, 77, "HOT"), (10, 70, "IDLE")):
            pet.update(sample(cpuTemp=temp), now)
            self.assertEqual(pet.tick(now), expected)
        self.assertEqual(pet.tick(19), "OFFLINE")
        pet.update(sample(), 23)
        self.assertEqual(pet.tick(23), "WAKE")

    def test_sustained_cpu_and_low_battery(self):
        pet = Behavior()
        for now in range(0, 19, 2):
            pet.update(sample(cpu=90), now)
            pet.tick(now)
        self.assertEqual(pet.tick(18), "STRESSED")
        pet.update(sample(cpu=64, battery=14), 20)
        self.assertEqual(pet.tick(20), "HUNGRY")
        pet.update(sample(battery=19), 22)
        self.assertEqual(pet.tick(22), "HUNGRY")
        pet.update(sample(battery=20, powerState="CHARGING"), 24)
        self.assertEqual(pet.tick(24), "CHARGING")

    def test_sleep_wake_love_and_party(self):
        pet = Behavior(interactions=20)
        pet.update(sample(idleSeconds=280), 300)
        self.assertEqual(pet.tick(300), "SLEEP")
        pet.update(sample(), 302)
        self.assertEqual(pet.tick(302), "WAKE")
        pet.touch("stroke", 303)
        self.assertEqual(pet.tick(303), "LOVE")
        self.assertEqual(pet.animation(304), "hearts")
        self.assertEqual(pet.interactions, 21)
        pet.update(sample(music=True), 309)
        self.assertEqual(pet.tick(309), "PARTY")

    def test_double_tap_then_thinking(self):
        pet = Behavior()
        pet.update(sample(), 0)
        pet.touch("double", 5)
        pet.update(sample(aiThinking=True), 5.2)
        self.assertEqual(pet.tick(5.2), "HAPPY")
        self.assertEqual(pet.tick(6.1), "THINKING")

    def test_thinking_curious_and_bored(self):
        pet = Behavior()
        pet.update(sample(), 0)
        pet.update(sample(activeApp="Preview"), 5)
        self.assertEqual(pet.tick(5), "CURIOUS")
        pet.update(sample(activeApp="Preview", aiThinking=True), 8)
        self.assertEqual(pet.tick(8), "THINKING")
        pet.update(sample(activeApp="Preview"), 245)
        self.assertEqual(pet.tick(245), "WAKE")
        pet.update(sample(activeApp="Preview"), 250)
        self.assertEqual(pet.tick(250), "BORED")


class GestureTests(unittest.TestCase):
    def test_reversed_axis_calibration(self):
        # Rotated sensor with a reversed axis and a small cross-axis offset.
        raw = ((3600, 350), (3590, 3600), (300, 330))
        for (x, y), expected in zip(raw, POINTS):
            self.assertEqual(coordinates(x, y, raw), expected)

    def test_usb_left_default_horizontal_motion(self):
        left = coordinates(2400, 2900, DEFAULT_MAP)
        right = coordinates(2400, 950, DEFAULT_MAP)
        self.assertGreater(right[0] - left[0], 150)
        self.assertLess(abs(right[1] - left[1]), 10)

    def test_swipe(self):
        gesture = Gestures()
        gesture.update((240, 100), 0)
        gesture.update((100, 103), .22)
        gesture.update(None, .24)
        self.assertEqual(gesture.update(None, .27), ("left", 100, 103))

    def test_double_and_hold(self):
        gesture = Gestures()
        self.assertIsNone(gesture.update((80, 90), 0))
        gesture.update(None, .075)
        self.assertIsNone(gesture.update(None, .1))
        gesture.update((81, 90), .17)
        gesture.update(None, .24)
        self.assertEqual(gesture.update(None, .28), ("double", 81, 90))
        gesture.update((30, 50), 1.0)
        self.assertEqual(gesture.update((30, 50), 1.8), ("hold", 30, 50))
        self.assertIsNone(gesture.update((30, 50), 2.0))

    def test_stroke(self):
        gesture = Gestures()
        for pos, t in (((100, 100), 0), ((137, 112), .22), ((120, 122), .42), ((101, 100), .56)):
            gesture.update(pos, t)
        gesture.update(None, .59)
        self.assertEqual(gesture.update(None, .62), ("stroke", 101, 100))


class SpeechTests(unittest.TestCase):
    reply = {"emotion": "HAPPY", "message": "Я на связи!", "animation": "spark"}
    profile = {"name": "GLITCH", "ageDays": 2, "friendship": 13}

    def test_validate_rejects_non_display_content(self):
        self.assertEqual(validate(self.reply), self.reply)
        for text in ("https://example.org", "Привет\nещё", "А" * 57, "Привет 🐈"):
            self.assertFalse(safe_message(text))
            with self.assertRaises(ValueError):
                validate({**self.reply, "message": text})

    @patch("ai.fetch")
    def test_ollama_output(self, fetch):
        import json
        fetch.return_value = {"message": {"content": json.dumps(self.reply)}}
        self.assertEqual(generate("ollama", None, "double", self.profile), self.reply)
        self.assertTrue(fetch.call_args.kwargs["local"])

    @patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"})
    @patch("ai.fetch")
    def test_openai_responses_output(self, fetch):
        import json
        fetch.return_value = {"output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(self.reply)}
        ]}]}
        self.assertEqual(generate("openai", None, "double", self.profile), self.reply)
        self.assertFalse(fetch.call_args.args[1]["store"])
        self.assertNotIn("activeApp", str(fetch.call_args.args[1]))


if __name__ == "__main__":
    unittest.main()
