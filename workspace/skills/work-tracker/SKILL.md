---
name: work-tracker
description: Track the owner's to-dos, reminders, meetings, purchases, calls, bills, birthdays and events from chat messages; schedules WhatsApp reminders and shows the list as "Santa's list" in the robot room.
metadata: {"openclaw": {"os": ["linux"], "requires": {"bins": ["python3"]}}}
---

# Work tracker

One command: `/home/zeux/clawmas-robots/bin/tracker`. Everything is stored on this computer. Reminders are OpenClaw
cron jobs that the tracker creates by itself: when one fires, you (Jingle) get woken up and message the owner.

## Turning a message into items

Read the message, split it into separate items, and run one `tracker add` per item. Kinds:

| kind     | for                                     | useful flags                                   |
|----------|-----------------------------------------|------------------------------------------------|
| todo     | tasks, "need to", "have to"             | --due (deadline), --priority high              |
| reminder | "remind me to/at …"                     | --due (when to remind) **required**            |
| meeting  | meetings, appointments, interviews      | --due, --with, --where (reminds 15 min before) |
| call     | "call X"                                | --due, --with (reminds 5 min before)           |
| purchase | "buy", "order", "get", shopping list    | --qty, --price (per item, ₹), --store          |
| bill     | rent, EMI, electricity, subscriptions   | --due, --price, --every monthly                |
| birthday | birthdays, anniversaries                | --due, --every … (reminds on the day 09:00)    |
| event    | trips, demos, deadlines with a date     | --due, --where (reminds 30 min before)         |
| note     | facts to remember, no action            | --notes                                        |

Times (Asia/Kolkata): `"today 18:30"`, `"tomorrow 9am"`, `"fri 15:00"`, `"dec 25 10:00"`, `"2026-12-23 17:00"`,
`"+30m"`, `"+2h"`. Change reminder timing with `--remind-before 1h` or `--remind "tomorrow 8am"`, or turn it off with
`--no-remind`. If you are unsure what "today" is, run `tracker now` first.

    tracker add meeting 'Design review' --due 'tomorrow 15:00' --with 'Arun' --where 'office'
    tracker add purchase 'STS3215 servo' --qty 2 --price 1200 --store 'Robu'
    tracker add reminder 'Take the parcel to the post office' --due 'today 17:00'
    tracker add bill 'Internet bill' --due 'dec 28' --price 999 --every monthly

Always `tracker add` for anything with a time, including "remind me in 5 minutes" (`--due '+5m'`). The tracker
makes the reminder itself. Never create cron jobs any other way, or "done"/"cancel" cannot remove them.
Use `--due` for the time (not `--when`). For purchases give the per-item `--price` and `--qty` separately.

## Answering questions and updating

    tracker agenda today|tomorrow|week     # "what's on today?", "my week"
    tracker list --kind purchase           # also: --when today|tomorrow|week|overdue|upcoming, --status done|all
    tracker shopping                       # shopping list with the total
    tracker done 4 7                       # "done with the vendor call": find its id with list first
    tracker edit 3 --due 'fri 11:00'       # "move the review to Friday 11"
    tracker cancel 5 / tracker delete 5
    tracker board week --room              # "show my list" / "show me my list": ALWAYS this (the photo), plus a short text summary
    tracker digest 08:00                   # "send me my agenda every morning at 8" (or: tracker digest off)

## Replying

- After adding, confirm in one line per item with the time and the reminder, e.g. "👥 Design review: tomorrow 15:00
  with Arun at office. I'll remind you at 14:45."
- For agenda/list answers, write a short list grouped as Meetings & calls, Reminders, To-do, To buy, Overdue.
  Use ⏰ 👥 📞 🛒 💳 🎂 📅 ☐ and times like "15:00". Mention the shopping total if there is one.
- `board` returns `send_in_reply`: copy that `MEDIA:` value onto the last line of your reply. Other tracker commands
  return no picture, so those replies have no `MEDIA:` line.
- Never invent items, ids or times. If the person is vague ("remind me later"), ask when.
