# nabz नब्ज़

**AI phone agents in [Blood](https://github.com/anomalyco/blood).** Someone rings your Twilio number, Gemini Live answers in their language, stops when it is interrupted, books the visit and hangs up. And you can test a twelve-minute phone call in about 0.15 seconds, with no phone, no API key and no network.

*Nabz* is Hindi and Urdu for *pulse*.

![A simulated call: caller and agent take turns, then the caller talks over the agent and it stops](docs/call.svg)

*Drawn from the log of a simulated call (`examples/ten-minutes`), not by hand.*

## An AI receptionist

```blood
struct Book { taken: Vec<str> }

impl nabz.Tools for Book {
    fn list(_b: Self) -> Vec<nabz.Tool> {
        [nabz.Tool { name: "book_visit", about: "Books a visit, after the caller has confirmed it", args: "{\"type\":\"object\",\"properties\":{\"slot\":{\"type\":\"string\"}}}" }]
    }
    fn run(mut b: Self, _name: str, args: [u8]) -> str {
        let slot = std.json.Cursor.new(args).str_or("slot", "") catch { std.json.Bad { .. } => "" }
        if b.taken.any({ t => t == slot }) { return "taken" }
        b.taken.push(slot)
        "booked"
    }
}

fn answer() -> nabz.Gemini<Book> {
    let cfg = nabz.GeminiConfig { instructions: "You answer the phone at Asha Clinic in Noida. Speak Hindi or English, as the caller does." }
    nabz.Gemini.with_tools<Book>(cfg, Book { taken: [] })
}
```

Run the complete one, `examples/receptionist`:

```sh
git clone https://github.com/TheAakashSingh/nabz && cd nabz/examples/receptionist
blood pkg fetch
GEMINI_API_KEY=... TWILIO_AUTH_TOKEN=... blood run -- https://calls.example.com
```

1. Get a key from [Google AI Studio](https://aistudio.google.com/apikey). There is a free tier; Google may use what is said on it to improve its products, so use a paid key for real callers.
2. Point a tunnel or proxy with HTTPS at `127.0.0.1:3000`, and use its address in the command.
3. In Twilio, set your number's voice webhook to `POST https://calls.example.com/voice`, and ring it.

## Why it feels like a conversation

- **It stops when you interrupt.** nabz notices the caller itself instead of waiting for the model, clears the audio Twilio has not played yet, and throws away what the model was still sending.
- **"Hmm" does not interrupt it.** Neither does a noisy street.
- **It adds almost nothing to the wait.** 0.6 s of silence ends the caller's turn (you can change that) and the model takes its own time. nabz added less than 70 ms in the tests, even with 50 AI calls at once.
- **A broken connection loses nothing.** It reconnects, resumes the conversation, and repeats the sentence the model had not answered.
- **Nobody is left on a dead line.** If the model cannot be reached or never answers, the caller hears three falling notes and the call ends.

## Test it without a phone, a key or a network

```blood
test "the caller interrupts, and is still answered" {
    let model = nabz.FakeGemini.new()
    model.think_ms = 1500
    model.answer_ms = 8000
    model.cuts = [9000]
    let (r, back) = nabz.simulate_with<nabz.Gemini<Book>, nabz.FakeGemini>(
        answer(), move model,
        [.TalkOver { after_ms: 2000, ms: 1500 }, .Wait { ms: 2500 }, .Listen],
        nabz.Network { noise: 80, loss: 8, delay_ms: 120 },
    )
    assert back.faults.len() == 0
    assert r.interruptions() == 1
}
```

The simulated caller talks, waits, presses keys and talks over you. The simulated network adds hiss, delay, and lost or repeated audio. The fake Gemini can be slow, silent, unreachable or cut off, and notes every rule of the protocol you break. The same seed always gives the same call. The report says how long people waited, how often they cut the agent off, and how long both were talking at once.

## Without AI, or with another model

The core knows nothing about Gemini. An agent is any struct that answers events:

```blood
namespace echo

/// Repeats every sentence the caller speaks. Press # to hang up.
struct Echo { sentences: u64 = 0 }

impl nabz.Agent for Echo {
    fn on(mut a: Self, move event: nabz.Event, mut reply: nabz.Reply) {
        match move event {
            .Answered { .. } => { let _ = reply.play(nabz.tone(660, 200, 2500)) }
            .Heard { audio, .. } => {
                a.sentences += 1
                let _ = reply.play(audio)
            }
            .Key { digit } => if digit == "#" { reply.hang_up() }
            _ => {}
        }
    }
}
```

Each call gets its own `Echo`, so its fields are that call's memory. Other events are `SpeechStarted`, `Interrupted` (with how much of your audio they really heard), `Played`, `Quiet` and `Ended`. For another speech model over a WebSocket, add `outbox`, `inbox` and `linked`, as `nabz/gemini.blood` does.

## Install

```sh
blood pkg add github:TheAakashSingh/nabz@v0.2.0 --path nabz --caps Clock,Net
```

That is the whole core: no dependencies. `nabz.serve` answers calls with it. For AI agents add `nabz.live` as well, which brings in Blood's `http` and `tls`. In `package.blood`:

```
deps: [
    Dep { name: "nabz", source: .Git { url: "https://github.com/TheAakashSingh/nabz.git", tag: "v0.2.0", path: "nabz" }, caps: [.Clock, .Net] }
    Dep { name: "nabz.live", source: .Git { url: "https://github.com/TheAakashSingh/nabz.git", tag: "v0.2.0", path: "nabz.live" }, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler, .Stdio] }
]
grants: [
    Grant { via: ["nabz.live", "http"], caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
    Grant { via: ["nabz.live", "tls"], caps: [.Fs] }
    Grant { via: ["nabz.live", "http", "schedule"], caps: [.Clock] }
    Grant { via: ["nabz.live", "http", "tls.io"], caps: [.Fs, .Net] }
]
```

Then run `blood pkg lock`.

## What has been checked

| Claim | How |
|---|---|
| AI calls work from end to end | 50 at once in real time, between a Twilio caller and a Gemini stand-in both written in Python, over TLS 1.3. The caller's words arrive bit for bit |
| The agent keeps the protocol | 1,500 random calls with a random model that is slow, cut off or interrupted: no rule broken |
| Turn-taking holds up | 1,500 random agents on random bad calls: no clip reported twice or out of order, one ending per call |
| Twilio signatures are right | Equal to Twilio's Python SDK on 60 random requests |
| μ-law audio is exact | Equal to Python's `audioop` for all 256 codes and all 65,536 samples |
| The server survives | Random bytes, forged signatures, oversized and unmasked frames, 200 silent connections, a model with the wrong certificate |

`./check.sh` repeats all of it, with 500 random calls of each kind.

**Speech detection**, on 20 synthesised sentences in Hindi, English and Spanish mixed with noise. A sentence counts when it is found as exactly one piece. WebRTC's detector, in its strictest mode, gets the same start and stop rules:

| Noise | nabz found | false alarms | WebRTC found | false alarms |
|---|---|---|---|---|
| none | 20/20 | 0 | 20/20 | 0 |
| hiss 20 dB | 20/20 | 0 | 20/20 | 0 |
| hiss 10 dB | 20/20 | 0 | 20/20 | 1 |
| hiss 5 dB | 18/20 | 0 | 15/20 | 5 |
| rumble 20 dB | 20/20 | 0 | 20/20 | 1 |
| rumble 10 dB | 20/20 | 0 | 14/20 | 5 |
| rumble 5 dB | 20/20 | 0 | 0/20 | 0 |
| hum 20 dB | 20/20 | 0 | 20/20 | 0 |
| hum 10 dB | 20/20 | 0 | 20/20 | 1 |
| hum 5 dB | 20/20 | 0 | 0/20 | 0 |
| babble 20 dB | 16/20 | 0 | 20/20 | 7 |
| babble 10 dB | 14/20 | 0 | 0/20 | 0 |
| babble 5 dB | 15/20 | 0 | 0/20 | 0 |

0/20 means the noise itself was taken for one long sentence. Synthesised voices are cleaner than people, and I wrote both the detector and this test, so treat this as a comparison, not a promise. Run it yourself with `scripts/ear_bench.py`.

## What it does not do yet

- **It has not carried a call from a real Twilio number, or spoken to the real Gemini, yet.** Both sides follow the published documentation, and the tests use other people's WebSocket and TLS code, but that is not the same thing.
- **Blood's TLS is early and unaudited**, in its authors' own words, and `nabz.live` uses it to reach Google. The core does not. Read [SECURITY.md](SECURITY.md) before you give it real callers.
- **Tools run on the call's own time**, so they must be quick.
- **Twilio only**, 8 kHz μ-law only.
- **Babble is hard.** With several people talking behind the caller it finds about three sentences in four.
- Blood is pre-alpha and changes often. This version is for Blood 0.0.20.

## Contributing

You need no phone, account or API key: see [CONTRIBUTING.md](CONTRIBUTING.md). New to Blood? Start with [Blood सीखो](https://blood-seekho.vercel.app), a free course in Hindi.

MIT © [Aakash Singh](https://github.com/TheAakashSingh), [SinghJi Tech](https://singhjitech.com)
