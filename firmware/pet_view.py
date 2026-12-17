import framebuf
import math
import random
from machine import PWM
from display import TelemetryDisplay, BAND, WIDTH, HEIGHT, rgb
from pet_font import draw_caption
from pet_touch import POINTS

EYE_X, EYE_Y, EYE_W, EYE_H = 24, 71, 272, 80
CAP_Y, CAP_H = 163, 40
FRAME_SECONDS = 0.038
FACE_SPI_HZ = 20_000_000
THEMES = (
    ("MATRIX GREEN", (94, 255, 136)),
    ("CYBER BLUE", (60, 200, 255)),
    ("AMBER", (255, 184, 63)),
    ("RED", (255, 79, 91)),
)
POSES = {
    # half-width, half-height, left/right rise, dark pupil
    "IDLE": (44, 30, 0, 0, True),
    "HAPPY": (46, 22, -1, -1, False),
    "SLEEP": (39, 3, 5, 5, False),
    "WAKE": (45, 28, 0, 0, True),
    "THINKING": (42, 16, -4, 4, True),
    "STRESSED": (39, 26, 4, -4, True),
    "HOT": (44, 12, 4, 4, False),
    "HUNGRY": (40, 15, 5, -5, True),
    "CHARGING": (44, 25, -2, -2, True),
    "CURIOUS": (39, 30, -3, 5, True),
    "OFFLINE": (43, 16, 5, 3, True),
    "LOVE": (43, 22, -2, -2, False),
    "BORED": (44, 12, 2, 2, True),
    "PARTY": (42, 26, 0, 0, True),
}


class PetView(TelemetryDisplay):
    def __init__(self, settings):
        self.settings = settings
        self.mode = "pet"
        self.header_color = rgb(192, 255, 215)
        self.subtle = rgb(29, 109, 65)
        self.edge = rgb(9, 53, 29)
        self.apply_theme()
        super().__init__()
        self.spi.init(baudrate=FACE_SPI_HZ)
        self.pwm = PWM(self.backlight, freq=1000)
        self.brightness()
        self.face_data = bytearray(EYE_W * EYE_H * 2)
        self.face = framebuf.FrameBuffer(self.face_data, EYE_W, EYE_H, framebuf.RGB565)
        self.caption_data = bytearray(WIDTH * CAP_H * 2)
        self.caption = framebuf.FrameBuffer(self.caption_data, WIDTH, CAP_H, framebuf.RGB565)
        self.eye_w, self.eye_h, self.left_y, self.right_y = 32.0, 2.0, 0.0, 0.0
        self.look_x = self.look_y = self.target_x = self.target_y = 0.0
        self.settle_at = self.blink_at = self.next_frame = 0
        self.blink_start = -4
        self.last_caption = None
        self.last_style = None

    def initialize(self):
        # The proven CYD initialization calls draw() before the backlight comes on.
        super().initialize()
        # Clear the telemetry splash prior to the first interactive frame.
        self.layout("pet")

    def apply_theme(self):
        base = THEMES[self.settings["theme"]][1]
        self.accent = rgb(*base)
        self.glow = rgb(*(v * 2 // 7 for v in base))
        self.soft = rgb(*(v // 6 for v in base))
        self.paper = rgb(*((v + 510) // 3 for v in base))

    def brightness(self, sleepy=False):
        percent = self.settings["brightness"]
        self.pwm.duty_u16(65535 * (min(percent, 14) if sleepy else percent) // 100)

    def layout(self, mode, point=0):
        self.mode = mode
        self.last_caption = None
        self.last_style = None
        if mode == "dashboard":
            super().draw()
            return
        for y in range(0, HEIGHT, BAND):
            self.surface.fill(0)
            text = self.text
            if mode == "pet":
                text("MATRIX PET", 17, 15-y, self.accent, 2)
                text("01 / " + self.settings["name"][:14], 18, 38-y, self.subtle)
                text("USB", 270, 18-y, self.subtle)
                self.surface.hline(16, 52-y, 288, self.edge)
                self.surface.hline(16, 209-y, 288, self.edge)
                text("MATRIX", 18, 220-y, self.subtle)
                text("PET", 274, 220-y, self.accent)
            elif mode == "menu":
                text("PET SETTINGS", 16, 12-y, self.accent, 2)
                labels = (
                    "BRIGHTNESS    -   %3d%%   +" % self.settings["brightness"],
                    "THEME         " + THEMES[self.settings["theme"]][0],
                    "EFFECTS       " + ("ON" if self.settings["effects"] else "OFF"),
                    "CALIBRATE TOUCH",
                    "BACK",
                )
                for idx, label in enumerate(labels):
                    at = 47 + idx * 34
                    self.surface.fill_rect(14, at-y, 292, 28, self.soft)
                    text(label, 22, at + 10-y, self.paper)
            elif mode == "calibration":
                x, sy = POINTS[point]
                text("TAP THE GREEN CROSS", 72, 110-y, self.paper)
                text("STEP %d / 3" % (point + 1), 117, 129-y, self.subtle)
                self.surface.hline(x-9, sy-y, 19, self.accent)
                self.surface.vline(x, sy-9-y, 19, self.accent)
            self.pixels(0, y, WIDTH, BAND, self.buffer)

    def dashboard(self, sample, online):
        self.sample, self.stale = sample, not online
        super().draw()

    def heart(self, face, x, y, color, size=1):
        for row, pattern in enumerate((0b0110110, 0b1111111, 0b1111111, 0b0111110, 0b0011100, 0b0001000)):
            for col in range(7):
                if pattern & (64 >> col):
                    face.fill_rect(x + col * size, y + row * size, size, size, color)

    def eye(self, cx, cy, width, height, mood, index, pupil):
        f = self.face
        glow = self.glow
        light = self.accent if mood not in ("SLEEP", "OFFLINE") else glow
        if mood in ("HAPPY", "LOVE") and height > 8:
            f.ellipse(cx, cy+4, width+3, height+6, glow, True, 3)
            f.ellipse(cx, cy+4, width, height+2, light, True, 3)
            f.ellipse(cx, cy+8, width-6, max(2, height-9), 0, True, 3)
        else:
            f.ellipse(cx, cy, width+3, height+3, glow, True)
            f.ellipse(cx, cy, width, height, light, True)
            if pupil and height > 9:
                px, py = cx + int(self.look_x), cy + int(self.look_y * height / 30)
                f.ellipse(px, py, 13, min(height-3, 17), self.soft, True)
                f.ellipse(px, py, 8, min(height-2, 12), 0, True)
                f.ellipse(px+6, py-5, 3, 3, self.paper, True)
        if mood in ("STRESSED", "HOT") and height > 8:
            slope = 1 if index == 0 else -1
            f.line(cx-31, cy-height-5*slope, cx+31, cy-height+5*slope, 0)
            f.line(cx-31, cy-height-5*slope+1, cx+31, cy-height+5*slope+1, 0)

    def code(self, now):
        for column in range(33):
            head = (int(now * (9 + column % 7)) + column * 13) % 18
            for tail in range(6):
                row = head - tail
                if 0 <= row < EYE_H // 8:
                    glyph = "0123456789ABCDEF"[(column * 13 + row * 9 + int(now * 5)) % 16]
                    self.face.text(glyph, 2+column*8, row*8, self.accent if not tail else self.glow)

    def draw_face(self, behavior, now):
        if now < self.next_frame:
            return
        self.next_frame = now + FRAME_SECONDS
        mood = behavior.mood
        if self.last_style != mood:
            self.brightness(mood == "SLEEP")
            self.last_style = mood
        effects = self.settings["effects"]
        if now >= self.settle_at:
            self.settle_at = now + random.uniform(.85, 3.2)
            self.target_x = random.randint(-14, 14)
            self.target_y = random.randint(-6, 6)
        if now >= self.blink_at:
            self.blink_start = now
            self.blink_at = now + random.uniform(2.4, 6.7)
        self.look_x += (self.target_x-self.look_x) * .23
        self.look_y += (self.target_y-self.look_y) * .23
        w, h, left, right, pupil = POSES[mood]
        self.eye_w += (w-self.eye_w)*.27
        self.eye_h += (h-self.eye_h)*.27
        self.left_y += (left-self.left_y)*.27
        self.right_y += (right-self.right_y)*.27
        phase = now - self.blink_start
        blink = max(.085, abs(phase-.078)/.078) if 0 <= phase <= .156 else 1
        breathe = math.sin(now * 2.2)
        age = min(behavior.interactions // 12 + int(behavior.sample.get("petAge") or 0) // 3, 5)
        pulse = behavior.animation(now)
        party = mood == "PARTY" or pulse == "dance"
        idle_y = (int(math.sin(now * 9) * 5) if party else 0)
        self.face.fill(0)
        if effects and now - behavior.boot < 1.6:
            self.code(now)
        else:
            if effects:
                for i in range(12):
                    x = (int(now * (8 + i % 4)) + i * 53) % EYE_W
                    y = (i * 13 + int(now * 6)) % EYE_H
                    if y < 9 or y > 70 or 117 < x < 155:
                        self.face.pixel(x, y, self.glow if i % 3 else self.accent)
            for i, rise in enumerate((self.left_y, self.right_y)):
                hub = 69 if i == 0 else 203
                if party:
                    hub += int(math.sin(now * 6 + i * 1.7) * 6)
                height = max(2, int((self.eye_h + breathe + (4 if mood == "CURIOUS" and i else 0)) * blink))
                self.eye(hub, 39+int(rise+breathe)+idle_y, int(self.eye_w)+age, height, mood, i, pupil)
            if effects and (pulse == "hearts" or mood == "LOVE"):
                for i in range(4):
                    self.heart(self.face, 7 + i * 78, 70-int((now*22+i*12) % 65),
                               self.accent if i % 2 else self.glow, 1 + i % 2)
            elif effects and (pulse == "spark" or (int(now) + behavior.interactions) % 137 == 119):
                for i in range(5):
                    x, y = 16 + (i*53) % 235, 8 + int((now * 32 + i*11) % 63)
                    self.face.hline(x-3, y, 7, self.accent)
                    self.face.vline(x, y-3, 7, self.accent)
        self.pixels(EYE_X, EYE_Y, EYE_W, EYE_H, self.face_data)
        self.draw_caption(behavior.message(now), mood, behavior.online(now))

    def draw_caption(self, message, mood, online):
        state = (message, mood, online)
        if state == self.last_caption:
            return
        self.last_caption = state
        self.caption.fill(0)
        if message:
            if len(message) > 35:
                cut = message.rfind(" ", 0, 35)
                cut = 35 if cut < 1 else cut
                lines = [message[:cut], message[cut:].strip()]
            else:
                lines = [message]
            width = max(len(line) for line in lines)*8+16
            height = 15 + len(lines)*9
            origin = (WIDTH-width)//2
            self.caption.fill_rect(origin, 3, width, height, self.soft)
            self.caption.rect(origin, 3, width, height, self.glow)
            for i, line in enumerate(lines):
                draw_caption(self.caption, line, (WIDTH-len(line)*8)//2, 9+i*9, self.paper)
        else:
            label = mood if online or mood == "SLEEP" else "OFFLINE"
            self.caption.text(label, (WIDTH-len(label)*8)//2, 17, self.subtle)
        self.pixels(0, CAP_Y, WIDTH, CAP_H, self.caption_data)
