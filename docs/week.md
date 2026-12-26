# Week Schedule: who works when

A week on one page, for Odoo Community. Drag shifts from person to person, copy last week, keep everybody's usual week, and give staff a view made for phones.

- **Same as last week** copies the shifts and the people. Whoever is off is left out, so you see what still needs somebody.
- **Usual week** is what people do every week. The next four weeks are filled in from it.
- **Warnings** before you give somebody a shift who is off, already busy, or would go over 40 hours.
- **Open shifts** that staff can sign up for themselves, with their own login.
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
| Let staff choose | Click the shift and tick **Put it out as open**. They see **I'll take it**. |

![The usual week](week-usual.png)

Times follow the company's time zone (Settings > Users & Companies > Companies). A new Odoo has UTC there, and then the time zone of whoever plans counts. Set it once if your managers are in different places.

What you change or delete on the schedule stays that way. The usual week doesn't overwrite it. If you change the usual week itself, the coming shifts that nobody touched change with it.

## 5. For staff

Staff need their own Community login: Settings > Users, then link it to their employee. On a phone, the app shows one day at a time.

![On a phone](week-phone.png)

Everybody with a login sees the whole schedule. Only people with the **Officer** right for Employees, or more, can change it. Staff can take open shifts and give back what they took themselves, not what a manager gave them. They never see why somebody is off.

## 6. With shifts from Odoo Enterprise

If you already use [Shifts both ways](shifts.md), install `week_schedule` in the same database. `week_schedule_bridge` then installs itself, and the page works with the shared shifts. A copied week goes to Enterprise too, as open shifts with the names as text. Shifts that were planned in Enterprise are not copied, because Enterprise plans those.

Shifts that you made with `week_schedule` before that stay in the database, but they are not moved to the shared ones.

## How it is built

`week_schedule` is also an example of how to build on `web_timebar`:

- `static/src/week.js` extends the timeline with two buttons, the hours per person and its own windows. The view asks for it with `js_class="week_schedule"`.
- `static/src/phone.js` takes over on small screens.
- `models/schedule.py` answers the page. It works with any model that has the same fields, see `_shift_model`.
- `models/usual.py` fills the coming weeks, once a night and after every change.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i week_schedule --test-tags /week_schedule --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on Odoo 20 Community in Docker, in Chrome on a computer and in a phone-sized window: adding, dragging, copying a week and taking it back, the usual week, days off, signing up, and the week in which the clocks change. With the bridge, also against a real Odoo 20 Enterprise database on Odoo.sh.

Not tested: a real phone, other browsers, several companies in one database, other Odoo versions, and hundreds of people.

What it doesn't have: messages to staff about new or changed shifts, breaks, and labor law rules. The 40 hours are only a warning. In the usual week, a shift has to end on the day it starts.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your roles, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
