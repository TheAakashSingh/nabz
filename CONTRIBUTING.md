# Contributing

You do not need a phone number, a Twilio account or a paid API to work on nabz. The simulated caller is enough.

```sh
git clone https://github.com/TheAakashSingh/nabz && cd nabz
./check.sh quick     # needs only Blood 0.0.20
./check.sh           # also compares with Python, Twilio's SDK and a real WebSocket client
```

## Where things are

| File | What it does |
|---|---|
| `src/ulaw.blood` | Phone audio to samples and back |
| `src/ear.blood` | Decides when somebody is speaking |
| `src/twilio.blood`, `src/sign.blood` | Twilio's messages, TwiML and signatures |
| `src/line.blood` | The call: turns, interruptions, silence, goodbyes |
| `src/sim.blood` | The simulated caller and phone network |
| `src/wire.blood`, `src/serve.blood` | HTTP, WebSocket and the server |

## Three rules

1. **Only `serve.blood` may touch the network or the clock.** Everything else takes time from the audio, which is why ten minutes of call can be tested in a blink.
2. **A bug fix starts with a test that fails.** For anything about a call, that is a `nabz.simulate` script.
3. **No dependencies.** People answering phones should be able to read everything they run.

## Good places to start

Look for [`good first issue`](https://github.com/TheAakashSingh/nabz/labels/good%20first%20issue). Reports in Hindi or Hinglish are welcome: हिंदी में लिखना हो तो बेझिझक लिखिए।
