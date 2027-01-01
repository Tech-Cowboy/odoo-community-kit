"""Brings a backup back, as a new database next to the others. It never overwrites one.

Usually the new database is a safe copy: Odoo's own way to make a database harmless ("neutralize") takes away its mail servers, its scheduled jobs and
its keys, before anybody can open it. After an emergency it is the real one, and stays as it was.

Until all of it is there and compared, nobody can get near it, see backstage.py."""
import contextlib
import logging
import os
import re
import shutil
import subprocess
import tempfile

import psycopg2.errorcodes

import odoo.modules
import odoo.modules.db
import odoo.modules.neutralize
from odoo.sql_db import db_connect
from odoo.tools import config
from odoo.tools.misc import find_pg_tool

from . import back, backstage, inside, notes, plan
from .places import broken
from .problems import Problem, size

_logger = logging.getLogger(__name__)
# PostgreSQL's newer tools set the first one, and servers before version 17 don't know it. The other is about a comment on an extension.
HARMLESS = r"transaction_timeout|must be owner of extension"
NO_INDEX = "functions in index expression must be marked IMMUTABLE"  # see accents()
SPARE = 200_000_000  # of Odoo's disk always stays free, because a full one stops everybody else, too
FULL = re.compile("No space left on device|Disk quota exceeded")


def bring_back(place, name, passphrases, target=None, real=False, known=None, say=lambda *what: None):
    """The backup `name` as the database `target`. Without one it is only a trial: all of it comes back, and goes away again without anybody seeing it.
    `known` are our own notes about its parts, if there are any: then nobody can have exchanged one. Returns what was in it."""
    about = place.about(name)
    if about.get("name") != name:  # an older or tampered backup slipped into this one's place; its own name inside no longer matches
        raise Problem("different", part=name)
    if known and known != about["parts"]:
        raise Problem("different", part=name)
    if part := broken(about["parts"], place.backups().get(name, {})):  # that shows at once, and not after an hour of work
        raise Problem("damaged", part=part)
    passphrase = back.passphrase_for(about, passphrases)
    contents = back.contents(place, about, passphrase)
    backstage.clear_up()
    with backstage.hold(target) if target else contextlib.nullcontext(True) as free:
        if not free:
            raise Problem("bringing", name=target)
        check(target, about, contents)
        say("found", about, contents)
        if target and os.path.lexists(folder := backstage.files_of(target)):  # before the work, so that there is time to stop it
            say("there", about, {**contents, "there": folder})
        if short := room(biggest(about) + contents.get("room", 0)):  # Maybe PostgreSQL has a disk of its own, nobody here knows. So restore() watches it.
            say("tight", about, {**contents, "short": short})
        with until_it_is_full(), backstage.new_database() as new:
            # First all of it comes here and is compared. Only then PostgreSQL gets to see it, because such a copy can hold any command.
            copy = backstage.desk(new) / "database.dump"
            with open(copy, "wb") as file:
                for block in back.fetch(place, about, "database.dump", passphrase):
                    file.write(block)
            marked = accents(new, contents)
            restore(copy, new, contents, marked)
            copy.unlink()
            files = compare(new, contents)
            if real:
                follow(new, place)
            else:
                make_safe(new)
            say("database", about, contents)
            if not marked:
                say("accents", about, contents)
            if room(biggest(about, "files.tar")):
                raise Problem("filled")
            folder = backstage.files_of(new)
            back.files_in(back.fetch(place, about, "files.tar", passphrase), folder)
            compare_files(files, folder, contents)
            say("files", about, contents)
            if not real:
                say("safe", about, contents)
            if target and (old := backstage.show(new, target)):
                say("aside", about, {**contents, "aside": old})
    return contents


def check(target, about, contents):
    """Everything that can be known before the work begins."""
    if target and (not odoo.modules.db.DB_NAME_RE.fullmatch(target) or len(target) > 63):
        raise Problem("name", name=target)
    if target and backstage.exists(target):
        raise Problem("exists", name=target)
    if hasattr(os, "getuid") and os.getuid() == 0 != os.stat(config["data_dir"]).st_uid:
        raise Problem("root")
    if short := room(biggest(about)):
        raise short
    with backstage.system() as cr:
        cr.execute("SELECT rolcreatedb OR rolsuper, rolname FROM pg_roles WHERE rolname = current_user")
        may, role = cr.fetchone()
        if not may:
            raise Problem("role", role=role)
        if (tools := inside.tools_version(cr)) < contents["tools"]:
            raise Problem("older_tools", then=contents["tools"], tools=tools)


# ------------------------------------------------------------ room
def biggest(about, begin=""):
    """What Odoo's disk has to hold for sure: the packed database, and when that is gone again, the files."""
    return max(part["size"] for name, part in about["parts"].items() if name.startswith(begin)) * 1.1


def room(needed=0):
    """Is Odoo's disk too small for that? A problem, or nothing."""
    needed, free = needed + SPARE, shutil.disk_usage(config["data_dir"]).free
    return Problem("small", needed=size(needed), free=size(free)) if free < needed else None


@contextlib.contextmanager
def until_it_is_full():
    """A disk that runs full in the middle says nothing about the backup, whoever notices it: we ourselves, PostgreSQL, or its program."""
    try:
        yield
    except Exception as error:
        if getattr(error, "pgcode", None) == psycopg2.errorcodes.DISK_FULL or FULL.search(str(error)):
            raise Problem("filled", said=getattr(error, "details", {}).get("said") or str(error)) from error
        raise


# ------------------------------------------------------------ the database
def accents(new, contents):
    """Odoo's search without accents needs a mark on this function, and a copy doesn't tell PostgreSQL about it. Only a superuser may set it. Without it,
    some indexes are missing, and Odoo finds the same, only slower. Says if everything is as it was."""
    if not contents.get("accents"):
        return True
    try:
        with notes.cursor(new) as cr:
            cr.execute("CREATE EXTENSION IF NOT EXISTS unaccent", log_exceptions=False)
            cr.execute("ALTER FUNCTION unaccent(text) IMMUTABLE", log_exceptions=False)
    except psycopg2.errors.InsufficientPrivilege:
        return False
    return True


def restore(copy, new, contents, marked=True):
    command = [find_pg_tool("pg_restore"), "--no-owner", "--no-acl", f"--dbname={new}", copy]
    with tempfile.TemporaryFile("w+") as errors, subprocess.Popen(command, env=inside.surroundings(), stdin=subprocess.DEVNULL, stderr=errors) as program:
        try:
            while program.poll() is None:
                if room():
                    raise Problem("filled")
                with contextlib.suppress(subprocess.TimeoutExpired):
                    program.wait(0.1)  # PostgreSQL can fill 200 MB in a second
        finally:
            program.kill()
        errors.seek(0)
        said = errors.read()
    harmless = re.compile(HARMLESS if marked else f"{HARMLESS}|{NO_INDEX}")
    problems = [line for line in said.splitlines() if line.startswith("pg_restore: error:") and not harmless.search(line)]
    if problems or program.returncode not in (0, 1):
        said = "\n".join(line[:200] for line in list(dict.fromkeys(problems))[:3]) or said[-600:]  # what comes after the first ones follows from them
        with backstage.system() as cr:  # an older server than the one of the backup often takes it, too, but PostgreSQL doesn't promise that
            then, now = contents["postgresql"], cr._cnx.server_version // 10000
        raise Problem("older_server", then=then, now=now, said=said) if now < then else Problem("restore", said=said)


def compare(new, contents):
    """Exactly as many records in every table as at the moment of the backup. Returns the files that belong to them."""
    with notes.cursor(new) as cr:
        rows = inside.count_rows(cr)
        cr.execute("ANALYZE")  # otherwise PostgreSQL has to guess for the first minutes, and Odoo is slow
        files = inside.files_known(cr)
    if different := [f"{table}: {rows.get(table, 0)} instead of {count}" for table, count in contents["tables"].items() if rows.get(table) != count]:
        raise Problem("fewer", said=", ".join(different[:9]))
    return files


def compare_files(files, folder, contents):
    os.makedirs(folder, exist_ok=True)
    there = sum(os.path.isfile(folder / name) for name in files)
    if there != contents["files"]:
        raise Problem("fewer", said=f"{there} files instead of {contents['files']}")


def follow(new, place):
    """When this backup was made, its own line still said "running", and the later ones were not there yet. And on a new server, the page has to say at
    once that no backups are made before somebody takes over, see Making.is_ours(). If the list can't be put right now, the next backup does it. In an
    emergency, that is no reason to give up."""
    try:
        with notes.cursor(new) as cr:
            notes.compare_with(cr, place)
            if place.owner() not in ("", inside.server()):
                line = notes.new_line(cr, f"{notes.now():{plan.STAMP}}", place.series)
                notes.note(cr, line, state="failed", finished=notes.now(), tries=1, problem={"what": "other"})
    except Exception:
        _logger.warning("The list of backups could not be compared with the place", exc_info=True)


def make_safe(new):
    """No emails, no scheduled jobs, no connections, and new numbers, so that nobody takes the copy for the real one."""
    with contextlib.closing(db_connect(new).cursor()) as cr:
        try:
            odoo.modules.neutralize.neutralize_database(cr)
        except Exception as error:
            raise Problem("neutralize", said=str(error)[:300]) from error
        cr.execute("UPDATE ir_config_parameter SET value = gen_random_uuid()::text WHERE key IN ('database.uuid', 'database.secret')")
        cr.commit()


def missing_addons(contents):
    """Add-ons that the database has installed, and this server doesn't have."""
    return sorted(name for name in contents["modules"] if not odoo.modules.Manifest.for_addon(name, display_warning=False))
