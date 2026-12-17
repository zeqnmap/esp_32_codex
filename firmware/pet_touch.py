"""XPT2046 on the independent CYD VSPI bus."""
from machine import Pin, SPI

POINTS = ((24, 24), (295, 24), (24, 215))
# Measured with the screen at MADCTL 0xA8 and the USB connector on the left.
# Across the display, raw Y decreases; down the display, raw X decreases.
DEFAULT_MAP = ((3400, 3400), (3500, 480), (580, 3520))


def determinant(points):
    (ax, ay), (bx, by), (cx, cy) = points
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def coordinates(x, y, points):
    (ax, ay), (bx, by), (cx, cy) = points
    det = determinant(points)
    screen_x = 24 + 271 * ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) // det
    screen_y = 24 + 191 * ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) // det
    return max(0, min(319, screen_x)), max(0, min(239, screen_y))


class Touch:
    def __init__(self):
        self.irq = Pin(36, Pin.IN)
        self.cs = Pin(33, Pin.OUT, value=1)
        self.spi = SPI(2, baudrate=1000000, sck=Pin(25), mosi=Pin(32), miso=Pin(39))
        self.tx = bytearray(3)
        self.rx = bytearray(3)

    def channel(self, cmd):
        self.tx[0] = cmd
        self.spi.write_readinto(self.tx, self.rx)
        return (self.rx[1] << 8 | self.rx[2]) >> 3 & 4095

    def raw(self, force=False):
        if not force and self.irq():
            return None
        self.cs(0)
        z1 = self.channel(0xB1)
        z2 = self.channel(0xC1)
        x = self.channel(0xD1)
        y = self.channel(0x91)
        x2 = self.channel(0xD1)
        y2 = self.channel(0x90)  # Power down conversion and restore PENIRQ.
        self.cs(1)
        pressure = z1 + 4095 - z2
        if not 120 < pressure < 6500 or min(x, y, x2, y2) < 70 or max(x, y, x2, y2) > 4040:
            return None
        if abs(x - x2) > 350 or abs(y - y2) > 350:
            return None
        return (x + x2) // 2, (y + y2) // 2, pressure


class Gestures:
    def __init__(self):
        self.start = None
        self.last = None
        self.length = 0
        self.missing = 0
        self.held = False
        self.pending = None

    def update(self, pos, now):
        if pos is None:
            if self.start:
                self.missing += 1
                if self.missing < 2:
                    return None
                x0, y0, t0 = self.start
                x, y = self.last
                held, length = self.held, self.length
                self.start = None
                if held or now - t0 < .045:
                    return None
                dx, dy = x - x0, y - y0
                duration = now - t0
                if abs(dx) >= 70 and abs(dx) > abs(dy) * 1.5 and duration < .75 and length < 1.6 * abs(dx):
                    self.pending = None
                    return ("right" if dx > 0 else "left", x, y)
                if length >= 35 and duration >= .18:
                    self.pending = None
                    return ("stroke", x, y)
                if self.pending and now <= self.pending[2] and abs(x - self.pending[0]) + abs(y - self.pending[1]) < 60:
                    self.pending = None
                    return ("double", x, y)
                self.pending = (x, y, now + .30)
            if self.pending and now >= self.pending[2]:
                x, y, _ = self.pending
                self.pending = None
                return ("tap", x, y)
            return None
        x, y = pos
        self.missing = 0
        if self.start is None:
            self.start = (x, y, now)
            self.last = (x, y)
            self.length = 0
            self.held = False
            return None
        step = abs(x - self.last[0]) + abs(y - self.last[1])
        if step >= 4:
            self.length += step
            self.last = (x, y)
        if not self.held and self.length < 24 and now - self.start[2] >= .75:
            self.pending = None
            self.held = True
            return ("hold", x, y)
        return None
