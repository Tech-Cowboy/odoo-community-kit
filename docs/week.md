# Week Schedule: who works when

A week on one page, for Odoo Community. Drag shifts from person to person, copy last week, keep everybody's usual week, and give staff a view made for phones.

- **Same as last week** copies the shifts and the people. Whoever is off is left out, so you see what still needs somebody.
- **Usual week** is what people do every week. The next four weeks are filled in from it.
- **Warnings** before you give somebody a shift who is off, already busy, or would go over 40 hours.
- **Open shifts** that staff can sign up for themselves, with their own login.
- **Tell the team** sends everybody one message with their own week, and only to those for whom something is new.
- **Print** the week for the wall.
- **Phone view**, one day at a time, for managers and for staff.

![The schedule](week-schedule.png)

This is our own code and our own design, written by Kavalo. It isn't Odoo's Planning app, which is part of Odoo Enterprise, and it isn't a copy of it. It doesn't need Enterprise.

| Module | What it does | Needs |
|---|---|---|
| `week_schedule` | Everything above | Employees, `web_timebar` (in this kit) |
| `week_schedule_bridge` | The same page for [shifts shared with Enterprise](shifts.md). Installs itself when both are there. | `week_schedule`, `bridge_shifts` |

Time Off is optional. If it is installed, the schedule knows who is off. With `timebar_time_off` it also shades those days.

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy `week_schedule` and `web_timebar` from `addons` into your addons folder, restart Odoo, turn on developer mode and choose **Apps > Update Apps List**.

## 2. Install

Apps > search **Week Schedule** > **Activate**. Then search **Timebar for Time Off** and activate that too, if you want days off on the schedule.

## 3. Fill in the made-up company (optional)

Only for an empty test database:

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/week.py
```

## 4. Use it

Open the **Week Schedule** app.

| To do this | Do that |
|---|---|
| Add a shift | Click an empty day in somebody's row. Choose more days if you like. |
| Give a shift to somebody else | Drag it to their row |
| See who is free | Click the shift. Those who are free come first. |
| Copy last week | Go to the new week, then **Same as last week**. **Undo** is in the message. |
| Make it happen every week | Tick **Every week from now on**, or press a day under **Usual week** |
| Need two people | Click the shift and raise **People needed** |
| Plan a night shift | Type an end that is before the start, like 10 PM to 6 AM. It ends on the next day. |
| Let staff choose | Click the shift and tick **Put it out as open**. They see **I'll take it**. |
| Tell everybody | **Tell the team**. A window shows who gets what first. Nothing goes out before you press the button in it. |
| Hang it on the wall | **Print**. One page, in the landscape format. |

![The usual week](week-usual.png)

The whole page goes by one clock: the time zone of the company (Settings > Users & Companies > Companies). That holds for managers who sit somewhere else too. What they type, what is checked and what they see is the company's time, and a line at the top of the page tells them so. If the company is on UTC, the time zone of whoever plans counts. Set it once if your managers are in different places.

What you change or delete on the schedule stays that way. The usual week doesn't overwrite it. If you change the usual week itself, the coming shifts that nobody touched change with it.

**Telling people.** Plan as long as you like, nobody hears about it meanwhile. The number on **Tell the team** says for how many people something is new in this week. Everybody gets one message with their own shifts, and what is new, moved, changed or gone stands out. Whoever knows it all already gets nothing. People with a login get it in Odoo, or by email if they chose that in their preferences. People without a login get an email to their work address. If there is none either, the window names them, and you tell them yourself. What people sign up for or give back themselves, they know already.

![Who gets which message](week-tell.png)

**Days off.** The usual week plans nobody on a day off. When time off is approved later, the next night takes that person off their usual shift. The shift stays, as one that needs somebody. A shift that you made or changed yourself stays as it is.

**When somebody leaves.** Archive or delete the employee, and they are taken off the coming shifts, which then need somebody. If you archive them, the shifts of the past keep their name.

## 5. For staff

Staff need their own Community login: Settings > Users, then link it to their employee. On a phone, the app shows one day at a time.

![On a phone](week-phone.png)

Everybody with a login sees the whole schedule. Only people with the **Officer** right for Employees, or more, can change it. Staff can take open shifts and give back what they took themselves, not what a manager gave them. Nobody can take two shifts at the same time, or one on a day off. They never see why somebody is off.

## 6. Several companies

With one company in your database you can skip this.

- A shift belongs to the company of the people on it. One that has nobody yet belongs to the company it was made in. People of two companies can't share a shift.
- Everybody sees and changes only the companies that they may work in and have ticked at the top right. **Same as last week** copies those as well, and no others.
- With several ticked, the schedule shows them all by the clock of the first one. The usual week goes by the clock of each person's own company, and says so next to the name.

## 7. With shifts from Odoo Enterprise

If you already use [Shifts both ways](shifts.md), install `week_schedule` in the same database. `week_schedule_bridge` then installs itself, and the page works with the shared shifts. A copied week goes to Enterprise too, as open shifts with the names as text. Shifts that were planned in Enterprise are not copied, because Enterprise plans those.

Shifts that you made with `week_schedule` before that stay in the database, but they are not moved to the shared ones.

## How it is built

`week_schedule` is also an example of how to build on `web_timebar`:

- `static/src/week.js` extends the timeline with two buttons, the hours per person and its own windows. The view asks for it with `js_class="week_schedule"`.
- `static/src/phone.js` takes over on small screens.
- `models/schedule.py` answers the page. It works with any model that has the same fields, see `_shift_model`.
- `models/usual.py` fills the coming weeks, once a night and after every change.

## What is new

**January 2027, version 20.0.1.2.0.** **Tell the team**, and a page for the printer. Nobody gets a message by themselves, only when you press the button. The first time, every coming shift of the week is new for everybody. To update, go by the steps below.

**December 26, 2026, version 20.0.1.1.0.** We went through the whole package once more and tried to break it. This is better now:

- **Several companies** are kept apart. Before, a manager of one company could change the shifts of another, and staff could read them. If you have more than one company, please update soon.
- **One clock.** A manager in another time zone got no warning about double shifts, because the page checked by the clock of the computer and saved by that of the company.
- **People who left** or got time off later no longer hide a gap. The shift shows up as one that needs somebody.
- **The usual week** changes the shifts that are there instead of making new ones.
- **Warnings** also come when you tick somebody in the window of a shift, as they did when you drag one.
- Staff can't take two shifts at the same time any more, and can't give back what a manager gave them.
- Two people who press **Same as last week** at the same moment get one copy. A copy that you moved isn't made again.
- Night shifts, clearer messages, and the right number of hours in the usual week when a line has ended.

To update, make a backup first. If you also have the bridge, go by the [first page](../README.md#updating). Without it, in this folder:

```bash
git pull
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -u web_timebar --stop-after-init --http-port 8099'
docker compose restart odoo
```

`web_timebar` is the timeline. Everything that builds on it is updated with it, the week schedule too. On your own server: replace the folders, restart Odoo, and run the same `-u web_timebar`.

Your shifts and your usual week stay. Each shift gets the company of the people on it, and one with nobody on it the company of whoever made it. If people of two companies shared one, it goes to the company of one of them: better make the other one a shift of their own. Gaps that were hidden until now show up after the next night. If you don't want to wait, turn on developer mode and go to Settings > Technical > Scheduled Actions > **Week Schedule: fill in the usual week** > **Run Manually**.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i week_schedule --test-tags /week_schedule --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on Odoo 20 Community in Docker, in Chrome on a computer and in a phone-sized window: adding, dragging, copying a week and taking it back, the usual week, days off, signing up, the week in which the clocks change, two companies in two time zones, and an update from the first version with shifts in it. With the bridge, the first version also ran against a real Odoo 20 Enterprise database on Odoo.sh. The changes of December 26, 2026 were tested next to the bridge packages, but without Enterprise.

The page was also tried with 200 made-up people and a year of shifts: a week is ready in well under a second.

Not tested: a real phone, a real mail server, a real printer, other browsers, and other Odoo versions.

What it doesn't have: text messages about shifts, breaks, and labor law rules. The 40 hours are only a warning. In the usual week, a shift has to end on the day it starts.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your roles, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
