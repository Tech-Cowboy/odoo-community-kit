"""What the tests with a real database share: the one that they run in goes into a backup, and comes back under other names."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

from odoo.sql_db import close_db
from odoo.tests import BaseCase, get_db_name
from odoo.tools import SQL, config, mute_logger

from ..engine import backstage, notes, seal
from ..engine.places import ABOUT, place_of
from ..engine.problems import Problem

PASSPHRASE = "maple-river-stone-lantern"
LOGS = "odoo.addons.nightly_backup.engine.make", "odoo.addons.nightly_backup.engine.trial"


class OneRunCase(BaseCase):
    """These tests look if anything is left behind. Two runs on the same database server would find each other's, so each class waits for its turn."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cr = cls.enterClassContext(backstage.system())
        cr.execute("SELECT pg_advisory_lock(%s, hashtext('tests'))", [notes.LOCK])
        cls.addClassCleanup(cr.execute, "SELECT pg_advisory_unlock(%s, hashtext('tests'))", [notes.LOCK])


class RoundCase(OneRunCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.db = get_db_name()
        cls.addClassCleanup(cls.sql, "DELETE FROM ir_config_parameter WHERE key LIKE 'nightly_backup.%'; DELETE FROM nightly_backup")

    @classmethod
    def sql(cls, query, values=None):
        with notes.cursor(cls.db) as cr:
            cr.execute(query, values)
            return cr.fetchall() if cr.description else None

    def setUp(self):
        super().setUp()
        self.folder = Path(tempfile.mkdtemp(prefix="nightly-backup-test-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.sql("DELETE FROM ir_config_parameter WHERE key LIKE 'nightly_backup.%'; DELETE FROM nightly_backup")
        for name, value in {"place": "folder", "folder": str(self.folder), "encrypt": "True", "passphrase": PASSPHRASE, "zone": "America/Chicago"}.items():
            self.set(name, value)
        self.target = f"{self.db[:50]}-back"
        self.addCleanup(self.throw_away, self.target)

    def throw_away(self, db):
        """A database that came back, with its files. Not with the package's own words, because those never delete one that is finished."""
        close_db(db)
        with backstage.system() as cr:
            cr.execute(SQL("ALTER DATABASE %s WITH IS_TEMPLATE false", SQL.identifier(db))) if backstage.exists(db) else None
            cr.execute(SQL("DROP DATABASE IF EXISTS %s WITH (FORCE)", SQL.identifier(db)))
        shutil.rmtree(config.filestore(db), ignore_errors=True)

    def set(self, name, value):
        self.sql("INSERT INTO ir_config_parameter (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                 [f"nightly_backup.{name}", value])

    def place(self):
        with notes.cursor(self.db) as cr:
            return place_of(notes.settings_of(cr))

    def copy(self, name, other):
        """The same backup once more, as if it had been made at another time."""
        home = self.place().home
        shutil.copytree(home / name, home / other)
        about = {**json.loads((home / other / ABOUT).read_text()), "name": other}
        (home / other / ABOUT).write_bytes(notes.as_json({**about, "mark": seal.mark(about, PASSPHRASE)}))

    def lines(self):
        with notes.cursor(self.db) as cr:
            return notes.lines(cr)

    def what(self, function, *args, **more):
        with self.assertRaises(Problem) as found, mute_logger(*LOGS):
            function(*args, **more)
        return found.exception.what

    def program(self, *words):
        return [sys.executable, sys.argv[0], f"--addons-path={','.join(config['addons_path'])}", "backup", *words, f"--data-dir={config['data_dir']}"]

    def there(self, query):
        with notes.cursor(self.target) as cr:
            cr.execute(query)
            return cr.fetchall()
