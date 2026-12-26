"""Gusto's own command-line tool (github.com/Gusto/gusto-cli), and how we call it.

For a company's own account this tool is the way in that Gusto offers. It can fill in a draft payroll, and it has no command to run one, so
nobody gets paid from here.

The tool keeps the sign-in itself, in a private folder next to Odoo's files. It is not in the database, and not in a backup of it."""
import fcntl
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from odoo import _
from odoo.tools import config

TOOL = "/usr/local/bin/gusto"
# Odoo keeps itself to 2.5 GB of address space, and whatever it starts inherits that. With so little, 2 of 100 sign-ins crashed at the start,
# without a word. So the tool gets as much as the server allows.
WITH_ROOM = ("sh", "-c", 'ulimit -S -v "$(ulimit -H -v)"; exec "$@"', "sh")
WANTS_SIGN_IN = 3  # this is how the tool ends then
NO_ANSWER = ("silent", "network_error", "api_server_error")  # ours, and two of the tool's: Gusto may have done what we asked, or not
TIME_TO_SIGN_IN = 15 * 60  # seconds
FROM_THE_SERVER = ("PATH", "LANG", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")


class GustoError(Exception):
    """Gusto, or its tool, said no."""

    def __init__(self, message, code="", sign_in=False):
        super().__init__(message)
        self.code, self.sign_in = code, sign_in


def installed():
    return os.access(TOOL, os.X_OK)


def practice():
    """The address of the practice payroll, if this server is set up to practice. Then nothing goes to Gusto."""
    return os.environ.get("GUSTO_API_BASE_URL", "").rstrip("/")


class Tool:
    """The tool, with the sign-in of one company."""

    def __init__(self, company):
        self.env = company.env
        self.folder = Path(config["data_dir"], "gusto", self.env.cr.dbname, f"{company.id}-practice" if practice() else str(company.id))
        self.signing_in = self.folder / "signing-in"  # what the tool says while somebody signs in

    def _surroundings(self):
        """What the tool gets to see: where to keep its sign-in, and none of our own passwords. When we practice, both addresses it knows
        lead to the practice payroll, so that not even a mistake reaches Gusto."""
        for folder in (self.folder.parent.parent, self.folder.parent, self.folder):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        given = {name: os.environ[name] for name in FROM_THE_SERVER if name in os.environ}
        if practice():
            given |= {"GUSTO_API_BASE_URL": practice(), "GUSTO_MCP_BASE_URL": practice(), "GUSTO_ENVIRONMENT": "sandbox", "GUSTO_ALLOW_HTTP": "1"}
        return {**given, "HOME": str(self.folder), "XDG_CONFIG_HOME": str(self.folder),
                "GUSTO_CLI_AUTO_UPDATE": "off", "GUSTO_TELEMETRY": "0", "GUSTO_CLI_FEEDBACK_NUDGE": "off"}

    def run(self, *words):
        """One command, and what Gusto answered."""
        self._check_installed()
        surroundings = self._surroundings()
        with open(self.folder / "lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # now and then the sign-in is renewed, and two at once would spoil it
            try:
                done = subprocess.run([*WITH_ROOM, TOOL, "--agent", *words], env=surroundings, stdin=subprocess.DEVNULL, capture_output=True,
                                      text=True, timeout=90, check=False)
            except subprocess.TimeoutExpired:
                raise GustoError(_("Gusto took too long to answer. Please try again in a minute."), "silent") from None
        return self._answer(done.stdout, done.returncode)

    def _check_installed(self):
        if not installed():
            raise GustoError(_("Gusto's command-line tool is not on this server yet. The instructions say how to add it."), "missing")

    def _answer(self, said, code=0):
        """The last line is the answer: {"ok": true, "data": ...}, or what went wrong."""
        try:
            answer = json.loads([line for line in said.splitlines() if line.startswith("{")][-1])
        except (IndexError, ValueError):
            raise GustoError(_("Gusto's tool gave no answer. Please try again in a minute."), "silent") from None
        if answer.get("ok"):
            return answer.get("data")
        error = answer.get("error") or {}
        details = error.get("details")
        reasons = [one for one in (details.get("errors") if isinstance(details, dict) else None) or [] if isinstance(one, dict)]
        words = " ".join(one["message"] for one in reasons if one.get("message")) or error.get("message") or _("Gusto said no without a reason.")
        stale = any(one.get("category") == "invalid_resource_version" for one in reasons)
        raise GustoError(words, "changed_there" if stale else error.get("code") or "", code == WANTS_SIGN_IN)

    # ------------------------------------------------------------ signing in
    def signed_in(self):
        return (self.folder / "gusto" / "credentials.toml").exists()

    def sign_in_start(self):
        """Ask for the page to sign in, and return its address. From then on the tool waits on this server for what Gusto sends back, longer
        than this click takes. The next click may reach another worker, so what the tool says goes into a file and not into our memory."""
        self._check_installed()
        self.sign_in_stop()
        surroundings = self._surroundings()
        with open(self.signing_in, "w") as said:
            waits = subprocess.Popen(
                [*WITH_ROOM, "timeout", str(TIME_TO_SIGN_IN), TOOL, "--agent", "auth", "login", "--no-browser", "--no-skills"],
                env=surroundings, stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.DEVNULL, start_new_session=True)
        ends = threading.Thread(target=waits.wait, daemon=True)  # so that nothing of it is left on the server when it ends
        ends.start()
        for _wait in range(200):
            if self._said() or not ends.is_alive():
                break
            time.sleep(0.1)
        if page := self.sign_in_page():
            return page
        said = "\n".join(self._said())  # no page: that can only be a no, or nothing at all
        waits.terminate()
        self.signing_in.unlink(missing_ok=True)
        self._answer(said)
        raise GustoError(_("Gusto did not offer a page to sign in. Please try again in a minute."))

    def _said(self):
        """Whole lines only: the tool may be in the middle of one."""
        try:
            return [line for line in self.signing_in.read_text().split("\n")[:-1] if line.startswith("{")]
        except FileNotFoundError:
            return []

    def sign_in_page(self):
        """The page to sign in, while the tool waits for somebody to do it."""
        said = self._said()
        waits = len(said) == 1 and time.time() - self.signing_in.stat().st_mtime < TIME_TO_SIGN_IN
        return json.loads(said[0]).get("sign_in_url") if waits else None

    def sign_in_finish(self, address):
        """Afterwards Gusto sends the browser to "this computer". That is right for a tool on somebody's own computer, but ours runs on the
        server. So the person brings the address along, and we hand it on. Nothing of it is used but the code, and only for this sign-in."""
        page = self.sign_in_page()
        if not page:
            raise GustoError(_("That took too long. Please start again."))
        expected = {name: values[0] for name, values in parse_qs(urlsplit(page).query).items()}
        try:
            given = {name: values[0] for name, values in parse_qs(urlsplit(address.strip()).query).items()}
        except ValueError:
            given = {}
        if given.get("state") != expected["state"] or not (given.get("code") or given.get("error")):
            raise GustoError(_("That is not the address that Gusto sent you to. Copy all of it: it begins with http://127.0.0.1"))
        self._tell(expected, {"code": given["code"]} if given.get("code") else {"error": "access_denied"})
        for _wait in range(300):
            if len(self._said()) > 1:
                break
            time.sleep(0.1)
        said = "\n".join(self._said()[1:])
        self.signing_in.unlink(missing_ok=True)
        if given.get("error"):
            raise GustoError(_("Gusto was not allowed to connect. Start again, and choose Allow there."))
        self._answer(said)

    def sign_in_stop(self):
        if page := self.sign_in_page():
            self._tell({name: values[0] for name, values in parse_qs(urlsplit(page).query).items()}, {"error": "access_denied"})
        self.signing_in.unlink(missing_ok=True)

    def _tell(self, expected, answer):
        """Give the waiting tool what Gusto's page would have sent it."""
        try:
            back = urlsplit(expected["redirect_uri"])
            with requests.Session() as session:
                session.trust_env = False  # never through a proxy
                session.get(f"http://127.0.0.1:{back.port}{back.path}?{urlencode({**answer, 'state': expected['state']})}", timeout=30)
        except requests.RequestException:
            pass  # not there any more. Whoever asks for its answer will notice

    def forget(self):
        """Take the sign-in off this server."""
        self.sign_in_stop()
        shutil.rmtree(self.folder, ignore_errors=True)
