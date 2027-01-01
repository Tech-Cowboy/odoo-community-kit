# One page for everything that waits for a manager

In free Odoo 20 Community, a manager opens one app after the other to see what waits there. With this module it's one page, and the answer is right there.

- **What waits**, from all your apps, with a number: time off to approve, who forgot to clock out, shifts without anybody, new leads, late follow-ups, broken equipment, late tasks, orders and deliveries.
- **One or two buttons in each row:** approve, decline with a reason, give to somebody, tomorrow, done. The row goes away, the number goes down, and where it's possible there is an **Undo**.
- **How the day looks**, next to it: who is at work, who is off, and the next seven days.
- **Who looks after what:** with several managers, everybody has their part on top.
- **On a phone** with one thumb, and at a desk with the keyboard.

![The manager page](manager-page-desk.png)

**No rules of its own.** A button here does what the same button in the app does, with the rights of whoever presses it. What somebody can't see or do in the app, they can't see or do here either.

This is our own code, written by Kavalo. It isn't a copy of anything in Odoo Enterprise.

## What you need

- Odoo 20 Community, and at least one of the apps below. What isn't installed is left out. An app that you add later shows up by itself.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `manager_page` | Everything on this page | Discuss (always there) |
| `manager_page_example` | A part of your own, to copy. You don't need it to use the page. | `manager_page`, Calendar |

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy `addons/manager_page` into your addons folder, restart Odoo, and go on with the next step. `nursery` is then the name of your own database.

## 2. Install

**In the Odoo you already use,** the page alone is enough:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i manager_page --stop-after-init --http-port 8099'
docker compose restart odoo
```

Or do it on the screen: turn on developer mode, choose **Apps > Update Apps List**, search for **Manager Page**, and click **Activate**.

**In an empty test database,** with all the apps that it knows, and the four from this repository:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i manager_page,hr_holidays,hr_attendance,crm,project,purchase,maintenance,event,week_schedule,easy_repairs,staff_costs,staff_papers --stop-after-init --http-port 8099'
docker compose restart odoo
```

## 3. Fill in the made-up company (optional)

Only for an empty test database. It stops if there are employees already.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/manager_page.py
```

You get six people, and 19 things that wait. Dana looks after everything, Owen may only work with tasks and repairs, and the others don't have the page. To look at it as one of them, give them a password: **Settings > Users & Companies > Users**, open Dana Whitlock, click the three dots next to her name, and choose **Change Password**.

## 4. Who gets the page

**Settings > Users & Companies > Users**, open the person, and under **Manager Page** choose **Has the page**. The administrator has it from the start.

That opens the page and gives no other right. What they see on it comes from their rights in each app:

| What waits | From the app | The answers | Who sees it |
|---|---|---|---|
| Still clocked in since yesterday. Whoever came late in the evening works the night, and shows up after twelve hours. | Attendances | Clock out at … | Officers of Attendances |
| Time off to approve | Time Off | Approve, Decline | Officers of Time Off see all of them, an approver only those of their own people. The same ones as under **Waiting For Me** in Odoo. |
| Shifts that need somebody, in the next 14 days. The list says who isn't free and why. You can choose them all the same, then it asks once more. With several companies open, it has only people of the company that the shift belongs to. | Week Schedule* | Put somebody on it | Whoever plans the week |
| Expenses to approve | Staff Expenses* | Approve, Decline | Whoever manages employees, but nobody their own |
| Papers that aren't signed, after three days | Staff Papers* | Remind them | Whoever manages employees |
| Leads that nobody has | CRM | Give to somebody, I'll take it | Whoever works with leads |
| Follow-ups that are late | CRM | Tomorrow, Done | Whoever works with leads |
| Broken, and nobody is on it | Maintenance, also with Easy Repairs* | Give to somebody, It works again | Whoever may change repairs |
| Tasks that are late | Project | Tomorrow, Done, or Give to somebody | Whoever works with tasks, for the projects they may see. Everybody else only their own to-dos. |
| Tasks that nobody has | Project | Give to somebody, I'll take it | Whoever works with tasks |
| Deliveries that are late. When an order comes in parts, only the part that should be here. | Purchase | It's here, Tomorrow | Buyers |
| Orders to confirm | Purchase | Confirm, Not needed | Buyers. Above your limit, only a purchase manager. |

\* from this repository: [Week Schedule](shifts.md), [Easy Repairs](repairs.md), [Staff Expenses and Staff Papers](hr-tools.md).

Next to it stands how the day looks, by the same rule: who is at work now (for officers of Attendances), who is off today, and the next seven days with who is off, events, your own meetings, shifts without anybody, deliveries, and tasks that are due. It says that somebody is off, but never why.

## 5. Use it

Open **Manager**. Your browser can keep the address `/odoo/manager` as a bookmark.

![On a phone](manager-page-phone.png)

| To do this | Do that |
|---|---|
| Answer something | Press the button in its row. If it needs a reason, a person or a time, a small window asks for it first. |
| See the whole thing | Click the row. It opens in its own app, and **Back** brings you to the same place. |
| See more than the first four | **See all** |
| Give the same answer to several | **Several at once**, next to **See all**, as soon as three of a kind wait. It shows up to 50 of them. Tick what you mean, or all of them, and press the button below: approve five expenses, give four tasks to Owen, move the rest to tomorrow. What doesn't work is named and holds up none of the others, and **Undo** takes back all of it. |
| Take it back | **Undo** in the message at the top right. It's there for twelve seconds. Everything is then as it was: an order that was sent is a sent one again, and not a draft. Somebody you clocked out is at work again, and overtime that Odoo split off is gone. |
| Get to another area | The buttons with the names and numbers. On a phone they stay at the top of the screen. |
| Work with the keyboard | **↑** and **↓** go through the rows, **Enter** opens one, **1** and **2** press its buttons, **U** takes the last answer back |

**What can't be undone here:** time off or an expense that was declined, because the person has the message already. A reminder. A follow-up that is done, because it's in the history of the lead. A task or the care of a machine that repeats, because the next one is made already. The second yes where time off needs two, because Odoo would take back the first one as well. An order that is confirmed. And with Inventory, an order that was written for something a customer bought, because their delivery changes with it. These two ask first.

**Undo is for the others too.** Odoo lets only an officer of Time Off take back a yes, and the person then gets a message that it isn't approved yet after all. The same with an expense: they have read that they get the money back, so they hear that it isn't approved yet after all. When you gave a lead or a task to somebody, Odoo has told them, and they follow it. With Undo they don't follow it any more and get a message that it isn't theirs after all, and a lead goes back to the team, the stage and the company that it had.

**When two answer the same thing,** the second one reads who was faster and what became of it, and the row goes away. Nothing is done twice. If something has changed since you opened the page, it asks you to look at it once more. That goes for the lines of an order too, like how much of it came. And Undo never writes over what somebody else has corrected in the meantime. Only whoever gave the answer can take it back here. And when you come back to the page after a while, it loads again by itself.

## 6. Who looks after what (optional)

**Manager > Who looks after what**, for the administrator, also for one who doesn't have the page. There are four areas. Name one or more people for an area, and drag the lines into the order you like.

![Who looks after what](manager-page-areas.png)

- Whoever was named has it at the top of their page, under **For me**. The rest is under **Everything**.
- What nobody was named for is everybody's. And a manager who wasn't named for anything still sees everything.
- It only sorts the page. It gives nobody a right and takes none away.

## 7. Add a part of your own

Every kind of thing on the page is one small Python class. Here is a complete one: invitations to meetings that you haven't answered yet. It's in `addons/manager_page_example/invitations.py`.

```python
from odoo import _, fields, models


class Invitations(models.AbstractModel):
    _name = "manager.part.invitations"  # any name that nobody else has
    _inherit = "manager.part"  # this puts it on the page
    _description = "Invitations without an answer"
    _waits_in = "calendar.attendee"  # the model that the rows come from
    _area = "manager_page.area_team"  # the heading that it stands under
    _icon = "calendar_today"
    _first = "event_id desc"  # the next meeting on top. Odoo's own order for meetings begins with the last one, so this turns it around

    def _title(self):
        return _("Invitations you haven't answered")

    def _waiting(self):
        """What waits, as a search domain. What was called off is archived. What repeats would be a row for each week, so the calendar has that."""
        meeting = [("active", "=", True), ("start", ">", fields.Datetime.now()), ("recurrence_id", "=", False)]
        return [("partner_id", "=", self.env.user.partner_id.id), ("state", "=", "needsAction"), ("event_id", "any", meeting)]

    def _row(self, invitation):
        meeting = invitation.event_id
        start = meeting.start_date if meeting.allday else meeting.start  # a whole day has no time
        return {"title": meeting.name, "text": self._join(self._day(start), "" if meeting.allday else self._time(start)), "day": str(self._day_of(start))}

    def _open(self, invitation):
        """What a tap on the row opens. Without this it's the record that waits, and here that is only the invitation."""
        return "calendar.event", invitation.event_id.id

    def _with_it(self, invitation):
        """What else the row shows. When the meeting moves, nobody says yes to the old time: the page asks them to look again."""
        return invitation.event_id

    def _buttons(self, invitation):
        return [{"name": "yes", "label": _("I'll be there")}, {"name": "no", "label": _("I can't"), "ask": "sure", "head": _("Say no?")}]

    def _do_yes(self, invitation, given):
        """The same method as the button in the calendar. A second value means: this can be undone."""
        invitation.do_accept()
        return _("You said yes: %s.", invitation.event_id.name), True

    def _undo_yes(self, invitation, before):
        invitation.state = "needsAction"

    def _do_no(self, invitation, given):
        invitation.do_decline()
        return _("You said no: %s.", invitation.event_id.name)
```

To try it, copy `addons/manager_page_example` as well and install it, like in step 2. To make your own, copy the folder, give it another name, and change the class. The page finds it by itself.

What you can use:

| In your class | What it is for |
|---|---|
| `_waits_in` | The model that the rows come from. If its app isn't installed, the part isn't there either. |
| `_area` | `area_team`, `area_customers`, `area_work` or `area_orders`, with `manager_page.` in front |
| `_urgent`, `_icon`, `_first` | A lower number stands further up. The name of one of the icons that come with Odoo, like `"build"` or `"phone"`. Which rows come first, like `"date_deadline, id"`. |
| `_waiting()` | What waits, as a search domain. The count and **See all** use it too. What this person may not change is left out by itself. |
| `_open(record)` | What a tap on the row opens. Without it: the record itself. |
| `_row(record)` | `title`, and if you like `text`, `quote`, `side` (an amount), `late` (in red), `chips` (a list), and `face` or `day` for the picture in front |
| `_buttons(record)` | One or two buttons with `name` and `label`. With `ask`, a window comes first: `"sure"`, `"why"`, `"who"` or `"when"`. With `many`, it can be pressed for several rows at once. It is what the page says then, like `"Approved: %(count)s."`. |
| `_do_…(record, given)` | What the button does, and what it says afterwards. `given` is what they wrote or chose. |
| `_undo_…(record, before)` | Takes it back. `before` is the second thing that `_do_…` gave back. |
| `_with_it(record)` | What else its row shows or its buttons change, like the meeting of an invitation. If somebody changes that in the meantime, the page notices. |
| `_may()` | Who gets this part. Without it: everybody who may change something in `_waits_in`. |
| `_people(record)` | For `"who"`: a list with `id` and `name`. `self._users("group.name")` gives you everybody in a group. |
| `_half(record)` | If an answer isn't the last word yet, like the first yes of two: what the page says about those when several were answered at once. |
| `_rows(records)` | All rows at once, if you have to look something up for them. |

Three things to keep in mind:

- **Let the app do it.** Call the method that its own button calls, and don't use `sudo()`. Then everybody can do exactly what they may do anyway.
- **Start the names of your methods with an underscore.** Odoo lets everybody with a login call the others over the API.
- **A mistake in your part doesn't take the page down.** The part says that it doesn't work, and the reason is in the log of Odoo.

## How it is built

| File | What is in it |
|---|---|
| `models/page.py` | The page: show all of it, answer one thing or several, undo it. The only six methods that the browser can call. |
| `models/part.py` | What every part can do, with a short explanation for each method |
| `parts/` | The twelve parts from the table above |
| `models/day.py` | Who is at work, who is off, and the next seven days |
| `models/area.py` | Who looks after what |
| `static/src/` | The page in the browser |

The page asks the database a few questions for each part, and not more of them when more waits. With 1,258 things waiting, putting it together took between 0.13 and 0.26 seconds on our computer. In the browser, with 1,169 things, it took between half a second and one second from the click in the menu to the rows.

## If it doesn't work

- **There is no menu "Manager":** the person doesn't have the page yet, see step 4. Then reload the browser.
- **Something is missing on the page:** nothing waits there, the app isn't installed, or the person has no right to change something in it. Try it in the app: what doesn't work there doesn't work here either.
- **"Your yes is in. Somebody from HR has to approve it as well":** this kind of time off needs two answers. That is set in Time Off.
- **"Odoo has a question about this order":** for example what becomes of the other offers, with Odoo's Purchase Alternative. Nothing was ordered. Click the row and confirm it there.
- **A late delivery only has "Tomorrow":** with Odoo's Inventory, what came is counted there. Click the row.
- **"… was faster":** somebody else has answered it. Nothing was done twice.
- **"This has changed since you opened the page":** look at the row once more. The button only counts for what you have seen.
- **"No connection right now":** the row is still there. Without a connection Odoo switches all buttons off, and on again when it's back. Then try once more.
- **"This part doesn't work right now":** the log of Odoo says why: `docker compose logs odoo --tail 100`. The other parts go on.
- **The times are wrong:** check your time zone in Odoo, under your name at the top right, **My Preferences**.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i manager_page,manager_page_example --test-tags /manager_page,/manager_page_example --stop-after-init --http-port 8099'
```

Tests for apps that aren't installed are passed over, and say so. Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

On two builds of Odoo 20 Community, from September 26 and from December 15, 2026:

- **The automatic tests**, once with all the apps from the table above, once more with Odoo's Inventory and Purchase Alternative next to them, once with the shifts of the [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), and once without any other app, where most of them have nothing to do. They press every button, with all rights, with half of them, and with none. They also try a second press, two people at the same moment, a part that breaks, requests that don't come from the page, a very full week, and the night when the clocks change. After every Undo they compare each field of the record with what it was before, from every state in which something can wait.
- **All of it in a real browser** (Chromium) with the made-up company, at a desk and in the size of a phone, and with a lost connection.

On the build from December 15 also:

- **More than a thousand things waiting at once,** see above.
- **Taking it off and installing it again.** What had been answered in the apps stayed as it was.

Not tested: a real phone, iPhones and Safari, other browsers, other languages, other Odoo versions, and Odoo Enterprise.

**New since January 2027:** several rows can get the same answer at once. Buttons where each one needs a look of its own can't: declining, confirming an order, clocking somebody out, and putting somebody on a shift. If you installed it before, update it (see the front page, "Updating").

What it doesn't have: messages about new things, and approval of vendor bills, sales orders, timesheets, expenses from Odoo's own Expenses app, and requests for extra days off. Those would be parts of your own.

## Take it off again

**Apps**, remove the filter, search for **Manager Page**, click its three dots, and choose **Uninstall…**. Only the page goes, and who looks after what. Everything that was answered stays answered in its own app.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your apps, your buttons, your page, in the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
