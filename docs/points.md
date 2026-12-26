# Points and booking, through one server action

Staff see their points in free Odoo Community and book a workshop with them. The points and the workshops live in Odoo Enterprise, and so does the decision.

- You give points in Enterprise, for example for an extra shift. A moment later they show up in Community.
- Staff open **My points** with their own Community login, and press **Book it**.
- Enterprise checks the points and the free places, takes the points and enters the attendee, all in one step.
- The way there is one **server action**. The bridge user can't read or change points, prices or events in any other way.

![My points on a phone](points-phone.png)

This is our own code, written by Kavalo. It isn't an Odoo app and not a copy of one.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. Whoever doesn't have that company under **Allowed companies** sees neither points nor workshops.

## The idea: one narrow door

The easy way would be to let the bridge user write points and attendees. Then its API key could also give points, change prices and enter anybody anywhere, and two people could get the last place, because "look" and "book" would be two steps.

Here the bridge user may run one action, and that action takes three values: what to do, which contact, which workshop. Everything else it looks up itself. You can use the same pattern for other things: a voucher, a parking space, a tool to borrow.

| Somebody with the API key can | and can't |
|---|---|
| See the points and the workshops | Give points, or change a price |
| Book a place for somebody on staff, with that person's points | Book without points, twice, or when it is full |
| Do what the Staff Bridge does with contacts, and what every Odoo user may do | Read or change the tables, the events or the action |

So the key is still a secret. Enterprise believes Community about **who** is booking, and about nothing else.

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- The **Events** app in Odoo Enterprise 20, and an administrator who may use developer mode.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_points` | The page for staff, and the question to Enterprise | `bridge_base` |

Why not Odoo's Loyalty app? By itself, without Sales or Point of Sale, it gave nobody the right to open its records in our test, not even the administrator. It is made for customers and orders. Three small tables do this job, and you can see what is in them.

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_points --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database.

## 2. Make the tables in Enterprise

Read the text before you paste it. It runs with your rights.

1. Turn on developer mode: Settings > General Settings > **Activate the developer mode**.
2. Settings > Technical > **Server Actions** > New. Name: `Staff points: tables`. Model: **Server Action**. Type: **Execute Code**.
3. On the **Code** tab, replace everything with [points/tables.py](points/tables.py). Save, and click **Run**.
4. Reload the page. There is a new app, **Staff points**, for whoever is an administrator of Events. You can delete this first action now.

It makes three tables: who has points, the lines that were given and used, and which events can be booked for how many points. It also makes an empty group, **Staff points bridge**.

## 3. Make the action

1. Server Actions > New. Name: `Staff points: look and book`. Model: **Staff points**. Type: **Execute Code**.
2. **Allowed Groups: Staff points bridge.** Don't leave this empty. An action without a group can be run by everybody who may change records of its model.
3. On the **Code** tab, replace everything with [points/action.py](points/action.py), and save.
4. Look at the address in the browser. It ends with a number, like `/server-actions/795`. You need it in step 5.
5. Settings > Users & Companies > **Groups** > Staff points bridge > **Add a line**, choose the user **Staff Bridge**, and save. The API key stays the same.

## 4. Three automation rules

Settings > Technical > **Automation Rules** > New, three times. They tell Community that something is new.

| Name | Model |
|---|---|
| Points | Staff points |
| Workshops | Workshops for points |
| Attendees | Event Registration |

For all three: trigger **On create and edit**, action **Send Webhook Notification**, and as URL the webhook address from Community, under Settings > Staff Bridge. Leave **Fields** empty. Treat the address like a password.

## 5. Tell Community the number

In Community: Settings > Staff Bridge > Points and booking > **Server action**. Enter the number from step 3, and save.

## 6. Use it

| To do this | Do that |
|---|---|
| Give points | In Enterprise, Staff points: open or add the person, **Add a line**, say what for and how many |
| Take points away | The same, with a minus |
| Offer a workshop | Make an event in Events. Then Staff points > Workshops for points: choose it, and enter the price |
| Limit the places | On the event, **Limit Registrations** |
| Cancel for somebody | Cancel the attendee in Events, and add a line that gives the points back. It isn't automatic. |
| See everybody's points here | Community, Points > Everybody. Only for HR. |

![My points on a computer](points-page.png)

![The lines in Enterprise](points-enterprise.png)

The contact has to be on staff in the Staff Bridge, and one line per person in Staff points is enough. An event with ticket types or several time slots isn't offered, because then somebody would have to choose. If the event has messages under **Communication**, Odoo sends them to these attendees as well.

## How the action stays safe

It is under 60 lines, and worth reading.

- **It starts with an empty context.** The API lets a caller send extra values along, such as defaults for new records. They are thrown away.
- **It never asks for a price or a balance.** If somebody sends them, nothing reads them.
- **It writes first.** Every booking changes a counter on the workshop and the points of the person. If two bookings want the same place or the same points, PostgreSQL lets one through. Odoo then starts the other one again from the top, and it sees what is left. We took the counter out once, to be sure: two people got the last place in three of three tries.
- **It knows who has a place.** Pressing twice, or again after the answer got lost, says "You have a place" and costs nothing.
- **It is all or nothing.** If the attendee can't be entered, the points are not used either.

Running it is one call: `POST /json/2/ir.actions.server/run`, with the number under `ids` and the three values under `context`. What the action puts into the variable `action` comes back as the answer.

## 7. When something gets lost

What you see in Community is a copy, so the page also opens while Enterprise is away. Booking needs Enterprise. If the copy is old, Enterprise still decides with its own numbers. Staff Bridge > Queue shows what arrived, and **Compare both sides** finds what was missed. It also runs by itself every hour.

Enterprise sends its webhooks before it answers. In our test, booking took 0.2 seconds without the three rules and about 2 seconds with them, and up to 4 seconds until the page was new.

## If it doesn't work

- **"You have no points yet":** is the person in Staff points in Enterprise, and is their login in Community connected to their employee?
- **"That didn't work, or the answer got lost":** the log of Community has the reason. A 403 means the bridge user isn't in the group. "Says nothing about points" means the number is wrong.
- **A workshop is missing:** is it in the future, not canceled or ended, with a price above zero, and without ticket types?
- **The webhook gets a 404:** keep one database per Odoo server.

## Good to know

[Odoo's guide to light users](https://www.odoo.com/documentation/20.0/applications/general/users/light_users.html) has a list of things that can make somebody without a login count as a light user. When we read it in December 2026, being an attendee of an event wasn't on that list. This package uses contacts, and makes no employee in Enterprise. That is no promise about what you will pay: check your own contract, and ask Odoo if you are unsure.

Points are meant as a small thank-you here. In some places there are rules for perks like this, so ask somebody who knows yours.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_points --test-tags /bridge_points --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database. `demo/points.py` fills an empty test database, to look at the pages.

## What was tested, and what wasn't

Tested with two real databases, Odoo 20 Community in Docker and Odoo 20 Enterprise on Odoo.sh: giving points, booking, a full workshop, too few points, a canceled event, two people taking the last place at the same moment, one person pressing twice, the same points for two workshops at once, points given during a booking, made-up prices and strange values sent with the real key, a wrong key, a wrong number and a missed webhook.

Tested only with a stand-in for Enterprise: several companies.

Not tested: Odoo Online, other Odoo versions, more than a handful of people, and more than three presses at the same moment. If somebody enters an attendee by hand in Events in the same second as a booking, only Odoo's own check of the seats counts, and the two could both get in.

What it doesn't have: canceling by staff, a waiting list, points that are given by themselves, and points that expire.

## What is new

December 26, 2026: `bridge_base` 20.0.1.1.0 and `bridge_points` 20.0.1.0.1. How to update is on the [first page](../README.md#updating). Nothing changes in Enterprise.

- **Security:** a customer with a login for the portal can no longer make the bridge ask Enterprise for a booking. They never got a place, because Enterprise doesn't know them as staff.
- **Security:** with several companies in one database, points and workshops are only shown to people of the company that has the bridge.
- If one part of the bridge can't be compared, the others still are. A short interruption no longer uses up the tries.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your points, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
