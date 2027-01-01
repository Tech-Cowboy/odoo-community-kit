# Nightly Backup: every night, outside of your server, and it comes back

A backup is only worth something if it comes back. This one is read back every night right after it was made. And you can try the whole way back before you need it.

- **Every night, everything:** the whole database and all files, both from the same moment, encrypted, into a bucket in the cloud or onto another disk.
- **One page, one glance:** green, or red with a sentence that says what to do. When a night is missing, every administrator gets an email, once a day until it works again.
- **Old ones go by themselves.** All backups of the last 30 days stay, and the first one of each of the last 12 months. It never touches anything else that lies there, and never the last good one.
- **The way back is one command.** As a harmless copy next to the real database, to look something up. Or as the real one, after an emergency. Everything is counted and compared.
- **It can try that by itself,** every Sunday.

![Thirty good nights, and what is in the last backup](backup-page.png)

This is our own code, written by Kavalo. It isn't made by Odoo, and it has nothing to do with the backups of Odoo Online or Odoo.sh. The copies are made by PostgreSQL's own programs, `pg_dump` and `pg_restore`.

## Why it needs a small program of its own

Odoo's scheduled jobs are not made for this. Odoo stops everything that takes longer than two minutes, and restarts itself to get rid of it. A big database takes longer. So the backups are made by a second small container, **the helper**, from the same image as Odoo. It looks once a minute if there is something to do. If Odoo is slow, busy, or can't start at all, the helper still does its work.

## What you need

- Odoo 20 Community **on a server of your own**, where you can type commands. It doesn't work on Odoo Online or Odoo.sh.
- A place outside of that server: a bucket at Cloudflare R2, Backblaze B2 or Amazon S3, or another disk or network drive. You can practice without any of them, see step 3.
- For the emails: an outgoing mail server in Odoo.
- Free room on the server only for bringing one back, as much as your database and your files. Making backups into a bucket needs none.
- A test database to try it in first.

| Module | What it does | Needs |
|---|---|---|
| `nightly_backup` | Everything on this page | Discuss (installed with it if it is missing) |

Odoo knows two more ways: the page `/web/database/manager`, and the command `odoo db dump`. Both are fine for one copy by hand. They don't come back every night, and they don't tell you when something is wrong.

## 1. Start Odoo and add the package

You need Docker. In this folder:

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
```

Open http://localhost:8069 and create a database called `nursery`. Keep the master password somewhere safe. Then:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i nightly_backup --stop-after-init --http-port 8099'
docker compose restart odoo
```

Already have an Odoo 20 server? Copy `addons/nightly_backup` into your addons folder, restart Odoo, turn on developer mode, choose **Apps > Update Apps List**, and activate **Nightly Backup**. `nursery` is then the name of your own database.

## 2. Fill in the made-up company (optional)

Only for an empty test database. It needs the apps Contacts and Project:

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d nursery -i contacts,project --stop-after-init --http-port 8099'
docker compose restart odoo
docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d nursery --http-port 8099' < demo/backup.py
```

You get a plant nursery with six people, 16 customers and a board of twelve orders, with pictures and papers. So there is something to lose, and you see at once if it is back.

## 3. Start the helper

**To practice,** with a bucket on this computer. No account, no costs. It lies on the same disk as Odoo, so it is no real backup:

```bash
echo "BUCKET_KEY=practice" >> .env
echo "BUCKET_SECRET=$(openssl rand -hex 16)" >> .env
echo "COMPOSE_FILE=docker-compose.yml:docker-compose.backup.yml:docker-compose.bucket.yml" >> .env
```

**For real,** only this:

```bash
echo "COMPOSE_FILE=docker-compose.yml:docker-compose.backup.yml" >> .env
```

On Windows, write `;` instead of `:` between the names of the files. Then, either way:

```bash
docker compose up -d
docker compose logs backup
```

The log has to say **The helper is here.**

You have a `docker-compose.yml` of your own? Copy the part `backup` from `docker-compose.backup.yml` into it. What counts: the same image as Odoo, the same database server, the same add-ons, and the same volume for the files. Without Docker, see [further down](#without-docker).

## 4. A place outside of your server

A backup holds everything about everybody. So the bucket is **private**, it is used **for nothing else**, and the key **can only reach this one bucket**.

We tried this with several servers for buckets that anybody can run themselves, but not with an account at Cloudflare, Backblaze or Amazon. The steps for those are from their own instructions, which are linked. Names of buttons there can change.

**The bucket to practice.** Open http://localhost:9001, log in with the key `practice` and the secret from `grep BUCKET_SECRET .env`. **Create Bucket**, name `nursery-backup`, **Create**. In step 5, its address is `http://bucket:9000`.

**Cloudflare R2.** [Their instructions](https://developers.cloudflare.com/r2/get-started/s3/)

1. **Storage & databases > R2 > Overview > Create bucket.** Give it a name.
2. On the overview, **API Tokens > Manage > Create Account API token**. Permission **Object Read & Write**, **Apply to specific buckets only**, and choose your bucket.
3. Keep what you see now: the Access Key ID, the Secret Access Key, which is shown only once, and the address, `https://<your account>.r2.cloudflarestorage.com`.

**Backblaze B2.** [Their instructions](https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys)

1. Create a bucket, **private**. Then open its **Lifecycle Settings** and choose **Keep only the last version of the file**. Otherwise B2 keeps everything that is ever deleted, and you go on paying for it. [Why](https://www.backblaze.com/docs/cloud-storage-lifecycle-rules)
2. **Application Keys > Add a New Application Key**. Allow access to this one bucket, **Read and Write**. The `keyID` is the key. The `applicationKey` is the secret one, and it is shown only once.
3. The address is the **Endpoint** of the bucket, for example `s3.us-west-004.backblazeb2.com`.

**Amazon S3.** [Their instructions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/example-policies-s3.html)

1. Create a bucket, and leave **Block all public access** on.
2. In IAM, create a user only for this, with this policy, and an access key for it. `nursery-backup` is the name of your bucket, twice:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:ListBucketMultipartUploads"], "Resource": "arn:aws:s3:::nursery-backup"},
       {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"], "Resource": "arn:aws:s3:::nursery-backup/*"}
     ]
   }
   ```
3. The address is `https://s3.us-east-1.amazonaws.com`, with your own region in it.

**Another disk or a network drive.** Make a folder on it that belongs to the user of Odoo. In the official image, that is number 100:

```bash
sudo mkdir -p /mnt/other-disk/odoo && sudo chown 100:101 /mnt/other-disk/odoo
```

In `docker-compose.backup.yml`, take the `#` away in front of `- /mnt/other-disk:/backups`, and write `- /mnt/other-disk/odoo:/backups` there. Then `docker compose up -d`. In step 5, the folder is `/backups`. If the disk isn't connected one night, nothing is written, and you hear about it.

## 5. Say where to

Open **Nightly Backup** and click on **Set it up**. Later, you find the same page there under **Settings**.

| Field | What goes in |
|---|---|
| Place | **A bucket in the cloud**, or **A folder on another disk** |
| Address, Name, Key, Secret key | What you kept in step 4. The name is only the name of the bucket, without a folder behind it. Leave **Region** empty. Only a server of your own may want one. |
| Every night at | The hour, and the time zone of your business. If the server is off then, the backup is made as soon as it is back. |
| Keep them | How many days all of them stay, and for how many months the first one of each |
| Encrypt the backups | Leave it on, and leave the passphrase empty. Then a strong one is made for you. |
| Try it every Sunday | See [step 7](#7-try-it-before-you-need-it) |
| Address to call | See [An alarm that isn't on your server](#an-alarm-that-isnt-on-your-server) |

Click on **Save**. The first backup begins at once. On the page **Nightly Backup** you see how far it is.

## 6. Save the emergency sheet

On the page, click on **Save the sheet**. It is a small text file with everything that is needed to bring your database back when the server is gone: the address, the key, and the passphrase.

Put it into your password manager, or print it and put it into a drawer. Not on this server, and not into the bucket.

**Without the passphrase, nobody can open your backups. Not you, not us, nobody. If it was only on the server, and the server is gone, all your backups are lost with it.**

Whoever has the sheet can read your backups. When you change the key or the passphrase, the page asks you to save it once more.

## 7. Try it, before you need it

On your server, in the folder of Odoo:

```bash
docker compose exec backup odoo backup restore nursery-copy -d nursery
```

```text
The backup from Saturday, December 26, 2026, 2:08 PM (2 minutes ago) of the database nursery, Odoo 20.0-20261215
  Database   28,419 records in 285 tables, all of them there
  Files      57 files, exactly as many as in the backup
  Made safe  no emails, no scheduled jobs, and Odoo's own connections to the outside are off

nursery-copy is ready. Look at it: http://localhost:8069/web?db=nursery-copy
```

Your usual login works in the copy. "Made safe" is Odoo's own way to make a copy harmless, it calls that *neutralized*, and shows a red banner. An add-on of somebody else that talks to another program does that only if it has thought of copies, with a file `data/neutralize.sql` in it. So look at such an add-on before you work with it in a copy: what you do there could arrive at the other program.

As long as there are two databases, Odoo asks everybody who isn't logged in which one they want, and a website doesn't open. So delete the copy when you are done:

```bash
docker compose exec backup odoo db drop nursery-copy
```

**Or let it try by itself.** **Try it out** on the page does the same, compares, and deletes the copy again. In the settings, **Try it every Sunday** does it every week. Nobody notices anything: until a database is complete, it has a name that nobody can guess, Odoo doesn't show it, and nobody can log in to it. If one doesn't come back, the page turns red, you get an email, and the next backups are tried as well until one of them does. If this server has no room for a second database, that says nothing about the backup: nothing turns red, and the page says so next to the button.

![The commands for one of the nights](backup-bring-back.png)

## The emergency

You need your emergency sheet. Bringing a backup back only reads it, so the backup itself can't break. And it never overwrites a database: if something goes wrong in the middle, everything is as it was before. If only the database is gone or broken, and the server is still there, begin with step 4.

**You only practise?** Do it on a second server, all of it, but leave out `--real` in step 7. Then it is a harmless copy: no emails go out from it, and it makes no backups. Open it at the address of the second server, because your usual one leads to the real database. With `--real`, both servers would send the same emails to your customers.

1. Get a server with [Docker](https://docs.docker.com/engine/install/). It needs as much free room as your database and your files, twice.
2. Get this kit again, or the copy of your own folder if you have one. If you had other add-ons, copy them into the folder `addons`. They are not in the backup.

   ```bash
   git clone https://github.com/Tech-Cowboy/odoo-community-kit.git
   cd odoo-community-kit
   ```
3. Start an empty Odoo and the helper. If your backups are in a folder, write it into `docker-compose.backup.yml` first, as in [step 4 above](#4-a-place-outside-of-your-server).

   ```bash
   echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
   echo "COMPOSE_FILE=docker-compose.yml:docker-compose.backup.yml" >> .env
   docker compose up -d
   ```
4. Put your sheet into this folder. It is called `nursery-emergency-sheet.txt`. If you only have it on paper, type its last lines into a text file with that name, beginning with `place =`.
5. Stop Odoo, always. An Odoo that is set up for one database makes a new, empty one as soon as it doesn't find it, and then the name is taken.

   ```bash
   docker compose stop odoo
   ```
6. Is the broken database still there? Don't delete it yet, you may need something from it. Give it another name, and switch off its emails and its scheduled jobs. Otherwise both databases would do them from now on:

   ```bash
   docker compose exec backup odoo db rename nursery nursery-broken
   docker compose exec backup odoo neutralize -d nursery-broken
   ```
7. Bring the newest backup back:

   ```bash
   docker compose exec -T backup odoo backup restore nursery --real --sheet < nursery-emergency-sheet.txt
   ```

   At the end it says that `nursery` is ready. Then start Odoo again:

   ```bash
   docker compose start odoo
   ```

   If the command names add-ons that are missing, copy them into `addons` and restart Odoo. If the database was gone, but the folder with its files is still there, the command says so at the beginning and waits ten seconds. At the end, that folder is moved aside, and you read where it is now. Nothing of it is deleted.
8. Open Odoo and log in as always. If you did step 6, Odoo asks which database you want, as long as both are there. What people entered after that backup is missing, so ask them.
9. Open **Nightly Backup**. On the same server, it goes on by itself. On a new one it says **Another server makes its backups here**, because it can't know if the old one is really gone. If it is, click on **This server takes over**. Before that, the new one makes no backups.
10. A new server has a new address. Change where your domain points to.
11. When you don't need the broken one any more: `docker compose exec backup odoo db drop nursery-broken`

**You want an older one,** because the damage was done days ago:

```bash
docker compose exec -T backup odoo backup list --sheet < nursery-emergency-sheet.txt
docker compose exec -T backup odoo backup restore nursery --real --sheet --backup 2026-12-20_080000Z < nursery-emergency-sheet.txt
```

**The newest one is damaged?** Then the command says so, leaves everything as it was, and names the one before it. Give the same command with that name.

What was waiting at the moment of the backup happens once more. For example, an email that was just about to go out is sent a second time.

## Every day

| To do this | Do that |
|---|---|
| See if all is well | Open **Nightly Backup**. Or don't: administrators have a red mark in the top bar when something is wrong, and get an email |
| Make one now | **Back up now**, or `docker compose exec backup odoo backup now -d nursery` |
| Look something up from last week | **Bring back** next to that night shows you the command for a copy |
| See if it comes back | **Try it out** |
| Move to another bucket or disk | Change it in the settings. The first backup there is made at once. The older ones stay where they are, and are on the list again if you go back. |
| Move Odoo to another server | Move it as usual. Then open **Nightly Backup** there, and click on **This server takes over**. |
| Move to another PostgreSQL, a newer one for example | Give the new one a data folder of its own, with a second Odoo and helper. Or stop Odoo and the helper of the old one first. Two database servers with the same data folder take the files away from each other. |
| Give the database another name | Its backups begin anew, in a folder with the new name. The older ones stay in the old folder for good. Keep the sheet that you have for them, and save a new one. |
| Take another passphrase | Enter it in the settings, then save the sheet again. The older ones stay on it, because the older backups need them. |
| Back up several databases | Install the package in each one, and set it up there. One helper looks after all of them, and each gets its own folder in the bucket. |
| See everything in the bucket | `docker compose exec backup odoo backup list -d nursery` |

When a backup fails, the helper tries again after 5 minutes, after 15, after an hour, and then every hour. If there is still none after three hours, the email goes out.

![A night is missing, and the page says why](backup-red.png)

## When files are gone

The page always says how many of Odoo's files are missing on the disk, next to the number of files. Sometimes there are a few, and nobody needs them. If there are more than in the last good backup, the page turns red, everybody gets the email, and no older backup is cleared away. Usually somebody has moved Odoo and forgotten a part of its data folder, or cleared up in the wrong place. Parts of Odoo's own pages are in there, too, so even the login page can look broken then. The commands here work all the same.

The list on the page shows which backups still have them. Take the newest one of those, bring it back as a copy, and copy its files over. The files are called by their fingerprint, so nothing newer is overwritten:

```bash
docker compose exec backup odoo backup restore nursery-copy -d nursery --backup 2026-12-20_080000Z
docker compose exec backup cp -r --update=none /var/lib/odoo/filestore/nursery-copy/. /var/lib/odoo/filestore/nursery/
docker compose exec backup odoo db drop nursery-copy
```

Then click on **Look again now**. If you don't need these files, click on **Go on without them**, and older backups are cleared away again as usual.

## An alarm that isn't on your server

The email about a missing night comes from Odoo. If Odoo can't start, or the whole server is off, nobody is left there to write it. So let somebody else wait for the backup.

A service like [Healthchecks.io](https://healthchecks.io/docs/configuring_checks/) gives you an address for each check. Set its period to **1 day** and its grace time to a few hours, and enter the address in the settings of Nightly Backup under **Address to call after each good backup**. The helper calls it every time. When the call doesn't come, that service writes to you.

## Open a backup without Odoo

You don't depend on this package. Each backup is a folder with four files, and everyday tools open them. Download them from your bucket, and then:

```bash
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -in database.dump.enc -out database.dump
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -in files.tar.enc -out files.tar
```

`openssl` asks for the passphrase. `database.dump` is for `pg_restore`. `files.tar` is a plain archive, and what is in it belongs into the folder `filestore/nursery` of Odoo's data. `about.json` isn't encrypted: it says when the backup was made, which version of `pg_restore` it needs at least, and which fingerprint each file has. `contents.json.enc` holds how many records were in each table.

## Without Docker

Copy the package into your addons folder and install it as in step 1. You need PostgreSQL's programs in at least the version of your server, on Debian and Ubuntu the package `postgresql-client`. Then the helper is a service of its own, `/etc/systemd/system/odoo-backup.service`:

```ini
[Unit]
Description=Nightly Backup for Odoo
After=network-online.target postgresql.service

[Service]
User=odoo
Environment=ODOO_RC=/etc/odoo/odoo.conf
ExecStart=/usr/bin/odoo backup
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now odoo-backup
```

It takes the database, the password and the folders from Odoo's own file. The commands on this page then begin like this:

```bash
sudo -u odoo ODOO_RC=/etc/odoo/odoo.conf odoo backup list -d nursery
```

## If it doesn't work

The page, the email and the command all say what is wrong and what to do. Some of it, with a little more:

- **"The helper isn't running":** `docker compose up -d backup`, and then `docker compose logs backup`.
- **"The bucket refuses the key":** the key is wrong, deleted or expired. Make a new one and enter both parts. Then save the emergency sheet again.
- **"A backup could not be brought back when it was tried out":** it stays red until one comes back. Try it out once more, or click on **Back up now**: after a trial that failed, each new one is tried by itself.
- **"The key works, but it isn't allowed to do this":** it has to list, read, write and delete in this bucket. Without the list, nobody could find a backup in an emergency.
- **"The bucket doesn't show what is in it":** the address or the name of the bucket isn't quite right. It wrote something there, but doesn't find it again.
- **"Another server makes its backups here":** a second server has the same database, for example after an emergency. See step 9 of [The emergency](#the-emergency).
- **"… of Odoo's files are gone":** see [When files are gone](#when-files-are-gone).
- **"… is gone, or not as it was":** somebody, or a broken disk, has changed this one backup. It doesn't count any more, and the others are fine. If it was the newest, click on **Back up now**.
- **"Older ones could not be cleared away":** the new backup is fine. The reason stands next to it, and it is tried again after the next one.
- **"There is a database called nursery already", but you have lost it:** then Odoo has made a new, empty one with this name. Look into it to be sure. Then stop Odoo, delete it with `docker compose exec backup odoo db drop nursery`, and give the command again.
- **"Somebody is bringing nursery back right now":** the command goes on, even if its window was closed. Wait until `nursery` is there.
- **"… doesn't answer":** this comes after a good minute of trying. Is the server connected, and is the address right? In a container, `localhost` is the container itself. A bucket on the same computer needs another name, like `bucket` in step 4.
- **"… can't take it right now":** the other side is busy, or something is broken there. A server of your own may say only this when its disk is full.
- **"There is no room left where the backups go":** make it bigger, or keep fewer. The older backups are still there.
- **"The helper can't see Odoo's files":** it needs the same volume for `/var/lib/odoo` as Odoo.
- **"The folder … is empty, and our backups were in it":** the disk isn't connected. If it is a new disk, make a folder on it, and enter that one in the settings.
- **"This server can't copy a database of PostgreSQL …":** your database server is newer than the programs in the image. Take the newest `odoo:20.0` for the helper: `docker compose pull backup && docker compose up -d backup`.
- **"This database server is too old for the backup":** the new server needs at least the same version of PostgreSQL as the old one.
- **"Nothing was backed up, and nothing was even tried":** the helper runs, but it doesn't see this database. Are both connected to the same database server?
- **"There isn't enough room to bring it back" or "There was no room left before everything was back":** Odoo's disk has to hold the packed database, and then the files. PostgreSQL's disk needs as much as the database had before. If both are on one disk, it is stopped before that disk is full. Everything is as it was, so make room and give the command again.
- **"Careful: some indexes are missing":** the backup comes from a server where Odoo's user was a superuser of PostgreSQL, and here it isn't. Everything is there, and Odoo finds the same, only slower. The command names the line that a superuser can run, and how Odoo makes the indexes after that.
- **"PostgreSQL doesn't let the user … make a new database":** a superuser of PostgreSQL has to allow it once, with the line that the command names.
- **Bringing one back was interrupted,** because the power went or somebody closed the window: give the same command once more. What was half there is cleared away, and nobody ever got to see it. Only if that database server is gone for good, a folder `nightly-backup-…` with a long number stays in Odoo's data folder. Delete it, because the copy in it isn't encrypted.
- **You want to stop it yourself:** in Docker, `docker compose restart backup`. Ctrl+C isn't enough if the command has `-T` in it: then only the window closes, and the command goes on. Either way, everything is as it was before.
- **The bucket grows and grows:** see Backblaze in step 4. Your bucket keeps older versions of everything.
- **Odoo shows a list of databases, or offers to create one:** see the end of [step 7](#7-try-it-before-you-need-it), or [The emergency](#the-emergency).

## Good to know

- **Each backup is a whole one,** not only what is new. With 30 days and 12 months, reckon with 42 times the size that the page shows. Fewer days need less room.
- **Reading back is a download.** Every night, each backup travels up once and down once. In December 2026, [Cloudflare](https://developers.cloudflare.com/r2/pricing/) charges nothing for downloads, [Backblaze](https://www.backblaze.com/cloud-storage/pricing) nothing up to three times of what you store, and Amazon charges for them.
- **Not in it:** the code of your add-ons, `.env`, `docker-compose.yml`, `odoo.conf`, and certificates. Copy this folder once to somewhere else.
- **Rights in PostgreSQL** that you gave to other users of the database server, for example to a program that only reads for reports, aren't in it either. Give them again after an emergency.
- **A copy of the whole server,** with its disks, is the same server for the helper. So switch the helper off in there: `docker compose stop backup`.
- **If you keep more days than before,** the nights that were cleared away already look as if they were missing, until enough new ones are there.
- **Up to a day can be missing.** What people enter after the last backup isn't in it.
- **The key and the passphrase are in your database,** readable for administrators and for whoever runs the server. They never go into a log, an error or the list of running programs.
- **Without encryption,** everybody who gets into the bucket can read everything, the key too, and could change a backup without anybody noticing. With it, a changed backup is refused.
- **Whoever takes over your server can also delete the backups** with that key. Some clouds have locks against that. We haven't tried them.
- **The two nights when the clocks change** have one backup each, like all others.
- The helper needs about 300 MB of memory while it works, however big your database is.

## Tests

```bash
docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d test -i nightly_backup --test-tags /nightly_backup --stop-after-init --http-port 8099'
```

Run them on a copy of your server, not next to your real database. They really make backups of the test database and bring them back, under names that begin with `test-`, and delete those again. They take some minutes.

## What was tested, and what wasn't

Tested on Odoo 20 Community in Docker, on the first official build of Odoo 20 and on that of December 15, 2026, with the commands on this page:

- **The whole way,** in Chromium, on a computer and at phone size: setting it up, the first backup, the sheet, a copy next to the real database, deleting the database, and bringing it back with every record, file and picture.
- **The emergency on a new, empty server,** step by step as written above, with nothing but the sheet: first to practise, then for real, with the new server taking over. Also an older night, with a broken database that is still there, and with a leftover folder of files after the database was lost.
- **Somebody who keeps trying to log in while a backup is brought back,** on an Odoo for all databases and on one that was started for just this one. Nobody got in before everything was there, and nobody ever saw a half database.
- **Bringing one back is broken off:** killed after 4, 14 and 24 seconds, and with all containers killed at once. What was half there was gone a little later, and the real database and the backup were as before. The automatic tests break it off before every single step at the end.
- **Files that are gone:** most of them moved away, the page red, the email, and all of them back with the commands above.
- **A backup that somebody has damaged:** parts of it deleted, cut off or changed, also the small files that describe it. The others on the list still came back.
- **Little room, and other users of the database:** PostgreSQL with a disk of its own, and Odoo's files on one of 420 MB, too small for both. A second database server with the same data folder, where a backup came back while one was tried out on the first. And a database user that is no superuser. Also both on one disk that is too small: bringing one back was stopped in time, and Odoo went on.
- **What can go wrong, each one for real:** a bucket with a limit that is reached and one on a full disk, a wrong key, a key that may not list or not delete, a bucket that isn't there, a network that is gone for some seconds or for good while a backup is sent or read back, a helper that is stopped or killed in the middle of a backup or of a trial, a folder that is missing, closed, read-only or not connected, a helper without Odoo's files, and an Odoo that can't start.
- **A big one:** 5 GB with 182 files took a little more than two minutes to send and read back, with the bucket on the same computer. Odoo went on as quickly as before. It also works with only 400 MB of memory for the helper.
- **Buckets:** RustFS, versitygw, MinIO, SeaweedFS and Garage, all of them servers that you run yourself.
- **PostgreSQL:** backups of versions 17 and 19. One of 17 was also brought back on 16 and on 19.
- The automatic tests also cover uploads and deletions while a backup runs, two backups at the same moment, the two nights when the clocks change, and who may do what over the API.
- **Without Odoo:** a backup opened with `openssl`, `pg_restore` and `tar` alone.

Not tested: a real account at Cloudflare R2, Backblaze B2 or Amazon S3. A real power cut, instead of killed programs. A server without Docker: the helper was tried with nothing but a configuration file, but not the service itself. Network drives, a slow line, databases of more than 5 GB, a real mail server, Healthchecks.io itself (only the call), locks on a bucket, other browsers and other languages.

## Take it off again

**First save the emergency sheet.** With the package, the key and the passphrase go away. The backups stay where they are, and so does the way back with the sheet.

**Apps**, search for **Nightly Backup**, click its three dots, and choose **Uninstall…**. Then stop the helper, and take its file out of the line `COMPOSE_FILE` in `.env`:

```bash
docker compose rm -sf backup
```

## License

LGPL-3, see `LICENSE` and `COPYING`. No warranty. Odoo is a trademark of Odoo S.A. Kavalo is independent and not affiliated with Odoo. Odoo has not checked, approved or endorsed this. The names of the clouds belong to their owners.

Made by [Kavalo](https://www.kavalo.ai). **We can build this for you**: set up on your server, tried out together with you, and somebody who looks when it turns red. Contact us at [kavalo.ai](https://www.kavalo.ai).
