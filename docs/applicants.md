# Job applicants, both ways

People apply on your Odoo Enterprise website. Whoever hires works in free Odoo Community: reads the resume, writes notes, gives stars, moves people along, refuses and hires. The two sides keep each other up to date.

- Applicants show up in Community's Recruitment with their name, email, phone, LinkedIn, job, stage, stars, tags, notes and recruiter, and with their **resume as a real file**.
- What you change in Community goes back to Enterprise, and the other way around. That includes refusing, with the reason. Applicants you type in here go there too, with their files.
- Notes and messages are on both sides, and so are the answers of the applicant. **Every email to an applicant is sent by Enterprise**, once. Community doesn't write to them itself.
- **Hire** puts somebody on the staff list in Community. In Enterprise they stay a contact with the Staff checkbox. No employee record is made there.

![An applicant in Community, with the resume next to it](applicants-resume.png)

This is our own code, written by Kavalo. It uses the Recruitment app that is part of free Odoo Community, and adds the connection. It is not a product of Odoo.

## Before you start

Odoo's guide to light users, linked in [the instructions for shifts](shifts.md), describes who counts when somebody has no login. This package makes no employee in Enterprise and gives nobody a login there. That is how it works, not a promise about what you will pay: check your own contract, and ask Odoo if you are unsure. People who work in Enterprise still need their own user there.

Resumes are private. With this package a copy of them is in Community, too. Decide who may see it (step 5), and tell applicants what you do with their data if your law asks for that.

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- The **Recruitment** app in Odoo Enterprise 20, and **Online Jobs** if people should apply on your website.
- An outgoing mail server in Enterprise. Community needs none to write to applicants.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_applicants` | The applicants, their files and messages, the Hire button, and the two directions | `bridge_base`, Odoo's own Recruitment |

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_applicants --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database. The command also installs Recruitment there.

Applicants who were in Community before stay as they are. They don't go to Enterprise, and Community keeps writing to them.

## 2. Let the bridge work with applicants

In Enterprise: Settings > Users & Companies > Users > **Staff Bridge**.

1. Change the **name** to one that applicants may read, like the name of your company. The emails about stages and refusals are sent in the name of this user.
2. Look at its **email address**: it is below the login, or the same as the login. Applicants see it in those emails and answer to it, so take one that somebody reads. Without one, Enterprise can't send, and refusals wait in the queue with an error.
3. Under Human Resources, set **Recruitment** to **Officer: Manage all applicants**.
4. Save. The API key stays the same.

**Contact** is on **Creation** already, from the setup of the Staff Bridge. The bridge needs that when you hire. It needs no other right.

You can also give the job an **Application email** in Enterprise (Recruitment, the job, **Configure**). Then answers come back into the conversation, on both sides.

If Odoo shows "Oops! Something went wrong" when you choose the right, it was **not** saved, even if the page looks like it afterwards. This is a fault in some builds of Odoo 20, for a user who is logged in somewhere, and you may just have done that to make the key. It can also come up when you change the name: change it under Contacts then, at the contact of this user. For the right, this way works: switch on the developer mode (Settings, at the bottom), open Settings > Users & Companies > **Groups**, look for **Recruitment / Officer: Manage all applicants** and open it. Under **Users**, click **Add a line**, choose this user, and save.

## 3. Three automation rules

In Enterprise, turn on developer mode: open Settings, scroll all the way down, and click **Activate the developer mode**. Then open Settings > Technical > **Automation Rules** > New. Make three:

| | First rule | Second rule | Third rule |
|---|---|---|---|
| Name | Applicants | Deleted applicants | Messages about applicants |
| Model | Applicant | Applicant | Message |
| Trigger | On create and edit | On deletion | On create |
| Condition | none | none | see below |
| Action | Send Webhook Notification | Send Webhook Notification | Send Webhook Notification |
| URL | the webhook address | the same address | the same address |
| Fields | leave empty | leave empty | leave empty |

The webhook address is in Community, under Settings > Staff Bridge. Treat it like a password.

The third rule needs a condition, so that only messages about applicants count. Click **Edit Domain**, put this into the field **Code editor**, and click **Confirm**:

```python
[("model", "=", "hr.applicant")]
```

The rules send no names and no resumes, only which record it is about. The bridge then reads it with its own key.

## 4. Get the ones who are there already

In Community: Staff Bridge > **Compare both sides**. Everybody in Enterprise's Recruitment who isn't refused comes over, with their files and conversation. In our test, 200 people took about a minute.

Only some jobs? Settings > Staff Bridge > Job applicants > **Only these jobs**, for example `Delivery Driver, Plant Care Assistant`. Empty means all jobs. If you shorten the list later, the comparison removes the copies that no longer belong here. Enterprise keeps them.

## 5. Who may see them in Community

Settings > Users & Companies > Users. That is Odoo's own Recruitment right, this package doesn't change it:

| Recruitment | What they see |
|---|---|
| Officer: Manage all applicants | All applicants with their resumes. They can refuse and hire. |
| Interviewer | Only the applicants or jobs where they are entered as interviewer |
| No | Nothing. Resumes neither, not even with the link to the file. |

To open the new employee after hiring, somebody also needs **Employees** set to **Officer**.

Odoo puts a copy of the resume into every interview in the calendar, where all colleagues can open it. For applicants who are also in Enterprise, this package takes that copy out again. Enter whoever leads the interview under **Interviewers** on the applicant, and they can read it there. The meeting itself, with name, email and phone, can be seen in the calendar like any other. Set its privacy to **Private** if you don't want that.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. Whoever doesn't have that company under **Allowed companies** doesn't see the applicants from Enterprise. And if two of them hire for a job with the same name, only the applicants of that one travel.

## 6. Use it

| To do this | Do that |
|---|---|
| Read the resume | Recruitment > Applications > All Applications, and open somebody. The resume is next to the form. |
| Give stars, tags, notes | On the form, and save. |
| Move somebody along | Drag the card on the board, or click the stage in the form and save. |
| Write a note for colleagues | **Log note**. It shows up in Enterprise under your name. The applicant doesn't get it. |
| Write to the applicant | **Send message**. Enterprise sends it, under your name. |
| Invite to an interview | **No Meeting** at the top of the applicant, choose a time in the calendar, and save. Enterprise sends the invitation. |
| Say no | **Refuse**, choose the reason. Switch off **Send Email** if they shouldn't get one. |
| Hire | **Hire** |
| Add somebody yourself | New, on the board. They go to Enterprise with the file you attach. |
| Delete somebody | Where they came in. The other side follows. |

![Refusing in Community, while Enterprise sends the email](applicants-refuse.png)

Enterprise knows you by the email address that you log in with in Community. The one in your preferences doesn't count, because everybody can change their own. It only counts for an administrator whose login is not an email address, such as `admin`.

If both sides change the same thing before they have talked to each other, Community wins.

### Which emails applicants get

All of them come from Enterprise, with the texts that you have there:

| When | They get |
|---|---|
| Somebody applies, or you type them in here | The email of the first stage. In a new Odoo, "New" has one: "We received your application". |
| They reach another stage | The email of that stage, if it has one |
| You refuse them | The email that belongs to the reason. In a new Odoo every reason has one, also Duplicate and Spam, so switch it off for those. |
| You write to them, one or many | Your message, once each |
| You invite them, change the time, or call it off | The invitation, the new time, or that it's off |

The invitation says when and where. Its buttons and little icons come from your Community, because the meeting is there. If the public address of your Community lets nothing through but the webhook, as in the setup of the Staff Bridge, they don't work for people outside. Then ask them to answer the email.

Colleagues in Enterprise who follow an applicant get a copy of what is sent, as always in Odoo.

Not covered, and still sent by Community: text messages, surveys, emails from automation rules of your own, and meetings that you plan in the calendar without starting from the applicant.

### What happens when you hire

1. The applicant moves to the hired stage on both sides.
2. The bridge looks in Enterprise for a contact with this name and email, or makes one. It ticks **Staff** and fills in the job title.
3. The Staff Bridge brings that contact to Community as an employee, linked to the application.

![Hired, with the employee at the top](applicants-hired.png)

- **The employee arrives twice?** No. The Staff Bridge goes by the number of the contact, so a second message changes the same employee.
- **Somebody clicks Create Employee in Enterprise?** Then there is an employee record there, which this package tries to avoid. Nothing doubles in Community.
- **They were on your staff list already,** typed in by hand in Community? Then they are there twice, because the Staff Bridge can't know that it's the same person. Archive the one you typed in.
- **Hired by mistake?** Untick Staff on the contact in Enterprise, and move the applicant back. The employee is archived.

## 7. Deleting, when somebody asks for it

Delete the application in Enterprise. The copy in Community goes too, with the files, the conversation, and the name in the queue. If Community is down at that moment, the next comparison does it.

Two things stay, as always in Odoo, and you delete them yourself: the **contact** with name, email and phone, on both sides, and a **meeting** in the calendar. For the contact in Community you need Odoo's free Contacts app.

People who applied in Enterprise can't be deleted in Community, so that nobody thinks they are gone while the original is still there. Somebody you typed in here can be deleted here. A file, too, is deleted where it came from.

## 8. When something gets lost

Staff Bridge > Queue shows everything that was sent. What fails is tried again by itself, later each time. **Compare both sides** finds what was missed, and it also runs by itself every hour. For messages it looks back 30 days.

If more than 20 applicants are suddenly missing in Enterprise, they are kept here and a line on top of the queue asks you, because that is more likely a missing right than a wish. If it was a wish, press **Try again**.

## What doesn't travel

- Degree, salary, source, skills, interviewers, planned activities, and meetings. Of a meeting, only the emails go there, without the calendar file.
- Talent pools. Somebody you add to a pool in Community is a separate copy that Enterprise doesn't know, and Community writes to that one.
- Later corrections of a note, or deleting it.
- Files over 20 MB.
- A file that somebody adds in Enterprise without changing anything else comes with the next change or message, at the latest with the hourly comparison.
- A recruiter whom the other side doesn't know by name. Each side then keeps its own.
- People who were refused or archived before you connected the two.

Jobs, stages, tags and reasons go by their name and are made when missing. Give a job the same name on both sides.

## If it doesn't work

- **Nothing arrives:** is the job in **Only these jobs**? Is Community reachable at the webhook address?
- **Applicants arrive, messages don't:** look at the condition of the third rule.
- **"Enterprise said 403" in the queue:** the bridge user in Enterprise isn't a Recruitment officer. Give it that right (step 2), then press **Try again**. If the line ends in `hr.recruitment.stage`, you made a new stage in Community, and Odoo lets only Recruitment administrators add stages. Add it in Enterprise yourself, with the same name, and press **Try again**.
- **"Enterprise said 401":** the API key of the bridge user is wrong or has expired.
- **"please configure the sender's email address" in the queue:** the bridge user in Enterprise has no email address. Enter one (step 2), then press **Try again**.
- **The applicant got no email:** does the reason or stage have one in Enterprise (Recruitment > Configuration)? Was it sent (Settings > Technical > Emails)?
- **No Hire button:** you need Recruitment: Officer, and the applicant has to be one that is also in Enterprise. For the others there is Odoo's own **Create Employee**.
- **The webhook gets a 404:** keep one database per Odoo server. With two, Odoo can't tell which one the address belongs to.

## Take it off again

In Enterprise, delete the three rules and set Recruitment to **No** for the bridge user. In Community, open Apps, remove the filter, find **Bridge: Job applicants**, and uninstall it. The copies stay as ordinary applicants with their files. From then on, Community writes to them itself, so look at the emails of its stages and reasons first.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_applicants --test-tags /bridge_applicants --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database.

To look around without an Enterprise, `demo/applicants.py` fills an empty database with a made-up garden center that is hiring. The first lines of the file say how.

## What was tested, and what wasn't

Tested with two running databases that talk to each other through their API and webhooks, most of it in a browser. Both were Odoo 20 **Community**, and the second one played Enterprise. An application on the website with a resume, stars, tags, notes and stages in both directions, an email that went out once and the answer to it, an interview that was planned, moved and called off, refusing with a reason, hiring, an employee that somebody makes in Enterprise as well, deleting, a change that was missed while Community was down, 200 applicants at once, an interviewer and a cashier who must not see everybody, a wrong key, a missing right, uninstalling, and a phone. The automatic tests add an Enterprise that doesn't answer, both sides changing the same thing, a try that broke off halfway, 25 applicants missing at once, and a resume that is really a web page.

Also tested with a real Odoo 20 Enterprise on Odoo.sh: an application through the form on the website with a resume, notes, stages, an interview, refusing, hiring, deleting, the same change on both sides, a wrong key, and a missed change. No email left that database, because it had no mail server, and the applicant's answer was put in by hand.

Not tested: a real mailbox, Odoo Online, other languages, other Odoo versions, and Enterprise's own apps that also touch applicants or their files. Several companies are only in the automatic tests. Try it with made-up people first.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your jobs, your stages, your emails, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
