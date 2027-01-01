# Easy Repairs: scan the label, take a photo, done

Something is broken. Anybody takes out their phone, scans the label on the machine, takes a photo and writes one line. Whoever repairs it sees it at once, and whoever reported it hears when it's fixed.

- **One page to report something**, made for the phone. Every employee can use it, without any rights in Maintenance.
- **Without a login too, if you want:** a driver or a customer scans the same label and gets a small page for this one machine.
- **Labels with a code** for your machines, ten to a sheet. A scan opens the page with that machine filled in, and says if it was reported already.
- **A board for whoever repairs:** what can't wait on top, then late, then today. Who has it, and who was told.
- **Regular care** that comes up again by itself when the last one is done, at the same time of the day.
- **Your equipment** with pictures: where it is, who uses it, what is broken right now, and what was done with it.

![A report on the phone, and the board a moment later](repairs-report.png)

This is our own code, written by Kavalo. It builds on **Maintenance**, an app of free Odoo Community. It isn't made by Odoo, and it uses nothing from Odoo Enterprise.

## What you need

- Odoo 20 Community. No Odoo yet? Step 1 of [the timeline instructions](timebar.md) starts one.
- An address at which phones reach your Odoo. See step 3.
- A login for everybody who reports something. The role **Light** is enough, without any rights in Maintenance. Or let people report without one, see step 5.
- For messages by email: an outgoing mail server in Odoo. Messages inside Odoo work without it. Odoo shows those only to the role **User**, so people with the role Light need email.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `easy_repairs` | Everything on this page | Maintenance (installed with it if it's missing) |

With the Employees app, a machine can belong to an employee or a department. Without it, to a user.

## 1. Add the package

In the folder of this kit:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i easy_repairs --stop-after-init --http-port 8099'
docker compose restart odoo
```

`nursery` is the name of your database.

Your Odoo runs somewhere else? Copy `addons/easy_repairs` into your addons folder, restart Odoo, turn on developer mode, choose **Apps > Update Apps List**, and activate **Easy Repairs**.

## 2. Fill in the made-up company (optional)

Only for an empty test database. It renames your company.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/repairs.py
```

The made-up people have no passwords. To log in as one of them: Settings > Users & Companies > Users, open the person, then the three dots next to the name > **Change Password**.

## 3. The address on the labels

A label holds the address of your Odoo. If that address is wrong, every label is wrong, so look at it before you print: **Easy Repairs > Setup > Settings > Address on the labels**.

- `localhost` and `127.0.0.1` only work on the computer itself. The page tells you so in red.
- **To try it at home or in the shop,** in the same Wi-Fi: in `docker-compose.yml`, change `"127.0.0.1:8069:8069"` to `"8069:8069"` and run `docker compose up -d`. Now everybody in your network can open it at the address of that computer, for example `http://192.168.1.20:8069`, unless its firewall says no. Nothing is encrypted that way, so don't open it to the internet like this.
- **For every day:** an address that starts with `https://` and works wherever your people are.

Odoo remembers the address at which an administrator logged in last. So log out, open the right address, log in as administrator, and look at the setting again. To keep it from changing: developer mode, Settings > Technical > System Parameters > New, key `web.base.url.freeze`, value `True`.

If the address changes later, print new labels.

## 4. Who repairs

**Easy Repairs > Setup > Teams**: click the team, add the people who repair under **Team Members**, and press **Save**. That is all. They find the board under **Easy Repairs**, everybody else finds the page to report something.

Managers see all teams and hear at once when something can't wait. In the user's settings, that is Maintenance: **Equipment Manager**. Officers of the Employees app have it too, and so does the administrator.

Several companies in one Odoo? A repair belongs to the company of the machine, or without a machine to the company of whoever reports it. The managers of the others hear nothing about it. Odoo only makes a team for the first company. In every other one, the first report makes a team without members, and the managers get the message.

## 5. What can break, and its label

**Easy Repairs > Equipment > New**: a name, a photo, where it is, and which team looks after it.

Then print: switch to the list at the top right, tick the machines, and press **Print labels**. For a single one, open the machine and press **Print label**.

The sheet is US Letter with ten labels of 4 x 2 inches, a common size for shipping labels. Print it at 100 % ("Actual size"), not "Fit to page".

![The labels, and what a phone shows after the scan](repairs-label.png)

### Reports without a login

**Easy Repairs > Setup > Settings > Report without a login.** It is off at first. When it's on, whoever scans a label gets a small page with that machine: what is wrong, a photo, their name, **Send**. The team hears about it like about every other report, and the card says "without a login".

![Reporting without a login, on a phone](repairs-guest.png)

- **Print new labels after you have switched it on.** Each one then has a long key in its code that nobody can guess. The labels that hang there already go on asking for a login, and so do all of them when you switch it off.
- They see the name, the place and the picture of this one machine, and that somebody has reported something already. Not what it is, no names, and no other machine.
- At most six such reports about one machine in an hour, and 60 a day for the whole company. After that, the page asks them to tell somebody who works there.
- They don't hear when it's fixed, because nobody checks who they are.
- **A label got into the wrong hands?** Open the machine and press **New code for the label**. It prints a new one, and the old one asks for a login again.

Whoever works for you and is logged in gets the usual page, also with a new label.

## 6. Regular care

**Easy Repairs > Regular care > New**: what has to be done, the machine, the **Planned Date**, and **Repeat Every**. When it's done, the next one is there.

- It keeps its time of the day, also after the clocks change.
- It never piles up. If nobody did a daily check for five days, that is one late card, and after it comes tomorrow.
- What is meant for the 31st comes on the last day of a shorter month.
- **Undo** takes the next one away again. But if somebody already changed it, wrote on it, or added a file or an activity, it stays.
- The hours are meant in the company's time zone. Without the Employees app, or if that says UTC, in the time zone of whoever presses **Done**.

## 7. Use it

| To do this | Do that |
|---|---|
| Report something | Scan the label with the phone's normal camera, or open **Easy Repairs** and type what it is about. Write one line, take a photo, **Send**. |
| Say that it can't wait | Turn on **This can't wait** before you send it. Sent already? Report it again within ten minutes: the same machine, the same line, and the switch turned on. |
| Add a photo or a few more words | The same way. What is new is added to your report. |
| See what became of it | **Your reports**, below the form |
| Take a repair | **I'll take it** on the card |
| Give it back | **Give it back**. Then nobody has it, and others can take it. |
| Finish it | **Done**. **Undo** is in the message at the top right. |
| Close something that wasn't broken | The three dots > **Not needed**, and why. Whoever reported it reads the reason. |
| Plan it for a day | The three dots > **Choose a day** |
| Leave out regular care once | The three dots > **Not this time**. The next date is planned as usual. |
| End regular care | Open it and press **Cancel**. Odoo's own button ends the series. |
| Give a repair to somebody | A click on its name opens Odoo's form: **Assignees** |

![Equipment](repairs-equipment.png)

## 8. Who hears what

| What happens | Who gets a message |
|---|---|
| Something is reported | The team that looks after the machine. If nobody is in that team: the managers. |
| It can't wait | The team, whoever has it already, and all managers |
| It is given to somebody | That person |
| It's fixed, or not needed | Whoever reported it |
| It's opened again | Whoever reported it |
| Regular care comes up | Nobody. It is on the board. |

Nobody gets a message about what they did themselves, and nobody gets the same one twice. By email or inside Odoo: everybody chooses that under My Preferences > **Notification**. With the role Light only email arrives: Odoo hides its messages from them. The card says who was told.

## What it changes in Maintenance

Odoo's own screens keep working, with the same data. Three things work differently for everybody. Each has its own switch under **Setup > Settings**:

- **Tell people:** our messages instead of Odoo's.
- **Regular care by the clock:** our next date instead of Odoo's. Odoo counts from the old date and in world time. So the hour moves when the clocks change, and what was missed comes up late again.
- **Steps are up to whoever repairs:** Odoo lets people close, move and delete the requests they made. Here, they can only correct what they wrote. And when a card is moved to "Repaired", it is also done.

## If it doesn't work

- **The phone doesn't find the code:** move it a little closer or farther away. Is the label printed sharp, with the white border around the code?
- **The scan opens nothing:** open the address under the code by hand. If that fails too, the phone isn't in the right network, or the address on the label is wrong. See step 3.
- **The phone asks for the login:** Odoo logs people out after a week without using it. After the login, the machine is filled in.
- **Nobody hears about a report:** is somebody in the team? Is an outgoing mail server set up?
- **Somebody doesn't see the board:** they are in no team, and aren't a manager.
- **The labels don't fit the sheet:** print at 100 %, on US Letter. There is no sheet for A4.
- **The log says `wkhtmltopdf … network error`:** the labels are still right. Odoo couldn't reach its own address from inside the container. The system parameter `report.url` with the value `http://localhost:8069` helps.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i easy_repairs --test-tags /easy_repairs --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, with and without the Employees app: 84 automatic tests, and two scripts in a real browser (Chromium), at the size of a phone and of a desktop. They set up a team and a machine, print the labels, report something, repair it, read the messages, and plan regular care. Also looked at with no records at all, and with 300 machines and 300 repairs. A program read the codes from the finished PDF.

Not tested: a real phone with its camera, labels on real paper, iPhones and Safari, other languages, other Odoo versions, and Odoo Enterprise. Several companies in one Odoo were only tested with the automatic tests.

**New since January 2027:** reports without a login. If you installed it before, update it (see the front page, "Updating"). Nothing changes until you switch it on.

What it doesn't have: spare parts, costs, and work without a connection. If there is none, the page says so and keeps what was written.

## Take it off again

Apps > Easy Repairs > **Uninstall**. Machines and repairs stay in Maintenance. The photos, the places, and who reported what are deleted, and the labels lead nowhere.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your machines, your teams, your rules, on the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
