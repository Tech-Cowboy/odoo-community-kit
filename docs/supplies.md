# Easy Supplies: what is running low, and who orders it

Potting soil, gloves, printer paper, coffee. Everybody notices when it's gone, nobody when it runs low. With this, anybody says so at the shelf with their phone, whoever orders has one list for each store, and the page learns how long one bag lasts.

- **One page for everybody**, on the phone and on the computer: what is out, what runs low, what is on its way, and what is enough. In words: "2 bags, about 9 days".
- **Labels with a code** for the shelf, ten to a sheet or one at a time. A scan opens that one supply.
- **Say that it runs low:** how many are left, a note or a photo if you like. Whoever orders gets one message, also when five people say the same. And whoever said it hears when it's ordered and when it's here.
- **Count** along the shelf with big plus and minus, half a bag too. After a few counts the page knows how long one lasts.
- **Order:** one list for each store, with how many to get so that it lasts until the next time. "Ordered" makes a real purchase order in Odoo. Then "It's here", also when only half of it came.

![What is out, what runs low, and what is on its way](supplies-page.png)

This is our own code, written by Kavalo. It isn't an app of Odoo's, and it isn't a copy of one. Underneath is Odoo's own free Inventory and Purchase: the counts, the deliveries, the prices and the purchase orders are the ones Odoo keeps anyway.

## When something else is the better choice

**Odoo's own reordering rules** are free as well, and part of Inventory. They fit what you sell, because there every piece that leaves is written down. You set a lowest and a highest number, and Odoo proposes the purchase. This page is for what you use up yourselves, where nobody writes down every pair of gloves.

**Something you both sell and use:** make two products of it, one for the shop and one with the tick "Supply". Otherwise the page counts what was sold as used up.

**Lot numbers, serial numbers and expiry dates** are not part of this. Odoo's Inventory has them.

## What you need

- Odoo 20 Community. **Inventory** and **Purchase** are installed with it if they are missing.
- A login for everybody who should say something. No rights in Inventory or Purchase, and the role **Light** is enough.
- For the labels, an address at which phones reach your Odoo. See step 5.
- A backup, and a test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `easy_supplies` | The page **Supplies**, the labels, and the messages | Inventory and Purchase (`purchase_stock`) |

## 1. Start Odoo

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
docker compose ps
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe.

Already have an Odoo 20 server? Copy the folder `addons/easy_supplies` into your addons folder, restart Odoo, and go on with the next step. `nursery` is then the name of your own database.

## 2. Install

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i easy_supplies --stop-after-init --http-port 8099'
docker compose restart odoo
```

Or do it on the screen: turn on developer mode, choose **Apps > Update Apps List**, and search for **Easy Supplies**.

## 3. Fill in the made-up company (optional)

Only for an empty test database. It stops if there are supplies already.

```bash
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/supplies.py
```

You get a plant nursery with six people, fourteen supplies, three stores, and ten weeks of counts and orders. To look at it as one of them, give them a password: **Settings > Users & Companies > Users**, open Dana Whitlock, click the three dots next to her name, and choose **Change Password**. Odoo asks for your own password first. Dana orders, all the others count and say what runs low.

## 4. Who orders, and what is on the list

1. **Who orders:** **Supplies > Setup > Who orders**. One tick for each person. They hear what runs low, they keep the list, and they see prices. At first it is the administrator.
2. **The first supply:** on the page **Supplies**, press **Add the first one**. Later it is **Add a supply**, at the end of the page.
   - **What is it?** Potting soil. A photo at the top right helps everybody.
   - **Counted in:** bag, box, roll. Type a word that isn't there yet, and Odoo offers to create it.
   - **Kept at:** the shed, the cupboard, the shelf. Type a new one here as well. What comes in goes there. These are storage locations in Odoo. The ones you have already are left as they are, and you can use them too.
   - **Kind:** cleaning, office. Only for finding things, you can leave it empty.
   - **One lasts about:** how many days, by heart. It is a first guess, and only used until people have counted a few times.
   - **Running low at:** leave it at 0, and the page works it out. Or say how many should be left at least.
   - **Where you get it:** the store and the price. Does the store sell it by the case? Choose that under **Sold as**, for example "Case of 10".
3. **It is a product in Odoo already?** Open it in Inventory and tick **Supply**, next to "Purchase". Only people with the tick from 1 see that, and they need the right to change products. Odoo has to track how many there are, without lots or serial numbers.
4. **Count everything once:** see step 6. The first count is a start, not a loss.

If a store sells by the case, also switch on **Settings > Inventory > Units of Measure & Packagings**. Our page says "1 Case of 10" either way. Odoo's own purchase order only says "1" without it.

**Settings > Supplies** has three more questions: may everybody count and take deliveries in, or only those who order? A message in the morning about what nobody said, yes or no? It also names what runs low because its order is late. And how many days before the end does something run low? (Seven, on top of the days that the store needs.)

**Several companies?** Each one has its own page, with its own counts, orders and places. Look at which company is chosen at the top of the screen.

- **Each company needs a warehouse in Odoo,** also for a single shelf. Odoo makes one for the first company, and none for those you add later. Without one the page says so, and nobody can count or order there. Choose that company at the top, then **Inventory > Configuration > Warehouses > New**. For that you need the right to manage Inventory.
- **A supply that all of them use** is kept at another place in each company. Choose the company first, then **Change this supply**.
- **A branch** also sees the supplies of the company it belongs to.

## 5. The labels

A label holds the address of your Odoo. If that address is wrong, every label is wrong, so look at it before you print: **Settings > Supplies > Address on the shelf labels**.

- **On your own computer** it is `http://localhost:8069`. A phone can't open that.
- **To try it in the shop,** in the same Wi-Fi: in `docker-compose.yml`, change `"127.0.0.1:8069:8069"` to `"8069:8069"` and run `docker compose up -d`. Now everybody in your network can open it at the address of that computer, for example `http://192.168.1.20:8069`, unless its firewall says no. Nothing is encrypted that way, so don't open it to the internet like this.
- **For every day:** an address that starts with `https://` and works wherever your people are.

Odoo remembers the address at which an administrator logged in last. So log out, open the right address, log in as administrator, and look at the setting again. To keep it from changing: developer mode, **Settings > Technical > System Parameters > New**, key `web.base.url.freeze`, value `True`.

**Only one database on the server?** A phone that isn't logged in yet has to know which one the label means. With two or more, Odoo answers a scan with "Not Found". The command for the tests below makes a second one as well. If you have several, name yours in `docker-compose.yml`, once it exists:

```yaml
    command: odoo --http-interface=0.0.0.0 -d nursery
```

Then run `docker compose up -d`. After that this Odoo opens only `nursery`.

Then print. At the end of the page **Supplies** is **Print … labels**: it prints what the page shows, so choose a place first if you only want those. For a single one, open the supply and press **Print its label**.

The sheet is US Letter with ten labels of 4 x 2 inches, a common size for shipping labels. The single label has the same size and fits label printers. Print at 100 % ("Actual size"), not "Fit to page".

If the address changes later, print new labels.

## 6. Use it

Everything is in the menu **Supplies**.

![After a scan, while counting, and when only a part came](supplies-phone.png)

For everybody:

| To do this | Do that |
|---|---|
| Say that something runs low | Scan the label with the phone's normal camera, or touch it on the page. Put in how many are left, then **It runs low, tell …** |
| Add a note or a photo | Before you press it. Neither is needed. |
| Ask for something that isn't on the list | **Something else is missing**, at the end of the page |
| Count | **Count**, choose the place, then plus and minus. The number in gray is what should be there. If it's right, press the check mark. **Save** at the end. |
| Count without a signal | Go on. It stays on the phone until you can save it, up to twelve hours. |
| Take a delivery in | **It's here** at the order, and correct what didn't come. More than was ordered? Then it asks once if that is right. Is something missing, say whether the rest comes later or never. If something didn't come at all, choose **Comes later**: only whoever orders can call it off. |
| Know how long something lasts | Touch it. There is also what happened lately, and who counted. |

For whoever orders:

| To do this | Do that |
|---|---|
| Order | **Order**. Every store has its list. Change how many, take something out, or add **Something else from here**. What you took out stands below the lists, with **Put back**. |
| Send the list to the store | **Copy the list**, and paste it into a message or read it out on the phone. Nothing goes to the store by itself. |
| Say that it's ordered | **Ordered**. Odoo writes and confirms the purchase order, and whoever said that something runs low gets a message. |
| Correct a price | Type the new one. Odoo keeps it for the next time. |
| Get it somewhere else this time | The little shop at the end of the line, then type the store, also a new one. The line then has the price, the unit and the days of that store. Nobody has written a price down there? It says **no price yet**: type it, or leave it empty. |
| Get it somewhere else from now on | Open the supply, **Change this supply**, and pull that store to the top of the list |
| Answer instead of ordering | **Answer**: "Two more are behind the door." |
| Say how often you order there | In the first line of the list: every so many days, and how long it takes to come |
| Another day, or it never comes | The three dots at the order, on the page **Supplies** |
| Put something new on the list that somebody asked for | **Add to the supplies**, at the top of **Order** |

![One list for each store](supplies-order.png)

**Two people count the same shelf?** The first one is saved. The second one is asked: "Owen Pryce counted here just now. Now it says 2½ packs. You counted 2." Then you decide, and nothing is written over by accident. It is the same when you say that something runs low and give a number: the message goes out right away, and only the number waits for your answer.

**What the page shows is what is ordered:** the same price, the same unit. If somebody changed a price in the meantime, nothing is ordered, and you look at the list again.

**Ordered already?** Then it is under **On its way** and not on the list any more, also when somebody ordered it in Odoo's Purchase app. An order that is only a draft there is shown below the lists.

## How the page knows how long one lasts

- **Between two counts, what is missing was used.** Three bags fewer after nine days, and a bag lasts three days. What came in between is taken into account.
- **The newest counts matter most.** It looks back eight weeks, or longer for things that go slowly.
- **The very first count is only a start.** What it changes was never used.
- **More than there should be?** Then somebody brought some and nobody wrote it down. That stretch is left out.
- **A slip of the finger, 70 for 7?** Count again, and it is right. If nobody saw it until the next count, the page takes the two stretches around it together, as soon as it has others to compare with.
- **Nothing on the shelf?** Those days don't count. Nobody can use what isn't there.
- **Never counted?** Then it learns from how often a delivery came. Until then your first guess counts, and the page says so.

Between two counts nobody writes anything down, so the page works out what should be left, and says "about". Odoo's own Inventory shows the number of the last count.

**It runs low** when it will be gone before a new one could be here, plus a week. Or when fewer are left than you said. **It proposes** as many as last until the order after this one is here, plus a week, in whole units of the store.

Nothing of that is stored, so it follows whatever you put right.

## What it writes into Odoo

| On the page | In Odoo |
|---|---|
| A count | The same as **Inventory > Operations > Physical Inventory** |
| Ordered | A confirmed purchase order. Odoo's reminder to the store is switched off for it. |
| It's here | The receipt of that order. What is still missing gets a receipt of its own. If something you sell is on the same receipt, the supplies leave it for one of their own, and the rest stays as it was. |
| It isn't coming | What is still open of the supplies on that order is called off. If nothing came yet and nothing else is on the order, the order is canceled. |
| A price you type | The vendor's price list of the product. An empty price is never written there, and it doesn't change the one that is there. In the purchase order it is 0. |

**Do you keep the value of your stock in Odoo's accounting?** As it comes, Odoo doesn't post anything for a count or a delivery, and this page doesn't change that. If your product categories post every movement, a count here posts the same as a count in Inventory, the first one too. For things you use up it is simpler to put them into a category without that.

**What you sell is left alone.** Only products with the tick are on this page. Nobody else sees a difference in Inventory or Purchase, no place is renamed, and no reordering rule or putaway rule is made.

## Who can do what

| | Everybody who works here | Who has the tick "Orders supplies" |
|---|---|---|
| See what is there, what runs low, what is on its way | yes | yes |
| Say that something runs low, ask for something | yes | yes |
| Count, take deliveries in | yes, unless you switch it off | yes |
| Say that the rest of something isn't coming | yes, when a part of it came | yes |
| Say that something isn't coming at all | no | yes |
| Print labels | yes | yes |
| Photos that people sent | their own | all |
| Prices, and what an order costs | no | yes |
| Order, answer, change the list, the places and the stores | no | yes |

This holds on the page and over the API. Customers with a portal login see nothing. People with rights in Odoo's Purchase app see prices there, as before. The field **Cost** of a product is Odoo's own, every employee can read it there. This package never fills it in.

Who has the tick needs no rights in Inventory or Purchase. They can change supplies and their prices, and no other product.

## If it doesn't work

- **The phone doesn't find the code:** move it a little closer or farther away. Is the label printed sharp, with the white border around the code?
- **The scan opens nothing:** open the address under the code by hand. If that fails too, the phone isn't in the right network, or the address on the label is wrong. See step 5.
- **"Not Found" after a scan, but only on phones that aren't logged in:** there is more than one database on the server. See step 5.
- **The phone asks for the login:** Odoo logs people out after a while. After the login, the supply opens.
- **"This is not on the list of supplies any more":** somebody took the tick away or archived it. Or you have several companies, and the wrong one is on the screen.
- **"… has no warehouse yet":** the company at the top of the screen has none. See "Several companies?" in step 4.
- **"“…” is not a place where … keeps things":** that place belongs to another company, or it isn't a place for stock. Choose another one.
- **"… can't be a supply":** Odoo has to track how many there are. Open the product, tick **Track Inventory**, and leave lots and serial numbers off.
- **"… has just ordered …":** somebody was faster. Look at the list again, then decide.
- **"Somebody has just changed the price of …":** the list shows the new one now. Look at it, then press **Ordered** again.
- **A store sells by the case, and the line says boxes:** the page doesn't know that yet. Open the supply, **Change this supply**, add the store there and choose the case under **Sold as**.
- **"This order still has to be approved in Purchase":** your Purchase app asks a second person from a certain amount on. That stays so.
- **"Odoo has a question about this delivery":** take it in on Odoo's own page this time. Nothing was booked twice.
- **The number is wrong:** count again. That is all.
- **It says that one lasts three days, and that can't be right:** it learns from two counts on, with at least a week between them. After three or four it is good. Did somebody bring something without pressing **It's here**? Then this stretch is left out at the next count. If somebody typed 0 by mistake, it can look a little too fast for a few weeks.
- **Nobody gets a message:** Does somebody have the tick? By email, Odoo needs an outgoing mail server, see **Settings > General Settings**. Whoever chose **In Odoo** in their preferences gets the messages inside Odoo instead.
- **The labels don't fit the sheet:** print at 100 %, on US Letter. There is no sheet for A4.

## Tests

```bash
docker compose exec -T odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i easy_supplies --test-tags /easy_supplies --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database. They make a database called `test`, and with two databases on one server the labels need the change in step 5.

## What was tested, and what wasn't

Tested on a new Odoo 20 Community in Docker, with the newest and with the first official build: more than a hundred automatic tests, among them every line of the table above, also over the API, two companies, a branch, a company without a warehouse, supplies on the same order as things you sell, the value of the stock, and the two nights on which the clocks change. And a script in a real browser (Chromium), at the size of a phone and of a desktop, which does everything in step 6 and checks the result. It also lets three people save the same shelf, and two people press "Ordered" and "It's here", in the same second. Looked at with nothing on the list, and with 300 supplies: the page opens in less than two seconds. A program read the codes from the finished labels.

Not tested: real phones and their cameras, labels on real paper, label printers, a real mail server, other browsers and other languages, and Odoo Enterprise.

What it doesn't have: a scanner inside the page (the phone's camera is enough), expiry dates, budgets, prices in steps (it takes the one for the smallest amount, and you type another), and orders that go to a store by themselves.

## Take it off again

**Apps**, remove the filter, search for **Easy Supplies**, click its three dots, and choose **Uninstall…**. The products, counts, purchase orders, places and stores stay in Odoo. What goes: the tick, where things are kept, your first guesses, what people said with their photos, the settings, and the page itself. The labels lead nowhere then. Make a backup first.

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: your shelves, your stores, your rules, in the Odoo you already have. Contact us at [kavalo.ai](https://www.kavalo.ai).
