#!/usr/bin/env python3
"""E-Flix: run JavaScript in the Steam client (SharedJSContext, via the CEF debug port Decky uses). stdlib only.
   steamjs.py 'expression'      (awaits promises, prints the JSON result)
   steamjs.py -f file.js
"""
import base64, json, os, socket, struct, sys, urllib.request


def target():
    for t in json.load(urllib.request.urlopen('http://127.0.0.1:8080/json', timeout=5)):
        if t.get('title') == 'SharedJSContext':
            return t['webSocketDebuggerUrl']
    raise SystemExit('Steam UI not running (no SharedJSContext)')


class WS:
    def __init__(self, url):
        rest = url.split('://', 1)[1]
        hp, path = rest.split('/', 1)
        host, port = hp.split(':')
        self.s = socket.create_connection((host, int(port)), timeout=120)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(('GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                        'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (path, hp, key)).encode())
        buf = b''
        while b'\r\n\r\n' not in buf:
            buf += self.s.recv(4096)
        self.buf = buf.split(b'\r\n\r\n', 1)[1]

    def send(self, text):
        b = text.encode(); mask = os.urandom(4)
        hdr = bytes([0x81])
        n = len(b)
        hdr += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536
                                                  else bytes([0x80 | 127]) + struct.pack('>Q', n))
        self.s.sendall(hdr + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(b)))

    def _read(self, n):
        while len(self.buf) < n:
            d = self.s.recv(65536)
            if not d:
                raise EOFError
            self.buf += d
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        msg = b''
        while True:
            h = self._read(2)
            fin, op, n = h[0] & 0x80, h[0] & 0x0f, h[1] & 0x7f
            if n == 126:
                n = struct.unpack('>H', self._read(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._read(8))[0]
            msg += self._read(n)
            if fin:
                return msg.decode('utf-8', 'replace')


def run(expr):
    ws = WS(target())
    ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate',
                        'params': {'expression': '(async () => { %s })().then(r => JSON.stringify(r))' % expr,
                                   'awaitPromise': True, 'returnByValue': True}}))
    while True:
        m = json.loads(ws.recv())
        if m.get('id') == 1:
            r = m.get('result', {})
            if r.get('exceptionDetails'):
                raise SystemExit('JS error: ' + json.dumps(r['exceptionDetails'])[:800])
            v = r.get('result', {}).get('value')
            return json.loads(v) if isinstance(v, str) else v


if __name__ == '__main__':
    code = open(sys.argv[2]).read() if sys.argv[1] == '-f' else sys.argv[1]
    print(json.dumps(run(code), indent=1))
