import time

synced = False


def sync_ntp():
    """Sincroniza el RTC por NTP. Devuelve True si lo logro."""
    global synced
    try:
        import ntptime
        ntptime.host = "pool.ntp.org"
        ntptime.timeout = 3
        ntptime.settime()
        synced = True
        print("[CLOCK] NTP OK:", iso())
    except Exception as e:
        print("[CLOCK] NTP fallo:", e)
    return synced


def iso():
    """Fecha/hora UTC actual: 2026-11-26T14:03:09Z"""
    t = time.localtime()
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (t[0], t[1], t[2], t[3], t[4], t[5])