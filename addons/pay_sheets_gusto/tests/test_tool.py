import os
import resource
import shutil
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch

from odoo.exceptions import RedirectWarning, UserError
from odoo.tests import TransactionCase, tagged

from ..models import tool as tool_file
from ..models.tool import GustoError, Tool, installed
from ..practice import standin
from .common import PracticeCase


class Catcher(BaseHTTPRequestHandler):
    """A proxy that lets nothing through and writes down who asked for what."""
    caught = None

    def log_message(self, *args):
        pass

    def note(self):
        self.caught.append(f"{self.command} {self.path}")
        self.send_error(403)

    do_CONNECT = do_GET = do_POST = do_PUT = note


@skipUnless(installed(), "Gusto's tool is not on this server")
@tagged("post_install", "-at_install")
class TestTool(PracticeCase):
    """The real tool, against the practice payroll."""

    def test_signing_in(self):
        tool = Tool(self.company)
        page = tool.sign_in_start()
        back = self.allow(page)
        for wrong in ("", "https://app.gusto.com/", back.split("&state=")[0], back.replace("state=", "state=x"), "http://[broken"):
            with self.assertRaisesRegex(GustoError, "not the address"):
                tool.sign_in_finish(wrong)
        self.assertEqual(tool.sign_in_page(), page, "A wrong paste does not end it")
        tool.sign_in_finish(f"  {back}\n")
        self.assertFalse(tool.sign_in_page())
        self.assertEqual(tool.run("company", "show")["summary"]["trade_name"], "Juniper Lane Nursery (practice)")
        kept = tool.folder / "gusto" / "credentials.toml"
        self.assertEqual([stat.S_IMODE(path.stat().st_mode) for path in (kept, tool.folder)], [0o600, 0o700], "For nobody else on the server")
        self.assertFalse(tool.signing_in.exists())
        with self.assertRaisesRegex(GustoError, "too long"):
            tool.sign_in_finish(back)

    def test_who_left(self):
        """Without being asked, the tool leaves out whoever left, and says nothing about it."""
        self.connect()
        self.practice.left = {standin.KEY("Owen Pryce"): self.first}
        asked = lambda *words: {one["first_name"] for one in Tool(self.company).run("employee", "list", *words, "--all")["employees"]}
        self.assertEqual(asked("--status", "all") - asked(), {"Owen"})

    def test_not_allowed(self):
        window = self.env["gusto.connection"].browse(self.env["gusto.connection"].action_open()["res_id"])
        window.address = self.allow(window.page, "no")
        with self.assertRaisesRegex(UserError, "not allowed"):
            window.action_finish()
        self.assertFalse(self.company._gusto_connected())

    def test_starting_twice(self):
        """The first page is no good any more. The second one is."""
        tool = Tool(self.company)
        first = self.allow(tool.sign_in_start())
        second = self.allow(tool.sign_in_start())
        with self.assertRaisesRegex(GustoError, "not the address"):
            tool.sign_in_finish(first)
        tool.sign_in_finish(second)
        self.assertTrue(tool.signed_in())

    def test_signed_out_there(self):
        sheet = self.a_week()
        self.practice.tokens.clear()
        self.practice.codes.clear()
        with self.assertRaisesRegex(UserError, "An administrator"):
            sheet.with_user(self.manager).action_gusto()
        with self.assertRaisesRegex(RedirectWarning, "sign in again"):
            sheet.action_gusto()
        self.connect(again=True)
        self.window(sheet).action_send()
        self.assertEqual(self.there("Owen Pryce"), [40, 5.5, 0])

    def test_disconnect(self):
        self.connect()
        window = self.env["gusto.connection"].browse(self.env["gusto.connection"].action_open()["res_id"])
        self.assertEqual((window.step, window.connected_to, window.page), ("connected", "Juniper Lane Nursery (practice)", False))
        window.action_disconnect()
        self.assertFalse(Tool(self.company).folder.exists())
        self.assertFalse(self.company._gusto_connected())

    def test_a_copy_of_the_database_is_not_connected(self):
        self.connect()
        tool = Tool(self.company)
        elsewhere = tool.folder.with_name("moved")
        tool.folder.rename(elsewhere)
        self.assertFalse(self.company._gusto_connected())
        elsewhere.rename(tool.folder)
        self.assertTrue(self.company._gusto_connected())

    def test_the_tool_does_not_see_our_passwords(self):
        with patch.dict(os.environ, {"PASSWORD": "secret", "PGPASSWORD": "secret", "MY_KEY": "secret"}):
            seen = Tool(self.company)._surroundings()
        self.assertNotIn("secret", seen.values())
        self.assertEqual((seen["GUSTO_API_BASE_URL"], seen["GUSTO_MCP_BASE_URL"], seen["GUSTO_TELEMETRY"]), (self.address, self.address, "0"))

    def test_nothing_goes_anywhere_else(self):
        """Every way out of this computer leads through a proxy that only writes down who asked. Nobody does, from signing in to sending."""
        caught = []
        proxy = ThreadingHTTPServer(("127.0.0.1", 0), type("Proxy", (Catcher,), {"caught": caught}))
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        self.addCleanup(proxy.server_close)
        self.addCleanup(proxy.shutdown)
        out = f"http://127.0.0.1:{proxy.server_port}"
        with patch.dict(os.environ, {"HTTPS_PROXY": out, "HTTP_PROXY": out, "NO_PROXY": "127.0.0.1"}):
            self.practice.places = 2
            self.window(self.a_week()).action_send()
            self.assertEqual(self.there("Owen Pryce"), [40, 5.5, 0])
            self.assertFalse(caught)
            # And the proxy would have noticed: this address belongs to nobody.
            with patch.dict(os.environ, {"GUSTO_API_BASE_URL": "https://payroll.example"}), self.assertRaises(GustoError):
                Tool(self.company).run("company", "show")
            self.assertIn("CONNECT payroll.example:443", caught)


@tagged("post_install", "-at_install")
class TestStartingIt(TransactionCase):
    """How we start the tool. A line of shell plays it here, so this is tested on every server."""

    def played_by(self, line):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        play = Path(folder.name, "gusto")
        play.write_text(f"#!/bin/sh\n{line}\n")
        play.chmod(0o700)
        self.patch(tool_file, "TOOL", str(play))
        tool = Tool(self.env["res.company"].create({"name": "Juniper Lane Nursery"}))
        self.addCleanup(shutil.rmtree, tool.folder, ignore_errors=True)
        return tool

    def test_room(self):
        """Not only the few gigabytes that Odoo allows itself: with those, the real tool crashes now and then when somebody wants to sign in."""
        before = resource.getrlimit(resource.RLIMIT_AS)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_AS, before)
        resource.setrlimit(resource.RLIMIT_AS, (2560 * 1024**2, before[1]))  # the way Odoo does it
        said = '{"ok": true, "data": "enough", "sign_in_url": "https://payroll.example"}'
        tool = self.played_by(f"""[ "$(ulimit -S -v)" = "$(ulimit -H -v)" ] && echo '{said}'""")
        self.assertEqual((tool.run(), tool.sign_in_start()), ("enough", "https://payroll.example"))

    def test_ending_without_a_word(self):
        tool, began = self.played_by("exit 1"), time.time()
        for start in (tool.run, tool.sign_in_start):
            with self.assertRaisesRegex(GustoError, "no answer"):
                start()
        self.assertLess(time.time() - began, 15, "Nobody waits for an answer that can't come any more")
        self.assertFalse(tool.signing_in.exists())
