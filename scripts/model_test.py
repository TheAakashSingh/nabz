"""Puts the receptionist example between a caller and a model that are both somebody else's code:
Python's `websockets` plays Twilio on one side and Gemini's Live API, over TLS 1.3, on the other.

Usage: model_test.py RECEPTIONIST_BINARY     (needs websockets, numpy, audioop-lts, cryptography)
"""
import asyncio, audioop, base64, datetime, ipaddress, json, os, socket, ssl, subprocess, sys, tempfile, time
import numpy as np, websockets
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

BIN, PORT, KEY = sys.argv[1], 3000, "test-key-not-real"
passed = failed = 0

def check(name, ok, note=""):
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    print(("ok    " if ok else "FAIL  ") + name + (f"  ({note})" if note else ""), flush=True)

def certificate(folder):
    now = datetime.datetime.now(datetime.timezone.utc)
    def make(name, issuer, signer, key, ca):
        b = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer).public_key(key.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
             .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
             .add_extension(x509.KeyUsage(not ca, False, False, False, False, ca, ca, False, False), critical=True))
        if not ca:
            b = (b.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
                 .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False))
        return b.sign(signer, hashes.SHA256())
    name = lambda s: x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, s)])
    pem = serialization.Encoding.PEM
    ck, k = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    root = make(name("nabz test root"), name("nabz test root"), ck, ck, True)
    leaf = make(name("localhost"), name("nabz test root"), ck, k, False)
    open(f"{folder}/root.pem", "wb").write(root.public_bytes(pem))
    open(f"{folder}/leaf.pem", "wb").write(leaf.public_bytes(pem))
    open(f"{folder}/key.pem", "wb").write(k.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    other = ec.generate_private_key(ec.SECP256R1())
    open(f"{folder}/other.pem", "wb").write(make(name("other"), name("other"), other, other, True).public_bytes(pem))

class Model:
    """Gemini, as far as its documentation describes the messages."""
    def __init__(self): self.reset()
    def reset(self): self.sessions, self.faults, self.turns, self.told, self.results, self.keys, self.handles, self.cut_after, self.tool = 0, [], [], [], [], set(), [], None, None
    async def serve(self, ws):
        self.sessions += 1
        self.keys.add(ws.request.headers.get("x-goog-api-key")); assert KEY not in ws.request.path
        n = self.sessions
        put = lambda m: ws.send(json.dumps(m).encode())  # binary, as Google does
        speaking, sound, task, asked = False, b"", None, 0
        async def answer():
            nonlocal asked
            asked += 1
            await asyncio.sleep(0.3)
            if self.tool and asked == 2:
                await put({"toolCall": {"functionCalls": [{"id": "c1", **self.tool}]}})
                await asyncio.sleep(0.1)
            t = np.arange(24000) / 24000
            pcm = (np.sin(2 * np.pi * 700 * t) * 8000).astype("<i2").tobytes()
            for i in range(0, len(pcm), 4801):  # odd on purpose: samples cut in half
                await put({"serverContent": {"modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(pcm[i : i + 4801]).decode()}}]}}})
            await put({"serverContent": {"generationComplete": True}}); await put({"serverContent": {"turnComplete": True}})
        try:
            first = json.loads(await ws.recv())["setup"]
            if first["model"] != "models/gemini-4-live" or first["generationConfig"]["responseModalities"] != ["AUDIO"]: self.faults.append("setup")
            if not first["systemInstruction"]["parts"][0]["text"].startswith("You answer the phone"): self.faults.append("instructions")
            self.names = [d["name"] for d in first["tools"][0]["functionDeclarations"]]
            self.handles.append(first["sessionResumption"].get("handle"))
            await asyncio.sleep(0.05); await put({"setupComplete": {}})
            await put({"sessionResumptionUpdate": {"newHandle": f"h{n}", "resumable": True}})
            async for m in ws:
                m = json.loads(m)
                if "toolResponse" in m: self.results += m["toolResponse"]["functionResponses"]; continue
                r = m["realtimeInput"]
                if "text" in r: self.told.append(r["text"]); task = asyncio.create_task(answer())
                elif "activityStart" in r:
                    if speaking: self.faults.append("start twice")
                    speaking, sound = True, b""
                    if task and not task.done(): task.cancel(); await put({"serverContent": {"interrupted": True}})
                elif "activityEnd" in r:
                    if not speaking: self.faults.append("end without start")
                    speaking = False; self.turns.append(sound); task = asyncio.create_task(answer())
                elif r["audio"]["mimeType"] == "audio/pcm;rate=8000" and speaking:
                    sound += base64.b64decode(r["audio"]["data"])
                    if self.cut_after and len(sound) > self.cut_after: self.cut_after = None; ws.transport.abort(); return
                else: self.faults.append("audio outside a turn")
        except websockets.ConnectionClosed: pass
        except Exception as e: self.faults.append(repr(e))

def speech(ms):
    t = np.arange(ms * 8) / 8000
    x = sum(np.sin(2 * np.pi * 130 * k * t) / k for k in range(1, 15)) * (0.1 + np.abs(np.sin(2 * np.pi * 2 * t)))
    return audioop.lin2ulaw((x * 4000).astype("<i2").tobytes(), 2)

class Caller:
    def __init__(self, ws): self.ws, self.at, self.chunk, self.audio, self.t0 = ws, 0, 0, [], time.time()
    async def begin(self):
        await self.ws.send(json.dumps({"event": "start", "start": {"streamSid": "MZ1", "callSid": "CA1", "customParameters": {}}, "streamSid": "MZ1"}))
        self.reader = asyncio.create_task(self.read())
    async def read(self):
        free = 0.0
        async def later(m, wait):
            await asyncio.sleep(wait)
            try: await self.ws.send(json.dumps(m))
            except websockets.ConnectionClosed: pass
        try:
            async for m in self.ws:
                m, now = json.loads(m), time.time()
                if m["event"] == "media":
                    a = base64.b64decode(m["media"]["payload"]); self.audio.append((now, a)); free = max(free, now) + len(a) / 8000
                elif m["event"] == "mark": asyncio.create_task(later({"event": "mark", "mark": m["mark"]}, max(0, free - now)))
                elif m["event"] == "clear": free = now
        except websockets.ConnectionClosed: pass
    async def say(self, ulaw):
        for i in range(0, len(ulaw), 160):
            await self.ws.send(json.dumps({"event": "media", "media": {"track": "inbound", "timestamp": str(self.at), "payload": base64.b64encode(ulaw[i : i + 160]).decode()}}))
            self.at += 20
            await asyncio.sleep(max(0, self.t0 + self.at / 1000 - time.time()))
    async def quiet(self, ms): await self.say(b"\xff" * 8 * ms)

def dial(): return websockets.connect(f"ws://127.0.0.1:{PORT}/media", proxy=None, compression=None)

async def call(said=None):
    """A greeting, one question, one answer. Returns the time from the last word to the answer."""
    async with dial() as ws:
        c = Caller(ws); await c.begin(); await c.quiet(2200)
        greeted = sum(len(a) for _, a in c.audio)
        n = len(c.audio); await c.say(said if said is not None else speech(1500)); done = time.time()
        await c.quiet(2600)
        answer = c.audio[n:]
        return greeted, sum(len(a) for _, a in answer), (answer[0][0] - done if answer else None), b"".join(a for _, a in answer)

def start(url, root):
    p = subprocess.Popen([BIN], env={**os.environ, "GEMINI_API_KEY": KEY, "NABZ_TEST_MODEL": url, "NABZ_TEST_ROOTS": root}, stderr=subprocess.PIPE, text=True)
    for _ in range(100):
        try: socket.create_connection(("127.0.0.1", PORT), 1).close(); return p
        except OSError: time.sleep(0.05)
    raise SystemExit("the server did not start")

def stop(p): p.kill(); return p.communicate()[1]

async def main():
    with tempfile.TemporaryDirectory() as d:
        certificate(d)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(f"{d}/leaf.pem", f"{d}/key.pem"); ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        model = Model()
        server = await websockets.serve(model.serve, "127.0.0.1", 0, ssl=ctx, compression=None, max_size=None)
        url = f"wss://localhost:{server.sockets[0].getsockname()[1]}/live"
        p = start(url, f"{d}/root.pem")
        try:
            said = speech(1500)
            greeted, heard, wait, answer = await call(said)
            check("the model greets the caller", abs(greeted - 8000) <= 16, f"{greeted / 8000:.2f} s of 1 s")
            pcm = audioop.ulaw2lin(said, 2)
            check("the caller's words reach the model bit for bit", len(model.turns) == 1 and pcm[1600:-1600] in model.turns[0])
            spectrum = np.abs(np.fft.rfft(np.frombuffer(audioop.ulaw2lin(answer, 2), "<i2").astype(float))) if answer else np.zeros(9)
            check("the caller hears the model's answer", abs(heard - 8000) <= 16 and abs(spectrum.argmax() * 8000 / max(1, len(answer)) - 700) < 5)
            check("the answer comes quickly", wait and wait < 1.1, f"{wait * 1000:.0f} ms after the last word: 600 listening, 300 is the model" if wait else "none")
            check("the key travels in a header, over TLS", model.keys == {KEY})
            check("the protocol is followed", model.faults == [], str(model.faults))

            model.reset(); model.tool = {"name": "book_visit", "args": {"day": "Friday", "time": "16:00", "name": "राहुल"}}
            await call()
            check("the model books a visit", len(model.results) == 1 and model.results[0]["response"]["result"] == "booked Friday 16:00" and model.results[0]["id"] == "c1", str(model.names))

            model.reset(); model.cut_after = 12_000
            _, heard, _, _ = await call(said)
            check("the connection breaks mid-sentence: the sentence still arrives whole, and is answered", model.sessions == 2 and model.handles[1] == "h1" and len(model.turns) == 1 and pcm[1600:-1600] in model.turns[0] and heard > 7900, f"{model.sessions} connections")
            check("and the protocol is still followed", model.faults == [], str(model.faults))

            model.reset()
            calls = [asyncio.create_task(call()) for _ in range(50)]
            await asyncio.sleep(2)
            r = await asyncio.create_subprocess_exec("curl", "-s", "-m", "2", "--noproxy", "*", "-X", "POST", f"http://127.0.0.1:{PORT}/voice", stdout=subprocess.PIPE)
            check("webhooks are answered while all 50 lines are busy", b"<Stream" in (await r.communicate())[0])
            try:
                async with dial(): refused = 0
            except websockets.InvalidStatus as e: refused = e.response.status_code
            check("the 51st call is told so", refused == 503)
            done = await asyncio.gather(*calls, return_exceptions=True)
            good = [x for x in done if not isinstance(x, Exception) and x[2] is not None and abs(x[1] - 8000) <= 16]
            waits = sorted(x[2] * 1000 for x in good)
            check("50 AI calls at once", len(good) == 50 and model.faults == [], f"answers after {waits[len(waits) // 2]:.0f} ms, slowest {waits[-1]:.0f} ms" if waits else str(done[:2]))
        finally: log = stop(p)
        check("the key is not in the log", KEY not in log)

        p = start(url, f"{d}/other.pem"); model.reset()
        async with dial() as ws:
            c = Caller(ws); await c.begin()
            try: await c.quiet(9000)
            except websockets.ConnectionClosed: pass
            await asyncio.wait_for(c.reader, 5)
            check("a server with the wrong certificate gets nothing; the caller hears a sorry and is let go", model.sessions == 0 and len(c.audio) == 3 and ws.close_code == 1000, f"{len(c.audio)} notes")
        log = stop(p)
        check("and the log says why", "cannot reach the model" in log)
        print("      " + log.strip().splitlines()[-1][:150])
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(failed > 0)

asyncio.run(main())
