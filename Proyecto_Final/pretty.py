
ESTADOS = {
    "IDLE": "En espera",
    "READY": "Listo",
    "CHARGING": "Cargando",
    "THROTTLED": "Carga limitada",
    "FAULT": "FALLA",
    "ESTOP": "Paro de emergencia",
}

MOTIVOS = {
    "GRID": "límite de la red",
    "TEMP": "temperatura alta",
    "ECO": "modo eco: solo solar",
    "STOP": "detenida por el usuario",
    "LOW": "energía insuficiente",
    "NO_DEMAND": "el vehículo no pide corriente",
    "E-STOP": "paro de emergencia",
}

EVENTOS = {
    "BOOT": "Estación iniciada",
    "VEHICLE_IN": "Vehículo detectado",
    "VEHICLE_OUT": "Vehículo retirado",
    "ESTOP_ON": "Paro de emergencia ACTIVADO",
    "ESTOP_OFF": "Paro de emergencia liberado",
    "TEMP_WARN": "Temperatura alta",
    "TEMP_OK": "Temperatura normalizada",
    "MQTT_UP": "Conectada al broker",
    "OUTBOX_FLUSHED": "Mensajes pendientes reenviados",
}
# Eventos cuyo 'detalle' tecnico no aporta nada al lector
SIN_DETALLE = ("BOOT", "VEHICLE_IN", "ESTOP_ON", "ESTOP_OFF", "MQTT_UP")

ORIGENES = {"mqtt": "MQTT", "boton": "botón local", "thingspeak": "ThingSpeak"}


def _estado(code):
    return ESTADOS.get(code, code)


def _motivo(code):
    return MOTIVOS.get(code, code)


def resumen(r):
    """Una linea con el estado completo de la estacion."""
    estado = _estado(r["state"])
    if r.get("reason"):
        estado += " (%s)" % _motivo(r["reason"])
    temp = "--" if r.get("temp_c") is None else "%.1f°C" % r["temp_c"]
    hum = "--" if r.get("hum") is None else "%.0f%%" % r["hum"]
    modo = "Eco (solo solar)" if r["mode"] == "ECO" else "Normal"
    return ("Estado: %s | Vehículo: %s | Corriente: %.1f A | Potencia: %.2f kW | "
            "Temperatura: %s | Humedad: %s | Solar: %.2f kW | Red: %.2f kW | "
            "Sesión: %.3f kWh | Modo: %s | Límite: %.0f A") % (
        estado, "presente" if r["vehicle"] else "ausente",
        r["delivered_a"], r["power_kw"], temp, hum,
        r["solar_kw"], r["grid_kw"], r["session_kwh"], modo, r["limit_a"])


def evento(kind, detail=""):
    """Texto legible de un evento."""
    if kind == "STATE":                                   # detalle: "IDLE->CHARGING GRID"
        partes = detail.split(" ", 1)
        ab = partes[0].split("->")
        if len(ab) == 2:
            txt = "Estado: %s → %s" % (_estado(ab[0]), _estado(ab[1]))
            if len(partes) > 1 and partes[1].strip():
                txt += " (%s)" % _motivo(partes[1].strip())
            return txt
    base = EVENTOS.get(kind, kind)
    if detail and kind not in SIN_DETALLE:
        base += ": " + detail
    return base


def comando(source, raw, result):
    """Texto legible del resultado de un comando."""
    origen = ORIGENES.get(source, source)
    res = "ejecutado" if result == "OK" else result
    return "Comando %s (desde %s): %s" % (raw, origen, res)