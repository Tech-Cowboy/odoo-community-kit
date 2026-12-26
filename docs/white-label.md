# White label: your own name, logo and colors

One settings page, and Odoo Community carries your own name, logo and colors.

- **Login page**, new password, sign up, "page not found": your logo, your color or picture, one line of text.
- **The app:** top bar, buttons and links in your colors, your icon and your name in the browser tab.
- **On a phone:** put on the home screen, it has your icon, your name and your color.
- **Emails:** your logo on top, your line and your help address at the bottom, no "Powered by".
- **The word "Odoo"** in the texts of the screens becomes your name where it means the program. The robot OdooBot gets a name too, and **Help** in everybody's menu leads to you.
- **One switch** turns all of it off again.

![The login page](white-label-login.png)

This is our own code, written by Kavalo. It isn't made by Odoo, and Odoo has not checked or approved it.

## What stays, on purpose

Odoo Community is free software. Its license, LGPL-3, lets you change how it looks. It also asks that the notices about who wrote it stay (section 5 d of the GPL, which the LGPL builds on). So these are left alone:

- **Settings > About**, with "Copyright © 2004 Odoo S.A." and the license. Please don't hide it by other means either.
- The files `COPYING` and `LICENSE`, and the notices in Odoo's code.
- Names and authors of modules under Apps and in the technical menus.
- The company and its products in texts: "Odoo S.A.", "Odoo Enterprise", "Odoo Community".

Untouched for another reason: everything people wrote themselves (a customer who writes "we use Odoo too" still says so), screens, templates and website pages that people made or changed, addresses, and code.

"Odoo" and its logo are trademarks of Odoo S.A., and trademarks have rules of their own, for example when you offer Odoo to others under your name. **This is no legal advice.** If you want to do more than use it in your own company, ask a lawyer.

Made for Odoo **Community**. Don't use it on Odoo Enterprise: that has another license.

## What you need

- Odoo 20 Community, and a user who may change the settings.
- A logo as PNG or JPG, best with a transparent background. A white logo works too: it gets a dark tone of your main color behind it.
- A square picture for the icons as PNG or JPG, best 512 by 512. Without one, the icon is the first letter of your name.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `white_label` | The settings page and everything on this page | Discuss (`mail`), which nearly every app brings along |

## 1. Add the package

In the folder of this kit. New here? [Start Odoo](timebar.md#1-start-odoo) first.

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i white_label --stop-after-init --http-port 8099'
docker compose restart odoo
```

`nursery` is the name of your database.

Already have an Odoo 20 server? Copy `addons/white_label` into your addons folder, restart Odoo, turn on developer mode and choose **Apps > Update Apps List**. Then remove the filter **Apps** from the search box, search for **White Label**, and click **Activate**.

Nothing changes yet. It starts switched off.

## 2. Fill in the made-up company (optional)

Only for an empty test database that has the app **Contacts**:

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/white_label.py
```

A made-up logo, icon and picture are in `demo/white_label`.

## 3. Set up your brand

Settings > **Your brand**. The preview on the right follows while you choose. Nothing is saved until you click **Save**.

1. Tick **Use your own brand**.
2. **Name of the system:** the name for the program, like "Juniper Desk". It can be the name of your company too.
3. **Name of the assistant:** the robot that writes in chats and in the history of a record. Empty: your name and "Assistant".
4. **Logo** and **Square icon:** click the picture to choose a file.
5. **Main color** (top bar and buttons) and **Accent color** (links and what is selected): click the square to pick one, or type it, like `#2f6b4f`.
6. **Login page:** a background color or a picture, and one line of text.
7. **Footer line:** below the login page and below emails, for example your opening hours.
8. **Where people get help:** an email address, a phone number or a link. Empty: there is no Help entry.
9. Click **Save**. The first page after that takes a few seconds longer: Odoo builds its stylesheets again, once.

![The settings page with its preview](white-label-settings.png)

You can't pick a color that nobody can read. Text on your color is white where that is readable, else dark, and links and lines get a darker tone where they need one (at least 4.5 to 1, the measure of the web guidelines WCAG). The page tells you when that happens.

## 4. Use it

| To do this | Do that |
|---|---|
| Change a color later | The same page, then **Save** |
| Another language on the login page | Set your own language to it (your picture > My Preferences), type the line and the footer again, save. Each language keeps its own. |
| Your logo on invoices and in the customer portal | That's the logo of the company: Settings > Users & Companies > Companies |
| Put it on the home screen of a phone | Open it in the phone's browser, then **Install** or **Add to Home Screen**. Needs an address with `https`. |
| Buttons in emails in another color | They take the color of the company if you set one there. Only Odoo's purple is replaced. |
| Several companies | An email has the logo of its company if that has one of its own, else the one of the brand. The footer line and the help address are the same for all. |
| Switch it off | Untick **Use your own brand**, then **Save**. What you typed is kept, and each company gets back the color it had. |

![In the app, and the login page on a phone](white-label-app.png)

## If it doesn't work

- **Old colors or an old icon:** reload with Ctrl+Shift+R (on a Mac: Cmd+Shift+R). Browsers keep icons for a while. On a phone, remove the app from the home screen and add it again.
- **The page for choosing a database still says Odoo:** it's shown before any database is open, so no module can change it. Switch it off with `list_db = False` in the configuration of your server.
- **You have the Website app:** the login page is yours here too. All other pages keep the design, logo, name and icon of your website: change those there. "Powered by Odoo" below them becomes your footer line.
- **The regular summary by email is called "Your Odoo Periodic Digest":** that name is yours to change. Settings > General Settings > Digest Email > **Configure Digest Emails**.
- **"Odoo" is still somewhere else:** web addresses contain `/odoo`. The receipt and the customer screen of the point of sale, the attendance kiosk and the test page of the live chat say "Powered by Odoo" in places of their own. Sentences that sell Odoo Enterprise stay as they are. The small question marks in the settings lead to Odoo's manual, because the answers are there. And what OdooBot wrote before you switched this on, stays as it was written.
- **A sentence sounds odd in your language:** the name goes in where "Odoo" was. Some languages would bend it, like "d'Odoo" in French.

## How it works

- No file of Odoo is changed, so updates stay easy. Pages and emails are extended the usual way, and each of these places first asks if the brand is in use.
- **Texts** are changed on their way to the screen, never in the database: `models/words.py` holds the rule, `static/src/words.js` uses the same one in the browser. Screens are changed once and then kept in Odoo's memory, not for each visit.
- **Colors** are worked out in `models/colors.py` and written into one small stylesheet, only when you save.
- **Icons** in all sizes are made from the one square picture in `models/pictures.py`.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i white_label --test-tags /white_label --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database.

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, in Chrome:

- The pages, the app, the emails and the phone app before, with the brand on, switched off again, and after uninstalling. Switched off, the login page is the same as before, to the letter. After uninstalling, nothing of this module is left in the database.
- 3,000 random colors: every text on them can be read.
- English and German, an administrator and a normal user, screens of 390 and 1440 pixels.
- An update of all modules while the brand is on.
- A change that one process saves reaches another one at once, with its colors.
- The tests above also pass with 20 other apps installed, among them Website, Sales, Point of Sale, Inventory, Manufacturing, Events and Time Off. With Website, Sales and Live Chat we also looked at the pages and emails.
- Speed: the server needs as long for a page as before, give or take half a millisecond. Only the first page after new colors takes a few seconds longer.
- Several companies in the automatic tests: their colors and logos in emails.

Not tested: a real phone, other browsers than Chrome, real mail programs like Outlook or Gmail, several databases on one server, a server that runs with `workers`, languages written from right to left, Odoo.sh, and other Odoo versions.

What it doesn't have: a brand of its own for each company or website. There's one for the whole database.

## What is new

**December 26, 2026, version 20.0.1.0.1.** Nothing about security. Three repairs:

- Switching the brand off, or uninstalling it, gives each company the color for emails that it had. Before, a company that had chosen the same color itself got Odoo's purple.
- With several companies, an email has the logo of its own company.
- Deleting the brand over Odoo's API switches it off first. Before, its colors stayed.

To update, make a backup, get the new files, and copy `addons/white_label` as you did the first time. Then:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -u white_label --stop-after-init --http-port 8099'
docker compose restart odoo
```

Is the brand in use while you update, and had one of your companies chosen exactly its color before? Odoo can't know that any more. Set the color of that company once more after you switch the brand off.

## How to take it off

Open **Apps**, remove the filter **Apps** from the search box and search for **White Label**. Click its three dots, then **Uninstall**. The colors, the name of OdooBot, its picture and the color that each company had in emails come back.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your name, your logo and your colors on the Odoo you already have, down to the invoices. Contact us at [kavalo.ai](https://www.kavalo.ai).
