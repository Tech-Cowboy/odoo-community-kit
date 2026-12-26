# Projects and tasks, both ways

Plan your projects in Odoo Enterprise, and let the crew work through them in free Odoo Community, everybody with their own login. A task that is ticked off here is done there.

- Put the tag **Crew** on a project in Enterprise. A moment later it is in Community, with its stages, tasks, subtasks, tags and notes.
- The crew opens **My tasks**: one list with Late, Today, Next 7 days and Later, and a big circle to tick. It is made for a phone, and a tick can be taken back.
- Names, descriptions, stages, states, deadlines, people and notes go both ways. So do new tasks.
- Whoever only has a login in Community shows up in Enterprise as a tag with their name, right on the card.

![The office's board, and Owen's phone](projects-board.png)

This is our own code, written by Kavalo. It builds on the Project app of Odoo Community, and nothing in it comes from Odoo Enterprise. In these pictures, a second Community stands in for Enterprise.

## Why the crew shows up as tags

In Odoo, a task can only be given to somebody with a login.

| Who has a login | In Community | In Enterprise |
|---|---|---|
| On both sides, with the same email address | Assignee | Assignee |
| Only in Community | Assignee | A green tag with their name |
| Only in Enterprise | Named under **Also in Enterprise** | Assignee |

In Community, that email address has to be the **login**, the way the Staff Bridge makes it. The email address in somebody's preferences doesn't count, because everybody can change their own. It only counts for an administrator whose login is not an email address, such as `admin`.

We chose a tag and not a line in the description, because the board shows tags on every card, because you can search, filter and group by them, and because it works in both directions: put the tag `Owen Pryce` on a task in Enterprise, and it is on Owen's list.

This package never makes a user, an employee or a contact in Enterprise. Odoo's guide to light users ([linked with the shifts](shifts.md#why-nobody-is-put-on-the-shift-in-enterprise)) lists creating and managing project tasks among the things a light user can't do, so for the crew only the name goes over, as text. That is how this package works, not a promise about what you will pay: check your own contract, and ask Odoo if you are unsure. People who work in Enterprise still need their own user there.

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- The **Project** app in Odoo Enterprise 20.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_projects` | Projects, tasks and notes in both directions, and **My tasks** | `bridge_base`, `project` |

If you also use `timebar_project` from the [timeline](timebar.md), both share the same planned start.

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_projects --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database. If the Project app isn't in it yet, it is installed along with this.

## 2. Let the bridge into Project

In Enterprise: Settings > Users & Companies > Users > **Staff Bridge**. Set **Project** to **Administrator** and save. The API key stays the same.

It has to be Administrator, because the bridge makes the tags with the names, adds a stage when somebody makes one in Community, and has to see projects that only their team may see. It leaves projects without the tag alone.

If Odoo shows "Oops! Something went wrong" when you choose it, the right was **not** saved, even if the page looks like it afterwards. This is a fault in some builds of Odoo 20, for a user who is logged in somewhere, and you may just have done that to make the key. This way works: switch on the developer mode (Settings, at the bottom), open Settings > Users & Companies > **Groups**, look for **Project / Administrator** and open it. Under **Users**, click **Add a line**, choose Staff Bridge, and save.

## 3. Four automation rules

In Enterprise, open the list of automation rules: put `/odoo/automations` behind the address of your Odoo, like `https://mycompany.odoo.com/odoo/automations`. Click **New**, and make these four:

| Name | Model | Trigger | Apply on |
|---|---|---|---|
| Projects | Project | On create and edit | |
| Tasks | Task | On create and edit | |
| Deleted tasks | Task | On deletion | |
| Notes | Message | On create | **Related Document Model** contains `project.task`, and **Type** is equal to **Comment** |

All four get the same action: **Add an action**, then **Send Webhook Notification**. The URL is the webhook address. You find it in Community, under Settings > Staff Bridge. Leave the fields empty, and treat the address like a password.

Without the rule for notes everything else works, but notes from Enterprise take up to an hour.

## 4. Choose what the crew gets

In Enterprise, open Project. On the card of a project, click the three dots, then **Settings**. Under **Tags**, type `Crew`, create the tag, and save. A few seconds later, the project is in Community, under Project.

All open tasks come along, the finished ones that were changed in the last 30 days, and the notes at them. Nobody gets an email about that.

Should the tag have another name? In Community: Settings > Staff Bridge > Projects.

## 5. Let the crew in

In Community, everybody in the crew needs their own login, under Settings > Users & Companies > Users. They need no rights in Project: being on a task is enough to see it under **My tasks**, tick it off and write a note.

Tick **Starts on My tasks**, on the tab **Preferences** of the user, and they land on their list after logging in.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. Whoever doesn't have that company under **Allowed companies** doesn't see the projects from Enterprise.

## 6. Use it

| To do this | Do that |
|---|---|
| Plan a task | On either side, in the project, like any task. Give it a **deadline**, so that it lands under the right day. |
| Give it to somebody | In Community, under **Assignees**. In Enterprise the same, or with a tag, for somebody who only has a login in Community. The tag needs exactly the name of the user in Community. |
| Tick it off | **My tasks**, the circle. In Enterprise the task is done, in the stage **Done**, with a note that says who did it. |
| Take that back | **Take back**, next to it. Later you find it at the end of the list, under "done in the last 7 days". |
| Read more, write a note | Tap the name of the task |
| Write to the crew from Enterprise | At the task, with **Log note**. What you send to customers with **Send message** stays there. |
| Stop sharing a project | Take the tag off in Enterprise. The project stays in Community the way it is, but is **no longer linked**: nothing goes back and forth any more. Put the tag on again, and the two come together again. |
| Delete a task | On either side. On the other side it is archived and not deleted, because hours may be on it. |

<img src="projects-details.png" width="380" alt="What Owen sees when he taps a task: the description, the notes, and a field to write one">

In Enterprise, Owen's note is at the task, with his name:

![Owen's note at the task in Enterprise](projects-note.png)

**If both sides change something** before they have talked to each other, both changes count, as long as they are different things: a new deadline here and a new name there. If it is the same thing, Community wins.

**Stages** of a linked project are arranged in Enterprise: their names, their order, and which ones are folded. A stage that somebody makes in Community is made there too, as soon as a task is in it. If the stage for finished tasks has another name than **Done**, enter that in Community, under Settings > Staff Bridge > Projects. Empty the field, and finished tasks stay in the stage they are in.

**Repeating tasks:** the next one is made on the side where the task was set to repeat, and only there. The other side gets it like any new task.

**Private projects:** a project that only its team may see in Enterprise starts that way in Community too. All others are open to everybody with rights in Project. Customers can't see any of them in Community. After the first time, each side decides that on its own. Private to-dos and everybody's personal stages never leave their side.

A tag goes by the name, and in Odoo everybody can change their own name. If two people have the same one, the tag means the login that is older. So give a task that only one person may read to somebody with a login on both sides.

## 7. When something gets lost

Staff Bridge > Queue shows everything that went back and forth, and what came of it. What fails is tried again by itself, later each time. **Compare both sides** finds what was missed: everything that is open or was changed in the last 30 days, and the notes of the last 7 days. It also runs by itself every hour. If more than 20 tasks are suddenly missing in Enterprise, they are kept in Community and the queue tells you, because that is more likely a missing right than a wish.

While Community can't be reached, saving a task in Enterprise takes a few seconds longer.

## Who gets an email

Because of the bridge, Enterprise writes to nobody. Somebody who only has a login in Community gets Odoo's usual email from Community when a task is given to them, also when that happened in Enterprise. Notes send no emails to the other side. Customers are not carried over at all, so they hear from Enterprise only.

## What stays on its own side

Hours, milestones, activities, customers, which task waits for which, files in notes (their name is mentioned), and changes to a note that was sent already. That a task repeats in Enterprise is shown in Community, but can only be changed there. The planned start only goes along if tasks have one in your Enterprise.

## If it doesn't work

- **Nothing arrives:** is the tag on the project? Is Community reachable at the webhook address? Does **Compare both sides** bring it? Then one of the rules is missing.
- **403 in the queue:** the bridge user needs **Project: Administrator** in Enterprise.
- **A tag with a name doesn't put the task on somebody's list:** it has to be exactly the name of the user in Community, and that user has no login in Enterprise. Whoever has one is put on the task there as an assignee.
- **Somebody with two logins shows up as a tag:** the login in Community has to be an email address that they have in Enterprise.
- **The board doesn't move:** Odoo doesn't refresh a board that is open. Load the page again. And look at the filter **Open**: it hides finished tasks.
- **Everybody has a task "Welcome …!":** Odoo's To-do app makes that for every new user. Tick it off.
- **The webhook gets a 404:** keep one database per Odoo server. With two, Odoo can't tell which one the address belongs to.

## Take it off again

Take the tag off the projects and delete the four rules in Enterprise. In Community, open Apps, look for **Bridge: Projects**, and uninstall it. Projects, tasks and notes stay on both sides, also the tags with the names. What goes away in Community is the planned start (unless `timebar_project` is there too) and the memory of which task belongs to which.

## Try it without Enterprise

This makes an empty database, `nursery`, and fills it with a made-up garden center, so that you can look at **My tasks**. Do that on a copy of your server, after step 1, in the folder `odoo-staff-bridge`:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i bridge_projects --stop-after-init --http-port 8099'
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < ../odoo-community-kit/demo/projects.py
```

Log in to `nursery` as `admin`, password `admin`. Give Owen Pryce a password, under Settings > Users & Companies > Users, with **Change Password** in the menu next to his name. Then log in as `owen@juniperlane.example`.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_projects --test-tags /bridge_projects --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested with two databases of Odoo 20 Community in Docker, one of them in the role of Enterprise: it has the same Project app, answers the same calls and sends the same webhooks. In a real browser, on a computer and at the size of a phone: every step on this page, new tasks, changes, moving and deleting, people with and without a login on the other side, notes, a repeating task, a missed webhook, a phone without a signal, and somebody who lives in another time zone than the company. Also three people changing the same tasks on both sides at once for 45 seconds, a project with 300 tasks, and taking the package off again.

Also tested with a real Odoo 20 Enterprise on Odoo.sh: new tasks, changes and deleting from both sides, the planned start, notes, a repeating task, the same change on both sides, and a missed webhook.

Not tested: Odoo Online, other languages than English, pictures in descriptions, a server with several workers, and other Odoo versions. Several companies are only in the automatic tests.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your projects, your crew's own start page, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
