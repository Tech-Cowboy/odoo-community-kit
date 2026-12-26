# Guests at the door

Sell tickets in Odoo Enterprise, and check the guests in with free Odoo Community. Staff at the door use a phone or a tablet and their own Community login.

- Coming events arrive from Enterprise with their guests: name, ticket and time slot. No email addresses and no phone numbers.
- **One tap** next to the name, and the guest is here, with the time. **Undo** takes it back.
- **Scan the ticket** with the camera of the phone. The answer comes in a color, with a sound: come in, already here, wrong event, not paid yet, cancelled, unknown.
- **No ticket?** Add the guest at the door, if the event allows it. Enterprise gets a registration for them.
- Arrived shows up in Enterprise as **Attended** within seconds, and on every other phone at the door too. Nobody gets in twice on one ticket.
- If Enterprise can't be reached, the door keeps working and catches up later.

![The page at the door](door-page.png)

This is our own code, written by Kavalo. It doesn't replace Odoo's Events app: events, tickets and emails stay there. That app has a registration desk of its own, for people with a user in that database. This page is for staff who only have a login in Community.

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions. (The "door" in there is a small web server that guards the webhook address. It has nothing to do with this app.)
- The **Events** app in Odoo Enterprise 20.
- For the camera: Community on an address that starts with `https`, or on `localhost`. Browsers don't give the camera to anything else. Finding guests by name works without it.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_events` | The app **Door**, and the two directions | `bridge_base` |

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_events --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database.

To look around without Enterprise first: install it into an empty database on a test server, and fill that with made-up events.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < ../odoo-community-kit/demo/door.py
```

Then the page keeps saying that arrivals are on the way, because there is no Enterprise to take them. Everything else works.

## 2. Let the bridge see the guests

In Enterprise: Settings > Users & Companies > Users > **Staff Bridge**. Set **Events** to **Registration Desk** and save. That is enough to read events and to mark guests. The API key stays the same.

If Odoo shows "Oops! Something went wrong" when you choose it, the right was **not** saved, even if the page looks like it afterwards. This is a fault in some builds of Odoo 20, for a user who is logged in somewhere, and you may just have done that to make the key. This way works: switch on the developer mode (Settings, at the bottom), open Settings > Users & Companies > **Groups**, look for **Events / Registration Desk** and open it. Under **Users**, click **Add a line**, choose Staff Bridge, and save.

## 3. Two automation rules

In Enterprise, turn on the developer mode (at the bottom of Settings), then open Settings > Technical > **Automation Rules** > New. Make two:

| | First rule | Second rule |
|---|---|---|
| Name | Events | Guests |
| Model | Event | Event Registration |
| Trigger | On create and edit | On create and edit |
| Action | Send Webhook Notification | Send Webhook Notification |
| URL | the webhook address | the same address |
| Fields | leave empty | leave empty |

The webhook address is in Community, under Settings > Staff Bridge. Treat it like a password.

The events that you already have come over when you open **Staff Bridge** in Community and click **Compare both sides**.

## 4. Who may be at the door

In Community: Settings > Users & Companies > Users. There is a new right called **Door**:

| Right | What it allows |
|---|---|
| Lets guests in | See coming events and their guests, let them in, take it back, add somebody without a ticket |
| Manager | Also the list of events, and whether an event takes guests without a ticket |

Nobody else sees the app or the guests.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. Whoever doesn't have that company under **Allowed companies** doesn't see the events and the guests.

## 5. At the door

Open the app **Door**. It shows the event that is on now, or else the next one.

| To do this | Do that |
|---|---|
| Let somebody in | **Arrived**, next to the name |
| Find somebody | Type any part of the name. The name of whoever booked counts too, so `delg` finds the whole Delgado family. |
| Take it back | **Undo**, at the bottom right after the tap, or later under **Here** |
| A ticket for several people | **Arrived**, then how many of them are here. The others can come later on the same ticket. |
| Scan tickets | **Scan tickets**, and hold the square code in front of the camera |
| Somebody without a ticket | **No ticket**, the name, the kind of ticket, **Add and let in**. You take the money the way you always do, this page doesn't. |
| Not for this event | As a manager: Door > Events, and switch off **Guests without a ticket** |
| Another event or time slot | **All events**. If it is on that day, this phone stays with it until it is over. |

![Who is here, on a tablet](door-tablet.png)

## 6. What the camera says

![What the camera says](door-camera.png)

| The camera says | What it means |
|---|---|
| Come in | The guest is in. After three seconds it is ready for the next ticket. |
| How many are here? | A ticket for several people. Tap the number. |
| Already here | With the time, and who let them in |
| For another event, or another time | With its name and time. If that event is close enough, you can still tap **Let in anyway**. |
| Not paid yet | The registration is **Unconfirmed** in Enterprise. With a sales order, that is until the order is confirmed. The door doesn't look at invoices. |
| Cancelled | It was cancelled in Enterprise |
| We don't know this ticket | It isn't one of ours, or it was sold a second ago |
| No connection | The phone can't reach Community right now. Keep the ticket in front of the camera: it is checked again by itself. |

Events come over 60 days ahead. Guests can be let in from 12 hours before the start, and three days after the end the event leaves Community, together with its guests. In Enterprise everything stays. An event with time slots is on the page once for each time slot.

## 7. What Enterprise sees, and what it emails

In Enterprise, the guest is **Attended**, with the time. Who of your staff was at the door stays in Community. For a ticket for several people, Enterprise writes down each arrival but the last as a registration of its own, with "(copy)" behind the name and the time it was sent. That is how Odoo does it.

Marking somebody as arrived sends no email. What is set on the event under **Communication** still goes out as before: the confirmation, the reminders, and whatever you send afterwards. Somebody without a ticket has no address, so they get nothing. If the event has a mail "after each registration", Enterprise tries it for them too, and notes a failed email without an address.

## 8. When something gets lost

**No line to Enterprise:** the page says how many arrivals are still on the way. Just go on. They are kept, sent later, and tried again by themselves.

**No line from the phone to Community:** the page says so at the bottom. Names can still be looked up, but nobody can be let in until the connection is back. The page notices that by itself, and then also shows who came in through another door.

Staff Bridge > Queue shows everything that was sent. **Compare both sides** finds what was missed, in both directions. It also runs by itself every hour. If more than 20 guests are suddenly missing in Enterprise, they are kept in Community and the queue tells you, because that is more likely a missing right than a wish.

If both sides change the same guest before they have talked to each other, the door wins: whoever is inside is inside. Only cancelling is different. Somebody who is already inside and then gets their ticket cancelled in Enterprise, for example with a refund, isn't counted at the door any more. You still find them by name, with **Cancelled** next to it.

A guest who is **deleted** in Enterprise leaves the door with the next comparison, within an hour. Cancelling a registration works right away. If a whole event is deleted there while somebody is inside, it stays at the door until that arrival is taken back, or until a few days after its end. The queue says so once.

## If it doesn't work

- **No events:** are they within the next 60 days, and not cancelled? Then click **Compare both sides** and look into the queue.
- **"The bridge user may not do this":** step 2.
- **A new time slot is missing:** it comes with the first registration for it, or within an hour.
- **"The camera can't be used":** the address has to start with `https`, and the browser has to be allowed to use the camera.
- **The webhook gets a 404:** keep one database per Odoo server. With two, Odoo can't tell which one the address belongs to.
- **A chat window covers the guests:** OdooBot says hello to everybody who is new. Close it once.

## Take it off

Uninstall **Bridge: Door** under Apps, and delete the two automation rules in Enterprise. That removes events and guests from Community. Nothing changes in Enterprise.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_events --test-tags /bridge_events --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested with two connected Odoo 20 databases in Docker and real webhooks between them: one tap and taking it back, seen on a second phone and on the other side, a ticket for four, somebody without a ticket, time slots, the same ticket scanned four times at the same moment, eight phones that give away the last place at once, a sales order before and after it was confirmed, changes and deleting on the other side, no line to the other side for a while, a phone without a connection for a while (switched off in the browser), changes that no webhook told about, an event with 2,000 guests, and taking the package off. The camera was tested in Chromium, with a video of tickets in place of a camera.

Most of this was between two databases of Odoo **Community**, because Odoo's Events app is part of it. The door was then tried with a real Odoo 20 Enterprise on Odoo.sh as well, in both directions: letting in and taking it back, a ticket for four, four scans at once, somebody without a ticket, time slots, the same guest changed on both sides, deleting and cancelling, no line for a while, and changes that no webhook told about.

Not tested: real phones and their cameras, Odoo Online, other Odoo versions, and a real crowd. Several companies are only in the automatic tests.

What it doesn't have: payments at the door, printed badges, the answers to an event's questions, and phones that work without a connection to Community. If Enterprise sells the last place in the same second in which the door gives it away, Enterprise refuses the guest from the door, and the queue shows it.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your events, your door, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
