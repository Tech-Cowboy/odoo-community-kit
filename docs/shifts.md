# Shifts, both ways

Plan what you need in Odoo Enterprise, and put people on it in free Odoo Community. The two sides keep each other up to date.

- A published **open shift** in Enterprise shows up in Community, with its role, time and note.
- You put people on it in Community. Their names go back as text, at the start of the note: `[Owen Pryce] Water everything`.
- Change a time or a note on either side, and the other one follows. Shifts can also be made in Community.
- Staff see the schedule with their own Community login, and can sign up for shifts that you open for them.

![The schedule in Community](shifts-schedule.png)

This is our own code, written by Kavalo. It isn't Odoo's Planning app, which is part of Odoo Enterprise, and it isn't a copy of it.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with: employees who come over are made there. Whoever doesn't have that company under **Allowed companies** doesn't see the shifts, and can't plan in the [week schedule](week.md) while the bridge is installed.

## Why nobody is put on the shift in Enterprise

[Odoo's guide to light users](https://www.odoo.com/documentation/20.0/applications/general/users/light_users.html) lists planning shifts among the things that can make somebody without a login count as a light user, so here the shift in Enterprise stays open and only carries the name as text. That is how this package works, not a promise about what you will pay: check your own contract, and ask Odoo if you are unsure. People who work in Enterprise still need their own user there.

The Attendances app is on the same list. That is why this kit has no package that writes clock-ins into Enterprise.

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- The **Planning** app in Odoo Enterprise 20.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_shifts` | The shifts, signing up, and the two directions | `bridge_base` |
| `timebar_shifts` | The schedule as a [timeline](timebar.md), one row per person | `bridge_shifts`, `web_timebar` |

Without `timebar_shifts` you get a calendar and a list.

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i timebar_shifts --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database.

## 2. Let the bridge plan

In Enterprise: Settings > Users & Companies > Users > **Staff Bridge**. Set **Planning** to **Administrator** and save. The API key stays the same.

If Odoo shows "Oops! Something went wrong" when you choose it, the right was **not** saved, even if the page looks like it afterwards. This is a fault in some builds of Odoo 20, for a user who is logged in somewhere, and you may just have done that to make the key. This way works: switch on the developer mode (Settings, at the bottom), open Settings > Users & Companies > **Groups**, look for **Planning / Administrator** and open it. Under **Users**, click **Add a line**, choose Staff Bridge, and save.

## 3. Two automation rules

In Enterprise, open Planning, then Studio > **Automations** > New. Make two:

| | First rule | Second rule |
|---|---|---|
| Name | Shifts | Deleted shifts |
| Trigger | On create and edit | On deletion |
| Action | Send Webhook Notification | Send Webhook Notification |
| URL | the webhook address | the same address |
| Fields | leave empty | leave empty |

The webhook address is in Community, under Settings > Staff Bridge. Treat it like a password.

## 4. Use it

| To do this | Do that |
|---|---|
| Ask for somebody | In Enterprise, make a shift, leave **Resources** empty, and **publish** it. Drafts stay there. |
| Put somebody on it | In Community, Shifts > Schedule: drag it from **Nobody yet** to a person |
| Need two people | Open the shift in Community and raise **People needed**. The note then says `[Owen Pryce, 1 open]`. |
| Let staff choose | Tick **Staff may sign up**. They find **I'll take it** under Shifts > Coming up. |
| Take it back | Staff can give back what they took themselves, not what a manager gave them |
| Delete a shift | Where it was made. The other side follows. |

![What staff see](shifts-coming-up.png)

![The name in Enterprise](shifts-enterprise.png)

The names in square brackets at the start belong to the bridge. If you change them in Enterprise, they are put back. Brackets of your own, like `[Bring keys] Lock up at ten`, are part of the note. If both sides change the same thing before they have talked to each other, Community wins.

If a shift in Enterprise is given to somebody there, it leaves Community, because then it is no longer open. When it is open again, it comes back.

If somebody leaves and you archive them, their shifts need somebody again.

## 5. When something gets lost

Staff Bridge > Queue shows everything that was sent. What fails is tried again by itself, later each time. **Compare both sides** finds what was missed, 60 days ahead, and puts it in the queue. It also runs by itself every hour. If more than 20 shifts are suddenly missing in Enterprise, they are kept in Community and the queue tells you, because that is more likely a missing right than a wish.

While Community can't be reached, saving a shift in Enterprise takes a few seconds longer.

## If it doesn't work

- **Nothing arrives:** is the shift published, and is **Resources** empty? Is Community reachable at the webhook address?
- **The webhook gets a 404:** keep one database per Odoo server. With two, Odoo can't tell which one the address belongs to.
- **An employee's email and phone are gone after they got a login:** update `staff_bridge` to 20.0.1.0.1 or later. Before that version, a new login without them emptied both.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i timebar_shifts --test-tags /bridge_shifts --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested with two real databases, Odoo 20 Community in Docker and Odoo 20 Enterprise on Odoo.sh: new shifts, changes and deleting from both sides, names as text, two people taking the last spot at the same moment, changes while the bridge is sending, a wrong API key, and a missed webhook.

The changes of December 26, 2026 were tested between two databases of Odoo Community, one of which played Enterprise. Several companies were tested without Enterprise.

Not tested: Odoo Online, repeating shifts, other Odoo versions, and hundreds of shifts a day.

What it doesn't have: messages to staff about new or changed shifts. For that, there is [Texts to your staff](texts.md).

## What is new

December 26, 2026: `bridge_base` and `bridge_shifts` 20.0.1.1.0, `week_schedule_bridge` 20.0.1.0.1. How to update is on the [first page](../README.md#updating).

- **Security:** only the bridge itself says which shift in Enterprise belongs to one in Community. Before, a manager could have pointed it at another shift, over Odoo's API.
- **Security:** with several companies in one database, the shifts are only shown to people of the company that has the bridge.
- A shift that is deleted and added again is no longer lost. Together with the [safety net](safety.md), both the old and the new one disappeared.
- A shift made in Community comes back when somebody in Enterprise had it for a while and gave it up again.
- A coming shift of somebody who was archived counts as open. The shifts they worked stay theirs.
- Words in square brackets that you write at the start of a note are kept. They were taken for names, and dropped on both sides.
- A role with `%` or `_` in its name is no longer mixed up with another one.
- If one part of the bridge can't be compared, the others still are. A short interruption no longer uses up the tries.
- In the [week schedule](week.md), nobody signs up for two shifts at the same time any more, or for one while they are off. The usual week of another company stays out of your Enterprise. Uninstalling the bridge leaves the week schedule in working order.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your shifts, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
