# Hours into Gusto

People clock in and out in free Odoo Community. Once per pay period you look at their hours, approve them, and put them into the draft payroll in Gusto with one button.

- A **pay sheet** for each pay period: everybody's hours by day, split into regular, overtime and double time, with time off next to them.
- What needs a look comes first, such as a forgotten clock-out.
- **Approve** freezes the numbers. If somebody changes an hour afterwards, the sheet says so.
- **Send to Gusto** first shows what would go, next to what is in the draft now. Running payroll stays a step in Gusto.
- **Practice mode** lets you try all of it without a Gusto account.

![What goes to Gusto, before it goes](gusto-send.png)

This is our own code, written by Kavalo. It isn't Odoo's Payroll app, which is part of Odoo Enterprise, and it isn't a copy of it. Kavalo isn't affiliated with Gusto either.

**We tested this against a stand-in for Gusto, never with a real account.** Practice first, and compare your first real payroll line by line before you run it.

## What you need

- Docker with Compose 2.17 or later.
- A computer with an Intel or AMD processor. Gusto publishes its tool for Linux on those only. On a Mac with an Apple chip, Docker acts like one. That worked in our test, and is slower.
- For the real thing, later: your company's Gusto account, and somebody who is an administrator there.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `pay_sheets` | The pay sheets: hours, overtime, approval, download. Works without Gusto. | Attendances, Time Off |
| `pay_sheets_gusto` | Who is who in Gusto, what would go, and sending it | `pay_sheets`, and [Gusto's command-line tool](https://github.com/Gusto/gusto-cli) |

## 1. Start Odoo with Gusto's tool, in practice mode

In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
echo "COMPOSE_FILE=docker-compose.yml:docker-compose.gusto.yml:docker-compose.practice.yml" >> .env
docker compose up -d --build
```

Is the kit running already? Then leave out the first line, or your database password is gone. On Windows, write `;` instead of `:` between the file names.

- `docker-compose.gusto.yml` puts version 0.5.0 of Gusto's tool into the Odoo image. The build compares it with the checksum that Gusto publishes, and stops if it is a different file.
- `docker-compose.practice.yml` starts a made-up payroll at http://localhost:8199, which plays Gusto. While this file is in the line, nothing goes to Gusto.

Open http://localhost:8069 and create a database called `payday`.

Already have an Odoo 20 server without Docker? Copy both modules into your addons folder, and put the tool at `/usr/local/bin/gusto`. For practice mode, run `python3 -m practice.standin` in the folder `pay_sheets_gusto`, and start Odoo with `GUSTO_API_BASE_URL=http://localhost:8199`.

## 2. Install

Apps > search **Pay Sheets** > activate **Pay Sheets to Gusto**. Odoo installs Pay Sheets, Attendances and Time Off with it if they are missing.

For the made-up company, only in an empty test database:

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d payday --http-port 8099' < demo/gusto.py
```

## 3. Say how you count

Pay Sheets > Settings:

| Setting | What it does |
|---|---|
| **Overtime** | None, over 40 hours a week, or California: over 8 hours a day, over 40 a week, double time over 12 a day, and the seventh day of the week. Until you choose, all hours are regular. |
| **Workweek** | The day it starts on. Overtime is counted from there. |
| **Pay period** | Suggests the days of the next pay sheet. They have to be the same days as in Gusto. |
| **Time zone** | Decides when a day begins. If you change it between two pay sheets, the next one shows whose hours around midnight are on both of them, or on neither. |

The rule is the same for everybody. Meal breaks are only checked with California: the first one by the end of the fifth hour of work, the second by the end of the tenth. This is how we read the rules, and no legal advice: check what applies to you.

To let somebody else approve hours: Settings > Users & Companies > Users, open the person, and choose **Manager: check and approve hours** at **Pay Sheets**.

## 4. Check the hours and approve them

Pay Sheets > **New**. Look at the days, then press **Work out the hours**.

![A pay sheet with two things to look at](gusto-sheet.png)

| To do this | Do that |
|---|---|
| Fix a forgotten clock-out | **Put it right**, next to it at the top. It changes in Attendances as well. |
| Say that a long day is right | **It's right**. If its times change after that, it asks again. |
| Change another day | Click that day in the person's row |
| Approve | **Approve**. It says no while a clock-out is missing. If something changed since you opened the page, it shows you that first. |
| Change something afterwards | **Open again**, change it, and approve once more |
| Use another payroll, or none | **Download** makes a CSV file |

A shift past midnight counts for the day it began on.

## 5. Connect Gusto, once

As an administrator: Pay Sheets > Gusto > **Connection**.

1. **Open the sign-in page**, sign in there, and allow it. Odoo never sees the password.
2. Then a page does not open. That is right: Gusto's tool expects your browser on its own computer, and here it runs on the server. Copy the whole address of that page. It begins with `http://127.0.0.1`.
3. Paste it in Odoo, and press **Connect**.

## 6. Say who is who

Next you see who is on the payroll there. People are matched by email address, or else by name. Everybody can change their own name and email address in Odoo, so look the list over once before the first hours go. For the others, choose the person under **On our team**, or press **Nobody here**. The list is under Pay Sheets > Gusto > **People in Gusto**. **Look again** there fetches new people. Whoever has left there is on it if they were matched before, or if the payroll you send to still has them.

## 7. Send the hours

Open the approved pay sheet and press **Send to Gusto**. A window shows what would go, what is in the draft now, and what does not go. For that, Gusto gets the draft ready, but no hours change until you press **Put these hours into the draft**.

![The hours in the draft of the practice payroll](gusto-draft.png)

| Goes into the draft | Is listed for you to do by hand |
|---|---|
| Regular hours, overtime and double time of everybody who is paid by the hour there | Time off, premiums for missed meal breaks, people with more than one job or place of work there, and people who aren't matched |

People on a salary get no hours. If they worked overtime, it is on your list, because some of them are owed it. If somebody left there during these days, their last hours go too, as long as they are on that payroll. The window names them, so that you can check that a last payroll has not paid these hours already. Everybody else in that payroll stays as they are. If somebody changed the payroll in Gusto while your window was open, nothing is sent.

If your company has several places of work in Gusto, opening the window takes about half a second per person, because Gusto is asked for each of them.

Then look at the draft in Gusto, and run payroll there.

## 8. Change it afterwards

**Open again**, click the day, change it, and approve. The sheet then says that these hours changed since they were sent. **Send to Gusto** replaces the old ones, also with a zero if somebody has no hours left. Whoever is not on the pay sheet at all any more is on your list instead. Once payroll was run in Gusto, nothing goes any more: a correction needs an extra payroll there.

## 9. From practice to your real payroll

Take `:docker-compose.practice.yml` out of the line in `.env`, then:

```bash
docker compose up -d --remove-orphans
```

Connect once more, this time on Gusto's own page. Then **compare the first real payroll line by line with the pay sheet** before you run it.

## What is kept, and where

- Odoo keeps the names and email addresses from Gusto, how many jobs somebody has there, and whether they are paid by the hour or have left. Gusto's answers also have pay rates and your tax number in them. We don't take those over, and a test looks for them in every table of the database.
- Gusto's tool keeps the sign-in, in a private folder next to Odoo's files. It isn't in the database, so a copy of your database can't send anything. A backup of all of Odoo's files does have it.
- Gusto's tool has no command to run a payroll. But its sign-in allows more than we use, such as changing somebody's address. So guard the server like the payroll account itself.

## If it doesn't work

- **The tool is not on this server yet:** check the line in `.env`, then run `docker compose up -d --build` again.
- **"Gusto has no payroll for exactly these days":** the message lists the days of the drafts that wait there. Give the pay sheet the same ones.
- **"Gusto did not answer, so the hours may be there or not":** press **Send to Gusto** once more. The window shows what is in the draft now.
- **"That is not the address that Gusto sent you to":** copy all of it, from your last try. You have 15 minutes to sign in.
- **"Gusto wants you to sign in again":** press **Sign in**. In practice mode this happens whenever the practice payroll was restarted, because it keeps nothing.
- **All hours are regular:** choose an overtime rule in the settings, then **Work it out again**.

## Take it off again

Pay Sheets > Gusto > Connection > **Disconnect** deletes the sign-in from the server. Then uninstall **Pay Sheets to Gusto** in Apps, take both files out of the line in `.env`, and run `docker compose up -d --remove-orphans`. Hours that are in a draft in Gusto stay there.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i pay_sheets_gusto --test-tags /pay_sheets,/pay_sheets_gusto --stop-after-init --http-port 8099'
```

They bring their own stand-in. One of them sends every way out of the server through a trap, and checks that Gusto's tool talks to nobody but the stand-in.

## What was tested, and what wasn't

Tested with Odoo 20 Community in Docker, on an Intel or AMD processor and on a Mac with an Apple chip, with version 0.5.0 of Gusto's real tool and the practice payroll of this package:

- Everything on this page, clicked through in a browser from an empty Docker to the hours in the draft. Once with two worker processes, and part of it on a phone.
- 69 automatic tests: the overtime rules, meal breaks, nights and weeks at the edge of a pay period, the night when the clocks go back, a changed time zone, rights, people who left, hours or a payroll that somebody changed in the meantime, hours that don't arrive, no answer at all, a wrong address, and signing in again.
- One pay sheet with 300 people and 6,000 clock-ins.

Not tested: a real Gusto account. The practice payroll answers the way Gusto's public documentation describes, and the real one may differ. Also not tested: Windows, other versions of the tool, and what happens on the Gusto side after you run payroll.

What it doesn't have: different overtime rules for different people, pay rates, and sending time off.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Gusto's tool isn't part of this kit: Docker gets it from Gusto, under the Apache License 2.0. Gusto is a trademark of Gusto, Inc., and Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with either. Neither has checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your overtime rules, your payroll, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
