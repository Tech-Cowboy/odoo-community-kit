# Clock in at work

Staff clock in on their own phone, but only when they are at work. Everybody without a phone uses one tablet at the wall. For free Odoo 20 Community, without extra devices.

- Odoo's own button at the top of the screen asks the phone where it is, and the server decides whether that counts.
- Too far away? It says how far, and what to do. Location off? It shows the steps for that phone.
- Your driver may clock in anywhere. Somebody else can, for one day.
- Forgot the clock? People say when they came or left, and a manager agrees.
- The tablet shows everybody with a picture: tap your name, tap the button, done.

![Too far away, at work, and forgot the clock](clock-in-phone.png)

This is our own code, written by Kavalo. It builds on Attendances, the clock that is part of free Odoo Community, and contains nothing from Odoo Enterprise.

## What is kept, and what isn't

Your people carry these phones home, so this package keeps as little as it can.

- **Kept:** at which workplace somebody clocked in or out, and how many feet from its middle.
- **Not kept:** the position. It is looked at once, when somebody presses the button, and then it's gone. A refused try isn't kept with the person either. The server's log gets the sentence, like "This device is about 1.8 miles from Nursery", without a name. But as for every click in Odoo, the internet address and a mark of the login stand beside it, so whoever can read that log can find out who it was.
- Odoo can also store the position, the internet address and the browser of everybody who clocks in, and look the address up at OpenStreetMap or Google. This package switches that off when you install it, and **Never keep where somebody was** in the settings keeps it off.

Rules about the location of staff differ from state to state and from country to country. Tell your people what the clock looks at and what it keeps, and check the rules where you are.

## What you need

- Odoo 20 Community with the **Attendances** app. It is installed along with this package if it's missing.
- An address with **https**. Phones only tell a page where they are if its address starts with https. The one exception is `localhost`, so you can try everything on the computer that Odoo runs on.
- For the tablet: any tablet with a current browser.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `clock_in_place` | Workplaces, the check, exceptions, "Forgot the clock?" | Attendances |
| `clock_in_tablet` | The tablet at the wall | `clock_in_place` |

## 1. Add the package

No Odoo yet? In the folder of this kit, with Docker:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
```

Open http://localhost:8069 and create a database called `nursery`. This setup only answers on your own computer. For phones, your Odoo needs an address with https, from your hosting or from a proxy in front of it. That isn't part of this kit.

Then install both modules:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i clock_in_tablet --stop-after-init --http-port 8099'
docker compose restart odoo
```

Only want the phones? Write `-i clock_in_place` instead.

Already have an Odoo 20 server? Copy both folders from `addons` into your addons folder, restart Odoo, turn on developer mode, choose **Apps > Update Apps List**, and install **Clock in: Tablet at the Wall**.

Until there is a workplace, people clock in from anywhere, as before. **Forgot the clock?** is there from the start.

**Made-up company (optional).** Only for an empty test database:

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/clock_in.py
```

It adds a garden center in the middle of the United States with 16 people. They have no passwords. Give one to those you want to try: Settings > Users & Companies > Users, open the person, and choose **Change Password** in the menu with the three dots.

## 2. Say where work is

Do this on a phone, standing in the middle of your workplace.

1. Attendances > Configuration > **Workplaces** > **New**. Give it a name.
2. Tap **I'm here now**, and allow the location. The phone fills in the coordinates and the time zone.
3. **Counts up to**: 500 feet (150 meters) to begin with.
4. Save. From now on, people can only clock in there.

At a desk? Paste the coordinates from a map instead, two numbers like `39.828, -98.579`. The address of a map works, too, if it has both numbers in it: those of the pin, or without a pin those of the middle of the map. **See it on a map** shows whether you got it right, and **Does it work from here?** tries it.

Several places are fine. Whoever is at any of them can clock in.

![A workplace](clock-in-workplace.png)

### How exact is a phone?

A phone says where it is, and how sure it is of that: "here, give or take 60 feet". Outside that is often 15 to 60 feet, indoors 50 to 150 feet and sometimes more. So:

| What the phone says | Does it count? |
|---|---|
| Inside the circle | Yes |
| Outside, but not further than the phone may be off | Yes. The doubt counts for your people. |
| Outside, even if the phone is off as much as it says | No. They see roughly how far away they are. |
| Give or take more than 500 feet (150 meters) | No. It only knows the neighborhood, which is what phones do when their exact location is switched off. The page shows how to turn it on. |

If people are turned away at the far end of your grounds, make the circle bigger, or add a second workplace. The smallest circle is 100 feet or 30 meters.

## 3. Set up the tablet

On the tablet itself, once:

1. Log in as somebody who may do it (see "Who may do what"), open Attendances > Configuration > **Tablets** > **New**.
2. Give it a name, like "Break room", and choose the workplace it hangs at.
3. Press **Use this device**. You're logged out, and the tablet shows the names.
4. Tap the sign for full screen at the top right, or add the page to the home screen.

![The tablet](clock-in-tablet.png)

Nobody is asked for a location there, because the tablet hangs at work. That is safe as long as it stays there: it has a key of its own, so the address `/clock/tablet` alone is no use to anybody at home. Is it lost, or is there a new one? Open it under Tablets and press **Lost or replaced**. The key is worth nothing from that moment.

The page keeps the screen on. Where the browser can't do that, a line at the bottom says so, and you set the tablet to never sleep. To keep people on this page, use what the tablet has for it: Guided Access on an iPad, app pinning on Android.

Everybody can tap every name, like at any time clock with cards. If you don't want that, give people a PIN on their employee page, under **Settings**.

After five wrong PINs in a row, the button of this one person waits: a minute at first, then longer, up to 15 minutes. Everybody else goes on clocking in. If it was them and not somebody who was guessing, open the tablet under Attendances > Configuration > **Tablets**, and press **Let them in again**.

## 4. Use it

| To do this | Do that |
|---|---|
| Clock in or out on the phone | Tap the dot at the top of the screen, then **Check in** or **Check out** |
| Clock in or out at the tablet | Tap your name, then **Clock in** or **Clock out**. Many names? Tap your first letter. |
| Say when you really came or left | On the phone: the dot, then **Forgot the clock?** At the tablet: your name, then **I forgot to clock out** |
| Say it again, because a time was wrong | The same way. The new times take the place of the old ones, as long as no manager agreed, and also after **Refuse** |
| Agree with it | Attendances > Management > **Forgot the clock**, then **Agree** or **Refuse**. It counts once you agree, and they read your answer the next time they clock in or out. Are you the approver of some people only? Then it's one step higher up: Attendances > **Forgot the clock** |
| Set who agrees for somebody | Employees > the person > **Settings**, under Approvers: **Attendance** |
| Let the driver clock in anywhere | Employees > the person > **Settings** > **May clock in anywhere** |
| Let somebody clock in elsewhere today | The same place: **Anywhere, on this day only** |
| See where somebody clocked in | Attendances > Management > **Attendances**, column **Clocked in** |
| Let people clock out from home | Attendances > Configuration > **Settings**: untick **For clocking out as well** |
| Switch the check off | The same page: untick **Only at work** |

While the check is on, people can't type in their own hours any more, although Odoo gives every new user the right to do so. Managers can, and so can those who may clock in anywhere.

**Set an approver for everybody.** That person hears about it when somebody forgot the clock. Odoo leaves the field empty, and being the manager on the employee's page isn't enough to agree. As long as there is no approver, everybody who may validate all hours gets the message.

It's wrong, but you know the right time? Then don't refuse it: open it, correct the time, and press **Validate**. If you refuse a day on which somebody really clocked in, the start that the clock knows is refused along with it, until they say it again with the right time.

The figure for the month on an employee's page is Odoo's own, and it counts every entry from the start: also what still waits for you, and what you refused. What counts is what the list shows with the filter **Validated**.

Odoo's own kiosk still works, and it's checked in the same way: its tablet has to say that it is at work.

If somebody works longer than their schedule, Odoo splits the day into hours and overtime once they clock out. That is Odoo's own rule. The tablet says goodbye with the whole day.

### Who may do what

| What | Right in Odoo |
|---|---|
| Clock in and out, say when they came or left | Every employee with a login. At the tablet, also without one. |
| Agree | The person's attendance approver, or Attendances: Officer for everybody |
| Workplaces and tablets | Attendances: Administrator |
| Exceptions and PINs | Employees: Officer |
| The settings page | Role: Administrator |

## If it doesn't work

- **"The address of this page starts with http":** phones need https. See "What you need".
- **"Your location is needed", although it was allowed:** on iPhones, the switch for the browser is in the settings of the phone, under Privacy & Security > Location Services. The page shows the steps.
- **"This device is about 40 miles away" at a desk:** computers without wifi are often guessed from their internet address. Use the phone or the tablet.
- **The tablet says that it isn't set up, although it was:** Attendances > Configuration > **Tablets** says why. Somebody pressed **Lost or replaced**, or its workplace is archived.
- **The tablet asks for a database:** keep one database per Odoo server.
- **Wrong day or wrong hours at the tablet:** look at the **Time zone** of the workplace. A new Odoo runs on UTC, so this package takes the time from there.
- **Somebody isn't on the tablet:** it shows the employees of the company that the workplace belongs to.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i clock_in_tablet --test-tags /clock_in_place,/clock_in_tablet --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested on Odoo 20 Community in Docker, on new databases: 69 automatic tests, and setting up and using the phones and the tablet in a real browser (Chromium) that pretended to be at made-up places. That includes: too far away, location not allowed, a phone that only knows roughly where it is, no internet, calls to the server that skip the page, typing in hours by hand, a company on UTC, night shifts and long days, wrong PINs, a tablet that was lost, Odoo's own kiosk, and 300 people on the tablet. The tests also ran next to the timelines of this kit.

Not tested: real phones and real tablets, including whether the screen stays on for days, and Odoo behind a proxy. Several companies in one Odoo were only tested with the automatic tests.

What it can't do: it doesn't notice apps that fake the location of a phone, and it doesn't know who holds the phone or taps the name. It makes honest mistakes and small shortcuts harder, no more than that.

**New since January 2027:** a pause after five wrong PINs, and people read on the clock what the manager answered when they had forgotten it. If you installed it before, update it (see the front page, "Updating").

What it doesn't have: badges on our tablet (Odoo's own kiosk has them), and clocking in without internet.

## Take it off again

In Apps, remove the filter, search for **Clock in**, and choose **Uninstall** in the menu (three dots) of **Clock in at Work**. The tablet goes with it. All hours stay, also those that people said themselves. What is gone: the workplaces, the tablets, and where somebody clocked in. Odoo's own switch for storing positions stays off until you turn it on.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your workplaces, your rules, on phones and on a tablet that fits your wall, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
