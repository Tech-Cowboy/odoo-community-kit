"""A practice payroll. It stands in for Gusto, so that everybody can try this without an account, and so that the tests have something to
talk to. It is not Gusto, and nobody gets paid from it.

    cd addons/pay_sheets_gusto && python3 -m practice.standin [port]

It answers the few calls that Gusto's command-line tool makes for us, the way Gusto's public documentation describes them, and shows its
payroll as a page in the browser. Everybody in it is made up. Nothing is kept: start it again, and it begins from the beginning.
"""
import json
import re
import secrets
import sys
import uuid
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import time
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

from .pages import allow_page, payroll_page

SINCE, LONG = date(2026, 1, 5), timedelta(days=14)  # pay periods of two weeks, from this Monday on. demo/gusto.py counts the same way
KINDS = ("Regular Hours", "Overtime", "Double overtime")  # what they are called in Gusto's API
KEY = lambda name: str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://juniperlane.example/{name}"))  # the same number for the same name, every time


def person(name, email, *jobs, salary=False):
    """What a payroll knows about somebody. The rate is in here to test that Odoo does not take it over."""
    given, family = name.split(" ", 1)
    return {"uuid": KEY(name), "first_name": given, "last_name": family, "email": email, "work_email": None, "terminated": False,
            "onboarding_status": "onboarding_completed", "jobs": [
                {"uuid": KEY(f"{name}, {job}"), "title": job, "active": True, "payment_unit": "Year" if salary else "Hour", "rate": "9876.54"} for job in jobs]}


class Practice:
    """The made-up company and its payrolls."""

    def __init__(self):
        self.company = {"uuid": KEY("company"), "name": "Juniper Lane Nursery LLC", "trade_name": "Juniper Lane Nursery (practice)", "ein": "00-9876543"}
        self.people = [
            person("Dana Whitlock", "dana@juniperlane.example", "Nursery manager", salary=True),
            person("Lena Marsh", "lena.marsh@mail.example", "Cashier"),  # another email address than at work
            person("Marcus Bell", "marcus.bell@mail.example", "Seasonal help"),  # not in Odoo at all, and with hours
            person("Owen Pryce", "owen@juniperlane.example", "Greenhouse lead"),
            person("Priya Nand", "priya@juniperlane.example", "Plant care", "Workshops"),
            person("Theodore Banks", "theo.banks@mail.example", "Delivery driver"),  # nothing the same: somebody has to say who this is
        ]
        self.places, self.several_places = 1, []  # for the tests: how many places the company has, and who works at more than one
        self.left = {}  # also for the tests: {number of somebody who left: their last day}
        self.lose, self.hang_up = False, False  # and these: take the hours and forget them, or take them and hang up without a word
        self.tokens, self.codes = set(), set()  # given out below
        self.start_over()

    def start_over(self):
        """The payrolls as they were in the beginning. Whoever is signed in stays signed in."""
        self.version, self.hours, self.run, self.changed, self.changed_on = 1, {}, set(), set(), 0

    # ------------------------------------------------------------ pay periods
    def periods(self):
        """First days: the last two that are paid already, the one that is over and waits, and the one that is running."""
        today = datetime.now(ZoneInfo("America/Chicago")).date()  # the made-up company is there, like the one in demo/gusto.py
        running = SINCE + (today - SINCE) // LONG * LONG
        return [running - LONG * number for number in (3, 2, 1, 0)]

    def is_run(self, first):
        return first in self.run or first < self.periods()[2]

    def hours_of(self, first):
        """{(person, job): {kind: hours}}"""
        if first not in self.hours:
            self.hours[first] = {(one["uuid"], job["uuid"]): dict.fromkeys(KINDS, 0.0)
                                 for one in self.people for job in one["jobs"] if job["payment_unit"] == "Hour"}
            self.hours[first][KEY("Marcus Bell"), KEY("Marcus Bell, Seasonal help")]["Regular Hours"] = 12.0
        return self.hours[first]

    def on_payroll(self, first):
        """Whoever left is on it for the last time when their last day is in it."""
        return [one for one in self.people if self.left.get(one["uuid"], first) >= first]

    def payroll(self, first):
        number, last = KEY(f"payroll {first}"), first + LONG - timedelta(days=1)
        return {"payroll_uuid": number, "uuid": number, "processed": self.is_run(first), "off_cycle": False,
                "check_date": str(last + timedelta(days=19)), "pay_period": {"start_date": str(first), "end_date": str(last)}}

    def prepared(self, first):
        rows = self.hours_of(first)
        return {**self.payroll(first), "totals": None, "employee_compensations": [{
            "employee_uuid": one["uuid"], "version": f"v{self.version}", "excluded": False, "payment_method": "Direct Deposit", "fixed_compensations": [],
            "hourly_compensations": [{"name": kind, "hours": f"{hours:.3f}", "job_uuid": job} for (who, job), kinds in rows.items() if who == one["uuid"]
                                     for kind, hours in kinds.items()]} for one in self.on_payroll(first)]}

    def update(self, first, rows):
        """New hours for some people. Whoever is not in it, and every kind that is not in it, stays as it is."""
        if self.is_run(first):
            return self.no(422, "invalid_operation", "This payroll has been processed and can't be changed.")
        if any(row.get("version") != f"v{self.version}" for row in rows):
            return self.no(409, "invalid_resource_version", "You have attempted to update a stale resource.")
        new = {(row["employee_uuid"], one["job_uuid"], one["name"]): one["hours"] for row in rows for one in row.get("hourly_compensations") or []}
        there = self.hours_of(first)
        if any(kind not in there.get((who, job), {}) for who, job, kind in new):
            return self.no(422, "invalid_attribute_value", "That kind of pay is not valid for this employee.")
        for (who, job, kind), hours in new.items():
            there[who, job][kind] = there[who, job][kind] if self.lose else float(hours)
        self.version, self.changed, self.changed_on = self.version + 1, set(new), time()
        return (0, None) if self.hang_up else (200, self.prepared(first))

    # ------------------------------------------------------------ what the tool asks for
    def no(self, status, category, message):
        return status, {"errors": [{"error_key": "base", "category": category, "message": message}]}

    def answer(self, method, path, asked=None, sent=None):
        """(status, answer) for one call of somebody who is signed in."""
        mine = f"/v1/companies/{self.company['uuid']}"
        payrolls = {f"{mine}/payrolls/{self.payroll(first)['uuid']}": first for first in self.periods()}
        if path == "/v1/token_info":
            return 200, {"scope": "employees:read payrolls:read payrolls:write", "resource": {"type": "Company", "uuid": self.company["uuid"]},
                         "resource_owner": {"type": "CompanyAdmin", "uuid": KEY("owner")}}
        if path == mine:
            return 200, self.company
        if path == f"{mine}/employees":  # also whoever left. The tool picks out who was asked for
            return 200, [{**one, "terminated": one["uuid"] in self.left} for one in self.people]
        if path == f"{mine}/locations":
            return 200, [{"uuid": KEY(f"place {number}"), "city": "Anytown", "active": True} for number in range(self.places)]
        found = re.fullmatch(r"/v1/employees/([\w-]+)/(work|home)_addresses", path)
        if found and found[1] in [one["uuid"] for one in self.people]:
            many = 0 if found[2] == "home" else 2 if found[1] in self.several_places else 1
            return 200, [{"uuid": KEY(f"address {number}"), "active": True} for number in range(many)]
        if path == f"{mine}/payrolls":
            wanted = asked["processing_statuses"].split(",")
            return 200, [self.payroll(first) for first in self.periods() if ("processed" if self.is_run(first) else "unprocessed") in wanted
                         and asked["start_date"] <= str(first) and str(first + LONG - timedelta(days=1)) <= asked["end_date"]]
        if method == "PUT" and path.removesuffix("/prepare") in payrolls:
            first = payrolls[path.removesuffix("/prepare")]
            return (200, self.prepared(first)) if path.endswith("/prepare") else self.update(first, sent["employee_compensations"])
        return self.no(404, "not_found", f"The practice payroll does not know {method} {path}")

    def token(self, form):
        """A code from the sign-in page, or a key to renew it, for a new key. Each works once."""
        given = form.get("code") or form.get("refresh_token")
        if given not in self.codes:
            return 400, {"error": "invalid_grant"}
        self.codes.discard(given)
        key, again = f"practice-{secrets.token_hex(12)}", f"practice-{secrets.token_hex(12)}"
        self.tokens.add(key)
        self.codes.add(again)
        return 200, {"access_token": key, "refresh_token": again, "token_type": "Bearer", "expires_in": 7200,
                     "scope": "employees:read payrolls:read payrolls:write"}


class Handler(BaseHTTPRequestHandler):
    practice = None  # set by serve()

    def log_message(self, *args):
        pass

    def say(self, status, body="", kind="application/json", **headers):
        data = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(status)
        for name, value in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(data)), "Cache-Control": "no-store", **headers}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(data)

    def handle_one(self):
        url, practice = urlsplit(self.path), self.practice
        asked = {name: values[0] for name, values in parse_qs(url.query).items()}
        sent = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        form = {name: values[0] for name, values in parse_qs(sent).items()} if "form" in (self.headers.get("Content-Type") or "") else {}
        # ---- pages for people
        if url.path == "/":
            return self.say(200, payroll_page(practice, asked.get("first")), "text/html")
        if url.path == "/version":  # the page asks for this every second, to notice a change
            return self.say(200, str(practice.version + len(practice.run)), "text/plain")
        if self.command == "POST" and url.path in ("/run", "/start-over"):
            if url.path == "/run":
                practice.run.add(date.fromisoformat(form["first"]))
            else:
                practice.start_over()
            return self.say(303, Location=f"/?{urlencode({'first': form.get('first', '')})}")
        # ---- signing in
        if url.path == "/v1/mcp/oauth/register":
            return self.say(201, {"client_id": "practice", "client_secret": secrets.token_hex(12)})
        if url.path == "/v1/mcp/oauth/authorize":
            back = form or asked
            if not re.match(r"http://(127\.0\.0\.1|localhost):\d+/", back.get("redirect_uri", "")):
                return self.say(400, "Only the tool on this computer can ask for this.", "text/plain")
            if self.command == "GET":
                return self.say(200, allow_page(practice, back), "text/html")
            answer = {"error": "access_denied"}
            if form.get("choice") == "allow":
                answer = {"code": secrets.token_hex(12)}
                practice.codes.add(answer["code"])
            return self.say(303, Location=back["redirect_uri"] + "?" + urlencode({**answer, "state": back.get("state", "")}))
        if url.path == "/v1/mcp/oauth/token":
            return self.say(*practice.token(form))
        # ---- everything else is for somebody who is signed in
        if self.headers.get("Authorization", "").removeprefix("Bearer ") not in practice.tokens:
            return self.say(401, {"error": "invalid_token"})
        status, answer = practice.answer(self.command, url.path, asked, json.loads(sent) if sent else None)
        return self.say(status, answer, x_total_pages="1") if status else None

    do_GET = do_POST = do_PUT = handle_one


def serve(practice, host="127.0.0.1", port=0):
    return ThreadingHTTPServer((host, port), type("PracticeHandler", (Handler,), {"practice": practice}))


if __name__ == "__main__":
    chosen = int(sys.argv[1]) if len(sys.argv) > 1 else 8199
    print(f"Practice payroll: http://localhost:{chosen}", flush=True)
    serve(Practice(), "0.0.0.0", chosen).serve_forever()
