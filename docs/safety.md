# The safety net

Two databases that are kept in step will lose each other sometimes. A key expires, a server is down, a webhook gets lost, somebody unticks the wrong list. This package notices, tells a manager once, and doesn't remove a lot at once without asking.

- One page, **Staff Bridge > Health**, says in plain words if both sides are in step, and what to do if they aren't.
- When Enterprise refuses the key or can't be reached, changes wait. They don't use up their tries, and they go out as soon as it works again.
- If more than five people or records would be removed at once, those removals wait until somebody says yes.
- Two weeks before the API key runs out, the managers hear about it.
- It works for contacts, [shifts](shifts.md) and every other kind of record that a bridge package adds. Bookings and guests of events have a limit of their own.

![Removals that are held back](safety-held.png)

This is our own code, written by Kavalo. It isn't part of Odoo.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. This page and its messages are for every administrator of Employees, whatever their company.

## What the bridge already does, and what this adds

| | Staff Bridge alone | With the safety net |
|---|---|---|
| One change fails | Tried again, later each time, eight times | The same. If it gives up, the managers are told |
| Key refused, or no answer | Every waiting change fails by itself and uses up its tries | One question every ten minutes, no tries used up, everything goes out when it works again |
| Comparison every hour | Yes. If it can't reach Enterprise it fails, and Odoo switches off a job that fails for a week | Yes, and it doesn't fail, so it stays on. If one part can't be compared, the others still are, and the page says which one |
| "Compare both sides" with a wrong key | An error window | It says what is wrong |
| The same webhook twice, or late | Does no harm: the bridge reads how the record is now | The same |
| Many removals at once | More than 20 records found missing by the comparison are kept. Contacts: all archived | More than five, of any kind, wait for a yes |
| A contact changes again while its first change is being written | The second one may be missed until the next comparison | Both are done |
| Finished jobs | Stay forever | Go after 30 days, except what you left in Enterprise |

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- Nothing new in Enterprise.
- A backup, and a test database to try it in first.

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/bridge_base odoo-community-kit/addons/bridge_safety odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_safety --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database.

## 2. Choose how you want to hear about it

Everybody who is an administrator of **Employees** in Community gets the messages, in Odoo or by email. Each of them chooses that under their picture > **My Preferences** > **Notifications**. For email, Community needs an outgoing mail server.

## 3. Choose the limit

Settings > Staff Bridge > **Removals without a yes**. It starts at 5. With a small team, make it 2. With 0 it asks every time.

## 4. Use it

Open **Staff Bridge > Health**.

![Both sides are in step](safety-good.png)

| Button | What it does |
|---|---|
| Compare both sides | Reads both sides in full and puts what differs in the queue. What it found is listed on the page. |
| Check the connection | Asks Enterprise one question, and calls our own public address the way Enterprise does |
| Try again | For changes the bridge gave up on |
| It's right, remove them | For removals that are held back |

You get one message when something starts, and none until it is over:

- Enterprise refuses the API key
- Enterprise has not answered for half an hour
- Enterprise answers again
- Removals are held back
- The bridge gave up on a change
- The comparison could not finish, or left out a part
- The API key runs out within two weeks

![A key that is refused](safety-key.png)

## When removals are held back

Removing means that an employee is archived, a record is archived or deleted here, or a record is deleted or archived in Enterprise. What ends in an everyday way doesn't count, however many there are: a lead that is lost, an applicant who is refused, a follow-up that is done. Every removal waits a minute or two first, so that the bridge can count how many there are. A single one then goes by itself. While some are held, new ones join them, so the last few of a big mistake don't slip through.

- **It was a mistake?** Put it right where it happened, for example tick **Staff** again in Enterprise. Then compare. The list empties itself.
- **It was right?** Click **It's right, remove them**.
- **Deleted here, but it should stay in Enterprise?** Open the Queue and click **Leave it there**.

If you uninstall the safety net while something is held back, nothing is forgotten: it stays in the Queue under **Needs attention**, and **Try again** removes it.

## For your own bridge package

You don't have to do anything if your records have a `bridge_agreed` field, as employees and shifts do. While a job is looked at for the first time, archiving or deleting such a record stops the job, undoes what it did here, and counts it. The same goes for `unlink`, `action_archive`, and `write` with `active` set to false, through `_ask`. A job may be run a second time after that, so it has to be safe to repeat, as all bridge jobs should be.

It counts jobs, not records: a job that archives ten things is one removal. So give every record its own job.

Three things to know, all in `bridge_base/models/job.py`:

| If you want | Then |
|---|---|
| An everyday end that doesn't count, like a lead that is lost | Do it `with_context(bridge_ended=True)` |
| To hear about records that another package hears about too, like messages | Add your kind in `_hook_jobs` |
| Your records in the hourly comparison | Add a line in `_comparisons`: a name, and the method that puts what differs in the queue and returns how many that were. Raise an error if something can't be compared. It is told once, and the other parts go on |

## If it doesn't work

- **"A web page came instead":** the address of Enterprise in the settings leads to some website. It has to be the address you see when you work in Enterprise, without anything behind it.
- **"Our own public address does not answer":** is the tunnel or your web server running, and is the address in the settings still the right one? Some networks don't let a server call its own public address. Then this message is wrong, and "Last news from Enterprise" tells you more.
- **The same message after you made a second database on this server:** Odoo no longer knows which one a webhook is for, and answers "not found". Keep one database per server, or set `dbfilter` in the Odoo configuration.
- **No message arrived:** look at step 2. Without a mail server, choose "In Odoo".
- **The date of the key is missing:** the bridge user may have no key with an end date. With several keys, the page shows the one that runs out first.
- **A person stays for a while after you unticked them:** that is the minute or two that every removal waits.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_safety --test-tags /bridge_safety --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise. Run them on a copy of your server, not next to your real database. To look at the page without an Enterprise, there is `demo/bridge_safety.py`.

## What was tested, and what wasn't

Tested with two real databases, Odoo 20 Community in Docker and Odoo 20 Enterprise on Odoo.sh, with contacts: changes both ways, a wrong key, an address that doesn't answer, Community stopped while Enterprise changes, a missed webhook, the same webhook five times, the same change on both sides, one removal, seven at once that were put right, seven at once that were confirmed, and staff without rights.

Tested only with a stand-in: shifts, leads, applicants, removals in Enterprise, a part that can't be compared, the message about a key that runs out, the message after half an hour without an answer, and giving up after eight tries.

Not tested: email messages, Odoo Online, several companies, other Odoo versions, and thousands of records.

What it can't do: tell you that Community itself is down. Nothing on a stopped server can send a message, so use an outside monitor for that. A small number of wrong removals, below your limit, still goes through. An archived employee can be brought back by ticking **Staff** again.

## What is new

December 26, 2026: `bridge_base` and `bridge_safety` 20.0.1.1.0. How to update is on the [first page](../README.md#updating).

- **Security:** managers can press **Try again**, but not turn a job into another one, over Odoo's API.
- Uninstalling the safety net no longer forgets the removals that wait for a yes.
- 0 under **Removals without a yes** means 0. It worked like 5.
- An address that leads to a web page is said in plain words, and the queue waits.
- If one part can't be compared, the others still are. The page says which one it was.
- Archiving in Enterprise counts as a removal, too. What ends in an everyday way doesn't, such as a lead that is lost.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your records, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
