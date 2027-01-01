"""What the helper and Odoo know from each other: the settings, and one line for each backup.

This is plain SQL and not Odoo's models, because it has to work while Odoo can't start. The table belongs to the model nightly.backup."""
import contextlib
import json
import re
from datetime import datetime, timezone

import psycopg2
from psycopg2.extras import Json

from odoo.sql_db import db_connect
from odoo.tools import SQL

from . import plan
from .places import ABOUT, broken, name_of
from .problems import Problem

SETTINGS = "nightly_backup."  # how our system parameters begin
LOCK = 2026_12_25  # any number will do, as long as everybody here uses the same
USUAL = {"hour": "2", "zone": "UTC", "days": "30", "months": "12"}  # what counts as long as nobody has chosen anything else


@contextlib.contextmanager
def cursor(db):
    with contextlib.closing(db_connect(db).cursor()) as cr:
        yield cr
        cr.commit()


def settings_of(cr):
    """Everything under Settings > Nightly Backup, and the folder of this database: its name and a piece of its number. A copy of the database
    has the same name on another server, or the same number if it was moved, but hardly ever both."""
    cr.execute("SELECT key, value FROM ir_config_parameter WHERE key = 'database.uuid' OR key LIKE %s", [SETTINGS.replace("_", r"\_") + "%"])
    found = {key.removeprefix(SETTINGS): value for key, value in cr.fetchall() if value and value != "False"}
    number = found.pop("database.uuid", "")
    return {**USUAL, **found, "series": f"{re.sub(r'[^A-Za-z0-9.-]', '_', cr.dbname)}-{number[:8]}", "database": cr.dbname}


def is_installed(cr):
    cr.execute("SELECT to_regclass('ir_module_module') IS NOT NULL AND to_regclass('nightly_backup') IS NOT NULL")
    if not cr.fetchone()[0]:
        return False  # another program's database, or one that Odoo is just making
    cr.execute("SELECT 1 FROM ir_module_module WHERE name = 'nightly_backup' AND state IN ('installed', 'to upgrade')")
    return bool(cr.fetchone())


def is_a_copy(cr):
    cr.execute("SELECT 1 FROM ir_config_parameter WHERE key = 'database.is_neutralized' AND lower(value) IN ('true', '1', 't')")
    return bool(cr.fetchone())


# ------------------------------------------------------------ one at a time
@contextlib.contextmanager
def alone(db):
    """Only one backup of a database at a time. PostgreSQL lets go of this lock by itself when the program ends, in whatever way it ends."""
    with contextlib.closing(db_connect(db).cursor()) as cr:
        cr.execute("SELECT pg_try_advisory_lock(%s)", [LOCK])
        free = cr.fetchone()[0]
        cr.commit()
        if not free:
            raise Problem("busy")
        try:
            yield
        finally:
            with contextlib.suppress(psycopg2.Error):
                cr.execute("SELECT pg_advisory_unlock(%s)", [LOCK])
                cr.commit()


def is_running(cr):
    """Somebody holds the lock. So this is still right after a power cut, when the line of the backup says "running" for ever."""
    cr.execute("""SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted AND objid = %s
                     AND database = (SELECT oid FROM pg_database WHERE datname = current_database())""", [LOCK])
    return bool(cr.fetchone())


# ------------------------------------------------------------ one line for each backup
def note(cr, line, **values):
    values = {name: Json(value) if isinstance(value, dict) else value for name, value in values.items()}
    cr.execute(SQL("UPDATE nightly_backup SET %s, write_date = now() AT TIME ZONE 'UTC' WHERE id = %s",
                   SQL(", ").join(SQL("%s = %s", SQL.identifier(name), value) for name, value in values.items()), line))


def new_line(cr, name, series=None):
    settings = settings_of(cr)
    cr.execute("""INSERT INTO nightly_backup (name, place, series, state, started, create_uid, write_uid, create_date)
                       VALUES (%s, %s, %s, 'running', %s, 1, 1, now() AT TIME ZONE 'UTC') RETURNING id""",
               [name, name_of(settings), series or settings["series"], plan.moment(name).replace(tzinfo=None)])
    return cr.fetchone()[0]


def begin(cr, name, night):
    """The line that is waiting since somebody has clicked on the button, or the one of this night that has failed before, or a new one.
    So one night is one line, however many tries it takes."""
    earlier = lines(cr, state="waiting") or [line for line in lines(cr, state="failed") if line["started"] >= night]
    line = earlier[0]["id"] if earlier else new_line(cr, name)
    note(cr, line, name=name, state="running", step="door", started=plan.moment(name).replace(tzinfo=None), finished=None,
          tries=(earlier[0]["tries"] or 0 if earlier else 0) + 1, done=0, problem=None)
    return line


def unfinished(cr):
    """Lines that say "running" although nothing runs: the server was switched off in the middle."""
    cr.execute("SELECT id FROM nightly_backup WHERE state = 'running'")
    for line, in cr.fetchall():
        note(cr, line, state="failed", step=None, finished=now(), problem={"what": "stopped"})


def lines(cr, **values):
    """All lines of the place that is chosen now, and of the folder of this database in it: from anywhere else, nobody can go back to one. The newest
    comes first, and at the very end what seems to be from the future, as in plan.newest_first. The database keeps world time without saying so. Here
    it is said."""
    settings = settings_of(cr)
    values = {"place": name_of(settings), "series": settings["series"], **values}
    where = SQL(" AND ").join(SQL("%s = %s", SQL.identifier(name), value) for name, value in values.items())
    cr.execute(SQL("""SELECT * FROM nightly_backup WHERE %s
                    ORDER BY started > (now() AT TIME ZONE 'UTC') + interval '1 hour', started DESC, id DESC""", where))
    return [{name: value.replace(tzinfo=timezone.utc) if isinstance(value, datetime) else value for name, value in line.items()} for line in cr.dictfetchall()]


def compare_with(cr, place):
    """The place is right, and the list follows it. After an emergency, the list is as old as the backup it came from, and somebody may have deleted
    something there by hand. The folder is that of the place: while a database is brought back, it still has another name. Returns the names of those
    that are damaged."""
    everything, known, damaged = place.backups(), {line["name"]: line for line in only_there(cr, place)}, set()
    for name in place.whole():
        line, about = known.get(name), None
        try:
            about = place.about(name)
            part = ABOUT if about["name"] != name else broken(about["parts"], everything[name])
        except Problem as problem:
            if problem.what != "damaged":  # the place itself doesn't answer
                raise
            part = ABOUT
        if part:
            damaged.add(name)
        elif line and line["state"] == "good" and line["started"] == plan.moment(name) and line["parts"] == about["parts"]:
            continue
        note(cr, line["id"] if line else new_line(cr, name, place.series), **(facts(about) if about else {}), state="failed" if part else "good", step=None,
             started=plan.moment(name).replace(tzinfo=None), finished=moment_of(about["finished"]) if about else now(), tries=1,
             problem={"what": "damaged", "part": part} if part else None)
    return damaged


def only_there(cr, place):
    """The lines of this place, without those of backups that are gone from it. What never became a backup stays for a while, see Making.clear_away()."""
    there, known = place.whole(), lines(cr, series=place.series)
    was = lambda line: line["state"] == "good" or (line["problem"] or {}).get("what") == "damaged"
    gone = [line["id"] for line in known if was(line) and line["name"] not in there]
    cr.execute("DELETE FROM nightly_backup WHERE id = ANY(%s)", [gone])
    return [line for line in known if line["id"] not in gone]


def facts(about):
    """What the list shows of a backup, from what is written about it."""
    length = {name.split(".")[0]: part["size"] for name, part in about["parts"].items()}
    return {"database_size": length["database"], "files_size": length["files"], "encrypted": bool(about["encrypted"]), "parts": about["parts"],
            "records": about.get("records", 0), "files": about.get("files", 0), "missing": about.get("missing", 0),
            "lost": about.get("lost", 0)}


def keep(cr, name, value):
    """One more setting, next to those that people make in Odoo."""
    cr.execute("""INSERT INTO ir_config_parameter (key, value, create_uid, write_uid, create_date, write_date)
                       VALUES (%s, %s, 1, 1, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC')
                  ON CONFLICT (key) DO UPDATE SET value = excluded.value""", [SETTINGS + name, value])


def forget(cr, name):
    cr.execute("DELETE FROM ir_config_parameter WHERE key = %s", [SETTINGS + name])


def passphrase(settings):
    """The one for new backups. When somebody changes it, the earlier ones stay in the lines below, because older backups still need them."""
    return next(iter(settings.get("passphrase", "").splitlines()), "") if settings.get("encrypt") else ""


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def moment_of(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)


def as_json(value):
    return json.dumps(value, indent=1, sort_keys=True).encode()
