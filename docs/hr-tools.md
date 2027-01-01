# Reviews, papers to sign, and expenses

Three small apps for the HR office in free Odoo 20 Community, and one page that says what waits for whom.

- **Reviews:** you plan a talk, they answer three questions before it, and you write down what goes well, what to work on, and goals with dates. They read your part once it is done. A private note stays with the managers. If you want, the talk comes again every year.
- **Papers to sign:** write a text or add a PDF, for everybody or for some. They read it and sign with their full name. You see who is missing, and remind them with one button. Print it with all signatures.
- **Expenses:** what people spent for work, with a photo of the receipt from their phone, or how far they drove in their own car. You approve it, and see what everybody gets back in total.

![What waits for a manager](hr-tools-desk.png)

This is our own code, written by Kavalo. It isn't Odoo's Appraisals or Sign app, which are part of Odoo Enterprise, and it isn't a copy of them.

## When something else is the better choice

**Odoo's own Expenses app** is free as well, and part of Community. It brings the accounting app along, and it knows accounts, taxes, several currencies, and expenses that a customer pays. If you do your books in Odoo, take that one and leave `staff_costs` out. Ours is for you if your books are somewhere else. It knows one currency, no taxes, and it books nothing.

**A certified signature** is something else than this. Here you get a record that somebody was logged in, read a text, typed their name and agreed: who, when, and a fingerprint of exactly that text. Nobody checks a passport, and there is no certificate. That is fine for house rules. For a contract, ask somebody who knows the law where you are.

Pay sheets are not part of this.

## What you need

- Odoo 20 Community. The **Employees** app is installed with it if it is missing.
- A login for everybody who should answer, sign or send expenses, linked to their employee.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `staff_own` | **Staff Desk**, the page that says what waits for you. Installed by itself with the others. | Employees |
| `staff_reviews` | Talks with three questions, a manager's part, a private note and goals | `staff_own` |
| `staff_papers` | Papers to read and sign, versions, who is missing | `staff_own` |
| `staff_costs` | Expenses, receipts, miles, and what to pay back | `staff_own` |

Take one, two, or all three.

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy the four modules from `addons` into your addons folder, restart Odoo, and go on with the next step. `nursery` is then the name of your own database.

## 2. Install

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i staff_reviews,staff_papers,staff_costs --stop-after-init --http-port 8099'
docker compose restart odoo
```

Leave out the names of what you don't want. Or do it on the screen: turn on developer mode, choose **Apps > Update Apps List**, and search for **Staff**.

## 3. Fill in the made-up company (optional)

Only for an empty test database. It stops if there are employees already.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/hr_tools.py
```

You get six people, seven reviews, three papers and nine expenses. To look at it as one of them, give them a password: **Settings > Users & Companies > Users**, open Dana Whitlock, click the three dots next to her name, and choose **Change Password**. Odoo asks for your own password first.

## 4. Two settings, and who is a manager

**Settings > Employees**, at the bottom:

1. **Questions before a talk:** change them to what fits you. Leave one empty to ask fewer. Whoever has been asked already keeps the old ones.
2. **Driving one's own car:** what you pay for each mile or kilometer. It is empty at first, because the official number changes. For the United States, the IRS has [the standard mileage rates](https://www.irs.gov/tax-professionals/standard-mileage-rates). Elsewhere, ask your tax office. An expense keeps the rate that was set when it was written down. If there was none yet, it gets the one that is set when it is sent, and miles are turned into kilometers if you chose those in the meantime.

**A manager is** everybody who may manage employees. **Settings > Users & Companies > Users**, open the person, and under **Employees** choose **Officer: Manage all employees** or **Administrator**.

**Everybody else** needs no rights, the role **Light** is enough. But their login has to be linked to their employee: **Employees**, open the person, tab **Settings**, field **User**.

## 5. Use it

Everything is in the menu **Staff Desk**.

![Answering, signing and a receipt on a phone](hr-tools-phone.png)

For everybody:

| To do this | Do that |
|---|---|
| Prepare a talk | Open it under **Questions before a talk**, answer what you like, and press **Send my answers**. Until then, only you can read them. |
| Sign a paper | Open it, read it, type your full name below it, and press **Sign**. Later, **Print my copy** is in the same place. |
| Get money back | **I spent money**: what for, how much, **Photo of the receipt**, **Send it** |
| Get miles paid | **I spent money**, then **I drove my own car**, and how far |
| Correct something you have sent | Open it and press **Take it back**. That works until somebody answers. |

For managers:

| To do this | Do that |
|---|---|
| Plan a talk | **Plan a talk**, choose who and when, then **Ask them to prepare** |
| Have a talk every year | Choose **Comes again**: every 3 months, every 6 months or every year. Once this talk is done, the next one is planned for the same day of the week, with nothing in it yet. Three weeks before, whoever leads it gets a message and finds it on the desk. The person hears about it when you press **Ask them to prepare**. |
| Go on if nobody answers | **Go on without answers**. What they wrote and didn't send stays theirs. They can still send it until you are done. |
| Finish it | Write your part and the goals, then **Done, let them read it** |
| Change what they have read | **Open again**. They get a message, and can't read it until it is done again. |
| Have something signed | **New paper**: write the text or add a PDF, then **Ask them to sign** |
| See who is missing | Open the paper, or look at the desk. **Remind** writes to those who are missing. |
| Change a paper that is signed | **New version**. Everybody signs again, and the old one is kept with its signatures. |
| Have it on paper | Open it and press **Print**: the text, who signed it, when and with which login, who is missing, and the fingerprint. A PDF is named there, print it separately. Old versions can be printed too. |
| Ask somebody who is new | Open the paper and press **Ask who is new** |
| Answer an expense | Open it, then **Approve**, or write why not and **Decline** |
| Say that it was paid | **Paid back** on the desk, one line per person with the total. The list of all expenses has a column **To pay back** with the total of everybody. |

![A paper, and who has signed](hr-tools-paper.png)

Everybody gets a message when something waits for them, by email or inside Odoo, as they chose in their own preferences. One message for each thing, and one reminder a day at most, however often you press the button.

## Who can see what

| | The person | Managers |
|---|---|---|
| Their answers | always | once they are sent |
| What goes well, what to work on, goals | once it is done | always |
| The private note | never | always |
| Papers | those they were asked to sign | all of them |
| Signatures | their own | all of them, and they can't change any |
| Expenses | their own | once they are sent |

**A manager is like anybody else in what is about themselves.** They don't see the private note about them, can't finish their own review, and can't approve their own expense or say that it was paid, the administrator neither. So you need a second manager for what is about the first one.

A finished review is kept, and its goals stay as they were read. Only **Reached** can still be ticked. If the manager who leads a talk has left, it is on the desk of all the others.

This holds on the screen, in exports and over the API. It doesn't hold against somebody who runs the server and can read the database, and somebody who manages employees can link a login to another employee.

## The fingerprint

It is a long number, made from the title, the version, the text and the file of a paper (SHA-256). Change one letter, and it is another number. Each signature keeps the one of the text that was signed. If they don't fit together any more, because somebody changed the text past all the rules, the paper says so, to the managers and to whoever signed it. It shows a change. It can't stop somebody who has the whole server and changes both.

## If it doesn't work

- **"Your login isn't linked to an employee yet":** see the last line of step 4.
- **"You work for …. Please choose that company":** you have more than one company, and the wrong one is on the screen. Choose the other one at the top right.
- **"… was changed and sent again while you had this page open", or a paper was:** reload the page and look once more. The button only counts for what you have seen.
- **"There is a picture in the text that is kept somewhere else":** take it out, or add the paper as a PDF. A picture from another address could be another one tomorrow.
- **"Has no login" next to a review:** they can't answer here. Ask them in your talk, and press **Go on without answers**.
- **"Has no login yet" next to a signature:** give them a login and link it. The paper is on their desk from then on, and **Remind** writes to them.
- **No emails:** Odoo needs an outgoing mail server, see **Settings > General Settings**. Whoever chose **In Odoo** in their preferences gets the messages inside Odoo instead.
- **"There is no rate for each mile or kilometer yet":** set one, see step 4. The expense waits until then, and can be sent afterwards.
- **A review can't be deleted:** it is done, and the person can read it.
- **An employee can't be deleted:** there is a review, a signature or an expense of theirs. Archive them instead. That is how these things are kept.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i staff_reviews,staff_papers,staff_costs --test-tags /staff_own,/staff_reviews,/staff_papers,/staff_costs --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, with the commands on this page: every right in the table above, as staff, as manager and as administrator, also with the number of somebody else's record, in exports, in searches and totals, for attached files and for messages. Everything in step 5 in Chromium, on a computer and at phone size. Also with 300 made-up people: the desk stays quick, and asking all of them to sign took 16 seconds on a busy computer.

Not tested: real phones and their cameras, a real mail server, other browsers, other languages, and other Odoo versions. Several companies only in the automatic tests.

What it doesn't have: approval in several steps, ratings, and bookings.

## What is new

**January 2027, version 20.0.1.1.0 of reviews and papers.** Talks can come again by themselves, and papers can be printed with their signatures. Nothing changes for the talks you have: they come again only if you choose it. To update, see below.

**December 27, 2026, version 20.0.1.0.2 of the desk (`staff_own`).** The desk scrolls, on a phone and in a small window too. Before, what was below the edge of the window couldn't be reached.

**December 26, 2026, version 20.0.1.0.1. Please update if you use reviews or papers.**

What it closes:

- Before this version, somebody with a login and technical knowledge could read more than they should. An employee with a paper to sign could read every other paper, also of another company. They could read the manager's part of their own review before it was done, and a manager could read the private note about themselves. None of this was on the screen, and Odoo keeps no list of who read what. So nobody can tell you afterwards whether it happened.
- **Go on without answers** showed managers what somebody had written and not sent. Now only answers that were sent can be read, also in old reviews. If one of those is missing now, open the review again and ask the person to send it.
- If a paper was changed while somebody had it open, they could sign the new text without having seen it. Now they get to read it first.
- A manager could put another file in the place of a signed PDF.
- An expense that was changed and sent again while a manager had it open could be approved unseen.
- A manager could write goals into their own review.

What was wrong or missing:

- A rate for kilometers was paid for each mile, if it was set after the expense was written down. If you pay for kilometers, look at older expenses that say miles.
- With several companies, the managers of the right company get the message.
- Finished reviews can't be deleted, and answers can come late. More about that above.
- The list of expenses added up what was declined and what was paid already.

To update, make a backup, get the new files, and copy the four modules as you did the first time. Then:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -u staff_own --stop-after-init --http-port 8099'
docker compose restart odoo
```

`staff_own` stands for all of them: Odoo updates what builds on it as well.

## Take it off again

**Apps**, remove the filter, search for **Staff Desk**, click its three dots, and choose **Uninstall…**. That removes all four modules **and everything in them**: reviews, papers, signatures and expenses. Make a backup first. To remove only one of them, uninstall that one.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your questions, your papers, your rules, in the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
