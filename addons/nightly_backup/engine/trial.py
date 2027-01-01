"""Tries the newest backup out: brings it back as a database of its own, compares everything, and deletes that database again.

A backup that nobody has ever brought back is only a hope."""
import logging
import time

from . import notes, restore
from .places import place_of
from .problems import Problem

_logger = logging.getLogger(__name__)
NOT_ITS_FAULT = "small", "filled", "role", "root"  # then this server can't try anything out, and nobody knows more about the backup than before


def try_it(db):
    with notes.alone(db):
        with notes.cursor(db) as cr:
            settings, good = notes.settings_of(cr), notes.lines(cr, state="good")
        if not good:
            raise Problem("none")
        line, begun = good[0], time.monotonic()
        before = {name: value for name, value in (line["trial"] or {}).items() if name not in ("asked", "skipped")}
        # The bad result stands there from the beginning. If the server is switched off in the middle, nobody has to correct anything.
        say(db, line, step="trial", tried=notes.now(), trial={"problem": {"what": "stopped"}})
        try:
            contents = restore.bring_back(place_of(settings), line["name"], settings.get("passphrase", ""), known=line["parts"])
            result = {"records": sum(contents["tables"].values()), "tables": len(contents["tables"]), "files": contents["files"],
                      "seconds": round(time.monotonic() - begun)}
        except Exception as error:
            problem = error if isinstance(error, Problem) else Problem("crash", said=f"{type(error).__name__}: {error}"[:300])
            if problem.what in NOT_ITS_FAULT:
                _logger.warning("%s: %s could not be tried out: %s", db, line["name"], str(problem).replace("\n", " "))
                say(db, line, step=None, trial={**before, "skipped": problem.note()})
            else:
                _logger.exception("%s: the trial with %s failed", db, line["name"])
                say(db, line, step=None, trial={"problem": problem.note()})
            raise problem from error
        say(db, line, step=None, trial=result)
        _logger.info("%s: %s came back: %s records, %s files", db, line["name"], result["records"], result["files"])
        return result


def stopped(cr):
    """After somebody has switched the server off in the middle of a trial. What it has left behind goes with backstage.clear_up()."""
    cr.execute("UPDATE nightly_backup SET step = NULL WHERE step = 'trial'")


def say(db, line, **values):
    with notes.cursor(db) as cr:
        notes.note(cr, line["id"], **values)
