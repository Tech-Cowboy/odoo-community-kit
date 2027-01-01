import logging
import signal
import sys
import time
from argparse import SUPPRESS
from contextlib import suppress
from datetime import datetime, timezone
from itertools import takewhile
from zoneinfo import ZoneInfo

import psycopg2

from odoo.addons.nightly_backup.engine import helper, inside, make, notes, plan, restore, s3, sheet, trial
from odoo.addons.nightly_backup.engine.places import place_of
from odoo.addons.nightly_backup.engine.problems import Problem, size
from odoo.cli import Command
from odoo.tools import config

_logger = logging.getLogger(__name__)
WAIT = 10  # seconds, so that somebody can read it. A small database is back in less.


class Backup(Command):
    """Nightly Backup: makes backups, shows them, tries them out and brings them back."""

    epilog = """
        odoo backup                                         the helper: stays, and makes the backups when they are due
        odoo backup now -d nursery                          makes one now
        odoo backup list -d nursery                         shows all of them
        odoo backup try -d nursery                          brings the newest one back, compares, and deletes that copy again
        odoo backup restore nursery-copy -d nursery         brings it back as a safe copy next to the real one
        odoo backup restore nursery --real --sheet < file   after an emergency: brings it back as the real one, with your emergency sheet
    """

    def run(self, args):
        self.parser.add_argument("-d", "--database", help="whose backups")
        self.parser.add_argument("--sheet", action="store_true", help="read the emergency sheet from the input, when there is no database any more")
        self.parser.add_argument("--backup", metavar="NAME", help="which one, as “odoo backup list” calls it. Without this, it is the newest one")
        self.parser.add_argument("--real", action="store_true", help="after an emergency: nothing is switched off, people go on working in it")
        self.parser.add_argument("--by-helper", action="store_true", help=SUPPRESS)  # it writes a log. People want to read a sentence.
        words = list(takewhile(lambda word: not word.startswith("-"), args))  # what to do comes first. All the rest are options, ours or Odoo's.
        said, rest = self.parser.parse_known_args(args[len(words):])
        said.what, said.name = [*words, None, None][:2]
        if said.what not in (None, "now", "list", "try", "restore") or len(words) > 2:
            self.parser.error(f"“{' '.join(words)}” is nothing that it can do")
        quiet = ["odoo.sql_db:WARNING"] if not said.what or said.by_helper else [":WARNING", "odoo.addons.nightly_backup.engine:ERROR"]
        quiet = [f"--log-handler={what}" for what in quiet]
        config.parse_config([*rest, *quiet, *(["-d", said.database] if said.database else [])], setup_logging=True)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit("Stopped."))
        if said.what and not said.by_helper:
            speak(s3.__name__)
        try:
            if not said.what:
                helper.run(rest)
            elif said.what == "now":
                print(f"{make.make(self.database(said))} is there, was read back and compared.")
            elif said.what == "try":
                came = trial.try_it(self.database(said))
                print(f"The newest one came back: {came['records']:,} records in {came['tables']} tables, {came['files']:,} files. The copy is deleted again.")
            else:
                getattr(self, f"_{said.what}")(said, self.settings(said))
        except (Problem, psycopg2.OperationalError) as problem:
            sys.exit(1 if said.by_helper else f"\n{problem}{getattr(problem, 'instead', '')}")
        except KeyboardInterrupt:
            sys.exit("\nStopped.")
        except Exception as error:
            if said.by_helper or not said.what:  # that one writes a log
                raise
            _logger.debug("It happened here:", exc_info=True)
            sys.exit(f"\nSomething went wrong that nobody has thought of: {type(error).__name__}: {error}\n"
                     "Nothing half stays behind. To see where it happened, give the same command with --log-handler=:DEBUG")

    def database(self, said):
        if not said.database:
            self.parser.error("whose backup? Say it with -d and the name of the database")
        try:
            with notes.cursor(said.database) as cr:
                there = notes.is_installed(cr)
        except psycopg2.OperationalError:
            there = False
        if not there:
            raise Problem("stranger", name=said.database)
        return said.database

    def settings(self, said):
        """From the database itself, or from the emergency sheet when it is gone."""
        if said.sheet:
            return sheet.read(sys.stdin.read())
        with notes.cursor(self.database(said)) as cr:
            return notes.settings_of(cr)

    def _list(self, _said, settings):
        place = place_of(settings)
        everything = place.backups()
        for name in place.whole() or [None]:
            print(f"{name}   {when(name, settings)}   {size(sum(everything[name].values())):>8}" if name else "There is no backup here yet.")

    def _restore(self, said, settings):
        if not said.name:
            self.parser.error("under which name? For example: odoo backup restore nursery-copy -d nursery")
        place = place_of(settings)
        whole = place.whole()
        if not whole:
            raise Problem("none")
        if said.backup and said.backup not in whole:
            raise Problem("unknown", name=said.backup)
        name = said.backup or whole[0]

        def say(step, about, contents):
            short = contents["short"].details if step == "tight" else {}
            files = f"{contents['files']:,} files, exactly as many as in the backup"
            if contents["missing"]:
                files += f" ({contents['missing']} were missing on the disk before already)"
            print({
                "there": f"  Careful    a folder with files of an earlier {said.name} is still here. At the end, it is moved aside, and nothing of it is lost.\n"
                         "             Does an Odoo on another database server still work with it? It would lose its files. So stop this now,\n"
                         f"             in Docker with “docker compose restart backup”, otherwise with Ctrl+C. It goes on in {WAIT} seconds.",
                "found": f"The backup from {when(name, settings)} of the database {about['database']}, Odoo {contents['odoo']}",
                "database": f"  Database   {sum(contents['tables'].values()):,} records in {len(contents['tables'])} tables, all of them there",
                "files": f"  Files      {files}",
                "safe": "  Made safe  no emails, no scheduled jobs, and Odoo's own connections to the outside are off",
                "tight": f"  Careful    this may need {short.get('needed')}, if the database lies on this disk as well, and {short.get('free')} are free",
                "aside": f"\nThe folder with files of an earlier {said.name} is here now:\n{contents.get('aside')}",
                "accents": "  Careful    some indexes are missing, because PostgreSQL lets only a superuser make them. Odoo finds the same, only slower.\n"
                           f"             What a superuser can do about it, in {said.name}: ALTER FUNCTION unaccent(text) IMMUTABLE;\n"
                           f"             Then restart Odoo, and make the indexes with: odoo -d {said.name} -u all --stop-after-init",
            }[step], flush=True)
            if step == "there":
                time.sleep(WAIT)

        try:
            contents = restore.bring_back(place, name, settings.get("passphrase", ""), said.name, real=said.real, say=say)
        except Problem as problem:
            older = next(iter(whole[whole.index(name) + 1:]), None)
            if older and problem.what in ("damaged", "different", "fewer", "restore"):  # only this one is broken
                problem.instead = f"\n\nThe one before it is from {when(older, settings)}.\nTo bring that one back, give the same command with: --backup {older}"
            raise
        if missing := restore.missing_addons(contents):
            print(f"\nThese add-ons are missing on this server, and Odoo needs them: {', '.join(missing)}")
        with notes.cursor(said.name) as cr:
            if said.real and said.sheet:
                notes.keep(cr, "sheet", sheet.mark(notes.settings_of(cr)))  # you have it, so the page doesn't have to ask for it
            cr.execute("SELECT value FROM ir_config_parameter WHERE key = 'web.base.url'")
            address = (cr.fetchone() or ["http://localhost:8069"])[0]
            newest = next(iter(notes.lines(cr)), {})
        if said.real and (newest.get("problem") or {}).get("what") == "other":
            print("\nUntil now, another server made its backups here. This one makes none before you say that the other one is gone:\n"
                  "open Nightly Backup, and click on “This server takes over”.")
        print(f"\n{said.name} is ready. {'Start Odoo again now, and everybody can go on.' if said.real else look_at_it(place, address, said.name)}")


def speak(name):
    """Somebody sits in front of it and reads. They want to see sentences, not the lines of a log."""
    logger, out = logging.getLogger(name), logging.StreamHandler()
    out.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(out)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def look_at_it(place, address, name):
    """The address in the backup is that of the server that made it. Who practises on a second one must not work in the real database by mistake."""
    with suppress(Problem):
        if place.owner() == inside.server():
            return f"Look at it: {address}/web?db={name}"
    return f"Look at it on this server: its own address, and then /web?db={name}"


def when(name, settings):
    there, now = plan.moment(name).astimezone(ZoneInfo(settings["zone"])), datetime.now(timezone.utc)
    if plan.from_the_future(there, now):
        return f"{there:%A, %B %-d, %Y, %-I:%M %p} (the clock was wrong then)"
    minutes = max((now - there).total_seconds(), 0) / 60
    number, unit = (minutes, "minute") if minutes < 120 else (minutes / 60, "hour") if minutes < 2880 else (minutes / 1440, "day")
    ago = f"{int(number)} {unit}{'' if int(number) == 1 else 's'} ago" if minutes >= 1 else "just now"
    return f"{there:%A, %B %-d, %Y, %-I:%M %p} ({ago})"
