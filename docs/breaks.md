# Breaks, and who is here today

Odoo's free time clock knows in and out, but no breaks. This adds a break button next to it, a reminder before a meal break is due, and one page that says who is here, who is on a break, who is late and who is off today. For free Odoo 20 Community.

- **The break button:** "Start my break", then it counts, then "I'm back". On the phone, on the computer, and at the tablet from [Clock in at work](clock-in.md).
- **Two kinds:** a meal break is off the clock. A short break is paid and only written down. You set how long they are, and you can switch off the one you don't need.
- **Breaks**, a page for managers: hours and breaks of everybody for a week, with a mark where a meal break is missing, was too short or came too late. And who went on a break and never came back.
- **Here Today**, a page for managers or for everybody. It keeps itself up to date, and it can hang on the wall as a big screen, without a login.

![Who is here, on a break, late and off](breaks-here.png)

This is our own code, written by Kavalo. It builds on Attendances, the clock that is part of free Odoo Community, and contains nothing from Odoo Enterprise.

## The rules are yours

How long a break has to be, when it's due, and whether it's paid differs from place to place, and sometimes from job to job. The numbers that are set after installing (30 minutes, after 5 hours of work at the latest, a reminder 30 minutes before) are only something to start with, and no legal advice. Please look up what applies to you, and change them.

## What you need

- Odoo 20 Community. **Attendances** is installed along with it if it's missing, and with Here Today also **Time Off**, to know who is off.
- For the button on their own phone or computer: a login for everybody, linked to their employee.
- For people without a login: the tablet from [Clock in at work](clock-in.md).
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `clock_breaks` | The buttons, the reminder, and the page **Breaks** | Attendances |
| `here_today` | The page **Here Today** and the screen on the wall | Attendances, Time Off |

Take one or both. They also work together with other packages of this kit, if you have them: **Clock in at work** asks where the phone is for a meal break too, the **Week schedule** says who should be here, and in the pay sheets of **Hours into Gusto** a meal break isn't in the hours.

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy the two folders `clock_breaks` and `here_today` from `addons` into your addons folder, restart Odoo, and go on with the next step. `nursery` is then the name of your own database.

## 2. Install

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i clock_breaks,here_today --stop-after-init --http-port 8099'
docker compose restart odoo
```

Leave out the name of what you don't want. Or do it on the screen: turn on developer mode, choose **Apps > Update Apps List**, and search for **Breaks** and **Here Today**.

## 3. Fill in the made-up company (optional)

Only for an empty test database. It stops if somebody has clocked in there already.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/breaks.py
```

You get a plant nursery in Chicago with 12 people, in the middle of a working day, and the two weeks before it. All times are around the moment when you run it, so it looks best between noon and seven in the evening over there. At any other time, first change `HERE` near the top of `demo/breaks.py` to a place where it's early afternoon now. To look at it as one of them, give them a password: **Settings > Users & Companies > Users**, open Dana Whitlock, click the three dots next to her name, and choose **Change Password**. Odoo asks for your own password first.

## 4. Your numbers

**Attendances > Configuration > Settings**, the first two parts:

1. **Meal break:** how many minutes. It is off the clock.
2. **Short break:** how many minutes. It is paid, so the hours stay as they are.
3. **When a meal break is due:** after how many hours of work without one, and how many minutes before that people get a reminder. The count starts again after each meal break, so a very long day has a second one.
4. **Not back from a break:** after how many hours somebody has gone home and isn't on a break any more.
5. **Everybody sees who is here:** off after installing. Then Here Today is only for managers.
6. **Late:** how many minutes after the planned start.

Odoo has a setting of its own further down, **Break Management on Checkout**: people type in their break when they leave. It can't be on together with our meal break, because the same break would count twice. Switch one on, and the other one goes off. If you use Odoo's when you install this package, it stays, and our meal break is off.

**Who should be here** comes from the week schedule of this kit for everybody who has a shift there, in the week before or the week after. So you can plan one team with it, and nothing changes for the others. For them it comes from their working hours in Odoo: **Employees**, open the person, and look for **Working Hours**. A new Odoo only knows "8 hours on that day" there, without a time. Then nobody can be late. Write in from when to when, and the page knows it.

**Two shifts on one day** count one by one. Whoever goes home after the first one is still expected for the second one, and late if they don't come. A night is one shift, also past midnight: whoever goes home at 11:30 PM isn't late for the rest of it. A day off covers the night that begins on it.

## 5. Use it

![The reminder, the buttons, and a break that counts](breaks-phone.png)

For everybody:

| To do this | Do that |
|---|---|
| Go on a break | Tap the green dot at the top, then **Start my break** or **Short break** |
| See how long it is already | It counts at the top of every page |
| Go back to work | Tap the counter, then **I'm back**. If the break was shorter than planned, it asks once more. |
| Go home from a break | **I'm not coming back today**. Your hours end when the break started. |
| Take a break at the tablet | Tap your name, then the break. Afterwards your name again, and **I'm back**. |
| See who is here | **Here Today**, if your manager has switched it on for everybody |

For managers:

| To do this | Do that |
|---|---|
| See who is here, late or off | **Here Today**. The phone button calls somebody who is late, a tap on a person opens their hours. |
| Put it right when somebody didn't come back | **Attendances > Breaks**, at the top. **Went home** is one click. **Came back** asks for the two times, and says the day if one of them is after midnight. Odoo writes down who changed it. |
| See the breaks of a week | **Attendances > Breaks**. **To look at** only shows the people with a mark. |
| Put a short break right that somebody forgot to end | Click the day there, open the entry, and change the times under **Short breaks**. The hours stay as they are, and Odoo writes down who changed it. |
| Hang it on the wall | **Here Today > Screen on the wall > Make an address**, and open that address on the screen |

![A week, and somebody who didn't come back](breaks-week.png)

## How breaks count

- **A meal break is a clock-out with a mark on it**, and "I'm back" is a clock-in. So Odoo's own hours are right in every list and report, also after you remove this package. If you approve hours in Odoo, a day with a meal break is two entries.
- **A short break is only written down.** Nothing in the hours changes.
- **To the second.** A break of 29 minutes and 50 seconds is too short for 30 minutes. That's why the clock says "Back at" with the next full minute: whoever is back by then has had all of it.
- **The marks:** "No break" is a day with more hours than allowed without a meal break. "No second break" is one where there was a real break, and then too many hours again without another one. "Too short" is one with a break that wasn't long enough. "Too late" means that there was a real break, but it began after the time in your settings. "Short break too long" is a short break that took half an hour longer than planned, or is still running after that: most likely somebody forgot to end it. They are a hint for you to look at, not a verdict. A day with several of them shows the worst one.
- **Next to the pay sheets** of "Hours into Gusto": both count the same way. With 30 minutes and 5 hours in the settings here, each day for which California's rule there finds a meal break missing or late also has a mark here, a night on the day on which it began. The other way round, not always: the count here starts again after each break, so a mark here isn't always an hour of pay there.
- **Gone for hours?** Whoever comes back later than the hours under "Not back from a break" had gone home in between. That was no break then, and a new shift begins.
- **A night** counts for the day on which it began, on the page Breaks. Odoo's own lists and the pay sheets go by each clock-in, so what comes after a break past midnight is on the next day there.
- **Still running after 14 hours?** Then the page asks whether somebody forgot to clock out.
- **"Since" on Here Today** is when somebody came today. "Back since" is when they came back from their last break. That one is also what the tablet and Odoo's own clock show.

## Who can see what

| | Manages all attendances | Approver | Everybody else | Screen on the wall |
|---|---|---|---|---|
| Who is here, on a break, not here yet, off, gone | yes | their own people, and everybody if you allow it | if you allow it | yes, first names |
| Since when, back at, planned for | yes | for their own people | only their own | no |
| Who is late, or never came | yes | for their own people | no | no |
| Why somebody is off | no | no | no | no |
| The page Breaks | yes | their own people | no | no |

You choose the roles in **Settings > Users & Companies > Users**, under **Attendances**. The settings and the screen on the wall need **Administrator**. Whoever is planned in the week schedule has their times there for everybody to see. So this page shows those to everybody, too. Working hours from Odoo only show up for managers.

**The screen on the wall** needs no login, so its address ends with a long random key. Whoever has it can see the first names. It isn't listed in search engines. If it got into the wrong hands, press **New address**, and the old one stops working at once.

## If it doesn't work

- **No break buttons:** you're not clocked in, both kinds are switched off, or the page is older than the installation. Reload it.
- **Only "Short break" is there:** the meal break is off in the settings, or Odoo's own setting **Single Check-In** is on. With that one, nobody clocks out by hand.
- **"You're not clocked in, so there is no break to start":** the page was old, and you had clocked out somewhere else. It never clocks you in by mistake.
- **"Check-in is recorded, but picture could not be captured":** Odoo's setting **Take Pictures on Check-In** is on, and coming back from a meal break is a check-in, too. Your break has ended. Allow the camera in the browser, and the next one has a picture.
- **"… would be 15 hours and 50 minutes. Please check both times":** a break of more than 12 hours, or more than 12 hours of work after it, isn't taken under **Came back**. Most of the time it's AM instead of PM. If it's right, write it down with **New** under **Attendances > Management > Attendances**.
- **"Somebody has put that right already":** another manager was faster, and your page is old. Reload it.
- **No reminder:** the person has no login, had one for this break already, has no button for a meal break (see above), or Odoo's scheduled actions don't run. The reminder comes up in Odoo and as a message, by email or inside Odoo, as they chose in their preferences. If one can't be sent, their manager gets a message instead.
- **Nobody is ever late:** see "Who should be here" in step 4.
- **Wrong times on the wall:** the screen has the time zone of whoever made its address. Set yours at the top right under **My Preferences**, and press **New address**.
- **The wall says "No internet":** it shows how it was, and goes on by itself.
- **The screen goes dark:** set it to never sleep. The page asks for that too, but browsers only allow it on addresses with https.
- **More than one company:** both pages show the company that is chosen at the top right. **Here Today** is in the menu as soon as one of your companies shows it to everybody. In the others, it says that it's only for managers.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i clock_breaks,here_today --test-tags /clock_breaks,/here_today --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested on two builds of Odoo 20 Community in Docker, the first one and the one of December 15, 2026: the automatic tests of both packages, alone and together with Clock in at work, its tablet, the week schedule and the pay sheets. That includes nights and long days, two shifts on one day, breaks that are some seconds too short, thousands of made-up days next to the rule of the pay sheets, the nights when the clocks change, a company on UTC with people somewhere else, and what an ordinary employee can reach over the API. Everything in step 5 in Chromium, on a computer, at phone size and at tablet size, with three taps at the same moment, with a page that was out of date, and with mistyped times. With 312 made-up people, the server took about 0.3 seconds for Here Today and less than a second for a week of Breaks. The picture at check-in was only tried with a camera that the browser pretends to have. Steps 1 to 3, the tests and taking it off were followed in a fresh copy of this folder, the way they're written here, only on another port. After taking it off, everybody's hours were the same as before.

Not tested: real phones, a real camera, a real tablet or a real screen on a wall for days, a real mail server, other browsers and other languages. Several companies only in the automatic tests.

What it doesn't have: breaks that come off by themselves, different rules for different people, breaks without internet, reminders for people without a login, and a button on Odoo's own kiosk page. Whoever clocks out and in again there has a break as well, only without the mark.

## Take it off again

**Apps**, remove the filter, search for **Breaks** or **Here Today**, click its three dots, and choose **Uninstall…**. All hours stay as they are, and a meal break stays time off the clock. What is gone: the marks that it was a break, and the short breaks.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your breaks, your rules, your screens, in the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
