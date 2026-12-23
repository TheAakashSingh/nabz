# nabz नब्ज़

**Answer real phone calls from [Blood](https://github.com/anomalyco/blood).** Your program picks up, listens, notices when it is interrupted, and talks back. And you can test a twelve-minute phone call in about 0.15 seconds, without a phone.

*Nabz* is Hindi and Urdu for *pulse*.

![A simulated call: caller and agent take turns, then the caller talks over the agent and it stops](docs/call.svg)

*The picture is drawn from the log of a simulated call (`examples/ten-minutes`), not by hand.*

## An agent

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

Each call gets its own `Echo`, so its fields are that call's memory. The other events are `SpeechStarted`, `Interrupted` (with how much of your audio they really heard), `Played`, `Quiet` and `Ended`.

## Test it without a phone

```blood
test "the echo answers, even on a bad line" {
    let r = nabz.simulate<Echo>(
        Echo {},
        [.Listen, .Talk { ms: 2000 }, .Wait { ms: 800 }, .TalkOver { after_ms: 500, ms: 1200 }],
        nabz.Network { noise: 80, loss: 8, delay_ms: 120 },
    )
    assert r.interruptions() == 1
    assert r.slowest_reply_ms() < 1200
}
```

The simulated caller talks, waits, presses keys and talks over you. The simulated network adds hiss, delay, and lost or repeated audio. Every message goes through the same code as a real call, and the same seed always gives the same call. The report says how long people waited for an answer, how often they cut your agent off, and how long both were talking at once.

## Answer a real call

```sh
blood pkg add github:TheAakashSingh/nabz@v0.1.0 --caps Clock,Net
```

```blood
nabz.serve<Echo>(nabz.ServeConfig { public_url: "https://calls.example.com", auth_token }) { => Echo {} }?
```

1. Start a tunnel or proxy with HTTPS to `127.0.0.1:3000` and use its address as `public_url`.
2. In Twilio, set your number's voice webhook to `POST https://calls.example.com/voice`.
3. Call the number.

With `auth_token` set, anything Twilio did not sign is refused. `examples/echo` is the complete program.

## What has been checked

| Claim | How |
|---|---|
| μ-law audio is exact | Equal to Python's `audioop` for all 256 codes and all 65,536 samples |
| Twilio signatures are right | Equal to Twilio's Python SDK on 60 random requests |
| Turn-taking holds up | 3,000 random agents on 3,000 random bad calls: no clip reported twice or out of order, one ending per call |
| The server works | 100 calls at once in real time, made with Python's `websockets` sending Twilio's message format |
| The server survives | Random bytes, forged signatures, oversized and unmasked frames, 200 silent connections |

`./check.sh` repeats the first, second, fourth and fifth, and 500 of the 3,000 random calls.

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

0/20 means the noise itself was taken for one long sentence.

Synthesised voices are cleaner than people, and I wrote both the detector and this test, so treat this as a comparison, not a promise. Run it yourself with `scripts/ear_bench.py`.

## What it does not do yet

- **It has not carried a call from a real Twilio number yet.** The messages follow Twilio's documentation, and the client in the tests is somebody else's, but that is not the same thing.
- **It has no speech-to-text, model or voice built in.** You get audio and you give audio. All calls share one thread, so an agent must not block; `Agent.tick` is where results from elsewhere arrive. Connecting a model is next.
- **Twilio only**, 8 kHz μ-law only.
- **Babble is hard.** With several people talking behind the caller it finds about three sentences in four.
- Blood is pre-alpha and changes often. This version is for Blood 0.0.20.

## Contributing

You need no phone, account or API key: see [CONTRIBUTING.md](CONTRIBUTING.md). New to Blood? Start with [Blood सीखो](https://blood-seekho.vercel.app), a free course in Hindi.

MIT © [Aakash Singh](https://github.com/TheAakashSingh), [SinghJi Tech](https://singhjitech.com)
