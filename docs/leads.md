# Leads, both ways

Leads come in at Odoo Enterprise, from your website or by email. The people who follow up on them work in free Odoo Community. Both sides show the same.

- A new lead in Enterprise shows up in the CRM app in Community, with name, company, email, phone, what the customer wrote, stage, tags and expected revenue.
- Whoever takes it in Community writes notes, plans the next call and **answers the customer**. Enterprise sends that answer, once, from the company's address.
- What the customer writes back lands at the lead on both sides.
- Moving a lead on, winning it, losing it with a reason: change it on either side, and the other one follows. Leads made in Community go to Enterprise.
- **Call today** shows on the phone who is waiting, with a button that calls.

![A lead in Community, with the whole conversation](leads-community.png)

This is our own code, written by Kavalo. It adds to the free CRM app of Odoo Community and talks to your Enterprise through Odoo's own API. Nothing in it comes from Odoo Enterprise, and nothing gets installed there.

## Who has the lead

If somebody has a login on both sides with the same email address, they have the lead on both sides. In Community, that address has to be the **login**, the way the Staff Bridge makes it. The email address in somebody's preferences doesn't count, because everybody can change their own. It only counts for an administrator whose login is not an email address, such as `admin`.

Somebody who only has a login in Community can have a lead too. Enterprise doesn't know them as a user, so there the lead has no salesperson. It gets a tag instead, **Staff: Owen Pryce**, that everybody sees on the card and on the lead, and can search for. It also works the other way: put that tag on a lead in Enterprise, and Owen has it, unless two people in Community have that name.

And if somebody has a lead in Enterprise who has no login in Community, it says so there: **With Nora Fields in Enterprise**. Give Nora a login in Community with the same email address, and within an hour the lead is theirs on both sides.

![The same lead on the other side](leads-enterprise.png)



That is how this package works, not a promise about what you will pay: check your own contract, and ask Odoo if you are unsure. People who work in Enterprise still need their own user there.

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- The **CRM** app in Odoo Enterprise 20, and outgoing email that works there.
- A backup, and a test database to try it in first. Use made-up customers with your own email address, because answers are really sent.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_leads` | The leads, the conversation, the follow-ups, and **Call today** | `bridge_base`, `crm` |

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_leads --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database. If it doesn't have the CRM app yet, it gets installed along with this.

People need the right to use CRM in Community: Settings > Users & Companies > Users, open somebody, and set **Sales**.

| Right | Which leads they see |
|---|---|
| User: Own Documents Only | Their own, those that nobody has on either side, and those that they follow, for example because a follow-up there is theirs |
| User: All Documents | Everybody's, also those of people who only work in Enterprise |

## 2. Let the bridge read and write leads

In Enterprise: Settings > Users & Companies > Users > **Staff Bridge**. Set **Sales** to **User: All Documents** and save. **Contact** stays on **Creation**. The API key stays the same.

If Odoo shows "Oops! Something went wrong" when you choose it, the right was **not** saved, even if the page looks like it afterwards. This is a fault in some builds of Odoo 20, for a user who is logged in somewhere, and you may just have done that to make the key. This way works: switch on the developer mode (Settings, at the bottom), open Settings > Users & Companies > **Groups**, look for **Sales / User: All Documents** and open it. Under **Users**, click **Add a line**, choose Staff Bridge, and save.

With **Administrator** instead, stages, sales teams and lost reasons that somebody makes in Community are also made in Enterprise. Without it, the lead tells you that Enterprise doesn't have that stage, and everything else still travels.

## 3. The automation rules

In Enterprise, open `/odoo/automations` behind your address, for example `https://mycompany.odoo.com/odoo/automations`. That is the list of all automation rules. **New**, and make these:

| Name | Model | Trigger | Apply on |
|---|---|---|---|
| Leads | Lead (`crm.lead`) | On create and edit | all |
| Deleted leads | Lead (`crm.lead`) | On deletion | all |
| Messages at leads | Message (`mail.message`) | On create and edit | **Add condition**: Related Document Model, `crm.lead` |
| Follow-ups | Activity (`mail.activity`) | On create and edit | all |
| Follow-ups taken off | Activity (`mail.activity`) | On deletion | all |

Each one gets the same action: **Add an action** > **Send Webhook Notification**, with the webhook address as URL, and the fields left empty. Typing the technical name into **Model** finds the right one.

The webhook address is in Community, under Settings > Staff Bridge. Treat it like a password.

The last two are for follow-ups. Without them, a follow-up from Enterprise arrives with the hourly comparison instead of right away.

## 4. Say which leads travel

In Community: Settings > **Staff Bridge** > **Leads**. Until you choose, nothing travels.

- **All leads**, or
- **Only leads of these sales teams**. Write the names the way Enterprise has them, separated by commas. Starting with one team is a good idea. A lead that has no sales team, as those from a website form may, doesn't travel then.

Whoever sees a lead here reads all of it: what the customer wrote, the internal notes from Enterprise, the expected revenue. If you have rules of your own in Enterprise about who may see which lead, they don't come along. So choose only teams whose leads the people here may read, and give **All Documents** only to those who may read everybody's.

Then **Save and bring them over**. The message says how many open leads there are, and **which address your customers get answers from**. If that isn't the right one, change the email of your company in Enterprise before anybody answers.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. Whoever doesn't have that company under **Allowed companies** doesn't see the leads from Enterprise. Leads that belong to another company here stay here.

Leads that are already won, lost or archived stay in Enterprise. If your Community has open leads of its own, they go to Enterprise with the same click, so archive the ones that shouldn't.

## 5. Use it

| To do this | Do that |
|---|---|
| Find new leads | CRM > Sales > My Pipeline. Take off the filter **My Opportunities**, or choose the filter **Nobody yet, on either side** |
| Take a lead | Open it, choose yourself as **Salesperson**, save |
| Write down what they said | **Log note**. In Enterprise it is a note too, with your name |
| Answer the customer | **Send message**. The customer is suggested; look at who gets it before you send. |
| Plan the next step | **Activity**: a line and a date |
| See who to call today | CRM > Sales > **Call today**. The button calls. The small phone next to it opens the list: the check mark there is for done, with a line about what they said |
| Move it on, win it, lose it | As always in Odoo, on either side |
| Hand a lead to somebody in Community, from Enterprise | Put the tag `Staff: Owen Pryce` on it, with the name as it is on their login |
| Plan a call for them, from Enterprise | Make an activity for nobody, with the name in front: `Owen Pryce: Ask which day suits them` |

![Call today, on the phone](leads-phone.png)

When a customer writes back, whoever has the lead and has no login in Enterprise gets an email from Community that says so. The answer belongs at the lead, not in a reply to that email. For this notice, Community needs an outgoing mail server. Without one, they see the answer when they look.

## 6. Good to know

- **Moving a lead can send emails.** If Enterprise has rules on stages, for example an email to the customer when a lead is won, then moving it in Community sets them off too. Look at your rules first.
- **From a lead, Community doesn't email the customer itself.** Followers, templates and rules in Community that would do it are stopped, so nobody gets a second copy. Writing to many leads at once isn't possible here either. Do that in Enterprise. The calendar and text messages (SMS) are not stopped: whoever invites a customer to a meeting in Community sends that invitation from Community.
- **Stages, teams, tags and reasons go by their name.** If one is missing in Community, it is made. The same name should mean the same on both sides, above all for "won".
- **Automatic assignment:** Enterprise may give leads without a salesperson to its own people. If you use that, leave out those with a tag that starts with "Staff:".
- **Odoo's paid lead enrichment** is left to Enterprise. Community doesn't look up leads that travel, so nobody pays for the same one twice.
- **Files** up to 10 MB travel, both ways. Of a bigger one only the name does. An answer with more than 10 MB of files isn't accepted, so nobody thinks that it was sent.
- **A lead that is deleted in Enterprise** is archived in Community, with a note. If it was merged with another one there, its conversation moves along. A lead that is deleted in Community is archived in Enterprise.
- If both sides change the same thing before they have talked to each other, Community wins.
- Not carried over: closing notes, meetings, quotations, addresses, and changes to a message that was already sent. Lines like "Stage changed" are written by each side for itself.

## 7. When something gets lost

If something that was written here hasn't arrived, the lead says so in a yellow line at the top, also when it was an answer to a customer. Staff Bridge > **Queue** shows everything that was sent. What fails is tried again by itself, later each time, and there is a **Try again** button.

**Compare both sides** finds what was missed: all open leads, closed ones of the last 60 days, and messages of the last 14 days. It also runs by itself every hour. If more than 20 leads are suddenly missing in Enterprise, they are kept in Community and the queue tells you, because that is more likely a missing right than a wish.

While Community can't be reached, saving a lead in Enterprise can take a few seconds longer. A new lead sets off several webhooks, so before you import many leads into Enterprise, switch the rules off (archive them), and use **Compare both sides** afterwards.

## If it doesn't work

- **Nothing arrives:** is **Which leads travel** set? Is the lead in one of your sales teams? Is Community reachable at the webhook address?
- **The queue says 403:** the bridge user may not do that. Look at step 2.
- **The answer arrived in Enterprise, but the customer got nothing:** Enterprise sends it, so look at the email there. A red envelope at the message means that it couldn't be sent.
- **An answer from the customer isn't at the lead:** it has to reach Enterprise first. Replies need the incoming email of your Enterprise.
- **Somebody doesn't see a lead:** with **Own Documents Only** they see their own and those that nobody has. If somebody in Enterprise has it, add them as a follower, or give them **All Documents**.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_leads --test-tags /bridge_leads --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database.

To try it with people and leads, there is `demo/leads.py`, for an empty test database. How to run it is in its first lines.

## What was tested, and what wasn't

Tested with two real databases on Odoo 20 **Community**, one of them playing Enterprise, with real webhooks and a real browser: a new lead, taking it, a note, an answer that went out exactly once and from the company's address, the customer's reply, moving on, winning, losing with a reason, handing over with the tag, follow-ups, and the phone. Without a browser, on the same two: merged and deleted leads, files, a missing right, and each side switched off for a while. 300 leads that came in at once arrived too. The automatic tests also cover the same thing changed on both sides, a stage that nobody may make in Enterprise, who sees a lead of somebody who only works in Enterprise, and a wrong webhook address.

Also tested with a real Odoo 20 Enterprise on Odoo.sh: leads both ways, an answer that makes exactly one email there, the customer's reply, winning, losing, follow-ups, deleted leads, the same change on both sides, a wrong key, and a missed webhook. No email left that database, because it had no mail server.

Not tested: Odoo Online, a real mail server and real customers' mail programs, other languages than English, thousands of leads, and other Odoo versions. Several companies are only in the automatic tests.

## Take it off

Choose **No leads** and save. Nothing travels any more, and both sides keep what they have. To remove the package, uninstall **Bridge: Leads** under Apps (take off the filter **Apps** to find it). The leads stay in Community, but nothing remembers which one belongs to which in Enterprise, or who has it there. Those then look as if nobody had them, so everybody with a Sales right sees them. The filter **With somebody in Enterprise** finds them before that. If you ever install it again, archive the old ones in Community first, or all the open ones are made a second time, on both sides. Delete the five rules in Enterprise, too.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your leads, your stages and your people, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
