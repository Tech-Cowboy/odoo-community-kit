"""What can go wrong, in words that say what to do about it.

A backup only notes the short name of its problem. The page and the email make the sentences out of it in the language of whoever reads them,
and the command prints them in English. Nothing secret ever goes into a problem: no key, no passphrase, no whole address of the bell."""
import odoo.http  # noqa: F401 outside of a running Odoo, the translations look for it
from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__, default_lang="en_US")
HELP = "https://github.com/Tech-Cowboy/odoo-community-kit/blob/main/docs/backup.md"

WORDS = {  # short name: (what happened, what to do)
    # ---- where the backups go
    "missing": (_lt("Something is missing in the settings: %(names)s"), _lt("Fill it in under Settings > Nightly Backup.")),
    "away": (_lt("%(host)s doesn't answer"),
             _lt("Is this server connected to the internet, and is the address in the settings right?")),
    "address": (_lt("Nobody can open this address: %(address)s"),
                _lt("Copy the address of your bucket once more, and enter it under Settings > Nightly Backup.")),
    "key": (_lt("The bucket refuses the key"),
            _lt("Is the key still there, or has it expired? Make a new one where your bucket is, and enter both parts of it under Settings > Nightly Backup.")),
    "rights": (_lt("The key works, but it isn't allowed to do this"),
               _lt("It has to be able to list, read, write and delete files in the bucket %(bucket)s.")),
    "bucket": (_lt("There is no bucket called %(bucket)s"), _lt("Look at its name and its address under Settings > Nightly Backup.")),
    "slash": (_lt("The name of the bucket can't have a slash in it: %(bucket)s"),
              _lt("Enter only the name of the bucket under Settings > Nightly Backup. The folder in it is made by itself.")),
    "unseen": (_lt("The bucket doesn't show what is in it"),
               _lt("The helper has just written a small file, and it isn't on the list. Nobody could find a backup there in an emergency. "
                   "Look at the address and the name of the bucket under Settings > Nightly Backup.")),
    "other": (_lt("Another server makes its backups here"),
              _lt("It has the same database. So this one stopped before it wrote anything: together, they would clear away each other's backups. "
                  "Is the other server gone? Then click on “This server takes over”.")),
    "region": (_lt("The bucket is in another region"), _lt("Enter the right address or region under Settings > Nightly Backup.")),
    "clock": (_lt("The clock of this server is wrong"),
              _lt("A bucket refuses everything that seems to be more than 15 minutes old. Set the clock of the server.")),
    "full": (_lt("There is no room left where the backups go"), _lt("Make it bigger, or keep fewer backups. The older ones are still there.")),
    "later": (_lt("%(host)s can't take it right now"),
              _lt("What it says is below. If this server is your own, look if its disk is full.")),
    "refused": (_lt("%(host)s says no"), _lt("What it says is below.")),
    "folder": (_lt("The helper finds no folder %(folder)s"), _lt("It has to be there before. In Docker, name it under “volumes” of the backup service.")),
    "unplugged": (_lt("The folder %(folder)s is empty, and our backups were in it"),
                  _lt("Is the disk or the network drive connected? Nothing was written, so that this server doesn't fill up instead. "
                   "If it is a new disk, make a folder on it, and enter that one in the settings.")),
    "closed": (_lt("The helper isn't allowed to write into %(folder)s"),
               _lt("Give the folder to the user that runs Odoo. In the official image, that is the user with the number 100.")),
    "room": (_lt("Not enough room: %(needed)s needed, %(free)s free"), _lt("Make room, or keep fewer backups. Nothing was written.")),
    # ---- nobody is there who makes them
    "helper": (_lt("The helper isn't running"), _lt("Nothing is backed up without it. Start it on your server: docker compose up -d backup")),
    "late": (_lt("Nothing was backed up, and nothing was even tried"),
             _lt("The helper is running, but it doesn't look after this database. Is it connected to the same database server as Odoo?")),
    "trial": (_lt("A backup could not be brought back when it was tried out"),
              _lt("What went wrong is below. Try it out once more, or make a new backup: after this, each new one is tried by itself until one comes back.")),
    # ---- making one
    "busy": (_lt("Another backup of this database is running right now"), _lt("Wait until it is done.")),
    "stopped": (_lt("It was stopped in the middle"),
                _lt("Somebody switched off the server or the helper while it was running.")),
    "tools": (_lt("This server can't copy a database of PostgreSQL %(server)s"),
              _lt("Its own tools are of version %(tools)s, and they may not be older than the database. Take a newer image of Odoo for the helper.")),
    "no_tools": (_lt("PostgreSQL's tools are not on this server"), _lt("Install the package postgresql-client in the version of your database.")),
    "dump": (_lt("PostgreSQL could not make the copy"), _lt("What it says is below.")),
    "tar": (_lt("Odoo's files could not be packed"), _lt("What it says is below.")),
    "files": (_lt("The helper can't see Odoo's files"),
              _lt("There is no folder %(folder)s for it. It needs the same data folder as Odoo. In Docker, that is the volume “files”.")),
    "different": (_lt("%(part)s came back different from how it was sent"),
                  _lt("This one doesn't count. If it happens again, something is wrong with the place or the line to it.")),
    "damaged": (_lt("%(part)s is gone, or not as it was"),
                _lt("This backup was good. Then somebody has changed something where the backups are. It doesn't count any more.")),
    "lost": (_lt("%(count)s of Odoo's files are gone"),
             _lt("Only older backups still have these pictures and papers. So for now, none of them is cleared away. Look if Odoo's data folder is complete. "
                 "The instructions say how to get the files back.")),
    # ---- bringing one back
    "none": (_lt("There is no backup here"), _lt("Look at the place under Settings > Nightly Backup, or at the lines of your emergency sheet.")),
    "stranger": (_lt("Nightly Backup isn't installed in a database called %(name)s"),
                 _lt("Is the name right? If the database is gone, give the command your emergency sheet instead of its name.")),
    "unknown": (_lt("There is no backup called %(name)s"), _lt("“odoo backup list” shows all of them.")),
    "passphrase": (_lt("The passphrase doesn't fit this backup"),
                   _lt("It needs the one that was set when it was made. Nobody can open it without. If you are sure of it, somebody has changed the backup.")),
    "exists": (_lt("There is a database called %(name)s already"),
               _lt("A backup never overwrites one. Choose another name, or delete that database first.")),
    "bringing": (_lt("Somebody is bringing %(name)s back right now"),
                 _lt("It was started before, and goes on even if its window was closed. Wait until %(name)s is there.")),
    "name": (_lt("A database can't be called %(name)s"), _lt("Letters without accents, numbers, dots, hyphens and underscores work, up to 63 of them.")),
    "root": (_lt("Don't do this as root"), _lt("The files would belong to root, and Odoo could not open them. Do it as the user that runs Odoo.")),
    "older_tools": (_lt("PostgreSQL's tools here are too old for this backup"),
                    _lt("It was made with version %(then)s, and this server has %(tools)s. Take a newer image of Odoo.")),
    "older_server": (_lt("This database server is too old for the backup"),
                     _lt("The backup comes from PostgreSQL %(then)s, and this is %(now)s. Take a server that isn't older, in Docker: image: postgres:%(then)s")),
    "small": (_lt("There isn't enough room to bring it back: %(needed)s needed, %(free)s free"),
              _lt("Make room on the disk with Odoo's files. The backup itself isn't the problem.")),
    "filled": (_lt("There was no room left before everything was back"),
               _lt("So all of it was deleted again. Make room on the disk of the database, and on the one with Odoo's files. The backup itself isn't the problem.")),
    "role": (_lt("PostgreSQL doesn't let the user %(role)s make a new database"),
             _lt("Nothing can be brought back without that. A superuser of PostgreSQL allows it with: ALTER ROLE \"%(role)s\" CREATEDB")),
    "restore": (_lt("PostgreSQL could not bring the database back"), _lt("What it says is below. The half database was deleted again.")),
    "fewer": (_lt("Not everything came back"), _lt("What is different is below. The new database was deleted again. Try an older backup.")),
    "neutralize": (_lt("The copy could not be made safe"), _lt("So it was deleted again: it could have sent emails.")),
    "sheet": (_lt("This is no emergency sheet, or not all of it (missing: %(names)s)"),
              _lt("It is the text file that you have saved on the page of Nightly Backup. Give it to the command with < and its name.")),
    "crash": (_lt("Something went wrong that nobody has thought of"),
              _lt("What it says is below, and the log of the helper has more.")),
}


class Problem(Exception):
    def __init__(self, what, **details):
        super().__init__(what)
        self.what, self.details = what, details

    def __str__(self):
        return story(self.note())

    def note(self):
        """What is kept in the database."""
        return {"what": self.what, **self.details}


def words(note, translate=str):
    """(what happened, what to do). translate is env._ for somebody who reads it in Odoo."""
    return tuple(translate(text) % note for text in WORDS.get(note["what"], WORDS["crash"]))


def story(note, translate=str):
    """All of it: what happened, what to do, and what the other side said."""
    title, advice = words(note, translate)
    return "\n".join(filter(None, (f"{title}.", advice, note.get("said"))))


def size(number):
    """1234567 is "1.2 MB", counted in thousands like the disks and the clouds do."""
    for unit in ("bytes", "KB", "MB", "GB"):
        if number < 999.5:
            break
        number, unit = number / 1000, {"bytes": "KB", "KB": "MB", "MB": "GB", "GB": "TB"}[unit]
    return f"{number:.0f} {unit}" if number >= 99.5 or unit in ("bytes", "KB") else f"{number:.1f} {unit}"
