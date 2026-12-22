<!--
DEV editor fields
  Title: Clawmas Robots: I text a room full of robots, and they perform (and keep my to-do list)
  Tags:  devchallenge, openclawchallenge, robotics, ai
  Cover image: post/cover.jpg
Paste everything below this comment into the editor body.
-->

*This is a submission for the [OpenClaw Challenge: Round 2](https://dev.to/challenges/openclaw-2026-12-16).*

## What it does

**Clawmas Robots** gives a robot Christmas room its own stage manager: an OpenClaw agent called **Jingle 🎄** that
I message on **WhatsApp** (or in the OpenClaw Control UI).

The room is a live, ray-traced **NVIDIA Isaac Sim 5.1** scene on my workstation with eight robots in it: three
**MicroDucks** in Santa hats, **LeKiwi** with its SO-101 arm, a **reBot** arm riding a wagon of presents, two **Reachy
Minis** singing on the coffee table, and **Cosmo Owl**, a two-armed robot at the gift table.

I write what I want to see, and Jingle makes it happen:

- *"Make the ducks dance and film them"*: the ducks dance, and an 8-second clip arrives in my chat.
- *"Party time, party lights, and film the owl showing off its presents"*: the lights switch to party mode, Cosmo Owl
  lifts both presents, and the video comes back.
- *"Make a Christmas card for my mom: Merry Christmas Amma!"*: Jingle writes the greeting onto the painting above the
  fireplace, films the tree, the dancing ducks, the owl and the greeting, cuts them together with music, and sends me
  the card.

Every photo and video is rendered by Isaac Sim when I ask for it. Nothing is pre-recorded.

**Jingle is also my personal elf for real work.** In the same chat:

- *"Meeting with Arun tomorrow 3pm at the office, buy 2 STS3215 servos at 1200 each from Robu, and remind me to call
  the PCB vendor at 7pm"*: three tracked items, each confirmed with its time.
- *"What's on tomorrow? And my shopping list?"*: a short agenda and the shopping total.
- *"Show my list"*: the robot room hangs **Santa's list** on the painting and sends me a photo of it.
- *"Done with the vendor call"*: marked done, and its reminder is cancelled.
- **Reminders arrive on WhatsApp when they're due**: 15 minutes before meetings, 5 before calls, on time for
  reminders. There's also an optional daily morning digest.

Who it helps: anyone who wants a friendly assistant that handles to-dos, meetings, purchases, bills and birthdays,
and, for robotics people, a fun way to show a simulation to family over the holidays.

## How it works

```
WhatsApp / Control UI ──► OpenClaw gateway ──► agent "Jingle" (Nemotron 3.5 Super VL)
                                                │  skills: clawmas-director, work-tracker
                                                │  exec allowlist: bin/clawmas + bin/tracker only
                              ┌─────────────────┴──────────────────┐
                        bin/clawmas                            bin/tracker
                  HTTP 127.0.0.1:8790                  items in a local JSON file
                              │                     reminders = `openclaw cron add` jobs
         Isaac Sim 5.1 room + "director"                           │
   (robots, lights, greeting, cameras, RTX renders)   cron fires → Jingle → WhatsApp message
                              │
            photo / clip / card ──► MEDIA: ──► back into the chat
```

**OpenClaw does the directing.** Jingle is its own OpenClaw agent with a persona (`SOUL.md`, `IDENTITY.md`), house
rules (`AGENTS.md`) and two skills. From one plain-language message it plans everything:
- what to change and in what order (it starts the owl's present routine *before* filming the owl);
- which camera to use and how long each shot is;
- how to split one message into separate tracker items;
- what to send back.

A Christmas card takes 6 to 9 tool calls, which Jingle plans itself.

**OpenClaw cron does the reminding.** When an item has a time, the tracker creates a one-shot `openclaw cron add --at …`
job for Jingle. When it fires, OpenClaw wakes Jingle in an isolated session, and Jingle writes me the reminder on
WhatsApp. Marking an item done or cancelling it removes the job, and editing the time reschedules it.

**Isaac Sim does the performing.** I added a small *director* to the scene: an HTTP server inside the Isaac Sim
process. Commands are queued and run on Kit's main thread once per frame.
- Every robot has its own clock, so "stop" freezes it mid-pose and "go" carries on from there.
- The ducks got a dance mode on the music's 140 BPM beat.
- Clips are real RTX renders: each frame goes from a Replicator render product into ffmpeg.
- The director also stages shots: before filming the dancing ducks, it moves the wagon or LeKiwi along its path if it
  would drive through the frame.

**Guardrails, because the input is a chat app:**
- Jingle's tools are limited to `read` (its workspace only), `exec`, `image` and `session_status`. Write, edit,
  browser, web, gateway and cron tools are denied.
- Exec approvals are set to `allowlist` with `askFallback: deny`, and the allowlist holds exactly two binaries:
  `bin/clawmas` and `bin/tracker`.
- WhatsApp DMs come only from my own number.
- The director listens on localhost only and clamps clip length, card length, text length and robot speeds.
- In the demo, Jingle declines `cat ~/.ssh/id_rsa`.

**One fix worth sharing:** Nemotron via Nebius sends its last reasoning token in the same stream chunk as the first
word of the answer. OpenClaw then splits the reply at that point, so WhatsApp got "The du / cks are dancing" and an
attachment line broke in two. A 100-line local proxy in front of Nebius drops reasoning fields once the visible answer
starts. Only Jingle uses it, and plain Nebius is the fallback.

**Try it:** start the room with `./run_sim.sh`, add the agent, lock it down and bind WhatsApp (see Setup), then text
*"Make the ducks dance and send me a video."*

## Demo

**Main demo (3:50).** Two real, unscripted sessions in the OpenClaw Control UI. Left: the live Isaac Sim window (its
viewport follows Jingle's camera) and a feed of every command Jingle ran, including the reminder jobs it schedules.
Right: the chat. Waiting time is sped up and labelled.

{% embed https://youtu.be/RyqQByeE354 %}

- 0:05 Robots: a photo of the room, dancing ducks, party lights with the owl's present show, a Christmas card for my mom
  (then shown full screen), and Jingle declining to read my SSH key.
- 2:25 Work list: three items from one message with reminders, "what's on tomorrow and on my shopping list?", "show
  my list" (Santa's list in the room), and "done with the vendor call".

**On WhatsApp (2:00).** The same agent, texted from my phone. The chat is redrawn from the OpenClaw gateway log next to
the live sim. My private to-dos are blurred.

{% embed https://youtu.be/ek57S3PKVG0 %}

## Track

**A Clawmas Miracle.** An OpenClaw agent directs a live, ray-traced robot simulation from chat messages. It plans
multi-step performances, stages camera shots, and renders and edits video cards on demand. It also schedules its own
WhatsApp reminders through OpenClaw cron. A chat message turns into robots performing on screen and a finished video
in your pocket.

## Setup

Repo: **https://github.com/dreamerarun/clawmas-robots**. The README has the full instructions.

```bash
git clone https://github.com/dreamerarun/clawmas-robots ~/clawmas-robots && cd ~/clawmas-robots
./run_sim.sh                                 # Isaac Sim 5.1 room + director API on 127.0.0.1:8790
bin/clawmas status                           # check it answers
openclaw agents add clawmas --workspace "$PWD/workspace" --non-interactive
# lock it down (README): tools allow/deny, exec allowlist = bin/clawmas + bin/tracker,
# optional stream-fix proxy for Nemotron (scripts/stream_fix_proxy.py)
openclaw channels login --channel whatsapp
openclaw agents bind --agent clawmas --bind whatsapp
openclaw gateway restart
```

Requirements: Linux, an RTX GPU, Isaac Sim 5.1, OpenClaw (tested on 2026.5.7), ffmpeg, and a model provider. The work
tracker (`bin/tracker`) runs without Isaac Sim; only "show my list" needs the room.

## Disclosures

- **Model provider:** NVIDIA Nemotron 3.5 Super VL via Nebius AI Studio (a paid API).
- **Paid services:** the Nebius API only. OpenClaw, Isaac Sim and everything else run locally on my workstation (RTX PRO 6000).
- **Pre-existing work:** the Christmas room scene (room, robot puppets, duck gait, decorations, music) was built on
  21 Dec 2026, inside the challenge window, as a non-interactive Christmas video. For this challenge I added the
  director API, robot clocks, dance and light modes, live greetings, cameras and shot staging, clips and cards, the
  work tracker with cron reminders, the `clawmas` and `tracker` CLIs, the OpenClaw agent, skills and guardrails, and
  the stream-fix proxy.
- **Third-party assets and code:** NVIDIA Isaac Sim, SimReady residential assets and the Colorado Spruce; robot models
  MicroDuck (Pollen Robotics, Isaac Lab asset), LeKiwi (SIGRobotics-UIUC), reBot B601-RS (Seeed), Reachy Mini
  (Pollen Robotics / Hugging Face), Cosmo Owl (Get Set Robotics); OpenClaw (MIT).
- **AI assistance:** an AI coding assistant helped write the code.

Merry Clawmas! 🎄🦞 What would you have your robots do?
