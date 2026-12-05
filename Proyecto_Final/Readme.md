# Sistema Inteligente de Carga para Vehículos Eléctricos (Smart EV Charging) con Raspberry Pi Pico W

Este proyecto implementa una arquitectura de Internet de las Cosas (IoT) orientada a eventos para la gestión, protección y monitoreo de una estación de carga inteligente para vehículos eléctricos (`ev01`), integrada en una microred con generación fotovoltaica y control dinámico de demanda (*peak shaving*). El sistema captura lecturas locales mediante sensores analógicos y digitales, ejecuta lógica de seguridad y protección térmica en el borde (*Edge*), persiste historiales con rotación automática ante fallos de conectividad y ofrece control bidireccional por MQTT, botones físicos y ThingSpeak.

## Integrantes y roles

| Integrante | Rol propuesto | Responsabilidades |
| ----- | ----- | ----- |
| `Alexander Toribio` | Firmware y lógica de control | Máquina de estados, reglas de corriente, eventos, comandos locales y remotos. |
| `Ricardo Camera` | Sensores, actuadores y simulación | Circuito Wokwi, asignación de pines, lectura de sensores y validación de actuadores/LCD. |
| `Miguel Caballero` | Conectividad y plataforma cloud | Wi-Fi, MQTT, ThingSpeak/TalkBack y pruebas de conectividad; documentar fallos observados. |
| `Luis Sanchez` | Persistencia, integración y documentación | Registros e históricos, revisión de entregables, documentación técnica y consolidación de evidencias. |

Se recomienda que todo el equipo participe en integración, revisión del código, pruebas y preparación de la sustentación.

## Arquitectura del Sistema

El proyecto está organizado en tres capas principales que garantizan operación autónoma en el borde, mensajería desacoplada y resiliencia ante desconexiones:

1. **Capa de Percepción y Control en el Borde (Edge / Hardware Simulado):**

   * **Raspberry Pi Pico W (MicroPython en Wokwi):** Ejecuta una arquitectura asíncrona basada en `asyncio` e interrupciones de hardware (`ThreadSafeFlag` con anti-rebote) sin dependencias externas.

   * **Sensores y Entradas (`sensors.py`):**

     * **Demanda del vehículo (`GP26` / ADC0):** Potenciómetro promediado (8 muestras) que simula la corriente solicitada entre `0.0 A` y `32.0 A` (mínimo operativo `6.0 A` según estándar J1772).

     * **Generación solar (`GP27` / ADC1):** Sensor LDR que estima irradiancia fotovoltaica hasta `4.0 kW` pico.

     * **Clima del gabinete (`GP15`):** Sensor `DHT22` muestreado cada `2 s` para temperatura y humedad interna.

     * **Presencia y botones con IRQ:** Sensor `PIR` (`GP14`, *timeout* de ausencia de `60 s`), paro de emergencia `E-STOP` (`GP13`), `START/STOP` (`GP12`) y `RESET` (`GP11`).

   * **Actuadores e Interfaz Local (`actuators.py`, `lcd_i2c.py`):**

     * **Seguridad electromecánica:** Servomotor de traba de conector (`GP18`, `0°` trabado / `90°` libre) y relé contactor (`GP16`), operando en secuencia segura (traba antes de energizar y desenergiza antes de destrabar).

     * **Señalización:** Pantalla `LCD 16x2 I2C` (`GP4`/`GP5`, dirección `0x27`), LEDs de estado (verde `GP19`, amarillo `GP20`, rojo `GP21`) y buzzer PWM (`GP17`) con patrones sonoros por transición.

   * **Persistencia Local y Reloj (`storage.py`, `clock.py`):**

     * Sincronización horaria UTC vía **NTP** (`pool.ntp.org`, reintento automático cada `30 s` si falla al inicio).

     * Base de datos local JSON-Lines en `db/` (`readings.jsonl`, `events.jsonl`, `commands.jsonl`) con rotación automática `.jsonl -> .jsonl.old` al superar `16,000 bytes`, más cola *store-and-forward* (`outbox.jsonl`, tope `8,000 bytes`) para reenviar mensajes pendientes al reconectar.

2. **Capa de Transporte e Intermediación (Mensajería IoT):**

   * **Broker MQTT (`broker.hivemq.com`):** Gestiona telemetría, eventos, confirmaciones, historial y comandos bajo el prefijo `utp/ds8/projecto/ev01` (`/telemetry`, `/events`, `/ack`, `/history`, `/status`, `/resumen`, `/log`, `/cmd`).

   * **Cliente MQTT Nativo (`mqtt_min.py`, `net.py`):** Implementación propia de MQTT 3.1.1 sobre sockets estándar con `Last Will` (`offline` retenido en `/status`), `client_id` único por arranque, *keepalive* y reconexión con espera exponencial (`5 s` hasta `60 s`).

3. **Capa de Visualización y Control Remoto (Cloud):**

   * **ThingSpeak (Opcional):** Publica las 8 métricas clave del canal cada `20 s` (`delivered_a`, `power_kw`, `temp_c`, `hum`, `solar_kw`, `grid_kw`, código de estado y `session_kwh`) y consulta comandos remotos mediante **TalkBack** cada `15 s`.

   * **Cliente MQTT / Panel de Supervisión:** Permite monitorear el estado legible en español (`pretty.py`), auditar eventos y enviar comandos en texto plano o JSON.

## Mapa de Conexiones (Pinout Pico W)

| Componente | GPIO | Función |
| ----- | ----- | ----- |
| LCD 16x2 I2C (SDA / SCL) | `GP4` / `GP5` | Pantalla local (`0x27`) |
| Botón `RESET` | `GP11` | Restablece fallas (`FAULT` / `ESTOP`) con pull-up |
| Botón `START/STOP` | `GP12` | Inicia o detiene la sesión de carga con pull-up |
| Botón `E-STOP` | `GP13` | Alterna paro de emergencia con pull-up |
| Sensor `PIR` | `GP14` | Detección de llegada/presencia del vehículo (IRQ) |
| Sensor `DHT22` | `GP15` | Temperatura y humedad del gabinete |
| Relé Contactor | `GP16` | Energización de potencia hacia el vehículo |
| Buzzer PWM | `GP17` | Alertas acústicas por estado y comando |
| Servomotor Traba | `GP18` | Bloqueo mecánico del conector (`0°` / `90°`) |
| LEDs (Verde / Amarillo / Rojo) | `GP19` / `GP20` / `GP21` | Indicadores de carga, espera/limitación y falla |
| Potenciómetro Demanda | `GP26` (ADC0) | Corriente solicitada por el EV (`0–32 A`) |
| Fotorresistencia `LDR` | `GP27` (ADC1) | Estimación de generación solar (`0–4.0 kW`) |

## Requisitos Previos

Antes de ejecutar el proyecto, asegúrate de contar con lo siguiente:

* Acceso a **Wokwi** (web o extensión de Wokwi en VS Code) con todos los módulos `.py` (`main.py`, `config.py`, `sensors.py`, `actuators.py`, `storage.py`, `net.py`, `mqtt_min.py`, `clock.py`, `lcd_i2c.py`, `pretty.py`) y `diagram.json`.

* Firmware de **MicroPython** para **Raspberry Pi Pico W** (no requiere librerías externas; usa únicamente módulos nativos como `asyncio`, `dht`, `network`, `socket`, `ujson`).

* Un cliente MQTT (como **MQTTX**, **MQTT Explorer** o el cliente web de HiveMQ) para suscribirse a los tópicos y enviar comandos.

* *(Opcional)* Cuenta en **ThingSpeak** con `TS_WRITE_KEY`, `TS_TALKBACK_ID` y `TS_TALKBACK_KEY` configurados en `config.py`.

## Guía de Ejecución (Paso a Paso)

### Paso 1: Revisar la configuración (`config.py`)

Abre `config.py` y verifica los parámetros principales antes de iniciar:

* **Red Wi-Fi:** `WIFI_SSID = "Wokwi-GUEST"` y `WIFI_PASS = ""`.

* **MQTT:** `MQTT_BROKER = "broker.hivemq.com"`, `MQTT_PORT = 1883` y `TOPIC_BASE = "utp/ds8/projecto/ev01"`.

* **Umbrales eléctricos y térmicos:** `GRID_V = 230.0`, `GRID_MAX_KW = 5.0` (*peak shaving*), `SOLAR_PEAK_KW = 4.0`, `MAX_CURRENT_A = 32.0`, `MIN_EV_A = 6.0`, `TEMP_WARN = 45.0 °C` (*derating* a `16.0 A`) y `TEMP_CRIT = 60.0 °C` (corte por `FAULT`).

* *(Opcional)* Completa las claves de **ThingSpeak** si deseas habilitar la subida periódica y **TalkBack**.

### Paso 2: Iniciar la simulación en Wokwi

1. Abre tu proyecto en **Wokwi** y haz clic en **Start Simulation** (Play).

2. Verifica en el monitor serial la secuencia de inicio:

   * `[WIFI] conectado, IP: ...`

   * `[CLOCK] NTP OK: ...`

   * `[EVENTO] ... BOOT estacion iniciada`

   * `[DB] ultimos eventos: ...`

   * `[MQTT] conectado a broker.hivemq.com`

### Paso 3: Validar escenarios en Wokwi

1. **Presencia y carga normal:** Activa el **PIR** (`VEHICLE_IN`), ajusta el **potenciómetro** entre `6.0 A` y `32.0 A` y regula el **LDR** (lux) para observar cómo se reparte la potencia entre energía solar (`S`) y red (`G`) en la pantalla **LCD 16x2**.

2. **Protección térmica:**

   * Sube el **DHT22** a `>= 45.0 °C` para verificar el estado `THROTTLED (TEMP)` limitado a `16.0 A`.

   * Sube el **DHT22** a `>= 60.0 °C` para disparar `FAULT (TEMP)`, abrir el relé y destrabar el servo. Baja la temperatura por debajo de `55.0 °C` (`TEMP_CRIT - 5`) antes de pulsar `RESET`.

3. **Paro de emergencia:** Presiona el botón rojo **E-STOP** para comprobar el corte inmediato (`ESTOP`) y vuélvelo a presionar para liberarlo.

### Paso 4: Verificación por MQTT

1. Conecta tu cliente MQTT a `broker.hivemq.com` (puerto `1883`) y suscríbete a `utp/ds8/projecto/ev01/#`.

2. Observa la telemetría JSON cada `10 s` en `/telemetry`, el resumen retenido en `/resumen` y la bitácora legible en `/log`.

3. Envía comandos de prueba a `utp/ds8/projecto/ev01/cmd` (en texto plano o formato `{"cmd": "...", "value": ...}`):

   * `STATUS` o `HISTORY=5` (consulta estado actual o últimas lecturas almacenadas localmente).

   * `MODE=ECO` o `MODE=NORMAL` (alterna entre carga exclusivamente solar y carga híbrida solar + red).

   * `LIMIT=16` (ajusta el límite dinámico de corriente entre `6.0 A` y `32.0 A`).

   * `START`, `STOP` o `RESET` (control de sesión y limpieza de fallas).