import gc
import time
import ujson

try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

from machine import Pin, I2C

import config as C
import clock
import net
import pretty
from sensors import DemandSensor, SolarSensor, CabinetClimate, IrqInput
from actuators import Relay, Buzzer, LatchServo, StatusLeds
from lcd_i2c import LcdI2C
from storage import LocalDB

# Codigo numerico del estado (para graficar en ThingSpeak)
STATE_CODE = {"IDLE": 0, "READY": 1, "CHARGING": 2, "THROTTLED": 3, "FAULT": 4, "ESTOP": 5}
# Sonido asociado a cada transicion de estado
STATE_SOUND = {"IDLE": "stop", "READY": "ok", "CHARGING": "start",
               "THROTTLED": "warn", "FAULT": "alarm", "ESTOP": "alarm"}


def parse_command(raw):
    """Devuelve (NOMBRE, argumento) a partir de 'LIMIT=16', 'LIMIT 16' o JSON."""
    raw = raw.strip()
    if raw.startswith("{"):
        d = ujson.loads(raw)
        return str(d.get("cmd", "")).upper(), d.get("value")
    for sep in ("=", ":", " "):
        if sep in raw:
            name, arg = raw.split(sep, 1)
            return name.strip().upper(), arg.strip()
    return raw.upper(), None


class Station:
    def __init__(self):
        # --- persistencia, nube y enlace ---
        self.db = LocalDB()
        self.mqtt = net.MqttLink(self.handle_command, self.db)
        self.ts = net.ThingSpeak()

        # --- sensores ---
        self.demand = DemandSensor(C.PIN_DEMAND)
        self.solar = SolarSensor(C.PIN_LDR)
        self.climate = CabinetClimate(C.PIN_DHT)
        self.pir = IrqInput(C.PIN_PIR, Pin.IRQ_RISING | Pin.IRQ_FALLING)
        self.estop_in = IrqInput(C.PIN_ESTOP, Pin.IRQ_FALLING, Pin.PULL_UP)
        self.btn_run = IrqInput(C.PIN_BTN_RUN, Pin.IRQ_FALLING, Pin.PULL_UP)       # START/STOP
        self.btn_reset = IrqInput(C.PIN_BTN_RESET, Pin.IRQ_FALLING, Pin.PULL_UP)   # RESET de falla

        # --- actuadores ---
        self.relay = Relay(C.PIN_RELAY)
        self.buzzer = Buzzer(C.PIN_BUZZER)
        self.latch = LatchServo(C.PIN_SERVO)
        self.leds = StatusLeds(C.PIN_LED_G, C.PIN_LED_Y, C.PIN_LED_R)
        try:
            i2c = I2C(0, sda=Pin(C.PIN_SDA), scl=Pin(C.PIN_SCL), freq=400000)
            self.lcd = LcdI2C(i2c, C.LCD_ADDR)
        except Exception as e:
            print("[LCD] no disponible:", e)
            self.lcd = None

        # --- estado de la estacion ---
        self.state = "IDLE"
        self.reason = ""
        self.vehicle = False
        self.session_on = False       # sesion habilitada (auto o por START)
        self.estop = False
        self.fault = False            # falla enclavada hasta RESET
        self.mode = "NORMAL"          # NORMAL | ECO (solo energia solar)
        self.limit_a = C.MAX_CURRENT_A
        self.last_motion = 0
        self.retry_s = 5              # espera entre reintentos MQTT (crece si falla)
        self.ntp_t = 0                # ultimo intento de sincronizar la hora (NTP)

        # --- mediciones ---
        self.requested_a = 0.0
        self.delivered_a = 0.0
        self.power_kw = 0.0
        self.solar_kw = 0.0
        self.grid_kw = 0.0
        self.temp = None
        self.hum = None
        self.temp_warn = False
        self.session_kwh = 0.0

    # ------------------------------------------------------------ eventos
    def event(self, kind, detail=""):
        """Registra el evento en la BD local, lo muestra y lo publica por MQTT."""
        self.db.log_event(kind, detail)
        print("[EVENTO]", clock.iso(), kind, detail)
        self.mqtt.publish(C.TOPIC_EVENTS, {"ts": clock.iso(), "type": kind, "detail": detail})
        self.mqtt.publish_text(C.TOPIC_LOG, pretty.evento(kind, detail))

    # ------------------------------------------------------------ control
    def compute(self):
        """Decide (estado, corriente_entregada, motivo) segun las condiciones actuales."""
        if self.temp is not None and self.temp >= C.TEMP_CRIT:
            self.fault = True                         # falla enclavada
        if self.estop:
            return "ESTOP", 0.0, "E-STOP"
        if self.fault:
            return "FAULT", 0.0, "TEMP"
        if not self.vehicle:
            return "IDLE", 0.0, ""
        if not self.session_on:
            return "READY", 0.0, "STOP"

        allowed = min(self.limit_a, C.MAX_CURRENT_A)
        reason = ""
        # Peak shaving: la red solo aporta hasta GRID_MAX_KW; el resto lo cubre el sol
        grid_a = (C.GRID_MAX_KW + self.solar_kw) * 1000 / C.GRID_V
        if grid_a < allowed:
            allowed, reason = grid_a, "GRID"
        # Derating por temperatura
        if self.temp is not None and self.temp >= C.TEMP_WARN and C.DERATE_A < allowed:
            allowed, reason = C.DERATE_A, "TEMP"
        # Modo ECO: solo energia solar disponible
        if self.mode == "ECO":
            eco_a = self.solar_kw * 1000 / C.GRID_V
            if eco_a < allowed:
                allowed, reason = eco_a, "ECO"

        if allowed < C.MIN_EV_A:
            return "READY", 0.0, reason or "LOW"
        if self.requested_a < C.MIN_EV_A:
            return "READY", 0.0, "NO_DEMAND"
        delivered = round(min(self.requested_a, allowed), 1)
        if delivered < self.requested_a - 0.5:
            return "THROTTLED", delivered, reason
        return "CHARGING", delivered, ""

    def update(self):
        """Evalua la logica y aplica el resultado a los actuadores."""
        state, amps, reason = self.compute()
        self.delivered_a = amps
        self.power_kw = amps * C.GRID_V / 1000
        self.grid_kw = max(0.0, self.power_kw - self.solar_kw)

        charging = state in ("CHARGING", "THROTTLED")
        if charging and not self.relay.is_on():
            self.latch.lock()          # primero traba el conector...
            self.relay.on()            # ...luego energiza
        elif not charging and self.relay.is_on():
            self.relay.off()           # primero corta la potencia...
            self.latch.unlock()        # ...luego libera el conector
        self.leds.show(state == "CHARGING", state in ("READY", "THROTTLED"), state in ("FAULT", "ESTOP"))

        if state != self.state:
            prev, self.state, self.reason = self.state, state, reason
            self.event("STATE", "%s->%s %s" % (prev, state, reason))
            self.buzzer.play(STATE_SOUND[state])
            self.publish_summary()

    # ------------------------------------------------------------ comandos
    def handle_command(self, source, raw):
        """Ejecuta un comando remoto, lo registra y publica el ACK."""
        try:
            name, arg = parse_command(raw)
        except Exception:
            name, arg = "", None
        result = "OK"
        try:
            if name == "START":
                if self.estop or self.fault:
                    result = "DENIED:falla"
                else:
                    self.session_on = True
            elif name == "STOP":
                self.session_on = False
            elif name == "RESET":
                if self.temp is not None and self.temp >= C.TEMP_CRIT - 5:
                    result = "DENIED:temperatura"
                else:
                    self.estop = False
                    self.fault = False
            elif name == "LIMIT":
                self.limit_a = max(C.MIN_EV_A, min(float(arg), C.MAX_CURRENT_A))
            elif name == "MODE":
                mode = str(arg).upper()
                if mode in ("ECO", "NORMAL"):
                    self.mode = mode
                else:
                    result = "ERR:modo"
            elif name == "STATUS":
                self.mqtt.publish(C.TOPIC_TELEMETRY, self.snapshot())
                self.publish_summary()
            elif name == "HISTORY":
                n = max(1, min(int(arg or 5), 10))
                self.mqtt.publish(C.TOPIC_HISTORY,
                                  {"ts": clock.iso(), "readings": self.db.query("readings", limit=n)},
                                  queue=False)
            else:
                result = "ERR:desconocido"
        except Exception as e:
            result = "ERR:%s" % e

        self.db.log_command(source, raw, result)
        print("[CMD]", source, raw, "->", result)
        self.mqtt.publish(C.TOPIC_ACK, {"ts": clock.iso(), "src": source, "cmd": raw, "result": result})
        self.mqtt.publish_text(C.TOPIC_LOG, pretty.comando(source, raw, result))
        self.buzzer.play("ok" if result == "OK" else "warn")
        self.update()
        return result

    # ------------------------------------------------------------ datos
    def snapshot(self):
        return {
            "ts": clock.iso(), "station": C.STATION_ID,
            "state": self.state, "reason": self.reason,
            "vehicle": int(self.vehicle), "mode": self.mode, "limit_a": self.limit_a,
            "requested_a": self.requested_a, "delivered_a": self.delivered_a,
            "power_kw": round(self.power_kw, 2), "solar_kw": self.solar_kw,
            "grid_kw": round(self.grid_kw, 2),
            "temp_c": self.temp, "hum": self.hum,
            "session_kwh": round(self.session_kwh, 3),
        }

    def publish_summary(self):
        """Mensaje legible para personas (el JSON de /telemetry es para maquinas)."""
        self.mqtt.publish_text(C.TOPIC_SUMMARY, pretty.resumen(self.snapshot()), retain=True)

    # ------------------------------------------------------------ tareas
    async def sensor_task(self):
        """Muestreo periodico de sensores + logica de control."""
        import time
        last = time.ticks_ms()
        loop = 0
        while True:
            now = time.ticks_ms()
            dt = time.ticks_diff(now, last) / 1000
            last = now

            self.requested_a = self.demand.read_amps()
            self.solar_kw = self.solar.read_kw()
            if loop % 2 == 0:                          # DHT22: maximo 1 lectura cada 2 s
                t, h = self.climate.read()
                if t is not None:
                    self.temp, self.hum = t, h
            loop += 1

            warn = self.temp is not None and self.temp >= C.TEMP_WARN
            if warn != self.temp_warn:
                self.temp_warn = warn
                self.event("TEMP_WARN" if warn else "TEMP_OK", "%.1fC" % self.temp)

            # El vehiculo "se fue" si el PIR no detecta movimiento en un rato
            if self.vehicle and time.ticks_diff(now, self.last_motion) > C.PRESENCE_TIMEOUT_S * 1000:
                self.vehicle = False
                self.session_on = False
                self.event("VEHICLE_OUT", "sesion %.3f kWh" % self.session_kwh)
                self.session_kwh = 0.0

            self.update()
            self.session_kwh += self.power_kw * dt / 3600   # energia entregada (kWh)
            await asyncio.sleep_ms(C.SAMPLE_MS)

    async def pir_task(self):
        """Evento: llegada del vehiculo (flanco del PIR)."""
        import time
        while True:
            await self.pir.wait()
            await asyncio.sleep_ms(30)                 # anti-rebote
            if self.pir.value():
                self.last_motion = time.ticks_ms()
                if not self.vehicle:
                    self.vehicle = True
                    self.session_on = C.AUTO_START
                    self.event("VEHICLE_IN", "PIR")
                    self.update()

    async def estop_task(self):
        """Evento: boton de emergencia (alterna ESTOP / liberado)."""
        while True:
            await self.estop_in.wait()
            await asyncio.sleep_ms(50)                 # anti-rebote
            if self.estop_in.value() == 0:
                self.estop = not self.estop
                self.event("ESTOP_ON" if self.estop else "ESTOP_OFF", "boton")
                self.update()
                while self.estop_in.value() == 0:      # espera a que lo suelten
                    await asyncio.sleep_ms(50)
                await asyncio.sleep_ms(50)
                self.estop_in.clear()

    async def button_task(self, inp, action):
        """
        Evento: boton local. 'action' devuelve el comando a ejecutar ("STOP",
        "START" o "RESET"). Pasa por handle_command, igual que un comando remoto,
        asi queda registrado en la BD (src = "boton") y se publica su ACK.
        """
        while True:
            await inp.wait()
            await asyncio.sleep_ms(50)                 # anti-rebote
            if inp.value() == 0:
                self.handle_command("boton", action())
                while inp.value() == 0:                # espera a que lo suelten
                    await asyncio.sleep_ms(50)
                await asyncio.sleep_ms(50)
                inp.clear()

    async def display_task(self):
        while True:
            if self.lcd:
                try:
                    self.lcd.line(0, "%-9s%5.1fA" % (self.state, self.delivered_a))
                    t = "--" if self.temp is None else "%2.0f" % self.temp
                    self.lcd.line(1, "T%sC S%.1f G%.1f" % (t, self.solar_kw, self.grid_kw))
                except OSError:
                    pass
            await asyncio.sleep_ms(1000)

    async def telemetry_task(self):
        """Guarda la lectura en la BD local y la publica por MQTT."""
        while True:
            await asyncio.sleep(C.TELEMETRY_S)
            r = self.snapshot()
            self.db.insert_reading(r)
            self.mqtt.publish(C.TOPIC_TELEMETRY, r)
            self.mqtt.publish_text(C.TOPIC_SUMMARY, pretty.resumen(r), retain=True)

    async def link_task(self):
        """Mantiene WiFi + MQTT, reenvia la outbox y atiende comandos."""
        while True:
            if not net.wifi_connected():
                await net.wifi_connect()
                if not net.wifi_connected():
                    await asyncio.sleep(10)
                    continue
            # Si NTP fallo al arrancar, reintenta cada 30 s hasta tener la hora real
            if not clock.synced and time.ticks_diff(time.ticks_ms(), self.ntp_t) > 30000:
                self.ntp_t = time.ticks_ms()
                clock.sync_ntp()
            if not self.mqtt.connected:
                if self.mqtt.connect():
                    self.retry_s = 5
                    self.event("MQTT_UP", C.MQTT_BROKER)
                    n = self.mqtt.flush_outbox()
                    if n:
                        self.event("OUTBOX_FLUSHED", str(n))
                else:
                    # Espera creciente (5, 10, 20, 40, 60 s): cada intento fallido
                    # congela el programa hasta MQTT_TIMEOUT_S, asi que se espacian.
                    await asyncio.sleep(self.retry_s)
                    self.retry_s = min(self.retry_s * 2, 60)
                    continue
            self.mqtt.poll()
            await asyncio.sleep_ms(200)

    async def cloud_task(self):
        """ThingSpeak: dashboard (update) y comandos (TalkBack)."""
        if not self.ts.enabled:
            print("[CLOUD] ThingSpeak sin configurar (config.py): tarea desactivada")
            return
        t_push, t_poll = 0, -8          # escalonados para no coincidir
        while True:
            await asyncio.sleep(1)
            t_push += 1
            t_poll += 1
            if not net.wifi_connected():
                continue
            if t_push >= C.TS_UPDATE_S:
                t_push = 0
                r = self.snapshot()
                ok = self.ts.push({1: r["delivered_a"], 2: r["power_kw"], 3: r["temp_c"],
                                   4: r["hum"], 5: r["solar_kw"], 6: r["grid_kw"],
                                   7: STATE_CODE[r["state"]], 8: r["session_kwh"]})
                print("[CLOUD] ThingSpeak update:", "OK" if ok else "FALLO")
            if self.ts.talkback_enabled and t_poll >= C.TS_POLL_S:
                t_poll = 0
                cmd = self.ts.next_command()
                if cmd:
                    self.handle_command("thingspeak", cmd)


async def main():
    st = Station()
    if st.lcd:
        st.lcd.line(0, "EV Station " + C.STATION_ID)
        st.lcd.line(1, "Iniciando...")

    if await net.wifi_connect():
        clock.sync_ntp()
    st.event("BOOT", "estacion iniciada")

    # Demo de consulta de historico por consola serie
    print("[DB] ultimos eventos:", st.db.query("events", limit=5))

    tasks = [
        asyncio.create_task(st.buzzer.run()),
        asyncio.create_task(st.sensor_task()),
        asyncio.create_task(st.pir_task()),
        asyncio.create_task(st.estop_task()),
        asyncio.create_task(st.button_task(st.btn_run, lambda: "STOP" if st.session_on else "START")),
        asyncio.create_task(st.button_task(st.btn_reset, lambda: "RESET")),
        asyncio.create_task(st.display_task()),
        asyncio.create_task(st.telemetry_task()),
        asyncio.create_task(st.link_task()),
        asyncio.create_task(st.cloud_task()),
    ]
    gc.collect()
    await asyncio.gather(*tasks)


try:
    asyncio.run(main())
finally:
    asyncio.new_event_loop()   # limpia el estado del loop al detener la simulacion