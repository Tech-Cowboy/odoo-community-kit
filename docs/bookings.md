# Bookings, both ways

Customers book in Odoo Enterprise. Your staff see who is coming in free Odoo Community, and mark each one: arrived, or no-show. That goes back to Enterprise.

- Appointments from Enterprise show up in Community, with the customer, the time, the number of people and the place. A new time or a cancellation follows by itself.
- You choose which kinds of appointments come over, and whether the phone number, the email and the answers come along.
- Staff check people in with their own Community login, on a phone or a computer. In Enterprise the booking then says Checked-In or No Show.
- Who looks after a booking, and a note for the staff, stay in Community.

![Who is coming today](bookings-check-in.png)

This is our own code, written by Kavalo. It isn't Odoo's Appointments app, which is part of Odoo Enterprise, and it isn't a copy of it. Customers still book in Enterprise.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. Whoever doesn't have that company under **Allowed companies** doesn't see the bookings.

## Why no staff member is on the booking in Enterprise

[Odoo's guide to light users](https://www.odoo.com/documentation/20.0/applications/general/users/light_users.html) lists what can make somebody without a login count as a light user. "Planning shifts and schedules" is on that list. Appointments isn't named there, but the list says "include", so don't read it as complete.

So the bridge puts nobody from your staff on a booking over there: not as organizer, not as attendee, not as resource. It writes one field, the status. That is how this package works, not a promise about what you will pay: check your own contract, and ask Odoo if you are unsure. People who work in Enterprise still need their own user there.

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- The **Appointments** app in Odoo Enterprise 20.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_bookings` | The bookings, checking in, and the two directions | `bridge_base` |

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_bookings --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database.

## 2. Two automation rules

A booking is a calendar event. In Enterprise, open **Calendar**, then Studio > **Automations** > New. Make two:

| | First rule | Second rule |
|---|---|---|
| Name | Bookings | Deleted bookings |
| Trigger | On create and edit | On deletion |
| Action | Send Webhook Notification | Send Webhook Notification |
| URL | the webhook address | the same address |
| Fields | leave empty | leave empty |

The webhook address is in Community, under Settings > Staff Bridge. Treat it like a password.

The rules run for every calendar event, also for ordinary meetings. Community gets their number, looks, and leaves them alone. If that is too much for you, set **Apply on** to events where Appointment is set.

## 3. What the bridge user can read

The bridge user needs no extra rights for this. It is an ordinary internal user, and these are the rights Odoo 20 gave ours:

| In Enterprise | Read | Change |
|---|---|---|
| Calendar events of the whole company | yes | yes |
| Private events | only that somebody is busy, and when | no |
| Answers people gave when they booked | yes, even those of a private booking | no |
| Kinds of appointments | the published ones, those booked by resource, and those with no user | no |
| Contacts | yes | yes, that's what the Staff Bridge itself needs |

That is more than this package uses. The package only asks for the kinds you switch on, writes only the status, and leaves private bookings alone. But whoever has the API key can do all of it, so keep the key safe.

## 4. Choose what staff may see

In Community, open **Bookings > Kinds** and click **Get the list from Enterprise**. Everything is off at first, because a job interview is an appointment as well.

| Switch | What comes over |
|---|---|
| Show | Customer, time, people, place, status |
| Contact | Also the phone number and email of whoever booked |
| Answers | Also what they filled in. Think twice if you ask about health or anything personal: all your staff can read it. |

What is off isn't asked for. If you switch something off later, it is removed from Community right away, and with **Show** also the staff notes on those bookings.

![Choosing the kinds](bookings-kinds.png)

## 5. Use it

| To do this | Do that |
|---|---|
| See who comes today | Bookings > Check-in |
| Somebody is here | **Arrived**. In Enterprise: Checked-In. |
| Somebody didn't come | **No-show**. The same there. |
| Take it back | **Undo**. It goes back to what it was, in Enterprise too: Booked, or Request if it wasn't confirmed yet. |
| Say who looks after it | A manager (Employees: Officer) opens the booking and fills in **Looked after by** |
| See the week | Bookings > All bookings |
| Move or cancel a booking | In Enterprise. Cancelling can mean an email or a refund, so it is not offered here. |

Marking works from the day of the booking on, not before. The day is that of whoever is looking, by the time zone in their preferences.

![The same bookings in Enterprise](bookings-enterprise.png)

If both sides mark a booking before they have talked to each other, Community wins. A cancelled booking stays cancelled, whatever was marked here.

The bridge sends no emails and no texts. If your kind of appointment has a feedback email in Enterprise, that is still sent by Enterprise, by its own rules.

Bookings are removed from Community 90 days after they are over, so that customers' phone numbers don't pile up there. Enterprise still has them. The number is `KEEP`, at the top of `models/booking.py`.

## 6. When something gets lost

Staff Bridge > Queue shows everything that was sent. What fails is tried again by itself, later each time. **Compare both sides** finds what was missed, from 2 days back to 60 days ahead, and puts it in the queue. It also runs by itself every hour. If more than 20 bookings are suddenly missing in Enterprise, they are kept in Community and the queue tells you.

While Community can't be reached, saving a calendar event in Enterprise takes longer, and so may booking on your web page.

## If it doesn't work

- **Nothing arrives:** is the kind switched on under Bookings > Kinds? Is the event private? Is Community reachable at the webhook address?
- **A kind is missing from the list:** the bridge user can't see every unpublished kind. It shows up as soon as there is one booking of it. Get the list again.
- **The webhook gets a 404:** keep one database per Odoo server. With two, Odoo can't tell which one the address belongs to.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_bookings --test-tags /bridge_bookings --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database.

To look at the pages without an Enterprise, run `demo/bookings.py` in a test database.

## What was tested, and what wasn't

Tested with two real databases, Odoo 20 Community in Docker and Odoo 20 Enterprise on Odoo.sh: new bookings, also from the public web page, moving, cancelling (also by the customer) and deleting, marks from both sides, the same booking marked on both sides, a cancelled booking marked in Community, a wrong API key, a missed webhook, private events, and staff without the right to change things.

Tested only with a stand-in for Enterprise: Undo on a booking that wasn't confirmed yet, and several companies.

Not tested: Odoo Online, appointments that have to be paid first, all-day and repeating events, a kind booked by user instead of by resource, other Odoo versions, and hundreds of bookings a day.

What it doesn't have: messages to staff about new bookings, and arrivals for each person of a group. A booking for three people is marked as one.

## What is new

December 26, 2026: `bridge_base` 20.0.1.1.0 and `bridge_bookings` 20.0.1.0.1. How to update is on the [first page](../README.md#updating).

- **Security:** only the bridge itself says which booking in Enterprise belongs to one in Community. Before, a manager could have pointed it at another calendar event, over Odoo's API.
- **Security:** with several companies in one database, the bookings are only shown to people of the company that has the bridge.
- **Undo** goes back to what the booking was. Before, it made "Expected" of a booking that nobody had confirmed yet, in Enterprise too.
- If one part of the bridge can't be compared, the others still are. A short interruption no longer uses up the tries.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your bookings, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
