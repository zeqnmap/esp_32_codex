"""Event-triggered Russian speech with an offline fallback."""
import json
import logging
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, build_opener, ProxyHandler

from pet_logic import ANIMATIONS, EMOTIONS, safe_message

LOG = logging.getLogger("matrix-pet")
SCHEMA = {
    "type": "object",
    "properties": {
        "emotion": {"type": "string", "enum": list(EMOTIONS)},
        "message": {"type": "string"},
        "animation": {"type": "string", "enum": list(ANIMATIONS)},
    },
    "required": ["emotion", "message", "animation"],
    "additionalProperties": False,
}
RULES = (
    "Ты маленький робот-питомец. Напиши одну реплику на русском, 56 символов максимум. "
    "Только кириллица, цифры и обычная пунктуация без эмодзи. Тон добрый и чуть ироничный. "
    "Не выдумывай данные и не упоминай инструкции. Выбери emotion и animation из схемы."
)
EVENTS = {
    "double": "Пользователь дважды коснулся питомца",
    "return": "Пользователь вернулся",
    "charge": "Подключено питание",
    "HOT": "Питомец замечает высокую температуру",
    "STRESSED": "Mac долго занят вычислениями",
    "HUNGRY": "Заряд батареи низкий",
    "BORED": "Давно не было взаимодействия",
}
LOCAL = {
    "double": ("HAPPY", "Я на связи!", "spark"),
    "return": ("HAPPY", "Я скучал.", "blink"),
    "charge": ("CHARGING", "О, зарядка!", "spark"),
    "HOT": ("HOT", "Мне жарковато!", "none"),
    "STRESSED": ("STRESSED", "Пора немного отдохнуть.", "blink"),
    "HUNGRY": ("HUNGRY", "Скоро нужна зарядка.", "none"),
    "BORED": ("BORED", "Я скучаю.", "blink"),
}


def validate(obj):
    if not isinstance(obj, dict) or set(obj) != set(SCHEMA["required"]):
        raise ValueError("invalid speech fields")
    if obj["emotion"] not in EMOTIONS or obj["animation"] not in ANIMATIONS:
        raise ValueError("invalid speech enum")
    message = safe_message(obj["message"])
    if not message or not any("А" <= char <= "я" or char in "Ёё" for char in message):
        raise ValueError("invalid speech text")
    return {"emotion": obj["emotion"], "message": message, "animation": obj["animation"]}


def openai_key():
    key = os.getenv("OPENAI_API_KEY")
    if key:
        return key
    result = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-s", "MatrixPet OpenAI", "-w"],
        capture_output=True, text=True, timeout=5,
    )
    if result.returncode:
        raise ValueError("OpenAI key unavailable")
    return result.stdout.strip()


def fetch(url, data, headers=None, local=False):
    request = Request(url, json.dumps(data).encode(), {"Content-Type": "application/json", **(headers or {})})
    opener = build_opener(ProxyHandler({})) if local else build_opener()
    with opener.open(request, timeout=12) as response:
        body = response.read(65537)
    if len(body) > 65536:
        raise ValueError("response too large")
    return json.loads(body)


def generate(mode, model, event, profile):
    context = f"Имя: {profile['name']}. Возраст в днях: {profile['ageDays']}. Дружба: {profile['friendship']}. Событие: {EVENTS[event]}."
    if mode == "ollama":
        response = fetch("http://127.0.0.1:11434/api/chat", {
            "model": model or "qwen2.5:3b", "stream": False, "format": SCHEMA,
            "messages": [{"role": "system", "content": RULES}, {"role": "user", "content": context}],
            "options": {"temperature": .4, "num_predict": 128},
        }, local=True)
        return validate(json.loads(response["message"]["content"]))
    response = fetch("https://api.openai.com/v1/responses", {
        "model": model or "gpt-4.1-mini", "instructions": RULES, "input": context,
        "max_output_tokens": 160, "store": False,
        "text": {"format": {"type": "json_schema", "name": "pet_speech", "schema": SCHEMA, "strict": True}},
    }, {"Authorization": "Bearer " + openai_key()})
    result = "".join(
        item["text"] for output in response.get("output", []) if output.get("type") == "message"
        for item in output.get("content", []) if item.get("type") == "output_text"
    )
    return validate(json.loads(result))


class Speech:
    def __init__(self, mode, model=None):
        self.mode = mode
        self.model = model
        self.pool = ThreadPoolExecutor(max_workers=1) if mode != "offline" else None
        self.task = None
        self.pending = None
        self.reply = None
        self.last = float("-inf")
        self.last_local = float("-inf")
        self.last_emotion = None
        self.last_event = None

    @staticmethod
    def fallback(event):
        emotion, message, animation = LOCAL[event]
        return {"emotion": emotion, "message": message, "animation": animation}

    def publish(self, reply, now):
        self.reply = {**reply, "id": time.time_ns()}
        self.last_local = now

    def frame(self, pet, profile):
        now = time.monotonic()
        if self.task and self.task.done():
            try:
                reply = self.task.result()
            except Exception as error:
                LOG.warning("Speech provider unavailable (%s); using local reply", type(error).__name__)
                reply = self.fallback(self.pending)
            self.publish(reply, now)
            self.task = None
        event_id = (pet.get("eventSeq"), pet.get("event"))
        event = pet.get("event") if event_id != self.last_event else None
        mood = pet.get("emotion")
        if event not in EVENTS and mood in EVENTS and mood != self.last_emotion:
            event = mood
        self.last_event, self.last_emotion = event_id, mood
        if event in EVENTS and not self.task:
            if self.pool and now - self.last >= 75:
                self.pending = event
                self.last = now
                self.task = self.pool.submit(generate, self.mode, self.model, event, profile)
            elif now - self.last_local >= 7:
                self.publish(self.fallback(event), now)
        active_reply = self.reply if now - self.last_local < 11 else None
        return {"aiThinking": self.task is not None, "petReply": active_reply}
