#!/bin/sh
# Everything CI runs. `./check.sh quick` needs only Blood; the rest also needs Python 3:
#   pip install audioop-lts twilio websockets numpy cryptography
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/.blood/bin:$PATH"
bin=$(mktemp -d)
trap 'rm -rf "$bin"' EXIT

blood pkg fetch
blood check
blood test
blood test -k "random" --engine native --release --seeds 0:500
[ "${1:-}" = quick ] && exit 0

(cd tools/probe && blood build probe.main --release -o "$bin/probe")
(cd examples/echo && blood build echo.main --release -o "$bin/echo")
(cd examples/receptionist && blood build receptionist.main --release -o "$bin/receptionist")
(cd examples/ten-minutes && blood build ten_minutes.main --release -o "$bin/ten")
"$bin/ten" | tail -2
python3 scripts/verify.py "$bin/probe"
python3 scripts/live_test.py "$bin/echo"
python3 scripts/model_test.py "$bin/receptionist"
