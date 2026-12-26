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
| See the details | Click the bar |
| Take a change back | **Undo** in the message at the top right |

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

Try it: activate **Timebar for Maintenance**, then add a few repairs with the same command as in step 3 and `demo/timebar_maintenance.py`. They are under Maintenance > Maintenance > Maintenance Requests.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i timebar_project,timebar_time_off,timebar_maintenance --test-tags /timebar_project --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, in Chrome: dragging, pulling, Undo, creating, the small card, every scale, days off, and opening it at phone size.

Not tested: other Odoo versions, Odoo Enterprise, other browsers, several companies, and very large databases. It reads at most 3,000 bars at a time.

What it doesn't have: arrows between tasks that depend on each other, automatic planning, and printing.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your own timelines, your own screens, connected to the systems you already use. Contact us at [kavalo.ai](https://www.kavalo.ai).
