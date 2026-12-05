from machine import Pin, PWM

try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

import config as C


class Relay:
    def __init__(self, pin):
        self._pin = Pin(pin, Pin.OUT)
        self._on = False
        self.off()

    def on(self):
        self._pin.value(1 if C.RELAY_ACTIVE_HIGH else 0)
        self._on = True

    def off(self):
        self._pin.value(0 if C.RELAY_ACTIVE_HIGH else 1)
        self._on = False

    def is_on(self):
        return self._on


# Patrones: lista de (frecuencia_Hz, duracion_ms); frecuencia 0 = silencio
PATTERNS = {
    "ok": [(1800, 80)],
    "start": [(1500, 100), (0, 40), (2200, 150)],
    "stop": [(2200, 100), (0, 40), (1500, 150)],
    "warn": [(1000, 200), (0, 100), (1000, 200)],
    "alarm": [(2800, 120), (0, 80)] * 4,
}


class Buzzer:
    def __init__(self, pin):
        self._pwm = PWM(Pin(pin))
        self._pwm.freq(1000)
        self._pwm.duty_u16(0)
        self._queue = []

    def play(self, name):
        """Encola un patron; lo reproduce la tarea run()."""
        if name in PATTERNS and len(self._queue) < 4:
            self._queue.append(name)

    async def run(self):
        while True:
            if self._queue:
                for freq, ms in PATTERNS[self._queue.pop(0)]:
                    if freq:
                        self._pwm.freq(freq)
                        self._pwm.duty_u16(32768)
                    else:
                        self._pwm.duty_u16(0)
                    await asyncio.sleep_ms(ms)
                self._pwm.duty_u16(0)
            else:
                await asyncio.sleep_ms(50)


class LatchServo:
    def __init__(self, pin):
        self._pwm = PWM(Pin(pin))
        self._pwm.freq(50)
        self.locked = False
        self.unlock()

    def _angle(self, deg):
        us = 500 + deg * 2000 / 180            # pulso 0.5 - 2.5 ms
        self._pwm.duty_u16(int(us / 20000 * 65535))

    def lock(self):
        self._angle(C.LATCH_LOCK_DEG)
        self.locked = True

    def unlock(self):
        self._angle(C.LATCH_UNLOCK_DEG)
        self.locked = False


class StatusLeds:
    def __init__(self, pin_g, pin_y, pin_r):
        self._g = Pin(pin_g, Pin.OUT)
        self._y = Pin(pin_y, Pin.OUT)
        self._r = Pin(pin_r, Pin.OUT)
        self.show()

    def show(self, green=False, yellow=False, red=False):
        self._g.value(1 if green else 0)
        self._y.value(1 if yellow else 0)
        self._r.value(1 if red else 0)