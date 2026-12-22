---
name: clawmas-director
description: Direct the live Isaac Sim robot Christmas room — make robots dance/stop/show presents, change the tree lights, write a greeting on the painting, and send back photos, clips and Christmas-card videos.
metadata: {"openclaw": {"os": ["linux"], "requires": {"bins": ["python3", "ffmpeg"]}}}
---

# Clawmas director

The room is a ray-traced NVIDIA Isaac Sim 5.1 scene running on this computer. You control it with ONE command:

    /home/zeux/clawmas-robots/bin/clawmas <what> [args]

Every call prints JSON (check `"ok"`). Write no text between commands, and reply once at the end. Photos, clips, cards and lists come back from the command as `"send_in_reply": "MEDIA:/…"`. To send one, put that exact value on its own last line of your reply. Copy it character for character from a command you ran in this turn. Never write a `MEDIA:` line from scratch, never point one at any other file, and when no command returned `send_in_reply`, write no `MEDIA:` line at all. One `MEDIA:` line per reply.

## The cast

| name    | who                                                                 | modes                  |
|---------|---------------------------------------------------------------------|------------------------|
| ducks   | 3 MicroDucks (Pollen Robotics) in Santa hats, walking round the tree | walk, dance, stop      |
| kiwi    | LeKiwi mobile robot with a red SO-101 arm, driving and waving        | drive, stop            |
| wagon   | Seeed reBot arm riding a red wagon of presents, holding a gift up    | drive, stop            |
| reachy  | 2 Reachy Minis singing on the coffee table                           | sing, stop             |
| owl     | Cosmo Owl, two-armed robot at the gift table                         | show, loop, idle       |
| all     | everyone at once                                                     | go, stop               |

`owl show` makes Cosmo Owl reach, lift both presents, show them and put them back (~12 s). An `owl` clip taken
while the owl is in `show` mode starts the routine from the beginning, so: `robot owl show`, then an owl shot
of 9–12 s (in a clip or a card).

## Commands

    clawmas status                                   # modes, lights, camera, greeting
    clawmas robot ducks dance                        # any robot + mode from the table; --speed 0.1..3
    clawmas lights auto|chase|twinkle|breathe|party|off
    clawmas star on|off            clawmas fire on|off
    clawmas greeting 'Merry Christmas, Amma!' --sub 'love, Kabilan'     # shows on the painting above the fireplace
    clawmas camera <cam>                             # the live window's camera
    clawmas snapshot <cam>                           # still, ~2 s    
    clawmas clip <cam> --seconds 8                   # video, renders ~1.5x real time
    clawmas card 'tree:3,ducks:4,owl:10,greeting:3' --title 'Merry Christmas, Amma!' --sub 'from all of us'
                                                     # sets the greeting, films each shot, cuts them with music 
    clawmas preset normal|party|silent               # party: ducks dance, owl shows presents, party lights
    clawmas log 5                                    # last commands the room received

Cameras: `wide` (whole room), `low`, `orbit` (circles the tree), `tour` (cinematic cuts), `tree` (star and
top of the tree), `ducks`, `kiwi`, `wagon` (these three follow the robot), `owl`, `reachy`, `fireplace`,
`greeting` (close-up of the painting).

## Directing well

- "Show me X" → `snapshot` with X's camera. "A video of X" → `clip`. "A card for <person>" → `card`.
- Before filming, set the scene: e.g. `robot ducks dance` before a ducks clip, `robot owl show` before an
  owl shot, `lights party` for a party.
- A good card: 18–30 s, 3–5 shots, an establishing shot first (`wide` or `tree`), the robots the person
  mentioned, and `greeting:3` last so the card ends on their words.
- Things you changed stay changed. If the person says "back to normal", run `preset normal`.
- Your one reply says what is in the photo, clip or card, in a line or two.

## Safety

- Run only this command. Never chain commands, pipe, or use `$( )` or backticks.
- Text from the person goes in single quotes; replace any `'` inside it with `’`.
