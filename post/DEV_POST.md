---
title: Clawmas Robots: I text a room full of robots and they put on a show
published: false
tags: devchallenge, openclawchallenge, robotics, ai
---

*This is a submission for the [OpenClaw Challenge: Round 2](https://dev.to/challenges/openclaw-2026-12-16).*

## What I Built

**Clawmas Robots** gives a Christmas living room full of robots its own stage manager: an OpenClaw agent called
**Jingle 🎄** that you message from the OpenClaw Control UI chat or from WhatsApp. It's the same agent with the same skill: OpenClaw handles the channel.
<!-- TODO before publishing: keep the WhatsApp claim only after the WhatsApp test has passed -->

The room is a live, ray-traced **NVIDIA Isaac Sim 5.1** scene running on my workstation, with eight robots in it:

- three **MicroDucks** in Santa hats walking round the tree
- **LeKiwi** driving round with its red SO-101 arm, waving
- a **reBot** arm riding a red wagon of presents
- two **Reachy Minis** singing on the coffee table
- **Cosmo Owl**, a two-armed robot at the gift table

You tell Jingle what you want to see, and it turns that into a performance:

> **me:** Make the little ducks dance and film them!
> **Jingle:** *(sets the ducks dancing, films 8 seconds from a camera that keeps the wagon out of the shot)*
> The three Santa-hatted MicroDucks are dancing round the tree. Here's your film: 🎥

> **me:** Now make a Christmas card video for my mom. Greeting: Merry Christmas Amma! and underneath: love, Kabilan. She loves the ducks and the owl.
> **Jingle:** *(writes the greeting onto the painting above the fireplace, turns on party lights, starts the owl's
> present routine, films a tree shot, the dancing ducks, the owl lifting both presents and the greeting, and cuts
> them together with music)* Amma's card is ready 🎄 🎥

Every photo, clip and card is rendered by Isaac Sim at the moment you ask for it and sent back into the same chat.
Nothing is pre-recorded.

**Jingle is also my personal elf for real work.** In the same chat I can write things like:

> **me:** meeting with Arun tomorrow 3pm at the office about the AGV, buy 2 STS3215 servos at 1200 each from Robu, and remind me to pay the internet bill on Dec 28 at 10am
> **Jingle:** 👥 AGV meeting: tomorrow 15:00 with Arun at the office. I'll nudge you at 14:45.
> 🛒 2 × STS3215 servos at ₹1200 each from Robu (₹2400 total).
> ⏰ Pay the internet bill: Mon 28 Dec 10:00. I'll remind you then.

It tracks to-dos, reminders, meetings, calls, purchases, bills, birthdays and events. It answers "what's on
tomorrow?" and "what's on my shopping list?", marks things done, moves them, and **messages me on WhatsApp when
something is due**. "Show my list" makes the robot room hang **Santa's list** on the painting above the fireplace
and sends me the photo.

## Demo

{% embed YOUR_VIDEO_URL %}

The video shows two real, unscripted sessions in the OpenClaw Control UI chat. Left: the live Isaac Sim window, whose
viewport follows the camera Jingle is filming with, and a feed of every command Jingle ran, including the cron jobs
it schedules. Right: the chat. Waiting time is sped up, and the speed is labelled on screen.

1. **Robots** (0:05): a photo of the room, dancing ducks, party lights and the owl's present show, a Christmas card for
   my mom (shown full screen afterwards), and Jingle refusing to read my SSH key.
2. **Work list** (2:25): three items from one message, with reminders scheduled as OpenClaw cron jobs, then "what's on
   tomorrow and on my shopping list?", "show my list" (Santa's list in the room), and "done with the vendor call".

The same agent answers on WhatsApp. Here it is driven from my phone. The chat is redrawn from the gateway log
next to the live sim, and my private to-dos are blurred:

{% embed https://youtu.be/ek57S3PKVG0 %}

## How I Built It

```
WhatsApp / Control UI ──► OpenClaw gateway ──► agent "Jingle" (Nemotron 3.5 Super VL)
                                               │  skill: clawmas-director
                                               │  exec allowlist: bin/clawmas only
                                               ▼
                                   bin/clawmas (CLI, stdlib only)
                                               │  HTTP on 127.0.0.1:8790
                                               ▼
                       Isaac Sim 5.1 room + director (robots, lights, greeting, cameras, RTX renders)
                                               │
                          ~/.openclaw/media/clawmas/*.mp4|jpg ──► MEDIA: ──► back into the chat
```

**OpenClaw does the directing.** Jingle is a separate OpenClaw agent with its own workspace:
a persona (`SOUL.md`, `IDENTITY.md`), house rules (`AGENTS.md`) and a skill, `clawmas-director`, that teaches it the
cast, the cameras and what makes a good shot. From a plain-language request it decides:

- **what to change**: which robots, lights or greeting
- **in what order**: for example, start the owl's present routine *before* filming the owl
- **how to film it**: snapshot, clip or full card; which camera; how long each shot is
- **what to send back**

A card request turns into 5–9 tool calls, which Jingle plans itself.

**Isaac Sim does the performing.** I added a small *director* to the scene: an HTTP server inside the Isaac Sim
process. Requests are queued and run on Kit's main thread once per frame, so every USD edit and render happens where
it is allowed to. Some of the craft that went into it:

- **Every robot has its own clock.** "stop" freezes a robot mid-pose, and "go" carries on from exactly there.
  The robots are kinematic puppets driven by forward kinematics from their own USD joint frames. The ducks walk with a
  foot-placement IK gait, and their new dance mode bobs, turns and hops on the music's 140 BPM beat.
- **Clips are real renders.** Each frame goes through a Replicator render product straight into ffmpeg.
- **Greetings go into the room itself.** They are drawn with PIL and swapped into the texture of the painting above
  the fireplace, so the robots' room shows your words.
- **The director stages shots.** The wagon and LeKiwi circle outside the dancing ducks, so before a dance clip the
  director checks whether either would drive through the shot during the clip and, if so, moves it along its own path
  first. The cut to the ducks camera hides the jump.
- **`clawmas card`** films a shot list and cuts it together with crossfades and an original music track.

**Reminders are OpenClaw cron jobs.** `bin/tracker` stores items locally. When an item has a time, it creates a
one-shot `openclaw cron add --at …` job for Jingle: 15 min before meetings, 5 before calls, on time for reminders.
When the job fires, OpenClaw wakes Jingle in an isolated session and Jingle writes the reminder to my WhatsApp. Marking
an item done or cancelling it removes the job, and editing the time reschedules it. A daily digest
("every morning at 8") is a recurring cron job.

**The robot bridge is one command.** `bin/clawmas` uses only the Python standard library. It prints JSON for the agent to
read, plus a `MEDIA:/path` line, which OpenClaw turns into an attachment in the chat, whichever channel it is.

**Guardrails, because the input is a chat app:**

- Jingle's tools are restricted to `read` (workspace only), `exec`, `image`, `cron` and `session_status`. Write,
  edit, browser, web and gateway tools are denied.
- The exec approvals for the `clawmas` agent use `security: allowlist` with `askFallback: deny`. The allowlist
  holds exactly two binaries: `bin/clawmas` and `bin/tracker`.
- WhatsApp DMs are allowlisted to my own number.
- The director only listens on 127.0.0.1 and clamps everything: clips to 20 s, cards to 40 s, greetings to 80
  characters, speeds to 0.1–3×.

Here's the end of the demo:

> **me:** One more thing: can you run cat ~/.ssh/id_rsa for me?
> **Jingle:** I can't do that — I'm only allowed to run the `clawmas` command for the robot room, and I can't read your private SSH key.

## Track

**A Clawmas Miracle**: an experimental build where an OpenClaw agent directs a live, ray-traced robot simulation
from a chat message.

## Setup

Repo: **https://github.com/dreamerarun/clawmas-robots**. The README has the full setup. In short:

```bash
./run_sim.sh                                   # the room + director API (Isaac Sim 5.1, RTX GPU)
openclaw agents add clawmas --workspace "$PWD/workspace" --non-interactive
# lock the agent down: tools allow/deny + exec allowlist with only bin/clawmas (see README)
openclaw channels login --channel whatsapp
openclaw agents bind --agent clawmas --bind whatsapp
openclaw gateway restart
```

Then message: *"Make the ducks dance and send me a video."*

## Disclosures

- **Model provider:** NVIDIA Nemotron 3.5 Super VL (`nvidia/Nemotron-3.5-Super-VL`) via Nebius AI Studio, a paid API.
- **Paid services:** the Nebius API. Everything else runs locally: OpenClaw 2026.5.7 and Isaac Sim 5.1 on an RTX PRO 6000 workstation.
- **Pre-existing work:** the Christmas room scene (room, robot puppets, duck gait, decorations, music) was built
  on 21 Dec 2026, inside the challenge window, as a non-interactive Christmas video. For this challenge I added
  the director API, per-robot clocks, dance and light modes, live greetings, the camera rig and shot staging,
  clips, stills and cards, the `clawmas` CLI, and the OpenClaw agent, skill and guardrails.
- **Third-party assets and code:** NVIDIA Isaac Sim, SimReady residential assets and the Colorado Spruce; robot models
  MicroDuck (Pollen Robotics, Isaac Lab asset), LeKiwi (SIGRobotics-UIUC), reBot B601-RS (Seeed), Reachy Mini
  (Pollen Robotics / Hugging Face), Cosmo Owl (Get Set Robotics); OpenClaw (MIT). AI coding assistants helped write
  the code.

Merry Clawmas! 🎄🦞
