# Clawmas Robots 🎄🦞

**Text a room full of robots on WhatsApp, and they perform for you.**

An [OpenClaw](https://github.com/openclaw/openclaw) agent called **Jingle** runs a live, ray-traced NVIDIA Isaac Sim
Christmas living room with eight robots in it: three MicroDucks, LeKiwi, a reBot arm on a wagon of presents, two
Reachy Minis and the two-armed Cosmo Owl. Send Jingle a message ("make the ducks dance", "party lights!", "make a
Christmas card for my mom") and it plans the scene, drives the robots, picks camera angles, films it and sends the
photo, clip or finished card back to your chat.

```
WhatsApp / Control UI ──► OpenClaw gateway ──► agent "Jingle" (Nemotron 3.5 Super VL)
                                               │  skill: clawmas-director
                                               │  exec allowlist: bin/clawmas only
                                               ▼
                                   bin/clawmas (CLI, stdlib only)
                                               │  HTTP, 127.0.0.1:8790
                                               ▼
                         Isaac Sim 5.1 scene + director (scripts/director.py)
                         robots, lights, greeting, cameras, RTX renders
                                               │
                         ~/.openclaw/media/clawmas/*.mp4|jpg ──► MEDIA: ──► back to the chat
```

## What Jingle can do

| Ask for                              | Jingle runs                                                       |
|--------------------------------------|-------------------------------------------------------------------|
| "show me the room"                   | `clawmas snapshot wide`, then replies with the photo              |
| "make the ducks dance and film them" | `robot ducks dance`, `clip ducks --seconds 8`                     |
| "party time, let the owl show off"   | `lights party`, `robot owl show`, `clip owl --seconds 11`         |
| "a Christmas card for my mom…"       | `card 'wide:3,ducks:4,owl:10,greeting:3' --title … --sub …`: sets the greeting on the painting, films each shot, cuts them with music |
| "back to normal" / "silent night"    | `preset normal` / `preset silent`                                 |

Robots: `ducks` (walk/dance/stop), `kiwi` (drive/stop), `wagon` (drive/stop), `reachy` (sing/stop),
`owl` (show/loop/idle), `all` (go/stop). Lights: `auto chase twinkle breathe party off`, plus `star` and `fire`.
Cameras: `wide low orbit tour tree ducks kiwi wagon owl reachy fireplace greeting`.

## Jingle also keeps your work list

Over the same chat, Jingle is a personal tracker for **to-dos, reminders, meetings, calls, purchases, bills,
birthdays, events and notes** (`bin/tracker`, skill `work-tracker`):

| You write                                                                 | Jingle does                                                         |
|---------------------------------------------------------------------------|---------------------------------------------------------------------|
| "meeting with Arun tomorrow 3pm at the office, buy 2 servos at 1200 from Robu, remind me to pay the internet bill Dec 28 10am" | three `tracker add` calls (meeting, purchase, reminder) and a one-line confirmation per item |
| "what's on tomorrow?" / "my shopping list"                                | `tracker agenda tomorrow` / `tracker shopping` (with the total)     |
| "done with the vendor call", "move the review to Friday 11"               | `tracker done 7`, `tracker edit 3 --due 'fri 11:00'`                |
| "show my list"                                                            | `tracker board week --room`: renders **Santa's list**, hangs it on the painting in the robot room, photographs it, sends the photo |
| "send me my agenda every morning at 8"                                    | `tracker digest 08:00`, a recurring OpenClaw cron job               |

**Reminders are OpenClaw cron jobs.** When an item has a time, the tracker itself creates a one-shot `openclaw
cron add --at …` job for the `clawmas` agent. Meetings get a reminder 15 min before, calls 5 min before and events
30 min before; reminders, to-dos and bills fire at the time given. When the job fires, Jingle wakes up in an isolated
session and messages you on WhatsApp. Marking an item done, cancelled or deleted removes its job, and editing the
time reschedules it. Items repeat with `--every daily|weekly|monthly`. Data stays on the machine in `data/tracker.json`.

## How it works

- **The room** (`scripts/clawmas_scene.py`): a Christmas living room built from NVIDIA SimReady assets with
  procedural decorations. The robots are kinematic puppets driven by forward kinematics from their own USD
  joint frames (`scripts/puppet.py`). The MicroDucks walk with a foot-placement IK gait (`scripts/duck_gait.py`).
- **The director** (`scripts/director.py`): a small HTTP server inside the Isaac Sim process. Requests are queued
  and run on the Kit main thread once per frame. Each robot has its own clock, so `stop` freezes it mid-pose and
  `go` carries on from there. Clips are rendered frame by frame through a Replicator render product into ffmpeg
  (an 8 s 720p clip takes about 13 s on an RTX PRO 6000). The greeting is drawn with PIL and swapped into the
  painting's texture.
- **The CLI** (`bin/clawmas`): one command for everything, standard library only. It prints JSON and a
  `MEDIA:<path>` line, which OpenClaw turns into an attachment on any channel. `clawmas card` films a shot list
  and cuts it together with crossfades and music.
- **The agent** (`workspace/`): Jingle's persona (`SOUL.md`, `IDENTITY.md`), rules (`AGENTS.md`) and the
  `clawmas-director` skill. Jingle decides which commands to run, in what order, which cameras to use and how long
  each shot is. For example, it triggers the owl's present routine before filming it, and it ends cards on the greeting.

### A stream fix for Nemotron

Nemotron 3.5 via Nebius sends its last reasoning token in the same stream delta as the first word of the answer.
OpenClaw then sees text, a thinking block, then more text, and joins them with a newline, so WhatsApp got "The du\ncks
are dancing" and a `MEDIA:` line broke in two. `scripts/stream_fix_proxy.py` is a 100-line local proxy in front of
Nebius, used only by Jingle's model (provider `nebius-jingle`, base URL `http://127.0.0.1:8793/v1`). From the first
visible word on, it drops reasoning fields from the stream. Plain Nebius is the fallback if the proxy is down.

    systemd-run --user --unit=clawmas-streamfix python3 scripts/stream_fix_proxy.py

### Guardrails

WhatsApp messages come from outside, so Jingle can do very little else:

- `tools.allow`: `read` (workspace only), `exec`, `image`, `cron`, `session_status`. Write, edit, browser,
  web and gateway tools are denied.
- Exec approvals: `security: allowlist`, `askFallback: deny`, and the allowlist holds exactly two binaries,
  `bin/clawmas` and `bin/tracker`.
- WhatsApp DMs: `dmPolicy: allowlist` (only the owner's number).
- The director listens on 127.0.0.1 only. It clamps clip length (20 s), card length (40 s), greeting length (80
  chars) and robot speeds.

## Setup

Needs: Linux, an RTX GPU, Isaac Sim 5.1 (`~/isaacsim` or `$ISAACSIM_ROOT`), OpenClaw (tested on 2026.5.7), ffmpeg.

```bash
git clone https://github.com/dreamerarun/clawmas-robots ~/clawmas-robots && cd ~/clawmas-robots
# 1. assets: the room's assets come from the Christmas-robots scene (NVIDIA SimReady / Vegetation / Isaac 6.3
#    MicroDuck, LeKiwi, Reachy Mini, reBot, Cosmo Owl). Put them (or a symlink) at ./assets
# 2. start the room (GUI on the desktop, or --headless)
./run_sim.sh            # director API on http://127.0.0.1:8790
bin/clawmas status      # check it answers
# 3. add the agent and lock it down
openclaw agents add clawmas --workspace "$PWD/workspace" --non-interactive
#    then in ~/.openclaw/openclaw.json, on the clawmas entry of agents.list:
#      "tools": {"allow": ["read","exec","image","cron","session_status"],
#                "deny": ["write","edit","apply_patch","process","browser","gateway","canvas","nodes","web_fetch","web_search"],
#                "fs": {"workspaceOnly": true}, "exec": {"security": "allowlist", "ask": "off"}}
#    and in ~/.openclaw/exec-approvals.json:
#      "agents": {"clawmas": {"security": "allowlist", "ask": "off", "askFallback": "deny",
#                 "allowlist": [{"pattern": "/abs/path/to/clawmas-robots/bin/clawmas"},
#                               {"pattern": "/abs/path/to/clawmas-robots/bin/tracker"}]}}
#    and "thinkingDefault": "low" on the clawmas agent (cleaner, faster chat replies)
# 4. route your WhatsApp to Jingle
openclaw channels login --channel whatsapp
openclaw agents bind --agent clawmas --bind whatsapp
openclaw gateway restart
```

The skills, `TOOLS.md` and the tracker's reminder prompts use absolute paths under `/home/zeux/clawmas-robots/`.
Change them if you clone elsewhere. Reminders go to the first number in `channels.whatsapp.allowFrom`, or to
`TRACKER_OWNER` if set.

## Files

```
run_sim.sh                       start Isaac Sim with the room and the director
scripts/clawmas_scene.py         the room, robots, lights, cameras; serve loop
scripts/director.py              HTTP control API, robot clocks, greeting, cameras, clip/still rendering
scripts/puppet.py, duck_gait.py  FK puppets and the MicroDuck walking gait
scripts/stream_fix_proxy.py      keeps Nemotron's streamed replies in one piece (see above)
bin/clawmas                      robot room command (Jingle may run this and bin/tracker, nothing else)
bin/tracker                      work tracker: items, reminders as OpenClaw cron jobs, agenda, Santa's-list board
workspace/                       Jingle: AGENTS.md, SOUL.md, IDENTITY.md, TOOLS.md, skills/clawmas-director, skills/work-tracker
demo/                            how the demo video was recorded (CDP-driven Control UI chat) and edited
media/music.m4a                  the cards' music (generated, original)
```

## Credits

Robots: MicroDuck (Pollen Robotics, Isaac Lab asset), LeKiwi (SIGRobotics-UIUC), reBot B601-RS (Seeed),
Reachy Mini (Pollen Robotics / Hugging Face), Cosmo Owl (Get Set Robotics). Room: NVIDIA SimReady residential assets,
NVIDIA Vegetation Colorado Spruce, ArchVis floor lamp. Simulator: NVIDIA Isaac Sim 5.1. Agent runtime: OpenClaw.
Model: NVIDIA Nemotron 3.5 Super VL via Nebius. The room scene was started on 21 Dec 2026 as a non-interactive
Christmas video. This project adds the director, the agent, the CLI, dancing and light modes, greetings and cards.
