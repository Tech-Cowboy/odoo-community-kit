# Odoo Community Kit

Small, free add-ons for Odoo 20 Community. Each one comes with a video that builds it step by step, and each one installs without the others unless its page says so.

## Free Odoo Community next to Odoo Enterprise

What people do in one database shows up in the other. All of these need the [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), which connects the two and has its own video.

| Package | What you get | Steps |
|---|---|---|
| Shifts both ways | Shifts planned in Odoo Enterprise, staffed in Community, names back as text | [docs/shifts.md](docs/shifts.md) |
| Leads both ways | Leads come in at Odoo Enterprise, people follow up on them in Community, and Enterprise sends the answers | [docs/leads.md](docs/leads.md) |
| Projects both ways | Projects planned in Odoo Enterprise, tasks ticked off in Community on a phone, names back as tags | [docs/projects.md](docs/projects.md) |
| Job applicants both ways | People apply in Odoo Enterprise, and you read, refuse and hire in Community, with the resume. Enterprise sends every email | [docs/applicants.md](docs/applicants.md) |
| Bookings both ways | Appointments booked in Odoo Enterprise, checked in by the staff in Community: arrived or no-show goes back | [docs/bookings.md](docs/bookings.md) |
| Guests at the door | Tickets sold in Odoo Enterprise, scanned or tapped at the door with a Community login | [docs/door.md](docs/door.md) |
| Points and booking | Staff see their points from Odoo Enterprise and book a workshop with them, through one safe server action | [docs/points.md](docs/points.md) |
| Texts to staff | Short messages written in Community, sent by the SMS service of Odoo Enterprise, only to people who said yes | [docs/texts.md](docs/texts.md) |
| Safety net | One page that shows if the bridge works, one message when it doesn't, and a stop before mass deletions | [docs/safety.md](docs/safety.md) |

## Everyday work of a team

These work in Odoo Community alone, without the bridge.

| Package | What you get | Steps |
|---|---|---|
| Week schedule | A week you can drag, copy last week, everybody's usual week, and a phone view where staff sign up | [docs/week.md](docs/week.md) |
| Clock in at work | Staff clock in on their phone, but only at work, and everybody else at a tablet on the wall | [docs/clock-in.md](docs/clock-in.md) |
| Breaks, and who is here today | A break button for the time clock, a reminder before a meal break is due, and one page that says who is here, on a break, late or off. Also for a big screen on the wall | [docs/breaks.md](docs/breaks.md) |
| Notices that people confirm | "The back gate stays locked this week." Write it once: everybody gets it at the top of Odoo, by email or as a text, taps "I've read this", and you see who hasn't yet. Also for people without a login | [docs/notices.md](docs/notices.md) |
| Easy Supplies | Scan the label on the shelf and say what runs low. Whoever orders has one list for each store, and the page learns from a few counts how long one bag lasts | [docs/supplies.md](docs/supplies.md) |
| Hours into Gusto | Hours from the time clock, checked and approved per pay period, then put into the draft payroll in Gusto. With a practice mode | [docs/gusto.md](docs/gusto.md) |
| Reviews, papers and expenses | Talks that both sides prepare, papers that everybody reads and signs, and money back for receipts and miles. Staff see only their own | [docs/hr-tools.md](docs/hr-tools.md) |
| Easy Repairs | Scan the label on a machine, take a photo, and whoever repairs it sees it at once. With a board, labels to print, and regular care that comes up again | [docs/repairs.md](docs/repairs.md) |
| Event plans | Pick the kind of event, and the list fills itself, every date counted back from the day. With partners, a budget, and a page by the minute that crew and partners open on their phone without a login | [docs/event-plan.md](docs/event-plan.md) |
| GoHighLevel in CRM | Leads from GoHighLevel in Odoo's free CRM: pipelines, steps, won and lost, notes and follow-ups, the same on both sides. With one key | [docs/highlevel.md](docs/highlevel.md) |

## How Odoo looks

For every app, also those you already have.

| Package | What you get | Steps |
|---|---|---|
| Home screen and phone bar | Every app as a tile, one search for apps, pages and records, a number where something waits, and four places at the bottom of the phone | [docs/home-screen.md](docs/home-screen.md) |
| Manager page | Everything that waits for a manager on one page, with the answer right there: approve, give to somebody, tomorrow, done, and undo | [docs/manager-page.md](docs/manager-page.md) |
| Tidy | Boards, lists and forms that are easier to read, on a phone too, with a switch for every user | [docs/tidy.md](docs/tidy.md) |
| Timebar | A timeline you can drag, for tasks, projects, time off and your own screens | [docs/timebar.md](docs/timebar.md) |
| White label | Your own name, logo and colors, set on one page: login page, browser tab, phone app, emails and menus | [docs/white-label.md](docs/white-label.md) |

## Your own server

For everybody who runs Odoo themselves.

| Package | What you get | Steps |
|---|---|---|
| Nightly Backup | The whole database and all files every night, encrypted, outside of your server. It reads each backup back, tells you when a night is missing, and brings everything back with one command | [docs/backup.md](docs/backup.md) |

## Updating

Each page says under **What is new** what has changed. The versions of December 26, 2026 close security gaps and keep dates and shifts from getting lost, so please update if yours are older.

Make a backup first. Get the files again, and copy the packages as you did the first time. If you use the [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), get both folders from the same day:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
```

Then one command updates everything from here that you have installed, and passes over the rest:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -u staff_bridge,web_timebar,staff_own,white_label,web_tidy,web_tiles,web_phone_bar,clock_in_place,pay_sheets,easy_repairs,crm_highlevel,manager_page,easy_supplies,staff_notices,clock_breaks,here_today,event_plan,nightly_backup --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database. `staff_bridge` stands for everything that talks to Enterprise, `web_timebar` for the timeline and the week schedule, `staff_own` for reviews, papers and expenses, `clock_in_place` for the tablet too, and `pay_sheets` for the way to Gusto.

Don't name a single one of those packages there, like `-u bridge_bookings`. Odoo then updates that one and what builds on it, but not what it builds on, and the others run with new code on an old database.

LGPL-3, no warranty. Try it with made-up data before you use it for real. Not approved or endorsed by Odoo.

Made by [Kavalo](https://www.kavalo.ai). If you'd rather not do it yourself, we can build this for you: contact us at [kavalo.ai](https://www.kavalo.ai).
