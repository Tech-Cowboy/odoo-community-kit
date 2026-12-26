# A home screen, and a bar for the phone

Free Odoo Community opens with a small menu and no start page. With these two modules it opens with a home screen, and on a phone the four things you use most sit under your thumb.

- Every app is a **tile**, in your own order. A number on it says how much waits for you there.
- One **search** finds apps, their pages, and people, tasks, leads, meetings and more. Only what you may see.
- Home lies **over** the page that is open. One click and you are back on it, and nothing you typed is lost.
- On a phone, a **bar at the bottom** has four places and all your apps. The company chooses the four, and everybody can change their own.

![The home screen](home-screen-desktop.png)

This is our own code, written by Kavalo. It isn't the home menu of Odoo Enterprise, and it isn't a copy of it. It has its own look and its own way to work.

| Module | What it does | Needs |
|---|---|---|
| `web_tiles` | The home screen: tiles, search and numbers | nothing |
| `web_phone_bar` | The bar at the bottom of a phone | nothing |

Each one works without the other. Both are made for Odoo 20 Community, not for Enterprise.

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy the modules from `addons` into your addons folder, restart Odoo, turn on developer mode and choose **Apps > Update Apps List**.

## 2. Install

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i web_tiles,web_phone_bar --stop-after-init --http-port 8099'
docker compose restart odoo
```

`nursery` is the name of your database. Would you rather click? Open **Apps**, take the filter **Apps** out of the search box, search for **Tiles** and click **Activate**. Then the same with **Phone Bar**.

Log in, and the home screen is there.

## 3. Fill in the made-up company (optional)

Only for an empty test database. The first command adds some of Odoo's own apps, the second one the people and their work:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i contacts,calendar,crm,project_todo,maintenance,survey,hr_attendance,hr_holidays --stop-after-init --http-port 8099'
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/home_screen.py
docker compose restart odoo
```

You are Alex now, the owner. The others have a login, but no password. To look at it as one of them, set one: **Settings > Users & Companies > Users**, open the person, **Security > Change password**. Theo drives and has his phone with him. Lena only clocks in and out, so she has two apps.

## 4. Use the home screen

| To do this | Do that |
|---|---|
| Open it | Click the nine dots at the top left, or press **Alt+H** (**Ctrl+H** on a Mac) |
| Go back to the page you had open | **Back to …** in the same corner, **Esc**, or your browser's Back button |
| Find something | Just type. Choose with the arrow keys and **Enter**, or click. |
| Change the order | Drag a tile. On a phone, hold it for a moment first. |
| Change the order without a mouse | Go to the tile with the arrow keys, then **Shift** and an arrow key |
| Have Odoo's small menu back, only for you | Your picture at the top right > **My Preferences**, untick **Home screen** |

![One word finds the school everywhere](home-screen-search.png)

**What counts as waiting:** *new* are chats with messages you haven't read. *Due* are your own activities and your own tasks, for today and everything before. They are counted each time home opens.

**What the search looks through:** the names of apps and their pages, and contacts, leads, tasks, projects, employees, applicants, meetings, events, equipment, repairs, surveys, products, orders and invoices, as far as you have the app and may see them. Up to five of each.

## 5. Use the bar on the phone

![Home, a page, and choosing a place](home-screen-phone.png)

| To do this | Do that |
|---|---|
| Choose the four places for everybody | **Settings > Phone Bar**, then **Save**. A place can be an app, or one page of an app. |
| Change a place, only for you | Hold it for a moment, then tap what you want there. Or: your picture > **My Phone Bar**. |
| Take the company's four again | In the same window: **As the company has it** |
| See everything | **All apps**, on the right. Tap it again to go back. |
| Have no bar, only for you | Your picture > **My Preferences**, untick **Phone bar** |

A name in gray on the settings page means that nobody has chosen this place yet, and what stands there now. Whoever may not open one of the four gets another app in that place, so no button leads nowhere.

The bar is there on every screen narrower than 768 pixels. It makes room while you type.

## 6. Your own apps

A new app needs nothing: it gets its tile from its menu, with its own icon. Its records and its numbers take a few lines in your module, which then needs `web_tiles` in its `depends`:

```python
from odoo import _, models


class WebTiles(models.AbstractModel):
    _inherit = "web.tiles"

    def _kinds(self):
        """What the search looks through: the model, and what to call it."""
        return {**super()._kinds(), "nursery.plant": _("Plants")}

    def _waiting(self):
        """The numbers on the tiles: the menu of the app, how many, and of what."""
        dry = self.env["nursery.plant"].search_count([("dry", "=", True)])
        return [*super()._waiting(), ("nursery_plants.menu_root", dry, _("to water"))]
```

The tile then says `3 to water`. Which fields the search looks at is up to your model: `_rec_names_search`, or else its name.

## If it doesn't work

- **Odoo's small menu is still there:** reload the page with **Ctrl+Shift+R** (**Cmd+Shift+R** on a Mac). Then look in **My Preferences**: is **Home screen** ticked?
- **Something isn't found:** type at least two letters, from the beginning of a word in its name. Somebody who has no app for it doesn't find it.
- **There is no bar on the phone:** a phone that lies on its side can be wide enough to count as a tablet. Is **Phone bar** ticked in **My Preferences**?
- **Odoo's bubble at the top says one more than the tile of Discuss:** it also counts Odoo's own line **Turn on notifications**, until you close that.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i web_tiles,web_phone_bar --test-tags /web_tiles,/web_phone_bar --stop-after-init --http-port 8099'
```

## What was tested, and what wasn't

Tested on new databases of Odoo 20 Community in Docker, in Chrome: as an owner with 13 apps, as somebody with only two, and with 40 apps. At the size of a phone, a tablet and a desktop. Dragging, the arrow keys, the way back to a form that is only half filled in, both switches, and each module without the other.

Not tested: real phones (Chrome played the phone, with its finger and its keyboard), a Mac, Safari and Firefox, screen readers, languages that are read from right to left, other Odoo versions, Odoo Enterprise, and databases with very many records.

What it doesn't have: folders for tiles, your own pictures on them, and one order for the whole company.

## Take it off again

Only for you: the two ticks in **My Preferences**. For everybody: open **Apps**, take the filter **Apps** out of the search box, search for **Tiles** or **Phone Bar**, and choose **Uninstall** behind the three dots. Odoo's own menu is there again. Only the order of the tiles and the chosen places are gone.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: a home screen with your apps, your numbers and your look, on the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
