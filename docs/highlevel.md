# GoHighLevel and Odoo's CRM, the same on both sides

Leads come in at GoHighLevel, from a form, an ad or a text. A moment later they are in Odoo's free CRM: same pipeline, same step, same contact. Whoever works in Odoo moves them on, wins or loses them, writes a note or plans a call, and GoHighLevel shows the same. It takes one key, and no third service in between.

![The pipeline from GoHighLevel in Odoo](highlevel-pipeline.png)

This is our own code, written by Kavalo. **It is not made, approved or endorsed by GoHighLevel.** HighLevel and GoHighLevel are trademarks of their owner, and what you pay them for your account stays between you and them.

## What travels

| | From GoHighLevel to Odoo | From Odoo to GoHighLevel |
|---|---|---|
| A new lead | with its contact, day and source | with its contact. Somebody who is there already is found by email, or by phone and name |
| Name, step, worth | yes | yes |
| Pipelines and their steps | each becomes a sales team with its own steps | no, they are made in GoHighLevel |
| Won, lost with a reason, given up | yes. Given up is archived in Odoo | yes. A reason that GoHighLevel doesn't have is added there |
| Who has it | if somebody in Odoo logs in with the same address | the same way round |
| Contact, company, email, phone | yes, as long as no customer is chosen at the lead. See [Whose contact it is](#whose-contact-it-is) | yes, for the same person |
| Notes | yes, with who wrote it and when | yes, also when they are changed later |
| Follow-ups | tasks become activities at the lead | the same way round. Done is done on both sides |
| Deleted | archived in Odoo | given up there, so somebody can bring it back |

**What stays where it is:** texts, emails and calls to customers, appointments, tags, custom fields, files, and leads in Odoo that nobody has made an opportunity yet. A file at a note in Odoo is named in GoHighLevel, not copied. A note that is deleted on one side stays on the other.

## Which side writes to customers

**GoHighLevel does, and only if you told it to.** The bridge itself never sends an email or a text to a customer. Your team gets no message from it either, not even when it brings over hundreds of leads. There is one exception: when it needs help, it writes to whoever connected it, once. If that person has left, it writes to the other administrators.

But a workflow in GoHighLevel can't tell who moved a lead. If one of yours sends a text when a lead gets to **Quote sent**, it does that too when somebody moves it there in Odoo. That may be just what you want. Look through your workflows before you start.

**Your own automation rules in Odoo** can write to customers too, for example a thank-you email for every new lead. That is meant for a lead that comes in today, not for three hundred that come over from GoHighLevel, some of them years old. So these rules rest for everything old: for what a pipeline brings when you choose it, also when you choose it again after a while or connect again after **Disconnect**, and for leads that were made there before that, like closed ones that you want later. For everything that happens afterwards they run, once for each change. Somebody who gets a thank-you when a lead is won gets one, also if the lead is won in GoHighLevel. What such a rule sets at a lead, for example the salesperson, goes to GoHighLevel too.

One thing to look at: every pipeline from GoHighLevel has its own step **Won** in Odoo. A rule with the trigger **Stage is set to** knows one step only, so a rule that waits for the **Won** you had before never sees a lead that is won in these pipelines. Let it go by the field **Won/Lost** instead, with the value **Won**. Then it sees them all.

Rules that go by the clock, like "three days after the last change", can't rest: Odoo runs them later, by itself. The preview names them. If one of them writes to customers, change it or switch it off before you start: in developer mode, **Settings > Technical > Automation Rules**.

What other modules do with new leads, or a scheduled action that somebody wrote for you, the bridge can't know. One of them comes with Odoo's CRM: **Lead Enrichment** looks up company data for new leads at a paid service of Odoo. If you don't want that for all the leads that come over, set it to **Enrich leads on demand only** first, under **CRM > Configuration > Settings**.

## What you need

- Odoo 20 Community with the **CRM** app. It is installed with it if it is missing.
- A sub-account in GoHighLevel, and a login there that may make private integrations.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `crm_highlevel` | Everything on this page | CRM |

It doesn't need the Staff Bridge, and nothing from Odoo Enterprise.

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy the module `crm_highlevel` from `addons` into your addons folder, restart Odoo, and go on with the next step. `nursery` is then the name of your own database.

## 2. Install

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i crm_highlevel --stop-after-init --http-port 8099'
docker compose restart odoo
```

Or do it on the screen: turn on developer mode, choose **Apps > Update Apps List**, and search for **GoHighLevel**.

## 3. Fill in the made-up company (optional)

Only for an empty test database. It stops if there are leads already.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/highlevel.py
```

You get a garden center with three people and three leads of its own.

## 4. Make a key in GoHighLevel

1. Open the sub-account, not the agency. A key of an agency doesn't work here.
2. Go to **Settings > Private Integrations** and choose **Create new integration**. If it isn't in the menu, look under **Settings > Labs**.
3. **Basic info:** give it a name, for example Odoo.
4. **Scopes:** that is what they call what a key may do. Type each of these nine into **Select scopes**, and tick the line that has exactly this behind the dash:

| For | Type this | What stands before the dash |
|---|---|---|
| Leads | `opportunities.readonly` | View Opportunities |
| | `opportunities.write` | Edit Opportunities |
| Contacts | `contacts.readonly` | View Contacts |
| | `contacts.write` | Edit Contacts |
| Notes | `notes.readonly` | notesreadonly |
| | `notes.write` | noteswrite, and not "Edit Field Services Notes", which comes up too |
| Follow-ups | `locations/tasks.readonly` | View Tasks |
| Who has a lead | `users.readonly` | View Users |
| Name and time zone | `locations.readonly` | View Locations |

5. Press **Create** and copy the key. GoHighLevel shows it only once.

Treat the key like a password: whoever has it can read and change your leads and contacts there.

**To change the scopes later,** open the integration, then the three dots, **Edit**, **Next**, **Scopes**, and **Update**. The key stays the same.

## 5. Connect

In Odoo, as administrator: **CRM > Configuration > GoHighLevel**.

1. **Paste the key** and press **Connect**. Odoo tries every permission without changing anything. If one is missing, the list marks it. Add it in GoHighLevel, as in step 4, and press **Try again**. The key stays the same.
2. **Choose the pipelines.** Each becomes a sales team with the same steps. Two pipelines can both have a step called "New lead". Teams, steps and leads that you have already stay as they are.
3. **Show what would happen.** It counts how many leads would come, and nothing is written yet, neither here nor there.
4. **Start.**

![What would happen](highlevel-preview.png)

**Leads that are in both already** are linked instead of coming twice, but only if exactly one open lead in Odoo is surely the same person: the same name, and the same email or phone. An email alone isn't enough if the names differ, because a family can share one. Only if one side has no name at all, the same email or phone will do, as long as nothing else differs. Then what stands in Odoo stays, each side gets what it lacks, and the lead moves to the pipeline and step it has in GoHighLevel. Where both have something else, both keep it, and the lead says what GoHighLevel has. If more than one fits, or it could be somebody else, nothing is linked: it comes as a new lead, and you decide. The preview says how many of each, with their names. This is done in the first look after you chose a pipeline.

**People** are matched by the address that they log in with, not by the email in their profile, because everybody can change that one. If somebody has no login in Odoo, the lead comes without a salesperson and says who has it in GoHighLevel.

**Salespeople who may see only their own leads** can't choose a pipeline at the top of CRM until they are members of its team. Add them under **CRM > Configuration > Sales Teams**. The bridge doesn't do that by itself, because in Odoo somebody is in one team at a time unless you allow more, and would leave the one they are in. Without it, they find their leads under **All Teams**.

## 6. Use it

Open **CRM**, and choose the pipeline at the top. The rest is Odoo's CRM as always.

| To do this | Do that |
|---|---|
| Move a lead | Drag it to the next step. GoHighLevel has it a few seconds later |
| Win or lose it | **Won** or **Lost** in the lead. The reason goes along |
| Give it up | The three dots, **Archive** |
| Write a note | **Log note** in the lead |
| Plan a call | **Activity** in the lead. It is a task in GoHighLevel, at noon in the time zone of your account, because Odoo has no time for it |
| Say that it is done | **Done** at the activity |
| Send a new lead there | Make it in one of these pipelines, with an email or phone. That's all. If GoHighLevel knows this person already, by the same name and email or phone, the lead gets what is known there, for example the company |
| Move a lead from another team there | Under **Extra Info** in the lead, choose the sales team |
| See somebody's texts and emails | **Open in GoHighLevel** at the top of the lead |

The line at the top of every lead says how it is: in step, on its way, paused, or what went wrong.

**"In step with GoHighLevel, except what is different there: phone …":** the lead belongs to somebody who was there already, with another phone number. Nobody can know which one is right, so both stay. Correct it on the side where it is wrong, and the other one follows. If it says **contact** and another name, the email belongs to somebody else there. Then see [Whose contact it is](#whose-contact-it-is).

![How it goes](highlevel-page.png)

**CRM > Configuration > GoHighLevel** shows how it goes: the last look, what waits, and what travelled. **Look now** looks right away. **Pause** stops both directions, and **Go on** catches up on everything that changed in the meantime.

## Whose contact it is

Nobody's contact is written over with somebody else's details. Before Odoo writes anything to a contact there, it has to be sure that this is the person at the lead: the same name, and the same email or phone. Another name speaks against it, whatever else is the same. In doubt nothing is written over on either side, everything else at the lead goes along, and the lead says so.

- **A corrected name, email or phone at a lead** goes to the contact in GoHighLevel, once both sides have meant the same person.
- **A new lead with an email that belongs to somebody else there,** because of a typo or because two people share one: GoHighLevel takes an email only once, so the lead hangs at the contact that has it. Neither side gets anything of the other. If it was a typo, correct it at the lead. The contact stays as it is, and the lead tells you how to go on. If it is one person with two names, give both sides the same name.
- **A lead that GoHighLevel refused,** because this contact has one in the pipeline already: if the email was wrong, correct it, and the lead goes to the right contact by itself.
- **Another customer at a lead** doesn't go there. The contact there stays as it was, everything else goes along, and the lead says that both sides have somebody else now. HighLevel's API can't give an opportunity another contact, so that takes a person: make a new lead for the new customer. Or choose the other contact at the opportunity in GoHighLevel, if your account lets you, and the lead follows.
- **Another contact at an opportunity in GoHighLevel:** the lead belongs to that one from then on. If a customer is chosen at the lead in Odoo, that one stays, and the lead says so if it is somebody else. None of the old one's details go to the new one.
- **A customer in Odoo** is never changed from outside, because that record may be on invoices, or have a login. If the email changes in GoHighLevel, the lead in Odoo says so, and you decide. A lead without a chosen customer simply takes the new email.
- **Two contacts that are merged in GoHighLevel:** the lead belongs to the one that is left, with its notes and follow-ups.

## How quickly

- **From Odoo to GoHighLevel:** at once, usually within a few seconds.
- **From GoHighLevel to Odoo:** every 5 minutes. You can set 1 to 1440 minutes on the page. GoHighLevel's own lists are one or two seconds behind. So if you change something there and click **Look now** at once, it can take one more look.
- **At once in this direction too,** if your Odoo has an address on the internet that begins with `https`: in GoHighLevel, make a workflow with the triggers **Opportunity created** and **Opportunity changed** and the action **Webhook**, and paste the address from the box **Look at once**. Take the plain **Webhook**, not **Custom webhook** with the crown, which costs extra. Odoo takes nothing from the call except that it is time to look. Whoever finds the address can make Odoo look, once in 30 seconds at most, and nothing else. You can make a new one at any time.

**What it costs in calls:** GoHighLevel allows 100 calls in 10 seconds and 200,000 a day, for all private integrations of a sub-account together. One look takes 6 calls: pipelines, reasons, people, leads, notes and follow-ups. For large accounts it is one more for every further 500 leads, 200 contacts, and 100 open tasks. With 5 minutes that is about 1,700 a day. A lead that is changed in Odoo takes 2 or 3, a new one 2 to 4, a note or a follow-up 1. The page shows the last count.

## When both sides change something

For each lead, Odoo remembers what both sides last agreed on, one by one: the step, the worth, the phone number. So only what changed travels, and if Dana changes the worth in Odoo while Sam moves it on in GoHighLevel, both stay.

**If both change the same thing between two looks, Odoo wins.**

**If a lot changes at once, it stops and asks.** More than 40 leads that changed on one side, or three out of ten that are missing in GoHighLevel, is rarely what somebody wanted. An administrator gets one message, and the page has two buttons: go on, or not. For changes made in Odoo, **No, take it back** gives these leads what they still have in GoHighLevel.

**If GoHighLevel doesn't answer, nothing is lost.** What waits is tried again after a few minutes, later once an hour, and at once when somebody clicks **Look now**. If it takes longer than two hours, or the key isn't accepted any more, whoever connected it gets one message, or the other administrators if that person has left.

**A copy of your database doesn't write into GoHighLevel.** The copy forgets the key by itself, if you duplicate the database in Odoo's database manager, restore a backup there as a copy, or neutralize it. A copy that you make with the tools of PostgreSQL can't be told from the original. Neutralize it before you start it.

## Who can see what

- Leads in Odoo follow Odoo's own rights. Whoever sees only their own documents sees only their own leads from GoHighLevel, plus those that nobody has, as always.
- A note goes to the other side for everybody who can open the lead or the contact there. If something is only for Odoo, don't write it as a note at such a lead.
- Only administrators open the page, and nobody can read the key there again, not on the screen, not in an export, and not over the API. It isn't written to the log. It is in the database, so whoever runs the server can find it, and it is in every backup.
- A customer's own record in Odoo keeps its email, whatever GoHighLevel says. Odoo sends new passwords to it.

## If it doesn't work

- **"GoHighLevel does not accept the key":** it was copied only in part, deleted, or belongs to an agency. Make a new one, step 4.
- **"One permission is still missing":** the list marks it. Add it in GoHighLevel, as at the end of step 4, and press **Try again**.
- **"This account has no pipeline yet":** make one in GoHighLevel under **Opportunities > Pipelines** first. **Settings > Opportunities & Pipelines** leads there too.
- **"This contact has an opportunity in this pipeline already":** your account allows one for each contact. In the new account we tried, it was so from the start. In its settings this is called **Duplicate opportunities**, or **Allow Multiple Opportunities per Contact** under **Objects > Opportunities**. The same contact in another pipeline is no problem.
- **"Another contact in GoHighLevel has this email or phone number already":** if two contacts there are the same person, merge them: **Contacts**, select both, **More > Merge**. That can't be undone. Then **Try again**, and the lead follows the one that is left. If they are two people who share a number, take it away from one of them.
- **"The customer here is …, in GoHighLevel it is …":** somebody chose another customer at the lead, or the email belongs to somebody else there. If they are one person, give both the same name and email. If not, see [Whose contact it is](#whose-contact-it-is).
- **"GoHighLevel has no step …":** somebody added this step in Odoo. Steps are made in GoHighLevel, so move the lead to one of those. Everything else at the lead goes along anyway.
- **Somebody can't choose a pipeline in CRM:** they may see only their own leads, and aren't a member of its team. See step 5.
- **"… has no login in GoHighLevel, so the owner there stays":** the salesperson in Odoo and the user in GoHighLevel, under **Settings > Users**, need the same address. Taking the owner away in Odoo changes nothing there either.
- **A lead isn't in Odoo:** is its pipeline chosen? Was it closed before you started, and you wanted open ones only? Did somebody delete it in Odoo? Then it stays away until it is open again there.
- **A follow-up is on another day:** a task late at night belongs to the day in the time zone of your GoHighLevel account, not to that of your computer.
- **The button opens the wrong address:** an agency can have its own name for GoHighLevel. Put that address into **Address of GoHighLevel** on the page.
- **Nothing happens at all:** Odoo's scheduled jobs have to run. In developer mode: **Settings > Technical > Scheduled Actions**, "GoHighLevel: send what waits, look what is new".

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i crm_highlevel,base_automation --test-tags /crm_highlevel --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database. `base_automation` is Odoo's own module for automation rules. Without it, the tests about them are skipped. No test calls GoHighLevel: a made-up account in `addons/crm_highlevel/tests/account.py` answers instead, the way HighLevel's documentation says and a real account did.

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, with the commands on this page: everything in the tables above, both ways, in more than a hundred automatic tests and in Chromium on a computer and at phone size. When GoHighLevel is down, slow or says there were too many calls. When an answer gets lost on the way. When both sides change the same. When somebody chooses another customer, types an email that belongs to somebody else, or merges two contacts. With automation rules that write to customers, counted email by email. Many at once, with 620 made-up leads. Who may do what. All of that **against a made-up account that answers the way HighLevel's documentation of December 2026 says, not against GoHighLevel itself.**

**On a real GoHighLevel account,** with made-up people, an earlier version was tried by hand on December 31, 2026: the key and its nine scopes, the first look, new leads both ways, a web form, steps, amounts, won, lost, notes, follow-ups, and deleted leads. It went both ways. What that showed has been corrected since, and the corrections ran against the made-up account only.

**New since January 2027:** with thousands of leads, a look at GoHighLevel took longer and longer, 12 seconds with 5,000 and minutes with more. Now it is about a second with 10,000, without the time that GoHighLevel itself needs. If you installed it before, update it (see the front page, "Updating").

Not tested: the workflow with the webhook, deleting the integration, and merged contacts on a real account, thousands of leads in it, whether its screens let you choose another contact at an opportunity, several sub-accounts in one Odoo (it connects one), several companies on the screen, other languages, a real phone, and other Odoo versions. GoHighLevel changes its software often. So try it with made-up people in an extra sub-account first.

## Take it off again

1. On the page: **Disconnect**. Odoo forgets the key, and nothing travels any more. If you connect the same account again later, everything goes on where it stopped. What happened in the meantime is old then, so no automation rule runs for it. And there is one exception: notes that somebody wrote in Odoo while nothing was connected stay in Odoo.
2. In GoHighLevel: **Settings > Private Integrations**, delete the integration.
3. **Apps**, remove the filter, search for **GoHighLevel**, click the three dots, and choose **Uninstall…**.

Your leads, their notes and follow-ups stay in Odoo, and so do the sales teams and their steps. In GoHighLevel nothing changes. If you install it again later, it doesn't know any more which leads belong together. It makes new sales teams then, links the leads that are clear, and brings the others a second time.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. HighLevel and GoHighLevel are trademarks of their owner. Kavalo is independent and not affiliated with either of them. Neither has checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your pipelines, your fields, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
