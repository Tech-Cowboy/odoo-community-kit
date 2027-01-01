"""Where a database stands while it is brought back: under a name that nobody can guess, and hidden from Odoo.

A database that is only half there must not meet anybody. As soon as it has its real name, Odoo opens it for every visitor. Then there is a login
too many in it, or it sends the emails that were waiting. So it gets its name at the very end, in four small steps, see show():

    1. The database gets its name, but stays closed. From here on, nobody else can take this name.
    2. If a folder with files is still there from a database that is lost, it is moved aside.
    3. The folder with the new files gets its name.
    4. The database opens.

If anything goes wrong before the fourth step, everything goes back to how it was, see take_away(). That also works later, when the power was gone:
a note on the database says that it is ours, and the names say how far it had come."""
import contextlib
import logging
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import psycopg2
from psycopg2 import sql

from odoo.sql_db import close_db, db_connect
from odoo.tools import config

from . import notes
from .problems import Problem

_logger = logging.getLogger(__name__)
OURS = "Nightly Backup is bringing this one back: "  # the note on a database that isn't finished. Its first name stands behind that.
BEGIN = "nightly-backup-"  # how that first name begins. Behind it: when it was, on which database server, and what nobody can guess.
FIRST_NAME = re.compile(BEGIN + r"\d{8}-\d{6}-[0-9a-f]{24}")


def desk(name):
    """A folder for the copy that isn't encrypted any more. It is there from the beginning to the very end, so whoever clears up looks for desks."""
    return Path(config["data_dir"]) / name


def files_of(name):
    return Path(config.filestore(name))


def aside(name, target):
    """Where a folder goes that is in the way. The time in it is the one in the first name of the database, so this is clear afterwards as well."""
    return files_of(f"{target}-before-{name[len(BEGIN):][:15]}")


# ------------------------------------------------------------ PostgreSQL
@contextlib.contextmanager
def system():
    """A cursor for what is about whole databases. PostgreSQL wants these commands outside of any transaction."""
    with contextlib.closing(db_connect(config["db_system"]).cursor()) as cr:
        cr._cnx.autocommit = True
        yield cr


def command(cr, text, *databases, values=None):
    cr.execute(sql.SQL(text).format(*map(sql.Identifier, databases)), values, log_exceptions=False)  # whoever called hears about it


def exists(db):
    with system() as cr:
        cr.execute("SELECT 1 FROM pg_database WHERE datname = %s", [db])
        return bool(cr.fetchone())


def server(cr):
    """Eight letters for this database server. While somebody moves to a new one, both can have the same data folder, and then each has to keep its
    hands off what belongs to the other: it doesn't see the other's databases, and not that somebody is at work on them."""
    try:
        cr.execute("SELECT system_identifier FROM pg_control_system()", log_exceptions=False)
        number = cr.fetchone()[0]
    except psycopg2.errors.InsufficientPrivilege:  # everybody may ask for it, unless somebody has forbidden it
        number = f"{cr._cnx.info.host}:{cr._cnx.info.port}"
    return sha256(str(number).encode()).hexdigest()[:8]


@contextlib.contextmanager
def hold(name):
    """Says if nobody else is at work on this name, and keeps it until the end. PostgreSQL lets go of it by itself when a program ends, in whatever way."""
    with system() as cr:
        cr.execute("SET idle_session_timeout = 0")  # this line only waits, for as long as the work takes
        cr.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s))", [notes.LOCK, name])
        free = cr.fetchone()[0]
        try:
            yield free
        finally:
            if free:
                with contextlib.suppress(psycopg2.Error):
                    cr.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", [notes.LOCK, name])


def settle():
    """Waits until everything is really on the disk. Otherwise the power could go, and PostgreSQL would know the new name, but the folder wouldn't have it."""
    if hasattr(os, "sync"):
        os.sync()


# ------------------------------------------------------------ from the beginning to the end
@contextlib.contextmanager
def new_database():
    """An empty database, by its first name. At the end it is gone again, unless it was shown to everybody.

    It is marked as a template, and Odoo leaves those out of its list. So Odoo doesn't ask every visitor which of the two databases they want, and
    none of its scheduled jobs runs in there. And who doesn't know the name can't ask for it."""
    with system() as cr:
        name = f"{BEGIN}{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{server(cr)}{secrets.token_hex(8)}"
    with hold(name):
        try:
            desk(name).mkdir(mode=0o700)
            with system() as cr:
                command(cr, "CREATE DATABASE {} ENCODING 'unicode' LC_COLLATE 'C' TEMPLATE template0 IS_TEMPLATE true", name)
                command(cr, "COMMENT ON DATABASE {} IS %s", name, values=[OURS + name])
            yield name
        finally:
            try:
                take_away(name)
            except (psycopg2.Error, OSError) as error:  # what went wrong before that is what people have to hear about
                _logger.warning("%s could not be cleared away yet, the helper tries it again: %s", name, error)


def show(name, target):
    """The last step: the database and its files get their real name. Says where a folder went that was still there, or nothing."""
    files, folder, old = files_of(name), files_of(target), aside(name, target)
    settle()
    with system() as cr:
        rename(cr, name, target)
        if os.path.lexists(folder):
            folder.rename(old)
        files.rename(folder)
        settle()
        command(cr, "ALTER DATABASE {0} WITH ALLOW_CONNECTIONS true IS_TEMPLATE false; COMMENT ON DATABASE {0} IS NULL", target)  # both, or none of it
    return old if os.path.lexists(old) else None


def rename(cr, name, target):
    """It is closed in the same moment. Whoever is connected to it, a program that watches the server for example, has to go, or PostgreSQL refuses."""
    close_db(name)
    with contextlib.suppress(psycopg2.Error):
        cr.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid != pg_backend_pid()", [name])
    try:
        command(cr, "ALTER DATABASE {0} WITH ALLOW_CONNECTIONS false; ALTER DATABASE {0} RENAME TO {1}", name, target)
    except psycopg2.errors.DuplicateDatabase:  # somebody has made one in the meantime
        raise Problem("exists", name=target) from None


def take_away(name):
    """All that is left of a database that wasn't shown. If it was, only its desk is still there."""
    files = files_of(name)
    with system() as cr:
        cr.execute("SELECT datname FROM pg_database WHERE datname = %s OR shobj_description(oid, 'pg_database') = %s", [name, OURS + name])
        if found := cr.fetchone():
            now = found[0]
            if now != name:  # it had its real name already, and was still closed. As long as that is so, both folders can only be ours.
                folder, old = files_of(now), aside(name, now)
                if not files.exists() and folder.exists():
                    folder.rename(files)
                if os.path.lexists(old):
                    old.rename(folder)
                settle()
                rename(cr, now, name)
        if files.exists():
            shutil.rmtree(files)
        if found:
            drop(cr, name)
    if desk(name).exists():
        shutil.rmtree(desk(name))  # goes last, because it says that there may be more


def drop(cr, name):
    """Only for what we have made ourselves, and what nobody has seen yet."""
    if not FIRST_NAME.fullmatch(name):
        raise ValueError(name)
    close_db(name)
    command(cr, "ALTER DATABASE {} WITH IS_TEMPLATE false ALLOW_CONNECTIONS false", name)  # PostgreSQL deletes no template. Closed, Odoo doesn't show it either.
    command(cr, "DROP DATABASE {} WITH (FORCE)", name)


def clear_up():
    """What is left when the power was gone in the middle, or somebody has killed the program. Nobody else would find it, because Odoo doesn't show it."""
    with system() as cr:
        ours = server(cr)
    for one in filter(lambda one: FIRST_NAME.fullmatch(one.name) and one.name.split("-")[-1].startswith(ours), Path(config["data_dir"]).iterdir()):
        with hold(one.name) as free:
            if free and one.exists():  # otherwise somebody is still at work on it
                try:
                    take_away(one.name)
                    _logger.info("%s was not finished, and is cleared away", one.name)
                except (psycopg2.Error, OSError) as error:
                    _logger.warning("%s could not be cleared away: %s", one.name, error)
