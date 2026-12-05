import gc
import time
import ujson
import network
import machine
import ubinascii

try:
    import asyncio
except ImportError:
    import uasyncio as asyncio

import config as C


# ------------------------------------------------------------------ WiFi
def wifi_connected():
    return network.WLAN(network.STA_IF).isconnected()


async def wifi_connect(timeout_s=15):
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(C.WIFI_SSID, C.WIFI_PASS)
        t0 = time.ticks_ms()
        while not wlan.isconnected() and time.ticks_diff(time.ticks_ms(), t0) < timeout_s * 1000:
            await asyncio.sleep_ms(250)
    if wlan.isconnected():
        print("[WIFI] conectado, IP:", wlan.ifconfig()[0])
    else:
        print("[WIFI] sin conexion")
    return wlan.isconnected()


# ------------------------------------------------------------------ MQTT
class MqttLink:
    def __init__(self, on_cmd, db):
        self.on_cmd = on_cmd          # funcion(source, texto)
        self.db = db
        self.client = None
        self.connected = False
        self._last_ping = 0

    def _drop(self):
        """Cierra el socket actual (tras un error) para no dejarlo colgado."""
        self.connected = False
        try:
            self.client.close()
        except Exception:
            pass

    def _make_client(self):
        from mqtt_min import MQTT                 # cliente propio, con timeouts
        import os
        # ID unico por ejecucion: en Wokwi unique_id() puede repetirse y el broker
        # expulsa a un cliente si otro entra con el mismo ID.
        cid = "ev-%s-%s-%s" % (C.STATION_ID,
                               ubinascii.hexlify(machine.unique_id()).decode(),
                               ubinascii.hexlify(os.urandom(3)).decode())
        c = MQTT(cid, C.MQTT_BROKER, C.MQTT_PORT, keepalive=60, timeout=C.MQTT_TIMEOUT_S)
        c.set_last_will(C.TOPIC_STATUS, b"offline", retain=True)
        c.set_callback(self._on_msg)
        return c

    def connect(self):
        try:
            self.client = self._make_client()
            self.client.connect()
            self.client.subscribe(C.TOPIC_CMD)
            self.client.publish(C.TOPIC_STATUS, b"online", retain=True)
            self.connected = True
            self._last_ping = time.ticks_ms()
            print("[MQTT] conectado a", C.MQTT_BROKER)
        except Exception as e:
            print("[MQTT] fallo al conectar:", e)
            self._drop()
        return self.connected

    def _on_msg(self, topic, msg):
        try:
            self.on_cmd("mqtt", msg.decode())
        except Exception as e:
            print("[MQTT] error procesando comando:", e)

    def poll(self):
        """Atiende mensajes entrantes y mantiene viva la conexion."""
        try:
            self.client.check_msg()
            if time.ticks_diff(time.ticks_ms(), self._last_ping) > 15000:
                self.client.ping()
                self._last_ping = time.ticks_ms()
        except Exception as e:
            print("[MQTT] conexion perdida:", e)
            self._drop()

    def publish(self, topic, obj, queue=True):
        """Publica un dict como JSON. Si falla y queue=True, lo guarda en la outbox."""
        payload = ujson.dumps(obj)
        if self.connected:
            try:
                self.client.publish(topic, payload)
                return True
            except Exception as e:
                print("[MQTT] fallo al publicar:", e)
                self._drop()
        if queue:
            self.db.outbox_push(topic, payload)
        return False

    def publish_text(self, topic, text, retain=False):
        """Mensaje de texto legible. Si no hay red se omite (no es un dato critico)."""
        if not self.connected:
            return False
        try:
            self.client.publish(topic, text, retain=retain)
            return True
        except Exception as e:
            print("[MQTT] fallo al publicar texto:", e)
            self._drop()
            return False

    def flush_outbox(self):
        if not self.connected:
            return 0
        return self.db.outbox_drain(lambda t, p: self.client.publish(t, p))


# ------------------------------------------------------------------ ThingSpeak
def _http():
    try:
        import urequests as r
    except ImportError:
        try:
            import requests as r
        except ImportError:
            import mip
            mip.install("requests")
            import requests as r
    return r


class ThingSpeak:
    @property
    def enabled(self):
        return bool(C.TS_WRITE_KEY)

    @property
    def talkback_enabled(self):
        return bool(C.TS_TALKBACK_ID and C.TS_TALKBACK_KEY)

    def push(self, fields):
        """fields: {1: valor, 2: valor, ...}  -> field1..field8 del canal."""
        url = "https://api.thingspeak.com/update?api_key=" + C.TS_WRITE_KEY
        for n, v in fields.items():
            if v is not None:
                url += "&field%d=%s" % (n, v)
        try:
            gc.collect()
            r = _http().get(url)
            ok = r.status_code == 200 and r.text.strip() != "0"
            r.close()
            return ok
        except Exception as e:
            print("[TS] error al enviar:", e)
            return False

    def next_command(self):
        """Pide el siguiente comando pendiente del TalkBack (o None)."""
        url = "https://api.thingspeak.com/talkbacks/%s/commands/execute" % C.TS_TALKBACK_ID
        try:
            gc.collect()
            r = _http().post(
                url,
                data="api_key=" + C.TS_TALKBACK_KEY,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            text = r.text.strip() if r.status_code == 200 else ""
            r.close()
            return text or None
        except Exception as e:
            print("[TS] error en TalkBack:", e)
            return None