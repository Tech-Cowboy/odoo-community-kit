# Notices that people confirm

"The back gate stays locked this week." You tell twelve people, and on Thursday the gate is open, because somebody didn't know.

With this, you write it once, in free Odoo 20 Community. Everybody gets it at the top of Odoo, by email or as a text, and taps **I've read this**. You see who hasn't yet.

- **You write it:** a title, a few lines, a picture or a PDF, for everybody, for departments or for some people, and until when. Before you send it, you see how it looks on a phone, how many people it reaches, and whom nothing reaches.
- **They read it:** a line at the top of every page in Odoo, until they have confirmed. It covers nothing. The email has one button. A text only goes to people who said yes to texts.
- **No login needed:** drivers, helpers and part-time staff get a link to a small page with this one notice, and nothing else.
- **You see who is missing:** 9 of 12, who and when, and one button that reminds the other three. Or it reminds them by itself.
- **It can change:** everybody is asked again, it says "This changed", and what people had confirmed before is kept.

![Who has read it, and who is missing](notices-gate.png)

This is our own code, written by Kavalo. It isn't part of Odoo, and it isn't a copy of one of Odoo's apps.

## A button, not a signature

A confirmation means: somebody had this notice in front of them and pressed the button, with their login or with the link that belongs to them. That is right for a gate, a closed road, or new opening hours.

It doesn't mean that they agreed to something. If people have to agree, for example to safety rules, use the papers to sign in [Reviews, papers and expenses](hr-tools.md): there they type their full name, and the paper keeps a fingerprint of the text.

And don't put a password or an alarm code into a notice. It is sent by email, and whoever has the link can read it.

## What you need

- Odoo 20 Community. **Employees** and Odoo's own text messages (**SMS gateway**) are installed with it if they are missing.
- Everybody who should get notices as an employee. With a login if they use Odoo, otherwise a work email address is enough.
- For emails: an outgoing mail server in Odoo.
- For emails and texts: an Odoo with a real address, one that a phone can open. On `localhost`, the links only work on that computer. The page of a new notice warns you about it.
- For texts: Odoo's text messages or Twilio, with money on it. **In the US, a business number has to be registered** with the phone companies before texts from it get through. That is done with your SMS service, not here.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `staff_notices` | **Notices**: write, send, confirm, remind, change, and the small page for people without a login | Employees, SMS gateway |

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy `addons/staff_notices` into your addons folder, restart Odoo, and go on with the next step. `nursery` is then the name of your own database.

## 2. Install

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i staff_notices --stop-after-init --http-port 8099'
docker compose restart odoo
```

Or do it on the screen: turn on developer mode, choose **Apps > Update Apps List**, and search for **Notices**.

## 3. Fill in the made-up company (optional)

Only for an empty test database. It stops if there are employees already.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/notices.py
```

You get thirteen people and five notices: one that is running, one that was changed, one that is over, one that is planned, and a draft. To look at it as one of them, give them a password: **Settings > Users & Companies > Users**, open Dana Whitlock, click the three dots next to her name, and choose **Change Password**. Odoo asks for your own password first.

## 4. The settings, and who may write

**Settings > Employees**, at the bottom, under **Notices**:

1. **At the top of every page:** on. Switch it off if you don't want the line. Notices are then only under **Notices > For you**, and in the emails.
2. **Notices as texts:** off. **Practice** does everything except send. **Send texts** is the real thing, and every text costs money: Odoo charges you for it, or Twilio if you have connected that. What one costs depends on the country, so look it up there first.
3. **The hours for texts:** 8 to 20 o'clock at first. A text that would go out later waits until the next morning. What counts is the clock of the person, or else of the company. If the notice is over before the morning, the text never goes out. The page tells you so before you send it.

With several companies, each has its own settings.

**Whoever may manage employees writes notices.** **Settings > Users & Companies > Users**, open the person, and under **Employees** choose **Officer: Manage all employees** or **Administrator**.

Some rights of other apps bring this one along, without saying so: **Officer: Manage all requests** and **Administrator** under **Time Off**, and **Administrator** under **Timesheets**. Whoever has one of them can write to everybody too, with texts that cost money. So look who has them before you switch texts on.

**Everybody else** needs no rights, the role **Light** is enough. But their login has to be linked to their employee: **Employees**, open the person, tab **Settings**, field **User**.

## 5. Use it

![Writing a notice: how it looks on a phone, and whom it reaches](notices-write.png)

If you write notices:

| To do this | Do that |
|---|---|
| Tell everybody something | **Notices > New**: title, text, maybe a picture or a PDF, then **Send it to … people** |
| Tell only some | **For: Departments** or **Some people**. A department includes those inside of it. |
| Send it tomorrow | Choose a day and an hour in **From**. It goes out by itself. |
| Try it out | **For: Some people**, and choose yourself. Otherwise you don't get your own notices. |
| See who is missing | Open the notice. The numbers move while you watch. |
| Let it remind them by itself | **Remind whoever is missing: Every day**, every two days or every week. You can change it while the notice runs. It uses the same ways as the notice, never goes out at night, and stops after five reminders: then they need a word from you. Texts cost money each time. |
| Remind them right now | **Remind them**. Only those who are missing get it, and nobody more often than every four hours. An email or text that didn't get out doesn't count. |
| See how somebody confirmed | Under **Have read it**: in Odoo, or with the link, and to which address that link was sent |
| Change it | **Change the words**, write, **Send the change**. Until then, people keep seeing the old words. Afterwards everybody is asked again. |
| Look up an old wording | At the bottom of the notice, under **Versions**: the words, and who had confirmed them |
| Let it run longer, or shorter | **It counts until**, at the bottom of the notice |
| Bring one back that is over, or that you took down | Choose a later end under **It counts until**. It is back at the top of Odoo for whoever is missing, and **the links they already have work again**. They get no new email by themselves, only with **Remind them**. |
| End it now | **Take it down**. Nobody is asked any more, and the links stop working, as long as you don't choose a later end. The list of who has read it stays. |
| Stop a link that got into the wrong hands | **Stop link** at the end of the person's line, while the notice runs. That link never works again. The next reminder brings them a new one. |

If you read them:

| To do this | Do that |
|---|---|
| Confirm | **Read it** at the top of the page, then **I've read this**. Or the button in the email. |
| Read it later | **Later**. It stays at the top. |
| Look something up | **Notices > For you**: everything you got, with the day you confirmed it. If a notice was changed after that, what you had confirmed says **Old words**, and the new ones stand there as well. |
| Get notices as texts | **Notices > Notices as texts**, type your number, **Yes, send me texts**. It shows the number once more, large. If every digit is right: **Yes, this is my phone** |
| Get no more texts | The same place, **No more texts**. Or the last line on the page behind the link in the text. |

![In Odoo on a phone, and the small page for somebody without a login](notices-phone.png)

**Somebody new** gets every notice that still counts for them, within the hour, without you doing anything. Somebody who has left isn't missing any more: archive them, as usual in Odoo, and what they had confirmed stays. If you delete an employee, that goes with them.

**Somebody who gets a login, or another one,** is asked once more about the notices that still run, and says yes to texts again on their own. What was over by then stays as it was.

**Another language:** if you have more than one in Odoo, click the small language code next to the title or the text, and write it in the other one too. Everybody gets their own. The buttons and the words around it are in English so far.

## Texts

A text only goes out if three things are true: the company has switched it on, the notice says **Also as a text**, and the person has said yes. A phone number in the employee file is no yes.

- People with a login say yes themselves, and nobody can do that for them, managers neither. The yes belongs to that login. If they get another one, it is gone.
- **The number is not checked with a code.** Whoever types a wrong one sends their texts to a stranger, and the link in them confirms in their name. That's why the number is shown once more before the yes is saved. To be sure, send only this person a short notice as a text, and ask whether it came.
- The yes is for one number. For another one, it has to be said again, in the same place. A new phone number in the employee file changes nothing there.
- People without a login, or with one that is switched off, tell you. Ask them, then **Employees**, open the person, tab **Settings**, **Ask them, and write it down**. Your name and the day are kept with it.

The text itself is short: your company, the title and the link. The words of the notice aren't in it, because a text shows on a locked phone. Before you send it, the page says how many texts it will be. A long title can make two out of one.

With Odoo's own text service, people can't answer a text, so writing STOP doesn't reach you. They stop it on the page behind the link, in Odoo, or by telling you. We didn't test what other services do with it.

If the text service reports later that a text never arrived, for example because the number is a landline, that shows next to the name. We only tried this with made-up reports.

## The link for people without a login

- It is long and random (22 characters, 128 bits), and there is one for every person and notice. Nobody can guess it.
- Whoever has it can read this one notice, confirm it as this person, and end this person's texts. Nothing else. So the email asks them not to pass it on, and no page for managers shows it. An administrator can find it, see below.
- **But managers decide where it goes.** Whoever manages employees can write an address of their own into somebody's file, get the link, and confirm in that person's name. Nothing here prevents that. It shows, though: once somebody has confirmed with the link, every address it was sent to stands next to their name.
- **Opening it confirms nothing.** Some mail programs open every link by themselves to check it. Only the button counts.
- When the notice is over, was taken down, or the person has left, the page is gone. It says the same as for a link that never existed. If the notice runs again, or the person is back, so is the page.
- It isn't for search engines, it loads nothing from other servers, and it sets no cookie of its own.

## Who can see what

| | The person | Managers |
|---|---|---|
| The words of a notice | those they were asked to read | all of them |
| Drafts and planned ones | never | all of them |
| Who has read it, and how | only their own line | everybody's. They can't change any, but another login asks again (see step 5) |
| Their phone number and their yes to texts | their own | everybody's, and they can only write down a yes for people who can't log in |
| The key in the link | in their own email or text | not shown, but they decide which address it goes to |

**In Odoo, everybody confirms only for themselves,** also over the API, and an administrator can't do it for them either. What counts is the login in the employee's file. Whoever puts another login there can confirm with it, but the list names it: "In Odoo, as …" shows up whenever it wasn't the login that is in the file today. And when the right login is back, the person is asked again, as long as the notice runs. A confirmed notice can't be deleted, only taken down.

**An administrator can find links.** They are in Odoo's technical lists: in an email until it has gone out, and in a text also after it was sent, until the service says that it arrived, or for half a year. And Odoo's log on the server has the full address of every small page that somebody opens or confirms. With such a link, one can confirm as that person while the notice runs. An administrator can also give somebody a new password. And none of this holds against somebody who runs the server and can read the database.

A picture is made smaller and drawn anew, so that a photo doesn't tell everybody where it was taken. A PDF is sent as it is.

## If it doesn't work

- **The line at the top doesn't show up for somebody:** their login isn't linked to an employee (see step 4), the employee belongs to another company than the notice, or the setting is off.
- **"Nothing reaches …":** no login that works, no email address, no yes to texts. Tell them yourself. Or add a work email address, and press **Remind them**: they get it right away.
- **"The text has to wait until …, and the notice is over by then":** choose a later end under **It counts until**. Then the text still goes out in the morning.
- **The link in an email starts with `localhost`, or with an old address:** Odoo uses the address at which an administrator logged in last. Log out, open the right address, and log in there as administrator.
- **The link says "Not Found", for everybody:** there is more than one database on this server, and Odoo doesn't know which one the link is for. Keep one database per server. Or tell Odoo which one it is: in `docker-compose.yml`, add `--db-filter=^nursery$$` to the `command` of `odoo`, and run `docker compose up -d`.
- **"The email didn't get out: …" next to a name:** what stands after it comes from your mail server. If it is so for everybody, look at **Settings > General Settings**, outgoing mail servers.
- **Emails and texts don't go out at all:** the job **Notices: give them out, and send the emails and texts** does it, once an hour and right after you send something. With developer mode on, **Settings > Technical > Scheduled Actions** shows whether it runs.
- **"They were told less than 4 hours ago":** so that nobody gets a reminder every ten minutes. Whom nothing has reached, you can remind at any time.
- **An email went out, and they say it never came:** the list only knows whether your mail server took it. An email that comes back later isn't noticed here.
- **"This picture can't be used here":** take a photo, or save it as JPG or PNG.
- **You can't delete a notice:** somebody has confirmed it. Take it down instead.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i staff_notices --test-tags /staff_notices --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, set up with the commands on this page: every right in the table above, as staff, as manager and as administrator, on the screen and over the API. Everything in step 5 in Chromium, on a computer and at phone size. The same button pressed twelve times at the same moment. A second database on the same server. Taking it off again. And 300 made-up people: sending took less than two seconds, and the emails and texts were ready a few seconds later. Emails were written by Odoo and looked at, but caught on the test computer.

Emails and texts that don't get out were tried with a stand-in for the mail server and for the text service, and so were the reports about texts that never arrive.

Texts at night, the two nights when the clocks change, two companies and two languages are in the automatic tests. Those pass on the first build of Odoo 20 and on that of December 15, 2026. What the video shows was played in the browser on both.

Not tested: real text messages, a real mail server and real mail programs like Outlook or Gmail, real phones, other browsers, a server that runs with `workers`, and other Odoo versions.

**New since January 2027:** a notice can remind whoever is missing by itself. If you installed Notices before, update it (see the front page, "Updating"). Nothing changes for the notices you have.

What it doesn't have: answers and comments below a notice, messages on a locked phone other than texts, and more than one picture.

## Take it off again

**Apps**, remove the filter, search for **Notices**, click its three dots, and choose **Uninstall…**. That removes the module **and everything in it**: all notices, who has read them, and who said yes to texts. Make a backup first. The links in emails and texts stop working. Emails and texts about notices that still wait in Odoo's own lists are cancelled, so that nobody gets a link that leads nowhere. Odoo's own text messages stay installed. If you don't use them, uninstall **SMS gateway** too.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your notices, your rules, in the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
