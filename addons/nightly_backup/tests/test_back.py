"""Bringing a backup back, trying one out, and everything that can happen in the middle of it."""
import errno
import json
import shutil
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

import psutil
import psycopg2

from odoo.modules import neutralize
from odoo.tests import tagged
from odoo.tools import config
from odoo.tools.misc import exec_pg_environ

from ..engine import back, backstage, helper, inside, make, notes, restore, sheet, trial
from ..engine.places import ABOUT, place_of
from ..engine.problems import Problem
from .common import PASSPHRASE, RoundCase


@tagged("post_install", "-at_install")
class TestBack(RoundCase):
    def test_with_nothing_but_the_sheet(self):
        """The way it is in an emergency: another program, no database, and a text file."""
        make.make(self.db)
        with notes.cursor(self.db) as cr:
            text = f"EMERGENCY SHEET\n\n{sheet.lines(notes.settings_of(cr))}\n"

        def command(*words, given=text):
            return subprocess.run(self.program(*words), input=given, env=exec_pg_environ(), capture_output=True, text=True, check=False)

        done = command("restore", self.target, "--real", "--sheet")
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertIn("all of them there", done.stdout)
        self.assertIn(f"{self.target} is ready.", done.stdout)
        self.assertNotIn(PASSPHRASE, done.stdout + done.stderr)
        self.assertIn("hello", self.there("SELECT 'hello'")[0])
        self.assertIn("This is no emergency sheet", command("list", "--sheet", given="hello").stderr)
        self.assertIn("isn't installed in a database called", command("list", "-d", f"{self.db}-nowhere").stderr)

    def test_on_a_new_server(self):
        """Right after it, the page has to say that nothing is backed up yet, and not first after the next night. And who only practises there must not be
        sent to the address in the backup: that is the real one."""
        make.make(self.db)
        with notes.cursor(self.db) as cr:
            settings = notes.settings_of(cr)
        moved = {**settings, "series": settings["series"].replace(self.db, self.target, 1)}  # as if the database had been called like the new one
        (self.folder / settings["series"]).rename(self.folder / moved["series"])

        def bring(owner, *words):
            self.throw_away(self.target)
            place_of(moved).belongs_to(owner)
            done = subprocess.run(self.program("restore", self.target, "--sheet", *words), input=f"EMERGENCY SHEET\n\n{sheet.lines(moved)}\n",
                                  env=exec_pg_environ(), capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            with notes.cursor(self.target) as cr:
                return done.stdout, [(line["problem"] or {}).get("what") or line["state"] for line in notes.lines(cr)]

        said, lines = bring("another one", "--real")
        self.assertEqual(lines, ["other", "good"])
        self.assertIn("“This server takes over”", said)
        said, lines = bring(inside.server(), "--real")
        self.assertEqual(lines, ["good"])
        self.assertNotIn("takes over", said)
        self.assertIn(f"/web?db={self.target}", bring(inside.server())[0])
        said, _lines = bring("another one")
        self.assertNotIn("http", said)
        self.assertIn(f"/web?db={self.target}", said)

    def test_a_swapped_backup_is_refused(self):
        """A backup whose own name inside no longer matches the one asked for — an older one slipped into its place — is refused, in spite of encryption."""
        name = make.make(self.db)
        self.addCleanup(shutil.rmtree, self.place().home / name, ignore_errors=True)  # don't leave it in the shared folder for the counting tests
        about = self.place().home / name / ABOUT
        data = json.loads(about.read_text())
        data["name"] = "2020-01-01_000000Z"
        about.write_text(json.dumps(data))
        self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.target), "different")

    def test_search_without_accents(self):
        """Odoo can have an index for that. PostgreSQL only makes it again if it hears first that it may."""
        if not self.sql("SELECT 1 FROM pg_extension WHERE extname = 'unaccent'"):
            self.addCleanup(self.sql, "DROP EXTENSION unaccent")
        self.sql("CREATE EXTENSION IF NOT EXISTS unaccent; ALTER FUNCTION unaccent(text) IMMUTABLE; CREATE INDEX nightly_test ON res_partner (unaccent(name))")
        self.addCleanup(self.sql, "DROP INDEX nightly_test")
        restore.bring_back(self.place(), make.make(self.db), PASSPHRASE, self.target)
        self.assertTrue(self.there("SELECT 1 FROM pg_indexes WHERE indexname = 'nightly_test'"))

    def left_over(self):
        """Everything of a database that isn't finished: in PostgreSQL, and in Odoo's data folder."""
        folders = [path.name for folder in (Path(config["data_dir"]), backstage.files_of(self.target).parent) for path in folder.glob(f"{backstage.BEGIN}2*")]
        return [name for name, in self.sql("SELECT datname FROM pg_database WHERE datname LIKE %s", [f"{backstage.BEGIN}2%"])] + folders

    def test_the_files_of_a_lost_database_are_still_there(self):
        """The database is gone, its folder isn't. That is an everyday emergency. Nothing of the folder is deleted, because nobody knows what is in it."""
        name, folder = make.make(self.db), backstage.files_of(self.target)
        (folder / "ab").mkdir(parents=True)
        (folder / "ab" / "abcdef").write_text("a photo from after the backup")
        said = {}

        def say(step, _about, contents):
            said[step] = contents
            if step == "there":
                self.assertEqual((contents["there"], (folder / "ab" / "abcdef").exists(), self.left_over()), (folder, True, []), "before anything has begun")
        restore.bring_back(self.place(), name, PASSPHRASE, self.target, real=True, say=say)
        self.assertEqual(list(said), ["found", "there", "database", "files", "aside"])
        aside = said["aside"]["aside"]
        self.addCleanup(shutil.rmtree, aside)
        self.assertEqual((aside / "ab" / "abcdef").read_text(), "a photo from after the backup")
        self.assertRegex(aside.name, rf"^{self.target}-before-\d{{8}}-\d{{6}}$")
        self.assertFalse((folder / "ab" / "abcdef").exists(), "and it isn't mixed up with the files from the backup")
        self.assertFalse(self.left_over())

    def test_nothing_half_stays(self):
        """Whatever goes wrong, and wherever: no database, no files, no copy that isn't encrypted. And what was there before stays as it was."""
        name, folder = make.make(self.db), backstage.files_of(self.target)
        folder.mkdir()
        self.addCleanup(shutil.rmtree, folder)
        (folder / "mine").write_text("still here")
        backup = {path: path.read_bytes() for path in self.place().home.rglob("*") if path.is_file()}
        for what, broken in {
            "fewer": patch.object(inside, "count_rows", lambda _cr: {}), "neutralize": patch.object(neutralize, "neutralize_database", side_effect=ValueError),
            "different": patch.object(back, "files_in", side_effect=Problem("different", part="files.tar")),
            "restore": patch.object(restore, "restore", side_effect=Problem("restore")),
        }.items():
            with broken:
                self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.target), what)
            self.assertFalse(backstage.exists(self.target) or self.left_over(), what)
            self.assertEqual([path.name for path in folder.iterdir()], ["mine"], what)
        self.assertEqual(self.what(restore.bring_back, self.place(), name, "wrong", self.target), "passphrase")
        self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, 'a"; DROP'), "name")
        self.assertEqual({path: path.read_bytes() for path in self.place().home.rglob("*") if path.is_file()}, backup, "the backup is only read")

    def disk(self, *free):
        """Odoo's disk has so much room, and the last number stays. It is asked before the work, and again and again while PostgreSQL is at it."""
        rest = iter(free[:-1])
        return patch("shutil.disk_usage", side_effect=lambda _folder: shutil._ntuple_diskusage(10**12, 10**12, next(rest, free[-1])))

    def test_room(self):
        """In the bucket, everything is packed, and PostgreSQL needs far more room for it. But it can have a disk of its own, and nobody here knows."""
        name = make.make(self.db)
        enough = max(part["size"] for part in self.lines()[0]["parts"].values()) * 1.1 + restore.SPARE
        for real in (False, True):
            said = []
            with self.disk(enough + 1):
                restore.bring_back(self.place(), name, PASSPHRASE, self.target, real=real, say=lambda step, *_: said.append(step))
            self.assertEqual(said, ["found", "tight", "database", "files", *([] if real else ["safe"])])
            self.throw_away(self.target)
            with self.disk(enough - 1):
                self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.target, real=real), "small")
        with self.disk(enough + 1):
            self.assertEqual(trial.try_it(self.db), self.lines()[0]["trial"])

    def test_it_is_the_same_disk(self):
        """PostgreSQL would fill it, and then nobody on this server could work any more. So it is stopped before that."""
        name = make.make(self.db)
        for what, free in {"while PostgreSQL is at it": (10**9, 10**9, restore.SPARE - 1), "then the files don't fit": (*[10**9] * 2, restore.SPARE)}.items():
            with self.disk(*free), patch.object(restore, "compare", wraps=restore.compare) as compare:
                self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.target), "filled", what)
            self.assertEqual(compare.called, "files" in what)
            self.assertFalse(backstage.exists(self.target) or self.left_over(), what)

    def test_a_disk_is_full(self):
        """Whoever notices it first says it in its own words."""
        name, says = make.make(self.db), "could not extend file: No space left on device"
        for where, error in {"restore": Problem("restore", said=says), "compare": psycopg2.errors.DiskFull(says), "compare_files": OSError(errno.ENOSPC, "No space left on device"),
                             "make_safe": Problem("neutralize", said=says)}.items():
            with patch.object(restore, where, side_effect=error):
                self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.target), "filled", where)
                self.assertFalse(self.left_over(), where)
        with patch.object(restore, "restore", side_effect=PermissionError("something else")), self.assertRaises(PermissionError):
            restore.bring_back(self.place(), name, PASSPHRASE, self.target)

    def test_no_room_to_try_it_says_nothing_about_the_backup(self):
        make.make(self.db)
        with self.disk(10**6):
            self.assertEqual(self.what(trial.try_it, self.db), "small")
        line = self.lines()[0]
        self.assertEqual((list(line["trial"]), line["trial"]["skipped"]["what"], line["step"]), (["skipped"], "small", None))
        with patch.object(restore, "compare", side_effect=Problem("fewer")):
            self.assertEqual(self.what(trial.try_it, self.db), "fewer")
        with self.disk(10**6):
            self.assertEqual(self.what(trial.try_it, self.db), "small")
        self.assertEqual(self.lines()[0]["trial"]["problem"], {"what": "fewer"}, "what is known about it is still known")
        trial.try_it(self.db)
        self.assertEqual(set(self.lines()[0]["trial"]), {"records", "tables", "files", "seconds"})

    def user(self, *rights):
        """A program as another user of PostgreSQL, one that is no superuser, as on many servers."""
        name = f"{self.db[:50]}-user"
        with backstage.system() as cr:
            backstage.command(cr, f"CREATE ROLE {{}} LOGIN PASSWORD 'maple' {' '.join(rights)}", name)
        self.addCleanup(self.drop_user, name)
        environ = {**exec_pg_environ(), "PGUSER": name, "PGPASSWORD": "maple"}
        return lambda *words, **more: subprocess.run(self.program(*words), env=environ, capture_output=True, text=True, check=False, **more)

    def drop_user(self, name):
        self.throw_away(self.target)
        with backstage.system() as cr:
            backstage.command(cr, "DROP ROLE {}", name)

    def test_the_user_is_no_superuser(self):
        """Then PostgreSQL doesn't take Odoo's mark for the search without accents. That isn't worth an emergency without a database."""
        had = self.sql("SELECT 1 FROM pg_extension WHERE extname = 'unaccent'")
        self.sql("CREATE EXTENSION IF NOT EXISTS unaccent; ALTER FUNCTION unaccent(text) IMMUTABLE; CREATE INDEX nightly_test ON res_partner (unaccent(name))")
        self.addCleanup(self.sql, "DROP INDEX nightly_test" + ("" if had else "; DROP EXTENSION unaccent"))
        make.make(self.db)
        with notes.cursor(self.db) as cr:
            lines = sheet.lines(notes.settings_of(cr))
        done = self.user("CREATEDB")("restore", self.target, "--real", "--sheet", input=lines)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.count(f"in {self.target}: ALTER FUNCTION unaccent(text) IMMUTABLE;"), 1)
        self.assertEqual(self.there("SELECT count(*) FROM res_partner"), self.sql("SELECT count(*) FROM res_partner"))
        indexes = "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
        self.assertEqual({*self.sql(indexes)} - {*self.there(indexes)}, {*self.sql(f"{indexes} AND strpos(indexdef, 'unaccent(') > 0")}, "only those are missing")

    def test_the_user_may_not_make_a_database(self):
        make.make(self.db)
        with notes.cursor(self.db) as cr:
            lines = sheet.lines(notes.settings_of(cr))
        done = self.user()("restore", self.target, "--real", "--sheet", input=lines)
        self.assertEqual((done.returncode, done.stderr.count("CREATEDB"), "Traceback" in done.stderr), (1, 1, False), done.stderr)

    def test_two_at_once(self):
        """Somebody has closed the window, and gives the same command again. The first one is still at work."""
        name = make.make(self.db)
        with backstage.hold(self.target):
            self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.target), "bringing")

    # ------------------------------------------------------------ only to try it
    def test_trial(self):
        self.assertEqual(self.what(trial.try_it, self.db), "none")
        make.make(self.db)
        seen, compare_files = [], restore.compare_files

        def look(*args):
            """In the middle of it."""
            (new, template), = self.sql("SELECT datname, datistemplate FROM pg_database WHERE datname LIKE %s", [f"{backstage.BEGIN}2%"])
            with notes.cursor(new) as cr:
                seen.append((template, notes.is_a_copy(cr)))
            return compare_files(*args)
        with patch.object(restore, "compare_files", look):
            result = trial.try_it(self.db)
        self.assertEqual(seen, [(True, True)], "Odoo doesn't show it, and it is harmless already")
        line = self.lines()[0]
        self.assertEqual((line["trial"], line["step"]), (result, None))
        self.assertTrue(line["tried"])
        self.assertFalse(self.left_over(), "the copy is gone again")

    def test_the_power_goes_in_the_middle_of_a_trial(self):
        """Here it is another program, and it is killed. What it leaves behind goes with the next look of the helper."""
        make.make(self.db)
        with subprocess.Popen(self.program("try", "-d", self.db), env=exec_pg_environ(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as trying:
            end = time.monotonic() + 60
            while len(self.left_over()) < 2 and time.monotonic() < end:
                time.sleep(0.05)
            backstage.clear_up()
            self.assertGreaterEqual(len(self.left_over()), 2, "nobody clears away what somebody is still working on")
            trying.kill()
        for left in psutil.Process().children():  # in a container we are the first program, and get what the killed one has started
            if left.name().startswith("pg_"):
                left.kill()
                left.wait(9)
        self.assertGreaterEqual(len(self.left_over()), 2, "the database, and the copy that isn't encrypted")
        self.assertEqual((self.lines()[0]["step"], self.lines()[0]["trial"]), ("trial", {"problem": {"what": "stopped"}}))
        backstage.clear_up()
        self.assertFalse(self.left_over())
        self.assertIsNone(helper.due(self.db))
        self.assertIsNone(self.lines()[0]["step"])
