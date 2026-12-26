# Timebar: a timeline view for Odoo Community

People, projects or anything else as rows, time from left to right, and a bar for everything that has a start and an end. Drag a bar to another day or to another person, pull its end, drag over empty days to add something new. Every change has an **Undo**.

This is our own view, written by Kavalo. It is not Odoo's Gantt view, which is part of Odoo Enterprise, and it isn't a copy of it. It has its own name, `timebar`, so it doesn't pretend to be the other one.

![Tasks by person](timebar-tasks.png)

| Module | What it does | Needs |
|---|---|---|
| `web_timebar` | The view itself. Nothing to see until another module uses it. | nothing |
| `timebar_project` | Tasks by person, projects by date. Adds **Planned start** to tasks. | Project |
| `timebar_time_off` | Who is away. Also shades approved days off in the other timelines. | Time Off |
| `timebar_maintenance` | The smallest example: one XML file, no Python. | Maintenance |

Made for Odoo 20 Community.

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy the modules from `addons` into your addons folder, restart Odoo, turn on developer mode and choose **Apps > Update Apps List**.

## 2. Install

Apps > search **Timebar** > activate **Timebar for Project** and **Timebar for Time Off**. Odoo installs Project and Time Off with them if they are missing.

## 3. Fill in the made-up company (optional)

Only for an empty test database:

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/timebar.py
```

## 4. Use it

Project > Tasks > All Tasks, then the timeline button at the top right.

| To do this | Do that |
|---|---|
| Move something to other days | Drag the bar left or right |
| Give it to somebody else | Drag it to that person's row |
| Make it longer or shorter | Pull one end of the bar |
| Add something new | Drag over empty days in a row |
| Give a project its dates | Drag over its row. This only works while it has none. |
| Find a project whose dates are in another part of the year | Its row says when it is. Click that. |
| See the details | Click the bar |
| Take a change back | **Undo** in the message at the top right |

**Undo** brings back exactly what was in the database before, also when somebody else had changed it while your page was open.

A task needs a deadline to appear. Without a planned start it is one hour long, until you pull it longer.

![Projects](timebar-projects.png)

![Who is away](timebar-time-off.png)

## 5. Put it on your own screens

Any model with a start and an end can have one. This is all of `timebar_maintenance`:

```xml
<record id="request_timebar" model="ir.ui.view">
    <field name="name">maintenance.request.timebar</field>
    <field name="model">maintenance.request</field>
    <field name="arch" type="xml">
        <timebar date_start="schedule_date" date_stop="schedule_end"
                 rows="equipment_id" color="maintenance_type">
            <field name="equipment_id"/>
            <field name="maintenance_type"/>
            <field name="stage_id"/>
        </timebar>
    </field>
</record>

<record id="maintenance.hr_equipment_request_action" model="ir.actions.act_window">
    <field name="view_mode">kanban,list,timebar,form,pivot,graph,calendar,activity</field>
</record>
```

The fields inside are what the small card shows. Every other attribute is explained at the top of `addons/web_timebar/static/src/timebar_view.js`, together with the Python methods you can extend.

The second record changes one of Odoo's own actions, and Odoo doesn't change it back when your package is taken off. `web_timebar` does that for you: together with the last timeline of a model, the word `timebar` goes out of every action for that model. You have nothing to write for it. Only copy the list of Odoo's own views from the app exactly as it is and add `timebar`, because yours takes its place.

Try it: activate **Timebar for Maintenance**, then add a few repairs with the same command as in step 3 and `demo/timebar_maintenance.py`. They are under Maintenance > Maintenance > Maintenance Requests.

## Take it off

**Apps**, search for **Timebar**, then the three dots on the card > **Uninstall**. In any order. If you take **Timebar View** off, Odoo takes the others with it. Odoo's own pages are then as they were before.

**Planned start** of your tasks is a part of **Timebar for Project** and goes with it. Deadlines, and the dates of projects, time off and repairs, belong to Odoo and stay.

The first version left something behind: after taking a package off, the pages of its app didn't open any more. If that happened to you, there are two ways to repair it:

- **Timebar View is still there:** update it (see [What is new](#what-is-new)).
- **Everything is gone:** update the app of Odoo that doesn't open. **Apps**, then the three dots on **Project**, **Time Off** or **Maintenance** > **Upgrade**.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i timebar_project,timebar_time_off,timebar_maintenance --test-tags /web_timebar,/timebar_project,/timebar_time_off --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, in Chrome: dragging, pulling, Undo, creating, the small card, every scale, days off, and opening it at phone size. Also in Arabic, where the days run from right to left, with 3,105 tasks in one month, and taking the packages off in different orders.

Not tested: other Odoo versions, Odoo Enterprise, other browsers, several companies, and very large databases. It reads at most 3,000 bars at a time, and says so on the page when there are more. Our own words, such as "Nobody yet", are only there in English.

What it doesn't have: arrows between tasks that depend on each other, automatic planning, and printing.

## What is new

**December 26, 2026, version 20.0.1.0.1. Please update: the first version could lose dates.**

- One click in the empty row of a project gave it new dates, although it had some in another part of the year, and **Undo** then emptied them. Now such a row says when the project is and leads there, and its dates stay.
- Pulling the start of a repair made it one hour long. Now only the end that you pull changes, everywhere.
- **Undo** brings back what the database had, not what the page remembered. After moving a task from one of its two people to the other, it brings back both.
- The packages come off cleanly, in any order.
- The page says so when there are more than 3,000 bars. Before, it left the others out without a word.
- When you search, rows of projects that don't match are gone. Before, they stayed there empty.
- In languages that are written from right to left, such as Arabic, the days run that way too, like in Odoo's calendar.
- The script with the made-up company sends no emails.

To update, make a backup, get the new files, and copy the modules as you did the first time. Then:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -u web_timebar --stop-after-init --http-port 8099'
docker compose restart odoo
```

`nursery` is the name of your database. The other Timebar packages, also the one for [shifts](shifts.md), are updated together with this one. Without a command line: copy the files, restart Odoo, then **Apps**, the three dots on **Timebar View** > **Upgrade**.

Did somebody click in the row of a project with the first version, and its dates are wrong now? Odoo writes changes of the end date below the project, so the old one is there. It doesn't write down the start.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your own timelines, your own screens, connected to the systems you already use. Contact us at [kavalo.ai](https://www.kavalo.ai).
