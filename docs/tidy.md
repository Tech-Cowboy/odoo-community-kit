# Tidy: boards, lists and forms that are easier to read

Same Odoo, same data, one small module. More fits on one screen, what matters is on top, and what says nothing steps back.

- **Boards:** every column says how many cards it has, what they are worth, and in words what its bar of colors means: `2 late`, `2 today`, `2 planned`, `2 no date`. Click a word to see only those cards.
- **Names:** columns of days say "Today", "Tomorrow" or "Fri, Jan 8". A column without a value says "Nobody yet" or "No project" instead of "None".
- **On a phone** the columns stand below each other on one page, instead of swiping from one to the next. Tap a name to fold its column.
- **Lists:** more rows on the screen, a head and a total that stay in sight, groups that look like headings. Small things, like stars nobody gave, only show under the mouse.
- **Forms:** a bold name, calm headings, labels that are all equally wide, and lines that are closer together.
- **A switch for every user**, "Tidy screens". Off means Odoo's own screens again.

![The same board without and with Tidy](tidy-board.png)

This is our own code, written by Kavalo. It isn't the look of Odoo Enterprise, and it isn't a copy of it. Colors and fonts stay the ones of your database.

It isn't made for one app. It changes the parts that all apps share, so it also works for apps it doesn't know, as long as they use Odoo's usual boards, lists and forms.

| Module | What it does | Needs |
|---|---|---|
| `web_tidy` | All of it | nothing |

Made for Odoo 20 Community. It only changes how screens look: it adds no data and changes none, apart from the switch on each user.

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy `addons/web_tidy` into your addons folder, restart Odoo, turn on developer mode and choose **Apps > Update Apps List**.

## 2. Install

In **Apps**, take away the filter **Apps** in the search bar, search for **tidy**, and click **Activate** on **Tidy Screens**. There is nothing to set up.

## 3. Fill in the made-up company (optional)

Only for an empty test database. Activate the apps you want to look at first, for example CRM and Project. The script fills those of CRM, Project, Calendar, Employees, Time Off, Recruitment and Maintenance that are there.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/tidy.py
```

## 4. Use it

| To do this | Do that |
|---|---|
| See only what is late | Click **late** below the bar of a column. Click it again to see everything. |
| See what nobody does yet | Group a board by **Salesperson** or **Assignees**. The column is called **Nobody yet**. When Odoo has folded it, click it. |
| See the work day by day | Group a board of tasks by **Deadline > Day** |
| Fold a column on a phone | Tap its name. The bar stays, so you still see that something is late. |
| Compare with Odoo's own screens | Click your picture at the top right, then **Tidy screens**. The same two clicks bring it back. |
| Switch it off for somebody else | Settings > Users & Companies > Users > the person > **Preferences** > **Tidy screens** |

Everybody also finds the switch in **My Preferences**. It only changes your own screens.

![On a phone: Odoo, with Tidy, and two columns folded](tidy-phone.png)

![A list with groups](tidy-list.png)

## 5. Good to know

- **Maintenance counts something else than before.** In Odoo, the bar there only knows "done" and "canceled", and everything else is gray. With Tidy it says what is late, today and planned, like in CRM.
- **Boards that have no bar in Odoo** get one if their records can have activities. If nothing is planned on the whole board, it stays away.
- **On a phone**, stars nobody gave and a clock with nothing planned are not on the cards. Open the card to set them.
- **In other languages than English**, the heads of columns use Odoo's own translated words, for example "1 En retard" and "Aucun" in French. Everything else is the same. Only the name of the switch stays English.
- **In a form**, a field that you can't fill in and that is empty is hidden together with its label.

## 6. How it works

| File in `static/src` | What it is for |
|---|---|
| `tidy.js`, `switch.js` | The switch, and its place in the menu under your picture |
| `boards.js`, `boards.xml`, `boards.scss` | The head of a column, the bar in words, and boards on a phone |
| `names.js` | "Today", "Nobody yet" |
| `cards.scss`, `lists.scss`, `forms.scss` | Cards, lists and forms |
| `quiet.scss` | What only shows under the mouse |

Every style starts with the class `o_tidy`, which the page only has while your switch is on. Every change to one of Odoo's components asks the switch first. That is why off means off, and a test checks both rules in every file.

## If it doesn't work

- **You can't find Tidy Screens in Apps:** is the filter **Apps** gone from the search bar? Is the server older than the folder? Then turn on developer mode and choose **Apps > Update Apps List**.
- **A board has no bar of colors:** nothing on it has an activity with a date, or its records can't have any.
- **A screen looks wrong:** switch it off and look again. If it's still wrong, it isn't Tidy.
- **After an update of Odoo, boards with columns say "Something went wrong":** Odoo has changed the head of its columns, and ours doesn't fit into it any more. The switch doesn't help then. Take the module off (see below): Apps still opens, and your boards are back. The tests below notice this, so run them on a copy before you update.
- **My Preferences shows an Access Error:** open it from the menu under your picture, not from a saved address. That is how Odoo works, with or without this module.

## Take it off

For yourself: the switch. For everybody: **Apps**, take away the filter **Apps**, search for **tidy**, then the three dots on the card > **Uninstall**. Your data stays as it is.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i web_tidy --test-tags /web_tidy --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, in Chrome, on a big screen (1440 pixels) and at phone size (390 pixels):

- CRM, Project, Contacts, Calendar, Employees, Time Off, Recruitment, Maintenance and Settings, with dialogs, a wizard and lists that you edit in place.
- The pages behind all 327 menus of 23 apps with Odoo's sample data, opened by a script that looks for errors and for pages that got wider than the screen.
- Dragging cards, adding records, folding columns, choosing rows, the keyboard, and the switch as an ordinary user.
- Odoo's own browser tests for boards, lists, forms, dialogs and the search bar, with this module loaded. With the switch off, all 3,296 pass. With the switch on, 3,233 pass. We looked at the other 63: they expect words that Tidy changes on purpose, such as "None" or "(2)", and one expects each column to scroll by itself on a phone.
- Next to the [Timebar](timebar.md) packages of this kit.
- The words on boards of CRM and Project in French.
- A list with 1,500 rows: moving the mouse, scrolling and choosing all of them take about as long as without Tidy.

Not tested: other Odoo versions, Odoo Enterprise, other browsers, more languages than English and French, languages that are written from right to left, several companies, and boards with thousands of cards.

What it doesn't have: colors, fonts or a logo of your own, and a switch for each part.

## What is new

**December 26, 2026, version 20.0.1.0.1.** Nothing about security. Two repairs:

- Long lists are as quick as without Tidy. In a list of 1,500 rows, moving the mouse took twice as long.
- Boards in other languages than English no longer mix in English words. They keep the words that Odoo has translated.

The script with the made-up company sends no emails any more.

To update, make a backup, get the new files, and copy `addons/web_tidy` as you did the first time. Then:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -u web_tidy --stop-after-init --http-port 8099'
docker compose restart odoo
```

`nursery` is the name of your database. Without a command line: copy the files, restart Odoo, then **Apps**, take away the filter **Apps**, search for **tidy**, and choose **Upgrade** under the three dots.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your screens, your words, the way your people work. Contact us at [kavalo.ai](https://www.kavalo.ai).
