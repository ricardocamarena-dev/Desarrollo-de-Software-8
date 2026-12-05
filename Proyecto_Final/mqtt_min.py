import socket
import struct


def _str(s):
    """Cadena MQTT: 2 bytes de longitud + contenido."""
    if isinstance(s, str):
        s = s.encode()
    return struct.pack("!H", len(s)) + s


def _remlen(n):
    """Codifica la longitud restante (formato de longitud variable de MQTT)."""
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            b |= 0x80
        out.append(b)
        if not n:
            break
    return bytes(out)


class MQTT:
    def __init__(self, client_id, server, port=1883, keepalive=30, timeout=5):
        self.cid = client_id.encode() if isinstance(client_id, str) else client_id
        self.server = server
        self.port = port
        self.keepalive = keepalive
        self.timeout = timeout
        self.sock = None
        self.cb = None
        self._lw_topic = None
        self._lw_msg = b""
        self._lw_retain = False
        self._pid = 0
        self._suback = False

    def set_callback(self, f):
        self.cb = f

    def set_last_will(self, topic, msg, retain=False):
        self._lw_topic = topic
        self._lw_msg = msg.encode() if isinstance(msg, str) else msg
        self._lw_retain = retain

    # ---------------------------------------------------------- bajo nivel
    def _read(self, n):
        """Lee exactamente n bytes (o lanza OSError por timeout / cierre)."""
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise OSError("conexion cerrada por el broker")
            buf += chunk
        return buf

    def _remaining(self):
        n = 0
        shift = 0
        while True:
            b = self._read(1)[0]
            n |= (b & 0x7F) << shift
            if not (b & 0x80):
                return n
            shift += 7

    def _handle(self, hdr):
        """Procesa un paquete entrante cuyo primer byte ya se leyo."""
        n = self._remaining()
        data = self._read(n) if n else b""
        kind = hdr & 0xF0
        if kind == 0x30:                                   # PUBLISH
            tl = struct.unpack("!H", data[:2])[0]
            topic = data[2:2 + tl]
            qos = (hdr >> 1) & 3
            off = 2 + tl + (2 if qos else 0)
            if qos == 1:                                   # confirmar (PUBACK)
                self.sock.write(b"\x40\x02" + data[2 + tl:4 + tl])
            if self.cb:
                self.cb(topic, data[off:])
        elif kind == 0x90:                                 # SUBACK
            self._suback = True
        # 0xD0 (PINGRESP) y otros: se ignoran

    # ---------------------------------------------------------- API publica
    def connect(self):
        addr = socket.getaddrinfo(self.server, self.port)[0][-1]
        s = socket.socket()
        s.settimeout(self.timeout)
        try:
            s.connect(addr)
            flags = 0x02                                   # clean session
            payload = _str(self.cid)
            if self._lw_topic is not None:
                flags |= 0x04 | (0x20 if self._lw_retain else 0)
                payload += _str(self._lw_topic) + _str(self._lw_msg)
            body = _str(b"MQTT") + bytes([4, flags]) + struct.pack("!H", self.keepalive) + payload
            s.write(b"\x10" + _remlen(len(body)) + body)
            resp = b""
            while len(resp) < 4:                           # CONNACK
                chunk = s.recv(4 - len(resp))
                if not chunk:
                    raise OSError("sin CONNACK")
                resp += chunk
            if resp[0] != 0x20 or resp[3] != 0:
                raise OSError("CONNACK rechazado: %r" % resp)
        except Exception:
            s.close()
            raise
        self.sock = s

    def publish(self, topic, msg, retain=False):
        if isinstance(msg, str):
            msg = msg.encode()
        body = _str(topic) + msg
        self.sock.write(bytes([0x30 | (1 if retain else 0)]) + _remlen(len(body)) + body)

    def subscribe(self, topic):
        self._pid = (self._pid % 65535) + 1
        body = struct.pack("!H", self._pid) + _str(topic) + b"\x00"
        self._suback = False
        self.sock.write(b"\x82" + _remlen(len(body)) + body)
        for _ in range(10):                                # espera el SUBACK
            self._handle(self._read(1)[0])
            if self._suback:
                return
        raise OSError("sin SUBACK")

    def check_msg(self):
        """Atiende un mensaje entrante si lo hay; no bloquea si no hay nada."""
        s = self.sock
        s.settimeout(0)
        try:
            b = s.recv(1)
        except OSError as e:
            if e.args and e.args[0] == 11:                 # EAGAIN: no hay datos
                b = None
            else:
                raise
        finally:
            s.settimeout(self.timeout)
        if b is None:
            return
        if not b:
            raise OSError("conexion cerrada por el broker")
        self._handle(b[0])

    def ping(self):
        self.sock.write(b"\xc0\x00")

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None