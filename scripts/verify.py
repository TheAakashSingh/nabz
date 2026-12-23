"""Compares nabz with other people's code: Python's audioop for mu-law, Twilio's SDK for signatures.

Usage: verify.py PROBE     (needs audioop-lts, twilio)
"""
import array, audioop, random, subprocess, sys
from twilio.request_validator import RequestValidator

run = lambda *a: subprocess.check_output([sys.argv[1], *a], text=True)
dec, enc = (list(map(int, line.split())) for line in run("ulaw").strip().split("\n"))
want_dec = array.array("h", audioop.ulaw2lin(bytes(range(256)), 2)).tolist()
want_enc = list(audioop.lin2ulaw(array.array("h", range(-32768, 32768)).tobytes(), 2))
assert dec == want_dec and enc == want_enc
print(f"ok    mu-law equals audioop: {len(dec)} codes and {len(enc)} samples")

r = random.Random(3)
for k in range(60):
    token = "".join(r.choice("0123456789abcdef") for _ in range(32))
    url = f"https://a{k}.example.com/voice"
    fields = {"".join(r.choice("ABCabcSid") for _ in range(5)): "".join(r.choice("+129 &=हिx") for _ in range(r.randint(0, 12))) for _ in range(r.randint(0, 8))}
    flat = [x for pair in r.sample(list(fields.items()), len(fields)) for x in pair]
    assert run("sign", token, url, *flat) == RequestValidator(token).compute_signature(url, fields), fields
print("ok    signatures equal Twilio's SDK: 60 random requests")
