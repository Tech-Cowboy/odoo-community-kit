"""The helper: a small program of its own next to Odoo, that does nothing but backups.

Why this isn't one of Odoo's scheduled jobs: Odoo stops everything that takes longer than two minutes ("limit_time_real"), and starts itself again
to get rid of it. The backup of a big database takes longer than that, and while it runs, the other scheduled jobs should go on.

Once a minute, the helper looks at every database that has this package. What is due is done in yet another program that ends afterwards. So its
memory is given back, and if it breaks, the helper is still there. If Odoo itself can't start any more, the helper doesn't notice."""
import contextlib
import logging
import select
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

import psycopg2

from odoo.modules.db import list_dbs
from odoo.sql_db import close_db, connection_info_for
from odoo.tools import config

from . import backstage, notes, plan, trial

_logger = logging.getLogger(__name__)
NAME = "nightly_backup"  # how PostgreSQL knows us: Odoo sees by this name that the helper is there, and wakes it up by it
EVERY = 60  # seconds between two looks
REST = 300  # seconds before a database is looked at again whose backup broke so badly that it couldn't even be noted


def run(words):
    """For ever. "words" are the options this program was started with, for the programs it starts."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # Docker says "stop" this way, and the first program in a container wouldn't listen
    _logger.info("The helper is here. It looks once a minute if a backup is due.")
    resting = {}
    while True:
        try:
            with contextlib.closing(connect()) as line:
                while True:
                    backstage.clear_up()
                    worked = [look_after(db, words, resting) for db in config["db_name"] or list_dbs(force=True)]
                    if not any(worked):  # after a new backup there may be something else to do right away: to try it out
                        listen(line)
        except psycopg2.Error as error:
            _logger.warning("The database server doesn't answer, the next try is in ten seconds: %s", str(error).strip().splitlines()[0])
            time.sleep(10)


def connect():
    line = psycopg2.connect(**{**connection_info_for(config["db_system"])[1], "application_name": NAME})
    line.autocommit = True
    line.cursor().execute(f"LISTEN {NAME}")
    return line


def listen(line):
    """Waits for a minute, or until somebody clicks on the button."""
    select.select([line], [], [], EVERY)
    line.poll()
    line.notifies.clear()


def look_after(db, words, resting):
    """Does what is due, and says if it has done something."""
    if resting.get(db, 0) > time.monotonic():
        return
    try:
        what = due(db)
    except psycopg2.Error as error:  # somebody is just creating or deleting it
        _logger.info("%s: can't be looked at now: %s", db, str(error).strip().splitlines()[0])
        return
    except Exception:  # one database with a problem is no reason to forget the others
        _logger.exception("%s: can't be looked at", db)
        resting[db] = time.monotonic() + REST
        return
    finally:
        close_db(db)  # nobody can delete or copy a database as long as somebody is connected to it
    if what:
        ended = work([sys.argv[0], "backup", what, *words, "-d", db, "--by-helper"])
        if ended not in (0, 1):  # 1 is a problem that is noted already
            _logger.error("%s: “odoo backup %s” ended with %s", db, what, ended)
            resting[db] = time.monotonic() + REST
        return ended == 0


def due(db):
    with notes.cursor(db) as cr:
        if not notes.is_installed(cr) or notes.is_a_copy(cr) or notes.is_running(cr):
            return None
        settings = notes.settings_of(cr)
        if not settings.get("place"):
            return None
        notes.unfinished(cr)
        trial.stopped(cr)
        return plan.due(datetime.now(timezone.utc), settings, notes.lines(cr))


def work(command):
    with subprocess.Popen(command) as program:
        try:
            return program.wait()
        finally:
            if program.poll() is None:  # the helper has to stop: let it note that, and take away what is half there
                program.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    program.wait(8)
                program.kill()
