#!/usr/bin/env bash
# Record the two demo sessions back to back: robots (run A) then the work tracker (run B).
set -u
cd "$(dirname "$0")/.."
A=$1; B=$2; TAG=${3:-$(date +%H%M%S)}
for R in "$A" "$B"; do rm -rf "$R"; mkdir -p "$R"; done
bin/clawmas camera wide >/dev/null
DISPLAY=:0 python3 demo/wincap.py "$A/isaac_window.mp4" 15 & W=$!
sleep 2
python3 demo/record_demo.py "$A" agent:clawmas:robots-$TAG > "$A/rec.log" 2>&1
kill $W; wait $W
bin/clawmas preset normal >/dev/null; bin/clawmas camera wide >/dev/null
DISPLAY=:0 python3 demo/wincap.py "$B/isaac_window.mp4" 15 & W=$!
sleep 2
python3 demo/record_demo.py "$B" agent:clawmas:tracker-$TAG demo/tracker_messages.json > "$B/rec.log" 2>&1
kill $W; wait $W
echo ALL-DONE
