"""Makes one backup: the database and the files of Odoo from the same moment, encrypted, sent, and then read back once from the first byte to the last."""
import contextlib
import logging
import time
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from . import back, bell, inside, notes, plan, seal
from .places import ABOUT, place_of
from .problems import HELP, Problem, size

_logger = logging.getLogger(__name__)


def make(db):
    """The whole way. Whatever goes wrong is written down, and nothing half stays behind."""
    with notes.alone(db):
        making = Making(db)
        _logger.info("%s: backup %s begins", db, making.name)
        try:
            making.go()
        except BaseException as error:  # also when somebody stops the program
            raise making.failed(error) from error
        _logger.info("%s: backup %s is there and was read back, %s", db, making.name, size(sum(part["size"] for part in making.about["parts"].values())))
        making.clear_away()
        bell.ring(making.settings)
        return making.name


class Making:
    """One backup while it is being made, and its line in the list."""

    def __init__(self, db):
        now = datetime.now(timezone.utc)
        self.db, self.name, self.place, self.about = db, now.strftime(plan.STAMP), None, None
        self.done, self.told, self.sent = 0, 0.0, False
        with notes.cursor(db) as cr:
            self.settings = notes.settings_of(cr)
            self.passphrase = notes.passphrase(self.settings)
            notes.unfinished(cr)
            self.older = notes.lines(cr, state="good")
            night = plan.last_planned(now, int(self.settings["hour"]), self.settings["zone"])
            self.line = notes.begin(cr, self.name, night)

    def say(self, **values):
        with notes.cursor(self.db) as cr:
            notes.note(cr, self.line, **values)

    def seen(self, length):
        """So and so many bytes more. The page hears about it every two seconds."""
        self.done += length
        if time.monotonic() - self.told > 2:
            self.told = time.monotonic()
            self.say(done=self.done)

    # ------------------------------------------------------------ step by step
    def go(self):
        self.place = place_of(self.settings)
        self.place.try_the_door(expected=bool(self.older))
        self.is_ours()
        with inside.snapshot(self.db) as (cr, moment):
            database, files = inside.weigh(cr)
            if self.older:  # the last copy of the database says better how big the next one gets than the database itself
                database = min(database, self.older[0]["database_size"] * 1.5)
            self.place.check_room(database + files)
            contents, wanted = inside.look(cr)
            before = next((line["missing"] for line in self.older if not line["lost"]), contents["missing"])  # in the last one that still had them
            self.about = {"name": self.name, "database": self.db, "what": "A backup of an Odoo database, made by Nightly Backup.", "help": HELP,
                          "encrypted": seal.HOW if self.passphrase else "", "pg_restore": contents["tools"], "parts": {},
                          "records": sum(contents["tables"].values()),
                          "files": contents["files"], "missing": contents["missing"], "lost": max(contents["missing"] - before, 0)}
            self.say(step="database", same_disk=self.place.is_beside_odoo())
            self.send("database.dump", inside.dump(self.db, moment), database)
        # The files come after the database. What somebody uploads in the meantime is one file too many, and that doesn't hurt. The other way round, the
        # database would know a file that isn't in the backup. And what somebody deletes in the meantime, Odoo keeps on the disk for another half an hour.
        self.say(step="files")
        self.send("files.tar", inside.pack(self.db), files)
        self.send("contents.json", [notes.as_json(contents)])
        self.read_back(contents, wanted)
        self.finish()

    def is_ours(self):
        """After an emergency, or when somebody only practises one, the same database is on a second server, and has the same folder here. If both made
        their backups in it, they would get mixed up, and clear away each other's. So the first one stays until somebody says that the other takes over."""
        server, owner = inside.server(), self.place.owner()
        if owner and owner != server and not self.settings.get("takeover"):
            raise Problem("other")
        if owner != server:
            self.place.belongs_to(server)
        with notes.cursor(self.db) as cr:
            notes.forget(cr, "takeover")

    def send(self, part, blocks, expected=0):
        """Encrypts it and sends it. How long it is and its fingerprint are noted for the way back."""
        length, fingerprint, self.sent = 0, sha256(), True

        def on_its_way():
            nonlocal length
            for block in seal.close(blocks, self.passphrase):
                length += len(block)
                fingerprint.update(block)
                self.seen(len(block))
                yield block

        file = f"{part}.enc" if self.passphrase else part
        self.place.put(f"{self.name}/{file}", on_its_way(), expected)
        self.about["parts"][file] = {"size": length, "sha256": fingerprint.hexdigest()}

    def read_back(self, contents, wanted):
        """What arrived is what counts. So all of it comes back once, is compared with what was sent, is opened with the passphrase, and has to make sense:
        as a copy of a database for PostgreSQL, and as a pile of files."""
        self.done = 0
        self.say(step="reading", done=0)
        fetch = lambda part: back.fetch(self.place, self.about, part, self.passphrase, self.seen)
        if lost := set(contents["tables"]) - back.tables_in(fetch("database.dump")):
            raise Problem("different", part="database.dump", said=", ".join(sorted(lost)[:9]))
        if lost := wanted - back.files_in(fetch("files.tar")):
            raise Problem("different", part="files.tar", said=", ".join(sorted(lost)[:9]))
        if back.contents(self.place, self.about, self.passphrase) != contents:
            raise Problem("different", part="contents.json")

    def finish(self):
        """Now it is a backup. This last file says so."""
        self.about["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if self.passphrase:
            self.about["mark"] = seal.mark(self.about, self.passphrase)
        self.place.put(f"{self.name}/{ABOUT}", [notes.as_json(self.about)])
        self.say(**notes.facts(self.about), state="good", step=None, finished=notes.now(), problem=None)

    # ------------------------------------------------------------ afterwards
    def failed(self, error):
        problem = error if isinstance(error, Problem) else Problem("stopped")
        if isinstance(error, Exception) and not isinstance(error, Problem):
            problem = Problem("crash", said=f"{type(error).__name__}: {error}"[:300])
            _logger.exception("%s: backup %s failed", self.db, self.name)
        else:
            _logger.warning("%s: backup %s failed: %s", self.db, self.name, str(problem).replace("\n", " "))
        with contextlib.suppress(Exception):  # if the database is gone as well, the helper finds this line later
            self.say(state="failed", step=None, finished=notes.now(), problem=problem.note())
        # If it has sent nothing yet, a folder of this name is from another server. And if nobody answers, the next good one clears it away, a day later.
        if self.sent and problem.what != "away":
            with contextlib.suppress(Exception):  # half a backup only costs room
                self.place.remove(self.name)
        return problem

    def clear_away(self):
        """Only after a good one, and only what is ours. If this doesn't work, the new backup is good all the same, and the page says so."""
        try:
            with notes.cursor(self.db) as cr:
                damaged = notes.compare_with(cr, self.place)
            everything, whole, now = self.place.backups(), self.place.whole(), datetime.now(timezone.utc)
            yesterday = (now - timedelta(days=1)).strftime(plan.STAMP)
            kept = self.kept(whole, damaged, now)
            try:
                for name in everything:
                    if name not in kept and (name in whole or name < yesterday):  # somebody may still be at work on a half one from today
                        self.place.remove(name)
                self.place.tidy()
            finally:
                with notes.cursor(self.db) as cr:
                    notes.only_there(cr, self.place)
            with notes.cursor(self.db) as cr:
                cr.execute("DELETE FROM nightly_backup WHERE state = 'failed' AND problem->>'what' != 'damaged' AND started < now() AT TIME ZONE 'UTC' - interval '90 days'")
        except Exception as error:
            problem = error if isinstance(error, Problem) else Problem("crash", said=f"{type(error).__name__}: {error}"[:300])
            _logger.warning("%s: old backups could not be cleared away: %s", self.db, str(problem).replace("\n", " "),
                            exc_info=not isinstance(error, Problem))
            self.say(uncleared=problem.note())

    def kept(self, whole, damaged, now):
        """As long as files are gone in Odoo that an older backup still has, all of them stay. And one that is damaged never takes the place of a good one."""
        if self.about["lost"]:
            return set(whole)
        keep = lambda names: plan.keep(names, int(self.settings["days"]), int(self.settings["months"]), self.settings["zone"], now)
        return keep(set(whole) - damaged) | keep(whole) & damaged
