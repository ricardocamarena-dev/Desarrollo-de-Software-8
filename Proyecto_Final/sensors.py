from machine import Pin, ADC
import dht

try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

import config as C


def _avg_u16(adc, n=8):
    """Promedia n muestras del ADC para reducir ruido."""
    acc = 0
    for _ in range(n):
        acc += adc.read_u16()
    return acc / n


class DemandSensor:
    """Corriente solicitada por el vehiculo (0..MAX_CURRENT_A)."""

    def __init__(self, pin):
        self._adc = ADC(Pin(pin))

    def read_amps(self):
        return round(_avg_u16(self._adc) / 65535 * C.MAX_CURRENT_A, 1)


class SolarSensor:
    """Generacion fotovoltaica estimada a partir de la luz (LDR)."""

    def __init__(self, pin):
        self._adc = ADC(Pin(pin))

    def read_fraction(self):
        f = _avg_u16(self._adc) / 65535
        return 1 - f if C.LDR_INVERT else f

    def read_kw(self):
        return round(self.read_fraction() * C.SOLAR_PEAK_KW, 2)


class CabinetClimate:
    """DHT22. Si una lectura falla devuelve (None, None) y se conserva la anterior."""

    def __init__(self, pin):
        self._d = dht.DHT22(Pin(pin))

    def read(self):
        try:
            self._d.measure()
            return self._d.temperature(), self._d.humidity()
        except OSError:
            return None, None


class IrqInput:
    """
    Entrada digital con interrupcion de hardware.
    La ISR solo levanta un ThreadSafeFlag (rapida, sin asignar memoria);
    el trabajo real lo hace una tarea asincrona que espera con wait().
    """

    def __init__(self, pin_no, trigger, pull=None):
        self.pin = Pin(pin_no, Pin.IN, pull)
        self.flag = asyncio.ThreadSafeFlag()
        self.pin.irq(trigger=trigger, handler=self._isr)

    def _isr(self, _pin):
        self.flag.set()

    async def wait(self):
        await self.flag.wait()

    def value(self):
        return self.pin.value()

    def clear(self):
        try:
            self.flag.clear()
        except AttributeError:
            pass