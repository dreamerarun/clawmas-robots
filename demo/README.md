# How the demo video was made

1. `run_sim.sh` (GUI) on the workstation; Jingle configured as in the main README.
2. `wincap.py` records only the Isaac Sim window's own pixels (X11 per-window grab), so nothing else on the desktop is captured.
3. `record_both.sh RUN_A RUN_B` records the robot session and then the tracker session (`tracker_messages.json`),
   each in a fresh chat session. `record_demo.py` opens the OpenClaw Control UI in headless Chrome (CDP, `cdp.py`), types five messages to Jingle
   like a person, waits for each answer, and saves the chat page ~5×/s with timestamps.
4. `edit_demo.py RUN_A out.mp4 --card CARD --run2 RUN_B --still2 BOARD_PHOTO` lines the two recordings up by wall-clock time. It shows the commands Jingle ran (from
   `logs/director.jsonl`), speeds up only the waiting parts (labelled ▶▶ 3×/5× on screen), and ends with the card
   Jingle sent, at full screen.

Nothing is re-ordered, re-shot or staged: every reply, clip and card is the one Jingle produced in that session.
