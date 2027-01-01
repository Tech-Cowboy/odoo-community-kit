"""While a backup is brought back, somebody keeps trying to log in. Before all of it is there, nobody may get in: a login leaves traces in the
database, and then it isn't what the backup says any more."""
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import suppress
from unittest.mock import patch

import requests
from passlib.context import CryptContext

from odoo.tests import tagged
from odoo.tools import config
from odoo.tools.misc import exec_pg_environ

from ..engine import back, backstage, inside, make, restore, trial
from .common import PASSPHRASE, RoundCase

PASSWORD = "seed-packets-and-string"


class Visitor(threading.Thread):
    """Tries the login page of a server again and again, with the right password, and asks it which databases there are."""

    def __init__(self, address, login, *databases):
        super().__init__(daemon=True)
        self.login, self.address, self.databases, self.over = login, address, databases, threading.Event()
        self.tries, self.inside, self.shown = 0, [], set()  # inside: when it got in, and where

    def run(self):
        while not self.over.is_set():
            for db in self.databases:
                self.tries += 1
                with suppress(requests.RequestException):
                    self.knock(db)
            with suppress(requests.RequestException, ValueError):
                answer = requests.post(f"{self.address}/web/database/list", json={"params": {}}, timeout=10).json()
                self.shown.update(answer.get("result") or ())

    def knock(self, db):
        with requests.Session() as browser:
            page = browser.get(f"{self.address}/web/login", params={"db": db}, timeout=10)
            if token := re.search(r'name="csrf_token" value="([^"]+)"', page.text):
                answer = browser.post(f"{self.address}/web/login", timeout=10, allow_redirects=False,
                                      data={"csrf_token": token[1], "login": self.login, "password": PASSWORD})
                if answer.is_redirect and "/web/login" not in answer.headers["Location"]:
                    session = browser.post(f"{self.address}/web/session/get_session_info", json={"params": {}}, timeout=10).json()
                    if session.get("result", {}).get("db") == db:  # with only one database, Odoo takes that one, whatever is asked for
                        self.inside.append((time.monotonic(), db))


@tagged("post_install", "-at_install")
class TestVisitors(RoundCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Alex gets another password for a while. In plain SQL, because these tests have to do with whole databases, and not with Odoo's models.
        login, before = cls.sql("SELECT login, password FROM res_users WHERE id = 2")[0]
        cls.login = login
        cls.sql("UPDATE res_users SET password = %s WHERE id = 2", [CryptContext(["pbkdf2_sha512"], pbkdf2_sha512__rounds=1000).hash(PASSWORD)])
        cls.addClassCleanup(cls.sql, "UPDATE res_users SET password = %s WHERE id = 2", [before])

    def server(self, *words):
        """A server of its own, as people have it."""
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        log = tempfile.TemporaryFile()
        self.addCleanup(log.close)
        program = subprocess.Popen(
            [sys.executable, sys.argv[0], f"--addons-path={','.join(config['addons_path'])}", f"--data-dir={config['data_dir']}", f"--http-port={port}",
             "--http-interface=127.0.0.1", "--max-cron-threads=0", "--log-level=warn", *words], env=exec_pg_environ(), stdout=log, stderr=log)
        self.addCleanup(program.wait, 20)
        self.addCleanup(program.kill)
        address, end = f"http://127.0.0.1:{port}", time.monotonic() + 60
        while time.monotonic() < end:
            with suppress(requests.RequestException):
                requests.get(f"{address}/web/login", timeout=10)
                return address
            time.sleep(0.2)
        log.seek(0)
        self.fail(f"The server doesn't answer: {log.read()[-2000:].decode()}")

    def meanwhile(self, address, databases, function):
        """Does something slowly, as with a big database, while somebody keeps trying: (its answer, when it was over, the visitor)."""
        def slowly(real):
            def later(*args, **more):
                time.sleep(3)
                return real(*args, **more)
            return later
        visitor = Visitor(address, self.login, *databases)
        with patch.object(inside, "count_rows", slowly(inside.count_rows)), patch.object(back, "files_in", slowly(back.files_in)):
            visitor.start()
            try:
                answer, over = function(), time.monotonic()
                end = time.monotonic() + 30
                while not visitor.inside and databases[0] == self.target and time.monotonic() < end:
                    time.sleep(0.2)  # afterwards everybody gets in, so the visitor knows how to do it
            finally:
                visitor.over.set()
                visitor.join(30)
        self.assertGreater(visitor.tries, 10)
        return answer, over, visitor

    def test_a_server_that_was_started_for_this_database(self):
        """It knows the name, and shows the database to everybody as soon as there is one."""
        name = make.make(self.db)
        with backstage.system() as cr:
            cr.execute(f'CREATE DATABASE "{self.target}"')
        address = self.server("-d", self.target)
        self.throw_away(self.target)  # and then it is lost
        contents, over, visitor = self.meanwhile(address, [self.target], lambda: restore.bring_back(self.place(), name, PASSPHRASE, self.target, real=True))
        self.assertFalse([moment for moment, _db in visitor.inside if moment < over - 0.5], "nobody gets in before it is done")
        self.assertTrue(visitor.inside, "and then everybody does")
        self.assertEqual(self.there("SELECT count(*) FROM res_partner"), [(contents["tables"]["res_partner"],)])

    def test_a_server_that_serves_every_database(self):
        """With the name in the address, everybody can ask for each database, also for one that Odoo doesn't show."""
        name = make.make(self.db)
        address = self.server()
        _contents, over, visitor = self.meanwhile(address, [self.target], lambda: restore.bring_back(self.place(), name, PASSPHRASE, self.target))
        self.assertFalse([moment for moment, _db in visitor.inside if moment < over - 0.5])
        self.assertTrue(visitor.inside)
        shown = visitor.shown

        _result, _over, visitor = self.meanwhile(address, [f"{self.db[:55]}-trial"], lambda: trial.try_it(self.db))
        self.assertFalse(visitor.inside, "nobody ever gets into a trial")
        self.assertIn(self.db, shown | visitor.shown, "the server shows what there is")
        self.assertFalse([db for db in shown | visitor.shown if db.startswith(backstage.BEGIN)], "but nothing that isn't finished")
