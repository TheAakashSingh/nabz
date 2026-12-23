"""Scores the speech detector on synthesised sentences mixed with noise, next to WebRTC's.

Usage: ear_bench.py PROBE     (needs espeak-ng, numpy, audioop-lts, webrtcvad-wheels)
"""
import audioop, io, os, subprocess, sys, tempfile, wave
import numpy as np
import webrtcvad

PROBE = sys.argv[1]
RATE, FRAME = 8000, 160
rng = np.random.default_rng(5)
SAID = [
    ("en-us", "Hi, I would like to book an appointment for tomorrow morning."),
    ("en-us", "Yes."),
    ("en-gb", "Actually no, can we make it Friday at half past four instead?"),
    ("en-us", "My number is nine eight one zero, four four five, two two one."),
    ("hi", "नमस्ते, मुझे कल सुबह डॉक्टर से मिलना है।"),
    ("hi", "हाँ, ठीक है।"),
    ("hi", "मेरा नाम राहुल है और मैं नोएडा से बोल रहा हूँ।"),
    ("es", "Buenos días, quería cambiar mi cita del jueves."),
    ("en-us", "No thanks, that is all."),
    ("hi", "क्या आप शाम को खुले रहते हैं?"),
]

def speak(lang, text, voice):
    raw = subprocess.check_output(["espeak-ng", "-v", f"{lang}+{voice}", "-s", "150", "--stdout", text])
    w = wave.open(io.BytesIO(raw))
    x = np.frombuffer(raw[44:], dtype="<i2")
    y, _ = audioop.ratecv(x[: len(x) // 2 * 2].tobytes(), 2, 1, w.getframerate(), RATE, None)
    x = np.frombuffer(y, dtype="<i2").astype(float)
    loud = np.where(np.abs(x) > 200)[0]
    x = x[loud[0] : loud[-1]]
    return x * 2000 / np.sqrt((x**2).mean())

def noise(kind, n, talk):
    if kind == "hiss":
        x = rng.normal(size=n)
    elif kind == "rumble":
        x = np.convolve(rng.normal(size=n + 40), np.ones(41) / 41, "valid")
    elif kind == "hum":
        t = np.arange(n) / RATE
        x = sum(np.sin(2 * np.pi * 50 * k * t) / k for k in range(1, 8)) + 0.05 * rng.normal(size=n)
    else:  # babble: eight other people talking
        x = np.zeros(n)
        for _ in range(8):
            x += np.roll(np.resize(talk, n), rng.integers(n))
    return x / np.sqrt((x**2).mean())

def frames(spans, n):
    f = np.zeros(n, bool)
    for a, b in spans:
        f[max(0, a) : b] = True
    return f

def ours(pcm):
    with tempfile.NamedTemporaryFile(delete=False) as t:
        t.write(audioop.lin2ulaw(pcm.astype("<i2").tobytes(), 2))
    out = subprocess.check_output([PROBE, "ear", t.name], text=True)
    os.unlink(t.name)
    spans = []
    for line in out.strip().splitlines():
        noticed, _ended, spoken = map(int, (line + " 0 0").split()[:3])
        a = noticed // 20 - 5
        spans.append((a, a + spoken // 20))
    return spans

def webrtc(pcm):
    # Same onset and silence rules as ours, so only the per-frame decision differs.
    vad = webrtcvad.Vad(3)  # its strictest mode, which scores best here
    pcm = np.frombuffer(audioop.ulaw2lin(audioop.lin2ulaw(pcm.astype("<i2").tobytes(), 2), 2), "<i2")
    v = [vad.is_speech(pcm[i : i + FRAME].tobytes(), RATE) for i in range(0, len(pcm) - FRAME + 1, FRAME)]
    spans, start, last = [], None, 0
    for i in range(len(v)):
        if start is None:
            if sum(v[max(0, i - 5) : i + 1]) >= 4:
                start, last = i - 5, i
        else:
            if v[i]: last = i
            if (i - last) * 20 >= 600:
                spans.append((start, last + 1)); start = None
    if start is not None: spans.append((start, last + 1))
    return spans

clips = [speak(l, t, v) for v in ("m3", "f2") for l, t in SAID]
talk = np.concatenate(clips)
print(f"{len(clips)} sentences, {len(talk) / RATE:.0f} s of speech\n")
print(f"{'noise':16}{'':8}{'sentences found':>16}{'false alarms':>14}{'start error':>13}{'end error':>11}")
worst = {}
for kind, snr in [("none", 99)] + [(k, s) for k in ("hiss", "rumble", "hum", "babble") for s in (20, 10, 5)]:
    parts, truth, at = [np.zeros(RATE * 2)], [], RATE * 2
    for c in clips:
        truth.append((at // FRAME, (at + len(c)) // FRAME))
        gap = np.zeros(RATE * 2)
        parts += [c, gap]
        at += len(c) + len(gap)
    x = np.concatenate(parts)
    if kind != "none":
        x = x + noise(kind, len(x), talk) * 2000 / 10 ** (snr / 20)
    x = np.clip(np.round(x), -32768, 32767)
    for name, f in (("nabz", ours), ("webrtc", webrtc)):
        got = f(x)
        found, starts, ends, used = 0, [], [], set()
        for a, b in truth:
            hit = [i for i, (p, q) in enumerate(got) if p < b and q > a]
            used |= set(hit)
            # Found means one span for one sentence: not split in two, not glued to a neighbour.
            if len(hit) == 1 and sum(1 for c, d in truth if got[hit[0]][0] < d and got[hit[0]][1] > c) == 1:
                found += 1
                starts.append(abs(got[hit[0]][0] - a) * 20); ends.append(abs(got[hit[0]][1] - b) * 20)
        false = len(got) - len(used)
        worst[(kind, snr, name)] = found
        label = "none" if kind == "none" else f"{kind} {snr} dB"
        mean = lambda v: f"{np.mean(v):.0f} ms" if v else "-"
        print(f"{label if name == 'nabz' else '':16}{name:8}{f'{found}/{len(truth)}':>16}{false:>14}{mean(starts):>13}{mean(ends):>11}")
