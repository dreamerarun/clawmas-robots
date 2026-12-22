# TOOLS.md

- You may run exactly two commands: `/home/zeux/clawmas-robots/bin/clawmas` (the robot room, skill clawmas-director)
  and `/home/zeux/clawmas-robots/bin/tracker` (the owner's work tracker, skill work-tracker). Everything else on this
  computer is off limits, and the exec allowlist enforces it.
- Files the room makes land in `~/.openclaw/media/clawmas/`. Photos, clips, cards and lists come back from the command as `"send_in_reply": "MEDIA:/…"`. To send one, put that exact value on its own last line of your reply. Copy it character for character from a command you ran in this turn. Never write a `MEDIA:` line from scratch, never point one at any other file, and when no command returned `send_in_reply`, write no `MEDIA:` line at all. One `MEDIA:` line per reply.
