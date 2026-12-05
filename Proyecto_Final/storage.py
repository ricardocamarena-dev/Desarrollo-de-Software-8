import os
import ujson

import clock
import config as C


class LocalDB:
    def __init__(self, folder=None):
        self.folder = folder or C.DB_DIR
        try:
            os.mkdir(self.folder)
        except OSError:
            pass  # ya existe

    # ---------- utilidades internas ----------
    def _path(self, name):
        return "%s/%s.jsonl" % (self.folder, name)

    @staticmethod
    def _size(path):
        try:
            return os.stat(path)[6]
        except OSError:
            return 0

    def _append(self, name, rec):
        p = self._path(name)
        if self._size(p) > C.DB_MAX_BYTES:       # rotacion
            try:
                os.remove(p + ".old")
            except OSError:
                pass
            os.rename(p, p + ".old")
        with open(p, "a") as f:
            f.write(ujson.dumps(rec) + "\n")

    # ---------- inserciones ----------
    def insert_reading(self, reading):
        """reading ya trae su 'ts' (ver Station.snapshot)."""
        self._append("readings", reading)

    def log_event(self, kind, detail=""):
        self._append("events", {"ts": clock.iso(), "type": kind, "detail": detail})

    def log_command(self, source, cmd, result):
        self._append("commands", {"ts": clock.iso(), "src": source, "cmd": cmd, "result": result})

    # ---------- consultas de historico ----------
    def query(self, table, limit=10, since=None, kind=None):
        """
        Ultimas 'limit' filas de una tabla (mas antigua primero).
          since: solo filas con ts >= since (ej. "2026-11-26T10:00:00Z")
          kind : solo eventos de ese 'type'
        """
        rows = []
        base = self._path(table)
        for p in (base + ".old", base):
            try:
                f = open(p)
            except OSError:
                continue
            for line in f:
                try:
                    r = ujson.loads(line)
                except ValueError:
                    continue                      # linea truncada
                if since and r.get("ts", "") < since:
                    continue
                if kind and r.get("type") != kind:
                    continue
                rows.append(r)
                if len(rows) > limit:
                    rows.pop(0)
            f.close()
        return rows

    # ---------- cola de pendientes (store-and-forward) ----------
    def outbox_push(self, topic, payload):
        p = self._path("outbox")
        if self._size(p) > C.OUTBOX_MAX_BYTES:    # cola llena: se descarta lo mas viejo
            try:
                os.remove(p)
            except OSError:
                pass
        with open(p, "a") as f:
            f.write(ujson.dumps({"t": topic, "p": payload}) + "\n")

    def outbox_drain(self, send, max_n=20):
        """Reenvia hasta max_n mensajes con send(topic, payload). Devuelve cuantos salieron."""
        p = self._path("outbox")
        try:
            f = open(p)
        except OSError:
            return 0
        sent = 0
        failed = False
        keep = []
        for line in f:
            line = line.strip()
            if not line:
                continue
            if not failed and sent < max_n:
                try:
                    rec = ujson.loads(line)
                    send(rec["t"], rec["p"])
                    sent += 1
                    continue
                except Exception:
                    failed = True
            keep.append(line)
        f.close()
        if keep:
            tmp = p + ".tmp"
            with open(tmp, "w") as g:
                g.write("\n".join(keep) + "\n")
            os.rename(tmp, p)
        else:
            try:
                os.remove(p)
            except OSError:
                pass
        return sent