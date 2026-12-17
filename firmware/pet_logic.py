"""Small deterministic behavior engine shared with host-side tests."""
EMOTIONS = (
    "IDLE", "HAPPY", "SLEEP", "WAKE", "THINKING", "STRESSED", "HOT",
    "HUNGRY", "CHARGING", "CURIOUS", "OFFLINE", "LOVE", "BORED", "PARTY",
)
ANIMATIONS = ("none", "blink", "hearts", "spark", "dance")
TEXT = {
    "WAKE": "Я проснулся!",
    "HOT": "Мне жарковато!",
    "STRESSED": "Пора немного отдохнуть.",
    "HUNGRY": "Скоро нужна зарядка.",
    "CHARGING": "О, зарядка!",
    "OFFLINE": "Жду связи с Маком.",
    "BORED": "Я скучаю.",
    "LOVE": "Мне приятно!",
    "PARTY": "Танцуем!",
}
PRIORITY = {"CURIOUS": 1, "HAPPY": 2, "CHARGING": 3, "WAKE": 4, "LOVE": 5}


def number(value, default=0):
    return value if type(value) in (float, int) else default


def clamp(value, low, high):
    return min(high, max(low, value))


def safe_message(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 56:
        return ""
    if not all(c in " .,!?:-0123456789" or "А" <= c <= "я" or c in "Ёё" for c in value):
        return ""
    return value.strip()


class Behavior:
    def __init__(self, now=0, interactions=0):
        self.last_packet = None
        self.last_touch = now
        self.boot = now
        self.last_event = ""
        self.event_number = 0
        self.interactions = interactions
        self.recent = ""
        self.recent_until = now
        self.recent_since = now
        self.hot = False
        self.stress_since = None
        self.stressed = False
        self.low = False
        self.asleep = False
        self.was_online = False
        self.previous_app = ""
        self.was_charging = None
        self.previous_wake = None
        self.thinking = False
        self.sample = {}
        self.reply = None
        self.reply_until = now
        self.reply_id = None
        self.mood = "OFFLINE"
        self.since = now

    def event(self, event, mood, now, duration=4):
        self.last_event = event
        self.event_number += 1
        if now >= self.recent_until or PRIORITY.get(mood, 0) >= PRIORITY.get(self.recent, 0):
            self.recent = mood
            self.recent_since = now
            self.recent_until = now + duration

    def touch(self, gesture, now):
        self.last_touch = now
        self.interactions += 1
        self.asleep = False
        mood = {"stroke": "LOVE", "double": "HAPPY"}.get(gesture, "HAPPY")
        self.event(gesture, mood, now, 6 if gesture != "tap" else 3.5)

    def update(self, sample, now):
        first = not self.online(now)
        previous_sleep = self.asleep
        self.last_packet = now
        self.sample = sample
        app = sample.get("activeApp")
        charge = sample.get("powerState") in ("CHARGING", "AC POWER")
        wake = sample.get("wakeCount")
        battery = number(sample.get("battery"), 100)
        temperature = sample.get("cpuTemp")
        cpu = sample.get("cpu")
        if type(temperature) in (float, int):
            self.hot = number(temperature) >= (72 if self.hot else 81)
        else:
            self.hot = False
        if type(cpu) not in (float, int) or number(cpu) < (65 if self.stressed else 85):
            self.stressed = False
            self.stress_since = None
        elif self.stress_since is None:
            self.stress_since = now
        else:
            self.stressed = now - self.stress_since >= 14
        self.low = not charge and battery <= (22 if self.low else 15)
        self.thinking = sample.get("aiThinking") is True
        reply = sample.get("petReply")
        if isinstance(reply, dict):
            message = safe_message(reply.get("message"))
            animation = reply.get("animation")
            emotion = reply.get("emotion")
            ident = reply.get("id")
            if message and emotion in EMOTIONS and animation in ANIMATIONS and type(ident) is int and ident != self.reply_id:
                self.reply_id = ident
                self.reply = (emotion, message, animation)
                self.reply_until = now + 9
        if first:
            self.event("connect", "WAKE", now, 4)
        elif self.was_charging is False and charge:
            self.event("charge", "CHARGING", now, 5)
        elif wake is not None and self.previous_wake is not None and wake != self.previous_wake:
            self.event("return", "WAKE", now, 5)
        elif previous_sleep and not self.wants_sleep(now):
            self.event("return", "WAKE", now, 5)
        elif app and self.previous_app and app != self.previous_app:
            self.event("app", "CURIOUS", now, 2.4)
        self.was_charging = charge
        self.previous_wake = wake
        if isinstance(app, str):
            self.previous_app = app

    def online(self, now):
        return self.last_packet is not None and now - self.last_packet < 8

    def wants_sleep(self, now):
        if now - self.last_touch < 15:
            return False
        if not self.online(now):
            return now - max(self.last_touch, self.last_packet or self.boot) >= 55
        return (self.sample.get("locked") is True or self.sample.get("sleeping") is True or
                number(self.sample.get("idleSeconds")) >= 270 or
                self.sample.get("night") is True and number(self.sample.get("idleSeconds")) >= 45)

    def tick(self, now):
        online = self.online(now)
        if self.was_online and not online:
            self.event("disconnect", "OFFLINE", now, 0)
            self.reply = None
            self.reply_until = now
        self.was_online = online
        self.asleep = self.wants_sleep(now)
        reply = self.reply if now < self.reply_until else None
        if self.asleep:
            mood = "SLEEP"
        elif self.recent == "LOVE" and now < self.recent_until:
            mood = "LOVE"
        elif online and self.hot:
            mood = "HOT"
        elif (online and self.thinking and not self.low and not self.stressed and
              now - self.recent_since >= .85):
            mood = "THINKING"
        elif now < self.recent_until:
            mood = self.recent
        elif not online:
            mood = "OFFLINE"
        elif self.low:
            mood = "HUNGRY"
        elif self.stressed:
            mood = "STRESSED"
        elif reply and reply[0] in ("IDLE", "HAPPY", "CURIOUS", "BORED", "PARTY", "LOVE"):
            mood = reply[0]
        elif self.sample.get("music") is True:
            mood = "PARTY"
        elif now - self.last_touch >= (240 + min(self.interactions, 60)):
            mood = "BORED"
        elif self.sample.get("powerState") == "CHARGING":
            mood = "CHARGING"
        else:
            mood = "IDLE"
        if mood != self.mood:
            self.mood, self.since = mood, now
        return mood

    def message(self, now):
        if self.reply and now < self.reply_until and self.mood not in ("SLEEP", "HOT", "OFFLINE"):
            return self.reply[1]
        if now - self.since < 5 and self.mood != "OFFLINE":
            return TEXT.get(self.mood, "")
        return ""

    def animation(self, now):
        if self.reply and now < self.reply_until and self.mood not in ("SLEEP", "HOT", "OFFLINE"):
            return self.reply[2]
        if now < self.recent_until:
            return "hearts" if self.recent == "LOVE" else "spark" if self.last_event == "double" else "none"
        return "none"
