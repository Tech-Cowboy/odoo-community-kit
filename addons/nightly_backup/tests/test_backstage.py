"""The last step of bringing a database back: it and its files get their real name. Here, something goes wrong before every single line of it."""
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

import psycopg2

from odoo.modules.db import list_dbs
from odoo.tests import get_db_name, tagged
from odoo.tools import config, mute_logger

from ..engine import backstage
from ..engine.problems import Problem
from .common import OneRunCase

LOG = "odoo.addons.nightly_backup.engine.backstage"


class PowerCut(BaseException):
    """Not an Exception, so nobody catches it by accident."""


class Breaks:
    """Stops the program before the given line, counted over all lines that run in these functions."""

    def __init__(self, line, *functions):
        self.line, self.codes, self.happened = line, {function.__code__ for function in functions}, False

    def __enter__(self):
        sys.settrace(self.look)
        return self

    def __exit__(self, kind, *_):
        sys.settrace(None)
        return kind is PowerCut

    def look(self, frame, event, _arg):
        if frame.f_code not in self.codes:
            return None
        if event == "line":
            self.line -= 1
            if not self.line:
                self.happened = True
                raise PowerCut
        return self.look


@tagged("post_install", "-at_install")
class TestBackstage(OneRunCase):
    def setUp(self):
        super().setUp()
        self.target = f"{get_db_name()[:50]}-stage"
        self.folder = backstage.files_of(self.target)
        self.addCleanup(self.throw_away)

    def throw_away(self):
        with backstage.system() as cr:
            if backstage.exists(self.target):
                backstage.command(cr, "ALTER DATABASE {} WITH IS_TEMPLATE false", self.target)
                backstage.command(cr, "DROP DATABASE {} WITH (FORCE)", self.target)
        for folder in self.folder.parent.glob(f"{self.target}*"):
            shutil.rmtree(folder)

    def files_are(self, folder, text):
        folder.mkdir()
        (folder / "photo").write_text(text)

    def bring(self, line=0, *more):
        """A tiny database comes back, and it breaks off before this line. Says if it did."""
        with Breaks(line, backstage.show, backstage.rename, backstage.command, *more) as breaks, backstage.new_database() as new:
            self.files_are(backstage.files_of(new), "new")
            backstage.show(new, self.target)
        return breaks.happened

    def now(self):
        """What everybody can see: "old", as it was before, or "new", all of it. Or a word about what is wrong."""
        with backstage.system() as cr:
            cr.execute("SELECT datallowconn AND NOT datistemplate AND shobj_description(oid, 'pg_database') IS NULL FROM pg_database WHERE datname = %s",
                       [self.target])
            database = cr.fetchone()
            cr.execute("SELECT count(*) FROM pg_database WHERE datname LIKE %s", [f"{backstage.BEGIN}2%"])
            half = cr.fetchone()[0]
        text = (self.folder / "photo").read_text() if self.folder.exists() else ""
        aside = [(folder / "photo").read_text() for folder in self.folder.parent.glob(f"{self.target}-before-*")]
        if half or [*Path(config["data_dir"]).glob(f"{backstage.BEGIN}2*"), *self.folder.parent.glob(f"{backstage.BEGIN}2*")]:
            return "something half is left"
        if not database and text in ("", "old") and not aside:
            return "old"
        if database == (True,) and text == "new" and aside in ([], ["old"]):
            return "new"
        return f"database: {database}, files: {text}, aside: {aside}"

    def test_it_breaks_before_every_line(self):
        """With and without a folder that is in the way. Once we can still clean up ourselves, and once only the helper can, later."""
        for left_over in (False, True):
            for power in (True, False):
                line, seen, happened = 0, [], True
                while happened:
                    line += 1
                    if left_over:
                        self.files_are(self.folder, "old")
                    if power:
                        happened = self.bring(line)
                    else:
                        with patch.object(backstage, "take_away", side_effect=OSError("the power is gone")), mute_logger(LOG):
                            happened = self.bring(line, backstage.new_database.__wrapped__, backstage.hold.__wrapped__)
                        backstage.clear_up()
                    seen.append(self.now())
                    self.throw_away()
                case = f"folder in the way: {left_over}, power: {power}: {seen}"
                self.assertEqual(set(seen), {"old", "new"}, case)
                self.assertEqual(seen, sorted(seen, reverse=True), f"first the old state, and then the new one. {case}")
                self.assertGreater(seen.count("old"), 8, case)

    def test_the_power_goes_again_while_it_is_cleared_away(self):
        """The new folder is in its place, and the database is still closed. Going back from there can break off as well, before every line."""
        line, happened = 0, True
        while happened:
            line += 1
            self.files_are(self.folder, "old")
            settle, calls = backstage.settle, []

            def second():
                calls.append(1)
                if len(calls) == 2:
                    raise PowerCut
                settle()
            with patch.object(backstage, "settle", second), patch.object(backstage, "take_away", side_effect=OSError("gone")), mute_logger(LOG):
                self.bring()
            self.assertEqual((self.folder / "photo").read_text(), "new", "that is where it broke off")
            with Breaks(line, backstage.take_away, backstage.rename, backstage.drop) as breaks:
                backstage.clear_up()
            happened = breaks.happened
            backstage.clear_up()
            self.assertEqual((self.now(), (self.folder / "photo").read_text()), ("old", "old"), f"line {line}")
            self.throw_away()
        self.assertGreater(line, 12)

    def test_somebody_else_takes_the_name(self):
        """For example Odoo itself: a server that was started for a database that isn't there makes a new, empty one. It is not ours."""
        with backstage.system() as cr:
            backstage.command(cr, "CREATE DATABASE {}", self.target)
        self.files_are(self.folder, "theirs")
        with self.assertRaises(Problem) as found:
            self.bring()
        self.assertEqual(found.exception.what, "exists")
        self.assertTrue(backstage.exists(self.target))
        self.assertEqual([path.read_text() for path in self.folder.parent.glob(f"{self.target}*/photo")], ["theirs"])

    def test_somebody_is_connected(self):
        """A program that watches the server, for example. PostgreSQL gives no other name to a database that somebody is using."""
        with backstage.new_database() as new, backstage.db_connect(new).cursor() as cr:
            cr.execute("SELECT 1")
            self.files_are(backstage.files_of(new), "new")
            with patch.object(backstage, "close_db"):
                backstage.show(new, self.target)
            cr._cnx.close()
        self.assertEqual(self.now(), "new")

    def test_nobody_sees_it_while_it_is_deleted(self):
        """PostgreSQL deletes no template. But without that mark Odoo would show it, and a big database takes some seconds to go."""
        seen, command = [], backstage.command

        def look(cr, text, *names, **more):
            if text.startswith("DROP"):
                seen.extend(name for name in list_dbs(force=True) if name.startswith(backstage.BEGIN))
                cr.execute("SELECT datallowconn FROM pg_database WHERE datname = %s", [names[0]])
                seen.append(cr.fetchone()[0])
            return command(cr, text, *names, **more)
        with patch.object(backstage, "command", look), patch.dict(config.options, {"db_name": []}), backstage.new_database():
            pass
        self.assertEqual(seen, [False])

    def test_two_database_servers_with_the_same_folder(self):
        """Somebody moves to a new PostgreSQL, and both are running. Ours can't see that the other one is at work, so it leaves it alone."""
        there = patch.object(backstage, "server", return_value="0" * 8)
        with there, backstage.new_database() as new:
            pass
        backstage.desk(new).mkdir()  # the database and the lock are over there, so here it looks as if nobody needed it any more
        self.addCleanup(shutil.rmtree, backstage.desk(new), ignore_errors=True)
        backstage.clear_up()
        self.assertTrue(backstage.desk(new).exists())
        with there:
            backstage.clear_up()
        self.assertFalse(backstage.desk(new).exists(), "that one clears it away itself")

    def test_which_database_server(self):
        """Most users of PostgreSQL may ask for its number. Who may not takes its address."""
        with backstage.system() as cr:
            number = backstage.server(cr)
            self.assertRegex(number, r"^[0-9a-f]{8}$")
            self.assertEqual(backstage.server(cr), number)
            with patch.object(cr, "execute", side_effect=psycopg2.errors.InsufficientPrivilege):
                other = backstage.server(cr)
            self.assertRegex(other, r"^[0-9a-f]{8}$")
            self.assertNotEqual(other, number)
        with backstage.new_database() as new:
            self.assertEqual(new.split("-")[-1][:8], number)

    def test_only_what_is_ours(self):
        folder = Path(config["data_dir"]) / "nightly-backup-notes"
        folder.mkdir()
        self.addCleanup(folder.rmdir)
        with backstage.new_database() as new:
            backstage.clear_up()
            self.assertTrue(backstage.exists(new), "somebody is at work on it")
        self.assertFalse(backstage.exists(new), "it was never shown, so it is gone")
        self.assertTrue(folder.exists())
        with backstage.system() as cr, self.assertRaises(ValueError):
            backstage.drop(cr, self.target)
