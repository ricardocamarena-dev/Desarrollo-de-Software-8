"""
config.py - Parametros centrales de la Estacion de Carga EV (Smart EV Charging).
Todo lo "ajustable" vive aqui: pines, red, umbrales electricos y claves de nube.
"""

# ---------------- Identidad ----------------
STATION_ID = "ev01"

# ---------------- WiFi (Wokwi) ----------------
WIFI_SSID = "Wokwi-GUEST"
WIFI_PASS = ""

# ---------------- MQTT ----------------
# El broker publico de HiveMQ lo usa todo el mundo: CAMBIA "CAMBIA_ESTO"
# por un prefijo unico tuyo (ej. "utp-ds8-grupo3") o recibiras mensajes ajenos.
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_TIMEOUT_S = 8         # tiempo maximo de espera en operaciones de red MQTT
TOPIC_BASE = "utp/ds8/projecto/" + STATION_ID
TOPIC_TELEMETRY = TOPIC_BASE + "/telemetry"   # dispositivo -> nube (lecturas)
TOPIC_EVENTS = TOPIC_BASE + "/events"         # dispositivo -> nube (eventos)
TOPIC_ACK = TOPIC_BASE + "/ack"               # dispositivo -> nube (resultado de comandos)
TOPIC_HISTORY = TOPIC_BASE + "/history"       # dispositivo -> nube (consulta de historico)
TOPIC_STATUS = TOPIC_BASE + "/status"         # online/offline (Last Will)
TOPIC_SUMMARY = TOPIC_BASE + "/resumen"       # texto legible: estado completo (retenido)
TOPIC_LOG = TOPIC_BASE + "/log"               # texto legible: eventos y comandos
TOPIC_CMD = TOPIC_BASE + "/cmd"               # nube -> dispositivo (comandos)

# ---------------- ThingSpeak (dejar "" para desactivar) ----------------
TS_WRITE_KEY = ""          # Write API Key del canal
TS_TALKBACK_ID = ""        # ID del TalkBack (comandos nube -> dispositivo)
TS_TALKBACK_KEY = ""       # API Key del TalkBack
TS_UPDATE_S = 20           # el plan gratuito exige >= 15 s entre escrituras
TS_POLL_S = 15             # cada cuantos segundos consulta comandos pendientes

# ---------------- Pines (Raspberry Pi Pico W) ----------------
PIN_SDA = 4          # I2C0 -> LCD 16x2
PIN_SCL = 5
LCD_ADDR = 0x27
PIN_DEMAND = 26      # ADC0: potenciometro = corriente solicitada por el vehiculo
PIN_LDR = 27         # ADC1: LDR = irradiancia solar (generacion fotovoltaica)
PIN_DHT = 15         # DHT22: temperatura/humedad del gabinete y conector
PIN_PIR = 14         # PIR: presencia del vehiculo en la bahia (IRQ)
PIN_ESTOP = 13       # Boton de paro de emergencia (IRQ, pull-up)
PIN_BTN_RUN = 12     # Boton START/STOP de la carga (IRQ, pull-up)
PIN_BTN_RESET = 11   # Boton RESET de falla (IRQ, pull-up)
PIN_RELAY = 16       # Rele = contactor de potencia hacia el vehiculo
PIN_BUZZER = 17      # Buzzer PWM
PIN_SERVO = 18       # Servo = traba del conector de carga
PIN_LED_G = 19
PIN_LED_Y = 20
PIN_LED_R = 21

# ---------------- Ajustes de hardware ----------------
RELAY_ACTIVE_HIGH = True   # si el rele de Wokwi actua al reves, ponlo en False
LDR_INVERT = False         # si "mas luz" te da MENOS kW, ponlo en True
LATCH_LOCK_DEG = 0         # angulo del servo con el conector trabado
LATCH_UNLOCK_DEG = 90      # angulo del servo con el conector libre

# ---------------- Parametros electricos / de microred ----------------
GRID_V = 230.0             # tension nominal (V)
MAX_CURRENT_A = 32.0       # corriente maxima del cargador (fondo de escala del pot)
MIN_EV_A = 6.0             # corriente minima para mantener una carga (estandar J1772)
SOLAR_PEAK_KW = 4.0        # generacion solar con luz maxima
GRID_MAX_KW = 5.0          # importacion maxima permitida de la red (peak shaving)
TEMP_WARN = 45.0           # C: reduce potencia (derating)
TEMP_CRIT = 60.0           # C: falla, corta la carga
DERATE_A = 16.0            # corriente maxima mientras hay sobretemperatura
PRESENCE_TIMEOUT_S = 60    # sin movimiento en PIR durante este tiempo = vehiculo se fue
AUTO_START = True          # inicia carga solo al detectar vehiculo

# ---------------- Periodos ----------------
SAMPLE_MS = 1000           # muestreo de sensores y logica de control
TELEMETRY_S = 10           # publicacion + guardado local de lecturas

# ---------------- Almacenamiento local ----------------
DB_DIR = "db"
DB_MAX_BYTES = 16000       # rotacion de cada tabla (.jsonl -> .jsonl.old)
OUTBOX_MAX_BYTES = 8000    # cola de mensajes pendientes si no hay red