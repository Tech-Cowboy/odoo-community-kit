# Texts to your staff

Write a short message in free Odoo Community, and it goes out as a text through the SMS service your Odoo Enterprise already has. For each person you see whether it went, and why not.

- Enterprise gets a phone number and the words, nothing else. No contact, no employee.
- Everybody is asked first. Without their own yes, nobody gets a text.
- Before each text, the bridge looks at the list of blocked numbers in Enterprise.
- Texts that can wait don't go out at night.
- It starts in **practice mode**: everything works, but nothing is really sent until you say so.

![What went out, and what didn't](texts-list.png)

Made-up people and practice texts. The "No credit" answer was put in by hand, because nothing was really sent.

This is our own code, written by Kavalo. It isn't Odoo's SMS Marketing app or a copy of it.

**More than one company in your database?** The bridge belongs to one of them, the one the database started with. Managers who don't have that company under **Allowed companies** can't write texts, and don't see what went out.

## Before you start: two things about texts

- **People have to agree.** This package asks each person and keeps the date of their yes. It is a tool, not legal advice. Check the rules where you are.
- **In the US, a business number has to be registered** with the phone companies before texts from it get through. That is done with your SMS service, not here. [Odoo's page about Twilio](https://www.odoo.com/documentation/20.0/applications/marketing/sms_marketing/twilio.html) says that only you can do it, not Odoo.

Texts cost money. The price comes from your SMS service, see [Odoo's page about prices](https://www.odoo.com/documentation/20.0/applications/marketing/sms_marketing/pricing_and_faq.html).

## What you need

- The [Staff Bridge](https://github.com/Tech-Cowboy/odoo-staff-bridge), set up and working. It has its own video and instructions.
- Odoo Enterprise 20 with an SMS service that works there. For practice you don't need one.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `bridge_base` | Lets the Staff Bridge carry more than contacts. Nothing to see. | `staff_bridge` |
| `bridge_texts` | The texts, everybody's yes or no, and the two directions | `bridge_base` |
| `texts_shifts` | If you like: a text for a new, changed or cancelled [shift](shifts.md) | `bridge_texts`, `bridge_shifts` |

## 1. Add the package

With both folders next to each other:

```bash
cp -r odoo-community-kit/addons/* odoo-staff-bridge/addons/
cd odoo-staff-bridge
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -i bridge_texts --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff` is the name of your Community database. For the texts about shifts, write `-i texts_shifts` instead.

## 2. Let the bridge hand over texts

In Enterprise, only administrators may make texts. Don't make the bridge an administrator: its key is on your staff server. Give it two small rights instead.

1. In Enterprise, open **Settings**, scroll to the bottom and click **Activate the developer mode**.
2. **Users & Companies > Groups > New**. Name it `Staff Bridge: texts`.
3. Tab **Users**: add the user **Staff Bridge**.
4. Tab **Access Rights**, **Add a line**, twice:

| | First line | Second line |
|---|---|---|
| Name | Its own texts | The STOP list |
| Model | Outgoing SMS | Phone Blacklist |
| Ticked | Create, Read | Read |
| Domain | `[('create_uid', '=', user.id)]` | leave empty |

The domain means: the bridge sees the texts it made itself, and no others. Save.

## 3. Two automation rules

Still in Enterprise: **Settings > Technical > Automation Rules > New**. Make two:

| | First rule | Second rule |
|---|---|---|
| Name | Texts | STOP list |
| Model | Outgoing SMS | Phone Blacklist |
| Trigger | On create and edit | On create and edit |
| Action | Send Webhook Notification | Send Webhook Notification |
| URL | the webhook address | the same address |

The webhook address is in Community, under Settings > Staff Bridge. Treat it like a password. The rules only make the news faster. Without them, Community finds out within the hour.

## 4. Settings

In Community: **Settings > Staff Bridge > Text messages**.

- **Really send texts** is off at the start. That is practice mode. Leave it off until everything looks right.
- **Quiet hours:** texts go out from 8 to 20 o'clock, unless you change it.
- **Time zone of the company:** look at it once. A new Odoo company is on UTC, and then 8 o'clock may be in the middle of the night. As long as it says UTC, the time zone of the user counts.

## 5. Everybody says yes, or not

Each person opens **Texts > My texts** with their own Community login, checks the number, and clicks **Yes, text me**. They can stop it there at any time. Nobody can say yes for somebody else, managers included.

![Everybody decides for themselves](texts-yes.png)

**Who said yes** shows managers who gets texts, at which number, and since when. Somebody without a login can't say yes, so they get none.

The package takes the number that the person types in, and doesn't check whose phone it is. Look through the list now and then.

## 6. Use it

![Writing a text](texts-write.png)

| To do this | Do that |
|---|---|
| Write to somebody | **Texts > Write a text**, or tick people in Employees and choose it under Actions |
| See who won't get it | Below the message, before you send |
| Send at night | Tick **Can't wait until morning** |
| Take one back | **Don't send**, as long as it is waiting |

Smart quotes, accents and emojis are replaced or left out. With a single one of them, only 70 characters fit in a text instead of 160. The longest message is 300 characters, which is billed as two texts.

| State | What it means |
|---|---|
| Waiting | For the morning, or for Enterprise to answer |
| In Enterprise | Handed over, not sent yet |
| Sent, Delivered | What the SMS service told Enterprise |
| Practice | It is in Enterprise, already cancelled. Nobody got it. |
| Did not go out | With the reason: no credit, a wrong number, no registration |
| Not sent | No yes, a blocked number, or somebody took it back |

### Practice mode

A practice text is made in Enterprise **already cancelled** and marked for deletion. The job there that sends texts takes neither. That is why you don't find it in the list of texts in Enterprise. Open the text in Community and click **Open in Enterprise**. Don't click **Retry** there.

A copy of your database that was [neutralized](https://github.com/Tech-Cowboy/odoo-staff-bridge#a-copy-for-testing) is in practice mode again. A plain copy isn't: it sends real texts.

A text stays what it was when it was written. If you switch on real texts while a practice text is waiting for the morning, it is still only practice. And if you switch them off, nothing that is waiting goes out for real any more.

### Texts about shifts

With `texts_shifts`, people get a text when a manager gives them a shift, moves it or takes it away. It waits two minutes first, so dragging a shift around costs one text and not five.

There is no text about shifts that only follow somebody's **usual week** (see [Week schedule](week.md)): not when the week is planned, not when a line of it is changed or taken away, and not when the next days are filled in at night. Otherwise one change would be a text for each of the coming weeks. Tell people about it yourself, under **Texts > Write a text**. If you change a single one of these shifts on the schedule, the person does get a text.

### About STOP

With Odoo's own SMS service, people can't reply to a text, so writing STOP doesn't reach you. They stop texts under **My texts**, or you add the number in Enterprise, under **Settings > Technical > Phone / SMS > Phone Blacklist**. If you use another service, ask it whether a STOP ends up in that list. We didn't test that.

## For your own modules

One line tells somebody something:

```python
self.env["staff.text"]._tell(employees, "The van is back.", start=None, urgent=False)
```

`start` is when the thing happens that it is about: no text goes out after that, and it doesn't wait for the morning if that would be too late. `texts_shifts` is a small example, about 90 lines. It doesn't text people about what they did themselves.

## If it doesn't work

- **403 in "What happened":** look at step 2. Is the bridge user in the group, and are both lines there?
- **"No credit left" or "isn't set up yet":** that is about the SMS service in Enterprise, not about the bridge.
- **It stays on "In Enterprise":** the sending job there may be off. Look under Settings > Technical > Scheduled Actions for **SMS: SMS Queue Manager**.
- **It says Practice:** **Really send texts** is still off.
- **It could not go out in time:** Enterprise wasn't reachable for six hours. Old news isn't sent any more.
- **Something was missed:** Staff Bridge > Queue shows every step, and **Compare both sides** asks again.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i bridge_texts --test-tags /bridge_texts --stop-after-init --http-port 8099'
```

They use a stand-in for Enterprise, so they can't send anything. Run them on a copy of your server, not next to your real database. To try it with made-up people, see `demo/texts.py`.

## What was tested, and what wasn't

**No real text was sent, and whether one arrives on a real phone was not tested.** Everything ran in practice mode, with numbers that don't exist.

Tested with two real databases, Odoo 20 Community in Docker and Odoo 20 Enterprise on Odoo.sh: texts arriving there with only number and words, the narrow rights, a yes and a no by staff themselves, quiet hours, a wrong API key, a missed webhook, and that Odoo's sending job leaves practice texts alone. The answers of the SMS service (no credit, not set up, wrong number, sent, delivered) were written into Enterprise by hand, to see that they arrive in Community.

Tested only with a stand-in for Enterprise: sending for real, a blocked number (Odoo doesn't take made-up numbers into that list), a lost answer, several companies, and `texts_shifts`.

Not tested: any SMS service, costs, registration, replies, numbers outside the US, Odoo Online, and hundreds of texts a day.

## What is new

December 26, 2026: `bridge_base` 20.0.1.1.0, `bridge_texts` and `texts_shifts` 20.0.1.0.1. How to update is on the [first page](../README.md#updating).

- **Security:** a copy of your database that was neutralized no longer sends real texts.
- **Security:** a text that was written in practice mode is never sent for real. Before, it was, if somebody switched on real texts while it waited for the morning.
- **Security:** with several companies in one database, only managers of the company that has the bridge write texts and see them.
- **Security:** nobody can say yes for somebody else over Odoo's API either.
- No texts any more about shifts that only follow somebody's usual week. Before, planning a week for one person sent up to 20 at once.
- If one part of the bridge can't be compared, the others still are. A short interruption no longer uses up the tries.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your messages, your rules, connected to the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
