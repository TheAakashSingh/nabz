"""Places calls to a running echo example the way Twilio does, with someone else's WebSocket client
and Twilio's own signing code, then tries to break the server.

Usage: live_test.py ECHO_BINARY     (needs websockets, twilio, numpy, audioop-lts)
"""
import asyncio, audioop, base64, json, os, socket, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import numpy as np, websockets
from twilio.request_validator import RequestValidator

ECHO, PORT, HOST, TOKEN = sys.argv[1], 3000, "calls.example.com", "0123456789abcdef0123456789abcdef"
sign = RequestValidator(TOKEN).compute_signature
passed = failed = 0

def check(name, ok, note=""):
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    print(("ok    " if ok else "FAIL  ") + name + (f"  ({note})" if note else ""), flush=True)

def start(*args, **env):
    p = subprocess.Popen([ECHO, *args], env={**os.environ, **env}, stdout=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", PORT), 1).close(); return p
        except OSError: time.sleep(0.05)
    raise SystemExit("the server did not start")

def http(method, path, body=b"", headers={}):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", body if method == "POST" else None, headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=5) as f: return f.status, f.read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode()

def raw(data, wait=2.0):
    s = socket.create_connection(("127.0.0.1", PORT), 5); s.settimeout(wait)
    out = b""
    try:
        s.sendall(data)
        while chunk := s.recv(65536): out += chunk
    except (TimeoutError, ConnectionError): pass
    s.close(); return out

def speech(ms):
    t = np.arange(ms * 8) / 8000
    x = sum(np.sin(2 * np.pi * 130 * k * t) / k for k in range(1, 15)) * (0.1 + np.abs(np.sin(2 * np.pi * 2 * t)))
    return audioop.lin2ulaw((x * 4000).astype("<i2").tobytes(), 2)

class Call:
    """What Twilio does on its side of the stream. `speed` 1 is real time."""
    def __init__(self, ws, speed): self.ws, self.speed, self.at, self.chunk = ws, speed, 0, 0; self.got = []; self.t0 = time.time(); self.seq = 0
    async def send(self, **m):
        self.seq += 1
        await self.ws.send(json.dumps({**m, "sequenceNumber": str(self.seq), "streamSid": "MZ" + "a" * 32}))
    async def begin(self):
        await self.ws.send(json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"}))
        await self.send(event="start", start={"accountSid": "AC1", "streamSid": "MZ" + "a" * 32, "callSid": "CA" + "b" * 32, "tracks": ["inbound"], "customParameters": {}, "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1}})
        self.reader = asyncio.create_task(self.read())
    async def read(self):
        try:
            async for m in self.ws:
                m = json.loads(m); self.got.append((self.at, m))
                if m["event"] == "mark": await self.send(event="mark", mark=m["mark"])
        except websockets.ConnectionClosed: pass
    async def audio(self, ulaw):
        for i in range(0, len(ulaw), 160):
            self.chunk += 1
            await self.send(event="media", media={"track": "inbound", "chunk": str(self.chunk), "timestamp": str(self.at), "payload": base64.b64encode(ulaw[i : i + 160]).decode()})
            self.at += 20
            await asyncio.sleep(max(0, self.t0 + self.at / 1000 / self.speed - time.time()))
    def heard(self): return [base64.b64decode(m["media"]["payload"]) for _, m in self.got if m["event"] == "media"]

def dial(headers={}, **kw): return websockets.connect(f"ws://127.0.0.1:{PORT}/media", additional_headers=headers, proxy=None, compression=None, **kw)

async def one_call(speed=1):
    said = speech(1500)
    async with dial({"X-Twilio-Signature": sign(f"wss://{HOST}/media", {})}) as ws:
        c = Call(ws, speed); await c.begin()
        await c.audio(b"\xff" * 160 * 25 + said + b"\xff" * 160 * 60)
        await asyncio.sleep(0.05)
        heard = c.heard()
        same = len(heard) == 2 and said[800:-800] in heard[1]
        await c.send(event="dtmf", dtmf={"track": "inbound", "digit": "#"})
        await asyncio.wait_for(c.reader, 5)
        return same, len(heard), ws.close_code

async def many(n):
    p = await asyncio.gather(*[one_call(speed=1) for _ in range(n)], return_exceptions=True)
    return sum(1 for x in p if not isinstance(x, Exception) and x[0] and x[2] == 1000), p

async def refused(headers):
    try:
        async with dial(headers): return 101
    except websockets.InvalidStatus as e: return e.response.status_code

async def closes_with(*frames, before=()):
    async with dial({"X-Twilio-Signature": sign(f"wss://{HOST}/media", {})}, max_size=None) as ws:
        for f in frames: await ws.send(f)
        try: await asyncio.wait_for(ws.recv(), 2)
        except websockets.ConnectionClosed: pass
        except TimeoutError: return None
        return ws.close_code

def shake(extra=b""):
    sig = sign(f"wss://{HOST}/media", {}).encode()
    return b"GET /media HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nX-Twilio-Signature: " + sig + b"\r\n\r\n" + extra

def main():
    p = start(f"https://{HOST}", TWILIO_AUTH_TOKEN=TOKEN)
    try:
        form = {"CallSid": "CA1", "From": "+919800000000", "CallerCity": "नोएडा & co", "Empty": ""}
        body = urllib.parse.urlencode(form).encode()
        good = {"X-Twilio-Signature": sign(f"https://{HOST}/voice", form)}
        s, text = http("POST", "/voice", body, good)
        check("a webhook signed by Twilio's SDK gets TwiML", s == 200 and f'url="wss://{HOST}/media"' in text)
        check("an unsigned webhook is refused", http("POST", "/voice", body)[0] == 403)
        check("a changed webhook is refused", http("POST", "/voice", body.replace(b"9800", b"9900"), good)[0] == 403)
        check("an unsigned stream is refused", asyncio.run(refused({})) == 403)
        check("a stream signed for another address is refused", asyncio.run(refused({"X-Twilio-Signature": sign("wss://evil.example/media", {})})) == 403)
        same, n, code = asyncio.run(one_call())
        check("a call in real time: beep, then my own words back, then # hangs up", same and code == 1000, f"{n} clips, close code {code}")
        ok, all_ = asyncio.run(many(100))
        check("100 calls at once in real time", ok == 100, f"{ok} of 100")
        if ok != 100: print([x for x in all_ if isinstance(x, Exception) or not x[0]][:3])

        check("a binary message closes with 1003", asyncio.run(closes_with(b"\x00\x01")) == 1003)
        check("a message over 64 KB closes with 1009", asyncio.run(closes_with("x" * 70_000)) == 1009)
        check("nonsense JSON is ignored, the call goes on", asyncio.run(closes_with("{", "[]", "null", '{"event":7}')) is None)
        check("an unmasked frame closes with 1002", raw(shake(b"\x81\x02hi")).endswith(b"\x88\x02\x03\xea"))
        check("a frame claiming 2^63 bytes closes with 1009", raw(shake(b"\x81\xff" + b"\x7f" + b"\xff" * 7)).endswith(b"\x88\x02\x03\xf1"))
        check("the handshake answer matches RFC 6455's example", b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in raw(shake(), 0.5))
        check("two content lengths are refused", raw(b"POST /voice HTTP/1.1\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\nab").startswith(b"HTTP/1.1 400"))
        check("chunked bodies are refused", raw(b"POST /voice HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n").startswith(b"HTTP/1.1 501"))
        check("a huge header is refused", raw(b"GET / HTTP/1.1\r\nA: " + b"a" * 40_000).startswith(b"HTTP/1.1 431"))
        rng = np.random.default_rng(1)
        for i in range(300):
            junk = rng.integers(0, 256, rng.integers(1, 400), dtype=np.uint8).tobytes()
            raw(shake(junk) if i % 2 else junk, 0.01)
        check("still answering after 300 bursts of random bytes", http("GET", "/health") == (200, "ok\n") and p.poll() is None)
        idle = [socket.create_connection(("127.0.0.1", PORT)) for _ in range(200)]
        t = time.time(); ok = http("GET", "/health")[0] == 200
        check("still answering with 200 silent connections open", ok and time.time() - t < 1)
        idle[0].settimeout(14)
        check("silent connections are dropped", idle[0].recv(1) == b"", f"after {time.time() - t:.0f} s")
        for s_ in idle: s_.close()
        check("and a normal call still works", asyncio.run(one_call())[0])
    finally:
        p.kill(); p.wait()
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(failed > 0)

main()
