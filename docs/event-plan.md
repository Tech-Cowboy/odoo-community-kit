# Event plans: the list fills itself, and the day runs on every phone

A spring open house takes forty small things, and half of them are only in one person's head. This package puts them on one page, for every event in Odoo's own Events app.

- **The plan:** pick the kind of event, and the list fills itself. Every task gets its day, counted back from the event. Or start like last time. Move the event, and everything that isn't done yet moves along.
- **Partners:** who sponsors, delivers, plays or helps, where it stands, and when to get back to them.
- **Budget:** what you planned, what it really was, what is still to pay, and one line that says how it stands.
- **The day, by the minute:** what happens when, who does it, and where. It starts fifteen minutes late? One tap, and everything after it moves.
- **A link for crew and partners:** the day on their phone, without a login. What is on now, what comes next, and only what's theirs if they tap their name.
- **All events on one page:** what is late, what is due in the next two weeks, and how each event stands.

![The plan of an event](event-plan-page.png)

This is our own code, written by Kavalo. It builds on **Events** and **Project**, two apps of free Odoo Community. It isn't made by Odoo, and it uses nothing from Odoo Enterprise.

## What you need

- Odoo 20 Community. No Odoo yet? Step 1 of [the timeline instructions](timebar.md) starts one.
- For the link: an address at which phones reach your Odoo. See step 3.
- The right **Events: User** for everybody who plans events. They need no rights in Project.
- The right **Project: User** for everybody who gets tasks. Without it, they can't open their tasks in Odoo.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `event_plan` | Everything on this page | Events and Project (installed with it if they're missing) |

## 1. Add the package

In the folder of this kit:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i event_plan --stop-after-init --http-port 8099'
docker compose restart odoo
```

`nursery` is the name of your database.

Your Odoo runs somewhere else? Copy `addons/event_plan` into your addons folder, restart Odoo, turn on developer mode, choose **Apps > Update Apps List**, remove the filter **Apps**, and activate **Event Plans**.

## 2. Fill in the made-up company (optional)

Only for an empty test database. It stops if there are events already, and it renames your company.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/event_plan.py
```

You get a garden center with a season of eight events. One is over, one is called off, and two have no plan yet. The seed swap is on right while you run the script, so that the page for the phone has something to say. A few hours later it is over.

The made-up people have no passwords. To log in as one of them: **Settings > Users & Companies > Users**, open the person, then the three dots next to the name > **Change Password**. Dana Whitlock runs the events, the others only have tasks.

## 3. The address in the link

The link for crew and partners, and its QR code, hold the address of your Odoo. It is the one at which an administrator logged in last. Until that has happened anywhere but on the computer itself, the link takes the address at which you have Odoo open right now, and the page says so next to the code.

- **"For now, the link only opens on this computer":** you have Odoo open at `localhost` or `127.0.0.1`. To look around, that is enough. A phone can't do anything with it.
- **To try it at home or in the shop,** in the same Wi-Fi: in `docker-compose.yml`, change `"127.0.0.1:8069:8069"` to `"8069:8069"` and run `docker compose up -d`. Now everybody in your network can open it at the address of that computer, for example `http://192.168.1.20:8069`, unless its firewall says no. Nothing is encrypted that way, so don't open it to the internet like this.
- **For every day:** an address that starts with `https://` and works wherever your people are.

**Before you print the code:** read the address below it, and hold your own phone over it, with the Wi-Fi of the phone off if people come from outside. If the page opens, print it.

If the address is wrong: log out, open Odoo at the right address, and log in as administrator. To keep it from changing again: developer mode, **Settings > Technical > System Parameters > New**, key `web.base.url.freeze`, value `True`. Links and codes that are out already keep the old address.

## 4. Make a plan

1. **Events**, and open an event, or make a new one. Set the day, the time and the time zone.
2. Press **Make a plan** at the top.
3. Choose **Like last time** or a checklist. You see the whole list with its dates before anything happens.
4. **Make the plan.** Everybody who got tasks gets one message, with how many there are and which one is first.

There are five checklists to start with: open house, workshop, dinner or fundraiser, market stand, private event. They are examples. Change them to what fits you, see below.

The tasks are Odoo's own tasks. They show up in **My Tasks**, in the Project app, and everywhere else that Odoo shows tasks. The plan is a project that only its people can see.

## 5. Use it

| To do this | Do that |
|---|---|
| Tick something off | The circle in front of it |
| Give a task to somebody, or change its day | Click the task. **No date yet** is a choice, too. A long or formatted note, or several tags, you change in the task itself: the link is right there. |
| See only what one person has to do | Click the name on the right |
| Move the event | **Move the event**, and choose the day. It says what will move before anything does. Changing the date on Odoo's own page of the event does the same. An event with **Multiple Slots**: here the slots move along, on Odoo's own page they don't. |
| Ask a partner | **Partners > Add a partner**: what they bring, whom to call, and when to get back to them. From then on one click: **Asked**, **Agreed**, **Said no** |
| Write down what something really cost | **Budget**, type it under **Real**. 0 counts, too: they played for free. An empty field means that you don't know yet. The circle next to it says that it's paid, and without a real amount it takes the planned one. |
| Plan the day | **The day > Start from an example or from last time**. Then click a line to say who does it, when, and where. |
| Keep a line away from crew and partners | **Only for the team**, in that line |
| Give them the link | **The day > Make the link**, then **Copy the link** or **Print the QR code** |
| Close a link that got into the wrong hands | **New link**. The old one stops at once, with its QR code. |
| Run late | While the event is on: **+ 15 min** at the top. It moves what hasn't begun yet. What is running stays, and takes longer if the next line begins just when it ends. At any time: **Later** next to a line moves that line and everything after it. What is over has no such button; click the line to correct its time. **Undo** is in the message, and puts every line back to where it was. |
| Cancel an event | On Odoo's page of the event, click the small circle at the top right and choose **Cancelled**. The page for the phone says so and shows nothing else. **Call off what is open** on the plan takes the tasks off everybody's list. |
| See all events | **Events > Plans** |
| Change the checklists, or write your own | **Events > Configuration > Checklists** |
| Keep what went well for the next time | On the plan, the three dots > **Save this plan as a checklist** |

![It runs late: one tap moves everything after it](event-plan-day.png)

## The page for crew and partners

![The same page on three phones: everything, only what Owen does, and after a change](event-plan-phone.png)

- **What stands on it:** the name, the day and the place of the event, and every line of the day that isn't "Only for the team": when, what, who, where, and what is good to know. Nothing else is sent to the phone, not even hidden. No phone numbers, no budget, no tasks.
- **Who can open it:** everybody who has the link. It has a key of 24 letters and signs that nobody can guess, and it tells search engines to stay away. Still, treat it like a key. What you write into a line stands on the page as you write it, so first names are enough, and "good to know" is no place for the code of the back door, unless the line is only for the team.
- **How long:** until three days after the end of the event.
- **It keeps up:** while something is on or near, it looks for changes every 20 seconds. What moved is marked, and the old time is crossed out. Without a connection the list stays, "now" and "next" go on with the time, and it says from when the list is.
- **The time** is the one at the event, from the field **Display Timezone** of the event. A phone in another time zone gets a hint.

## Who can see what

| | Whoever runs events | Everybody with a task | Other staff | Whoever has the link |
|---|---|---|---|---|
| The whole plan | yes | no | no | no |
| A task | all tasks of events | the ones that are theirs | no | no |
| Partners and their phone numbers | yes | no | no | no |
| The budget | yes | no | no | no |
| The day, by the minute | yes | with the link | with the link | what isn't only for the team |
| Checklists | yes | no | no | no |

"Runs events" is the right **Events: User**. Project administrators see the tasks as well, because Odoo shows them all projects. This holds on the screen, in exports and over the API. It doesn't hold against somebody who runs the server and can read the database.

## Good to know about the dates

- Tasks are due at five in the afternoon, where the event is.
- If there is less time than the checklist likes, the early tasks move closer together, and the last days before the event stay as they are.
- When an event moves, what is done stays, and so does a task without a date. The timeline of the day moves along.
- A new name of the event reaches its tasks as well. If the event goes to another company, its plan goes with it, and Odoo takes the tasks off people who don't work there.
- What happens after midnight still belongs to the evening before.
- A copy of an event has no plan. **Like last time** brings the tasks, the partners (to ask again), the budget (with what it really cost) and the day.
- If you delete an event, its partners, budget, timeline and link go with it. The project with the tasks goes into the archive.

## If it doesn't work

- **There is no "Make a plan" on the event:** you need the right **Events: User**, and the event has to be saved.
- **Somebody doesn't find their tasks:** give them the right **Project: User**.
- **The phone can't open the link:** see step 3.
- **"This page is closed":** there is a newer link, or the event was over more than three days ago.
- **The link says "Not Found", for everybody without a login:** there is more than one database on this server, and Odoo doesn't know which one the link is for. Keep one database per server. Or tell Odoo which one it is: in `docker-compose.yml`, add `--db-filter=^nursery$$` to the `command` of `odoo`, and run `docker compose up -d`.
- **"Somebody else changed the time just now":** two people pressed at the same moment. Only one of them counted, so look at the list, and press again if you need to.
- **"This event already has a plan":** somebody else just made it. Load the page again.
- **The plan is gone:** its project is in the archive. The page of the plan has a button **Bring it back**.
- **No messages by email:** Odoo needs an outgoing mail server. Whoever chose **In Odoo** in their preferences gets them inside Odoo.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i event_plan --test-tags /event_plan --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on two official builds of Odoo 20 Community in Docker, the first one and the one of December 15, 2026: the automatic tests that come with it, and a script in a real browser (Chromium) that does everything in the video, at the size of a desktop and of a phone. The tests cover who may see what for somebody who runs events, a manager of events, staff with and without tasks, and somebody without a login, also over the API. They cover things that run at the same time, the weekends when the clocks change, events over midnight and over several days, other time zones, two people who press at the same moment, and events that are moved, copied, cancelled, archived and deleted. On the newer build they also ran with the clock set to nine other days and hours, from New Year's Eve to a February 29. The page with all events was tested with 300 events and 900 tasks. A small program asked for the page for the phone 1,000 times, 100 at a time, on one computer: every answer came, the slowest after less than three seconds. And the package was taken off again, in a database with the made-up company: all events, projects and tasks were still there, unchanged.

Not tested: real phones, iPhones and Safari, the page in real sunlight, other languages, hundreds of real people on the link at once, and other Odoo versions. Several companies in one Odoo were only tested with the automatic tests.

What it doesn't have: accounting, partners as Odoo contacts, and tickets and guests (Odoo's Events app has those). In an event with **Multiple Slots**, the plan counts from the first day.

## Take it off again

**Apps**, remove the filter, search for **Event Plans**, click its three dots, and choose **Uninstall**. Your events, projects and tasks stay as they are. Partners, budgets, the days by the minute, checklists and links are deleted. Make a backup first. To open the projects afterwards, you need rights in the Project app.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your events, your checklists, your partners, in the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
