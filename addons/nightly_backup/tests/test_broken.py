"""One backup that is broken must never stand in the way of a healthy one, whatever has happened to it."""
import json
import shutil
import subprocess
from unittest.mock import patch

from odoo.tests import tagged
from odoo.tools.misc import exec_pg_environ

from ..engine import inside, make, notes, restore, sheet
from ..engine.places import ABOUT, OWNER
from ..engine.problems import Problem
from .common import PASSPHRASE, RoundCase

HEALTHY, BROKEN = "2026-01-02_080000Z", "2026-01-03_080000Z"


@tagged("post_install", "-at_install")
class TestBroken(RoundCase):
    def setUp(self):
        super().setUp()
        self.newest = make.make(self.db)
        self.home = self.place().home
        for name in (HEALTHY, BROKEN):
            self.copy(self.newest, name)

    def command(self, *words):
        with notes.cursor(self.db) as cr:
            text = f"EMERGENCY SHEET\n\n{sheet.lines(notes.settings_of(cr))}\n"
        return subprocess.run(self.program(*words, "--sheet"), input=text, env=exec_pg_environ(), capture_output=True, text=True, check=False)

    def states(self):
        return {line["name"]: (line["problem"] or {}).get("part") or line["state"] for line in self.lines()}

    def test_the_emergency_command(self):
        """The newest one can't be read any more. Somebody takes an older one, and it has to come back."""
        shutil.rmtree(self.home / self.newest)
        (self.home / BROKEN / ABOUT).write_text('{"name": "2026-01-')
        (self.home / OWNER).write_text("")
        (self.home / "2026-99-99_999999Z").mkdir()
        (self.home / "2026-99-99_999999Z" / ABOUT).write_text("{}")
        done = self.command("list")
        self.assertEqual((done.returncode, [line.split()[0] for line in done.stdout.splitlines()]), (0, [BROKEN, HEALTHY]), done.stderr[-2000:])
        done = self.command("restore", self.target, "--real")
        self.assertEqual(done.returncode, 1)
        self.assertIn("about.json is gone, or not as it was", done.stderr)
        self.assertIn(f"--backup {HEALTHY}", done.stderr, "and it says what to do now")
        self.assertNotIn("Traceback", done.stderr)
        done = self.command("restore", self.target, "--real", "--backup", HEALTHY)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertIn(f"{self.target} is ready.", done.stdout)

    def test_the_list(self):
        """Whatever is wrong with one, all others are on the list, the broken one is red, and the older ones are cleared away as always."""
        about = json.loads((self.home / BROKEN / ABOUT).read_text())
        for text in ('{"name": "2026-01-', "", "[]", "null", "{}", json.dumps({**about, "parts": {}}), json.dumps({**about, "finished": "soon"}),
                     json.dumps({**about, "name": HEALTHY})):
            with self.subTest(text[:40]):
                (self.home / BROKEN / ABOUT).write_text(text)
                with notes.cursor(self.db) as cr:
                    cr.execute("DELETE FROM nightly_backup")
                    notes.compare_with(cr, self.place())
                self.assertEqual(self.states(), {self.newest: "good", BROKEN: ABOUT, HEALTHY: "good"})
        (self.home / BROKEN / ABOUT).write_text(json.dumps(about))
        with notes.cursor(self.db) as cr:
            notes.compare_with(cr, self.place())
        self.assertEqual(self.states()[BROKEN], "good", "somebody has put it right")

    def test_the_next_night(self):
        """It was on the list as a good one, and it isn't any more. It doesn't take the place of a good one either."""
        self.set("days", "2")
        self.set("months", "0")
        with notes.cursor(self.db) as cr:
            notes.compare_with(cr, self.place())
        (self.home / BROKEN / ABOUT).write_text("x" * (self.home / BROKEN / ABOUT).stat().st_size)
        (self.home / OWNER).write_text("nobody can read this")
        newer = make.make(self.db)
        self.assertEqual(self.lines()[0]["uncleared"], None)
        self.assertEqual(self.states(), {newer: "good", self.newest: "good", BROKEN: ABOUT, HEALTHY: "good"})
        self.assertEqual(self.place().owner(), inside.server())

    def test_a_part_is_gone(self):
        """That shows at once, and not after an hour of work. And it is called what it is."""
        file = self.home / self.newest / "files.tar.enc"
        content = file.read_bytes()
        file.unlink()
        with patch.object(restore, "restore", side_effect=AssertionError("too late")):
            with self.assertRaises(Problem) as found:
                restore.bring_back(self.place(), self.newest, PASSPHRASE, self.target)
            self.assertIn("files.tar.enc is gone", str(found.exception))
            file.write_bytes(content[:-5])
            self.assertEqual(self.what(restore.bring_back, self.place(), self.newest, PASSPHRASE, self.target), "damaged")
