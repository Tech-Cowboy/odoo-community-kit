"""The whole way with a real database: the one that these tests run in goes into a backup, and comes back under other names."""
import contextlib
import errno
import os
import shutil
from pathlib import Path
from unittest.mock import patch

from odoo.sql_db import close_db
from odoo.tests import tagged
from odoo.tools import config, mute_logger

from ..engine import inside, make, notes, plan, restore, trial
from ..engine.places import ABOUT, OWNER
from ..engine.problems import Problem
from .common import LOGS, PASSPHRASE, RoundCase


@tagged("post_install", "-at_install")
class TestRound(RoundCase):
    # ------------------------------------------------------------ the whole way
    def test_there_and_back(self):
        name = make.make(self.db)
        line = self.lines()[0]
        self.assertEqual((line["state"], line["name"], line["problem"]), ("good", name, None))
        self.assertGreater(line["records"], 1000)
        self.assertFalse(b"PGDMP" in (self.place().home / name / "database.dump.enc").read_bytes()[:100], "nobody can read it")

        # As a copy: exactly as much in it, and harmless
        contents = restore.bring_back(self.place(), name, PASSPHRASE, self.target)
        self.assertEqual(self.there("SELECT count(*) FROM res_partner"), [(contents["tables"]["res_partner"],)])
        self.assertFalse(self.there("SELECT smtp_host FROM ir_mail_server WHERE active AND smtp_host != 'invalid'"), "no email leaves it")
        self.assertEqual(self.there("SELECT lower(value) FROM ir_config_parameter WHERE key = 'database.is_neutralized'"), [("true",)])
        self.assertFalse(self.there("SELECT 1 FROM ir_config_parameter WHERE key LIKE 'nightly_backup.%'"), "it can't touch the real backups")
        self.assertNotEqual(self.there("SELECT value FROM ir_config_parameter WHERE key = 'database.uuid'"),
                            self.sql("SELECT value FROM ir_config_parameter WHERE key = 'database.uuid'"))
        self.assertEqual(self.sql("SELECT datistemplate FROM pg_database WHERE datname = %s", [self.target]), [(False,)], "everybody can log in now")
        self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.target), "exists", "it never overwrites one")
        self.assertEqual(self.what(restore.bring_back, self.place(), name, PASSPHRASE, self.db), "exists")
        self.throw_away(self.target)

        # After an emergency: the same database again, with everything switched on
        restore.bring_back(self.place(), name, f"a newer one\n{PASSPHRASE}", self.target, real=True)
        self.assertEqual(self.there("SELECT value FROM ir_config_parameter WHERE key = 'database.uuid'"),
                         self.sql("SELECT value FROM ir_config_parameter WHERE key = 'database.uuid'"))
        self.assertFalse(self.there("SELECT value FROM ir_config_parameter WHERE key = 'database.is_neutralized'"))
        self.assertTrue(self.there("SELECT 1 FROM ir_config_parameter WHERE key = 'nightly_backup.passphrase'"))
        after = self.there("SELECT name, state, records FROM nightly_backup ORDER BY started DESC")
        self.assertEqual(after[0], (name, "good", line["records"]), "its list is right again")
        self.assertEqual({line[0] for line in after}, set(self.place().whole()), "everything that is there is on it")

    # ------------------------------------------------------------ what goes wrong
    def test_a_backup_that_fails(self):
        first = make.make(self.db)
        with patch.object(inside, "pack", side_effect=OSError("the disk hums")):
            self.assertEqual(self.what(make.make, self.db), "crash")
        failed, good = self.lines()
        self.assertEqual((failed["state"], good["state"]), ("failed", "good"))
        self.assertIn("the disk hums", failed["problem"]["said"])
        self.assertEqual(self.place().whole(), [first])
        self.assertEqual({path.name for path in self.place().home.iterdir()}, {first, OWNER}, "nothing half stays behind")
        # The next try goes into the same line
        with patch.object(plan, "last_planned", lambda *_: failed["started"]):
            make.make(self.db)
        self.assertEqual([(line["state"], line["tries"]) for line in self.lines()], [("good", 2), ("good", 1)])

    def test_only_the_error_itself(self):
        """In Odoo's official image, PostgreSQL's programs begin with eight lines about languages. Nobody wants to read those."""
        with self.assertRaises(Problem) as found:
            list(inside.dump(f"{self.db}-nowhere", "no moment"))
        self.assertTrue(found.exception.details["said"].startswith("pg_dump: error:"), found.exception.details["said"])

    def test_only_one_at_a_time(self):
        with notes.alone(self.db):
            self.assertEqual(self.what(make.make, self.db), "busy")
            self.assertEqual(self.what(trial.try_it, self.db), "busy")
        self.assertFalse(self.lines())

    def test_a_disk_that_is_not_connected(self):
        make.make(self.db)
        series = self.place().home
        series.rename(self.folder / "elsewhere")
        self.addCleanup(shutil.rmtree, self.folder / "elsewhere", ignore_errors=True)
        self.assertEqual(self.what(make.make, self.db), "unplugged")
        self.set("folder", str(self.folder / "nowhere"))
        self.assertEqual(self.what(make.make, self.db), "folder")
        self.assertFalse((self.folder / "nowhere").exists(), "it is never made, or the disk of the server would fill up")
        # A new disk. The backups from before aren't there, and nobody misses them.
        (self.folder / "new").mkdir()
        self.set("folder", f"{self.folder}/new/")
        self.assertFalse(self.lines(), "the list begins anew")
        make.make(self.db)
        self.assertEqual([line["state"] for line in self.lines()], ["good"])
        self.set("folder", str(self.folder))
        self.assertEqual({line["state"] for line in self.lines()}, {"failed", "good"}, "and whoever goes back finds the old ones")

    def test_not_enough_room(self):
        with patch("shutil.disk_usage", return_value=shutil._ntuple_diskusage(10**12, 10**12, 1000)):
            self.assertEqual(self.what(make.make, self.db), "room")

    # ------------------------------------------------------------ while people work
    def test_somebody_uploads_and_deletes_while_it_runs(self):
        """What is in the backup is one moment. A file that comes later is not in it, and one that goes later is."""
        folder, pack = Path(config.filestore(self.db)), inside.pack

        def attach(name):
            store = f"{name[:2]}/{name}"
            (folder / name[:2]).mkdir(exist_ok=True)
            (folder / store).write_bytes(b"a photo")
            self.addCleanup((folder / store).unlink, missing_ok=True)
            self.sql("INSERT INTO ir_attachment (name, store_fname, type) VALUES ('nightly-test', %s, 'binary')", [store])
        self.addCleanup(self.sql, "DELETE FROM ir_attachment WHERE name = 'nightly-test'")
        attach("aa-before")

        def busy(db):
            attach("bb-meanwhile")
            self.sql("DELETE FROM ir_attachment WHERE store_fname = 'aa/aa-before'")
            return pack(db)
        with patch.object(inside, "pack", busy):
            name = make.make(self.db)
        contents = restore.bring_back(self.place(), name, PASSPHRASE, self.target)
        self.assertEqual(self.there("SELECT store_fname FROM ir_attachment WHERE name = 'nightly-test'"), [("aa/aa-before",)])
        self.assertTrue((Path(config.filestore(self.target)) / "aa/aa-before").exists())
        self.assertEqual(contents["missing"], self.lines()[0]["missing"])

    # ------------------------------------------------------------ old ones
    def test_clearing_away(self):
        """Only ours, only after a good one, and the list says what is really there."""
        self.set("days", "2")
        self.set("months", "1")
        series = self.place().home
        first = make.make(self.db)
        for day in ("2026-01-01", "2026-01-02", "2026-02-03", "2026-02-04", "2099-01-01"):  # the clock was wrong when the last one was made
            self.copy(first, f"{day}_080000Z")
        self.addCleanup(shutil.rmtree, series / "2099-01-01_080000Z")
        (series / "2026-02-03_120000Z").mkdir()
        (series / "2026-02-03_120000Z" / "database.dump.enc").write_text("half")
        (series / "my own notes").mkdir()
        (series / "my own notes" / ABOUT).write_text("mine")
        with patch.object(inside, "dump", side_effect=Problem("dump")):
            self.what(make.make, self.db)
        self.assertEqual(len(self.place().whole()), 6, "a backup that failed clears nothing away")
        newest = make.make(self.db)
        left = sorted(path.name for path in series.iterdir())
        self.assertEqual(left, sorted({"2026-02-04_080000Z", first, newest, "2099-01-01_080000Z", "my own notes", OWNER}),
                         "two days, the first of this month, and what isn't ours or can't be right")
        self.assertEqual((self.place().whole()[0], self.lines()[0]["name"]), (newest, newest), "2099 is not the newest")
        self.assertEqual({line["name"] for line in self.lines() if line["state"] == "good"}, set(self.place().whole()))

    def test_clearing_away_does_not_work(self):
        """The new backup is good all the same. But somebody has to hear about it, or the bucket fills up."""
        self.set("days", "1")
        self.set("months", "0")
        first = make.make(self.db)
        self.copy(first, "2026-01-01_080000Z")
        unlink = Path.unlink

        def locked(path, **more):
            if path.parent.name.startswith("2026-01-01"):
                raise PermissionError(errno.EACCES, "Permission denied")
            unlink(path, **more)
        with patch.object(Path, "unlink", locked), mute_logger(*LOGS):
            make.make(self.db)
        line = self.lines()[0]
        self.assertEqual((line["state"], line["uncleared"]["what"]), ("good", "closed"))
        make.make(self.db)
        self.assertEqual((self.lines()[0]["uncleared"], len([one for one in self.lines() if one["name"].startswith("2026-01-01")])), (None, 0))

    def test_what_is_damaged_does_not_count(self):
        """Somebody has deleted a part of it, by hand in the bucket. The rest still looks like a backup."""
        first = make.make(self.db)
        (self.place().home / first / "database.dump.enc").unlink()
        for _night in range(2):
            make.make(self.db)
            line = next(line for line in self.lines() if line["name"] == first)
            self.assertEqual((line["state"], line["problem"]), ("failed", {"what": "damaged", "part": "database.dump.enc"}))

    # ------------------------------------------------------------ files that are gone
    def attach(self, *names):
        """Papers that somebody has added in Odoo."""
        folder = Path(config.filestore(self.db)) / "zz"
        folder.mkdir(exist_ok=True)
        for name in names:
            (folder / name).write_bytes(b"a photo")
            self.addCleanup((folder / name).unlink, missing_ok=True)
            self.sql("INSERT INTO ir_attachment (name, store_fname, type) VALUES ('nightly-test', %s, 'binary')", [f"zz/{name}"])
        return folder

    def test_files_are_gone(self):
        """Most of them could be lost without anybody noticing, and a month later the last backup that had them would be cleared away."""
        self.addCleanup(self.sql, "DELETE FROM ir_attachment WHERE name = 'nightly-test'")
        self.set("days", "1")
        self.set("months", "0")
        folder = self.attach("one", "two", "three")
        with_all = make.make(self.db)
        self.copy(with_all, "2026-01-01_080000Z")
        self.assertEqual(self.lines()[0]["lost"], 0)
        before = self.lines()[0]["missing"]
        (folder / "one").rename(folder / "elsewhere")
        (folder / "two").unlink()
        for _night in range(2):
            make.make(self.db)
            self.assertEqual((self.lines()[0]["missing"], self.lines()[0]["lost"]), (before + 2, 2), "also in the second night")
            self.assertIn("2026-01-01_080000Z", self.place().whole(), "it still has them, so it stays")
        (folder / "elsewhere").rename(folder / "one")
        make.make(self.db)
        self.assertEqual(self.lines()[0]["lost"], 1, "one of them came back")
        self.attach("two")
        make.make(self.db)
        self.assertEqual((self.lines()[0]["missing"], self.lines()[0]["lost"]), (before, 0))
        self.assertNotIn("2026-01-01_080000Z", self.place().whole(), "all are there again, so older ones go again as usual")

    # ------------------------------------------------------------ whose folder it is
    def test_another_server(self):
        """Somebody practises the emergency on a second server. There is the same database, so it has the same folder. The first night there would mix
        them up, and clear away the real ones."""
        name = make.make(self.db)
        with patch.object(inside, "server", lambda: "the other one"):
            self.assertEqual(self.what(make.make, self.db), "other")
            self.assertEqual(self.place().whole(), [name], "nothing was written, and nothing cleared away")
            self.set("takeover", "True")
            make.make(self.db)
            make.make(self.db)
        self.assertEqual(self.what(make.make, self.db), "other", "and now it is the first server that has to ask")
        self.assertEqual(len(self.place().whole()), 3)

    def test_two_servers_in_the_same_second(self):
        """Then both backups have the same name. The one that has to stop leaves the other one's alone, and so does one that doesn't even get in."""
        make.make(self.db)
        place = self.place()
        for what, stops in {"other": patch.object(inside, "server", lambda: "the other one"), "closed": patch.object(type(place), "try_the_door", side_effect=Problem("closed", folder="/backups"))}.items():
            with patch.object(type(place), "remove", autospec=True) as remove, stops:
                self.assertEqual(self.what(make.make, self.db), what)
            remove.assert_not_called()
        with patch.object(type(place), "remove", autospec=True) as remove, patch.object(inside, "pack", side_effect=Problem("tar")):
            self.assertEqual(self.what(make.make, self.db), "tar")
        remove.assert_called_once()

    def test_the_database_gets_another_name(self):
        """Its folder is called like it. So the backups begin anew, and nobody misses the older ones there."""
        make.make(self.db)
        before = self.sql("SELECT value FROM ir_config_parameter WHERE key = 'database.uuid'")[0]
        self.addCleanup(self.sql, "UPDATE ir_config_parameter SET value = %s WHERE key = 'database.uuid'", before)
        self.sql("UPDATE ir_config_parameter SET value = '00000000-another' WHERE key = 'database.uuid'")  # the folder has a piece of this number as well
        self.assertFalse(self.lines(), "one can't go back to those from here, so they aren't on the list")
        make.make(self.db)
        self.assertEqual([line["state"] for line in self.lines()], ["good"])
        self.sql("UPDATE ir_config_parameter SET value = %s WHERE key = 'database.uuid'", before)
        self.assertEqual([line["state"] for line in self.lines()], ["good"], "and whoever goes back finds the old ones")

    # ------------------------------------------------------------ nothing secret where others can see it
    def test_process_list(self):
        """Everybody who is logged in to a server can see which programs run there, and with which words they were started."""
        seen, dump = [], inside.dump

        def look(db, moment):
            for block in dump(db, moment):
                for path in Path("/proc").glob("[0-9]*/cmdline"):
                    with contextlib.suppress(OSError):
                        seen.append(path.read_bytes().replace(b"\0", b" ").decode(errors="replace"))
                yield block
        with patch.object(inside, "dump", look):
            make.make(self.db)
        self.assertTrue(any("pg_dump" in words for words in seen))
        self.assertFalse([words for words in seen if PASSPHRASE in words])
        close_db(self.target)
