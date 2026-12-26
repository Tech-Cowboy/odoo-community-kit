"""The practice payroll runs next to these tests and plays Gusto. On a server that has Gusto's tool, the real tool talks to it. On one
without, the few lines at the end of this file stand in for the tool, so that everything but the sign-in can be tested there too."""
import csv
import json
import os
import shutil
import threading
from datetime import datetime, time, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests

from odoo.tests import TransactionCase, new_test_user

from ..models.tool import Tool, installed
from ..practice import standin


class PracticeCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.practice = standin.Practice()
        server = standin.serve(cls.practice)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.address = f"http://127.0.0.1:{server.server_port}"
        # Both addresses that the tool knows, so that these tests can never reach Gusto.
        cls.startClassPatcher(patch.dict(os.environ, {"GUSTO_API_BASE_URL": cls.address, "GUSTO_MCP_BASE_URL": cls.address, "GUSTO_ALLOW_HTTP": "1"}))

        cls.company = cls.env["res.company"].create({"name": "Juniper Lane Nursery", "tz": "UTC", "pay_rule": "week", "pay_week_start": "1"})
        mine = {"company_id": cls.company.id, "company_ids": [(6, 0, cls.company.ids)], "tz": "America/Chicago"}
        cls.boss = new_test_user(cls.env, "alex.pay", groups="base.group_user,base.group_system,pay_sheets.group_pay_manager", **mine)
        cls.manager = new_test_user(cls.env, "dana.pay", groups="base.group_user,pay_sheets.group_pay_manager", **mine)
        cls.colleague = new_test_user(cls.env, "owen.pay", groups="base.group_user", **mine)
        cls.env = cls.env(user=cls.boss, context={"allowed_company_ids": cls.company.ids, "tz": "America/Chicago"})
        cls.company = cls.company.with_env(cls.env)
        cls.addClassCleanup(shutil.rmtree, Tool(cls.company).folder, ignore_errors=True)

        since = standin.SINCE
        cls.first = cls.practice.periods()[2]  # the pay period that is over and waits
        cls.dana, cls.lena, cls.owen, cls.priya, cls.theo = (cls.env["hr.employee"].sudo().create({
            "name": name, "work_email": email, "company_id": cls.company.id, "date_version": since, "contract_date_start": since}) for name, email in (
                ("Dana Whitlock", "dana@juniperlane.example"), ("Lena Marsh", "lena@juniperlane.example"), ("Owen Pryce", "Owen@JuniperLane.example "),
                ("Priya Nand", "priya@juniperlane.example"), ("Theo Banks", "theo@juniperlane.example")))
        if not installed():
            cls.startClassPatcher(patch.object(Tool, "run", without_the_tool(cls.practice)))
            cls.startClassPatcher(patch.object(Tool, "signed_in", lambda self: True))

    def setUp(self):
        super().setUp()
        self.practice.__init__()  # every test gets a fresh one

    # ------------------------------------------------------------ getting there
    def allow(self, page, choice="allow"):
        """What somebody does in the browser: open the page, press a button, and copy the address that Gusto sends them to."""
        asked = {name: values[0] for name, values in parse_qs(urlsplit(page).query).items()}
        self.assertTrue(page.startswith(self.address))
        self.assertEqual(requests.get(page, timeout=10).status_code, 200)
        form = {"redirect_uri": asked["redirect_uri"], "state": asked["state"], "choice": choice}
        return requests.post(page, data=form, timeout=10, allow_redirects=False).headers["Location"]

    def connect(self, again=False):
        if not installed():
            self.company.write({"gusto_name": "Juniper Lane Nursery (practice)", "gusto_where": self.address})
            return
        window = self.env["gusto.connection"].browse(self.env["gusto.connection"].action_open(again)["res_id"])
        window.address = self.allow(window.page)
        window.action_finish()

    def work(self, who, day, hours):
        """At work on this day of the pay period, from eight in the morning in Chicago."""
        start = datetime.combine(self.first + timedelta(days=day), time(14))
        return self.env["hr.attendance"].create({"employee_id": who.id, "check_in": start, "check_out": start + timedelta(hours=hours)})

    def approved(self, first=None):
        first = first or self.first
        sheet = self.env["pay.sheet"].create({"first": first, "last": first + timedelta(days=13)})
        sheet.action_approve()
        return sheet

    def a_week(self):
        """Owen 45:30, Lena 7:20, the others 8 hours. Everybody is matched except Theo."""
        for day, hours in enumerate((8, 8, 8, 13.5, 8)):
            self.work(self.owen, day, hours)
        self.work(self.lena, 1, 7 + 20 / 60)
        for who in (self.dana, self.priya, self.theo):
            self.work(who, 2, 8)
        self.connect()
        return self.approved()

    def window(self, sheet):
        return self.env["gusto.send"].browse(sheet.action_gusto()["res_id"])

    def there(self, name, job=None):
        """[regular, overtime, double time] of somebody in the practice payroll."""
        one = next(one for one in self.practice.people if one["first_name"] + " " + one["last_name"] == name)
        return list(self.practice.hours_of(self.first)[one["uuid"], job or one["jobs"][0]["uuid"]].values())


def without_the_tool(practice):
    """The commands that we use, answered the way Gusto's tool does."""
    mine = f"/v1/companies/{practice.company['uuid']}"

    def run(self, *words):
        ask = lambda method, path, **values: practice.answer(method, path, **values)
        match words:
            case ("company", "show"):
                status, data = ask("GET", mine)
                data = {"summary": data}
            case ("company", "locations"):
                status, data = ask("GET", f"{mine}/locations")
                data = {"locations": data}
            case ("employee", "list", "--status", "all", "--all"):
                status, data = ask("GET", f"{mine}/employees")
                data = {"employees": data}
            case ("employee", "addresses", who):
                status, data = ask("GET", f"/v1/employees/{who}/work_addresses")
                data = {"work_addresses": data, "home_addresses": []}
            case ("payroll", "list", "--processing-status", wanted, "--start-date", first, "--end-date", last):
                status, data = ask("GET", f"{mine}/payrolls", asked={"processing_statuses": wanted, "start_date": first, "end_date": last})
            case ("payroll", "prepare", number, "--confirm"):
                status, data = ask("PUT", f"{mine}/payrolls/{number}/prepare")
            case ("payroll", "update", number, "--input", path, "--confirm"):
                with open(path, newline="") as file:
                    rows = [{"employee_uuid": row["employee_uuid"], "version": row["version"], "hourly_compensations": [
                        {"name": kind, "hours": float(row[column]), "job_uuid": row["job_uuid"]} for column, kind in zip(
                            ("regular_hours", "overtime_hours", "double_overtime_hours"), standin.KINDS) if row[column]]} for row in csv.DictReader(file)]
                status, data = ask("PUT", f"{mine}/payrolls/{number}", sent={"employee_compensations": rows})
            case _:
                raise AssertionError(f"Nobody taught the tests this command: {words}")
        good, code = {"ok": True, "data": data}, "api_client_error" if status else "network_error"
        return self._answer(json.dumps(good if status == 200 else {"ok": False, "error": {"code": code, "message": "No", "details": data}}))
    return run
