# Contributing

You do not need a phone number, a Twilio account or a paid API to work on nabz. The simulated caller is enough.

```sh
git clone https://github.com/TheAakashSingh/nabz && cd nabz
./check.sh quick     # needs only Blood 0.0.20
./check.sh           # also compares with Python, Twilio's SDK and a real WebSocket client and a stand-in for Gemini
```

## Where things are

| File | What it does |
|---|---|
| `nabz/ulaw.blood` | Phone audio to samples and back |
| `nabz/ear.blood` | Decides when somebody is speaking |
| `nabz/twilio.blood`, `nabz/sign.blood` | Twilio's messages, TwiML and signatures |
| `nabz/line.blood` | The call: turns, interruptions, silence, goodbyes |
| `nabz/sim.blood` | The simulated caller and phone network |
| `nabz/gemini.blood`, `nabz/slow.blood` | The AI agent, and 24 kHz speech to 8 kHz |
| `nabz/fake.blood` | A strict stand-in for Gemini, for tests |
| `nabz/wire.blood`, `nabz/session.blood`, `nabz/serve.blood` | HTTP, WebSocket and the server |
| `nabz.live/live.blood` | Joins a call to a real model over TLS |

## Three rules

1. **In `nabz/`, only `serve.blood` may touch the network or the clock.** Everything else takes time from the audio, which is why ten minutes of call can be tested in a blink.
2. **A bug fix starts with a test that fails.** For anything about a call, that is a `nabz.simulate` script.
3. **No dependencies in `nabz/`.** People answering phones should be able to read everything they run.

## Good places to start

Look for [`good first issue`](https://github.com/TheAakashSingh/nabz/labels/good%20first%20issue). Reports in Hindi or Hinglish are welcome: हिंदी में लिखना हो तो बेझिझक लिखिए।
