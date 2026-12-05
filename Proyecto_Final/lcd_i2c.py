"""
lcd_i2c.py - Driver minimo para LCD 16x2 con adaptador I2C PCF8574 (modo 4 bits).
Sin dependencias externas: no hace falta subir lcd_api.py.
Usar solo caracteres ASCII.
"""
import time

_RS = 0x01
_EN = 0x04
_BL = 0x08   # luz de fondo


class LcdI2C:
    def __init__(self, i2c, addr=0x27, cols=16):
        self.i2c = i2c
        self.addr = addr
        self.cols = cols
        # Secuencia de arranque del HD44780 en modo 4 bits
        time.sleep_ms(50)
        self._nibble(0x03, 0)
        time.sleep_ms(5)
        self._nibble(0x03, 0)
        time.sleep_us(150)
        self._nibble(0x03, 0)
        self._nibble(0x02, 0)
        self._cmd(0x28)   # 4 bits, 2 lineas, 5x8
        self._cmd(0x0C)   # display ON, cursor OFF
        self._cmd(0x06)   # incremento automatico
        self.clear()

    def _write(self, b):
        self.i2c.writeto(self.addr, bytes([b | _BL]))

    def _nibble(self, nib, rs):
        b = (nib << 4) | rs
        self._write(b | _EN)
        time.sleep_us(2)
        self._write(b)
        time.sleep_us(60)

    def _cmd(self, c):
        self._nibble(c >> 4, 0)
        self._nibble(c & 0x0F, 0)

    def _chr(self, c):
        self._nibble(c >> 4, _RS)
        self._nibble(c & 0x0F, _RS)

    def clear(self):
        self._cmd(0x01)
        time.sleep_ms(2)

    def line(self, row, text):
        """Escribe 'text' en la fila 0 o 1, rellenando con espacios."""
        self._cmd(0x80 + (0x40 if row else 0x00))
        for ch in ("{:<%d}" % self.cols).format(text)[:self.cols]:
            self._chr(ord(ch))