from pet_app import Pet
from pet_logic import EMOTIONS
from machine import Pin
import gc
import time
from binascii import crc32
app = Pet()
assert app.view.madctl == 0xA8 and not app.view.inverted
assert crc32(b'123456789') == 0xcbf43926
for index, mood in enumerate(EMOTIONS):
    app.behavior.mood = mood
    app.view.next_frame = 0
    app.view.draw_face(app.behavior, 4 + index*.09)
    print(mood, gc.mem_free())
app.gesture("left")
assert app.mode == "dashboard"
app.gesture("right")
assert app.mode == "pet"
app.gesture("hold")
assert app.mode == "menu"
app.show("calibration")
assert app.mode == "calibration"
app.show("pet")
print("TOUCH IRQ:", app.touch.irq(), "TFT:", app.view.panel_id.hex())
print("FRAME:", len(app.view.face_data), "MEM:", gc.mem_free())
start = time.ticks_ms()
for frame in range(10):
    app.view.next_frame = 0
    app.view.draw_face(app.behavior, 6 + frame*.06)
print("10 frames in", time.ticks_diff(time.ticks_ms(), start), "ms")
app.view.spi.deinit()
app.touch.spi.deinit()
app.view.pwm.deinit()
print("PET HARDWARE SMOKE PASSED")
