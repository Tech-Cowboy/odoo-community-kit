import json
from unittest.mock import patch

import requests

from odoo import fields
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

from ..models.job import NO_ANSWER

SILENT = "Enterprise did not answer (ConnectTimeout). Check the address."


@tagged("post_install", "-at_install")
class TestQueue(TransactionCase):

    def setUp(self):
        super().setUp()
        self.jobs, self.saved = self.env["staff.bridge.job"], []
        self.jobs.search([]).unlink()
        self.put("ir.cron", "_commit_progress", lambda _self, done=0, remaining=None: self.saved.append((done, remaining)))
        self.put("staff.bridge.enterprise", "_me", lambda _self: 7)

    def put(self, model, name, new):
        self.startPatcher(patch.object(self.registry[model], name, new))

    def test_ten_webhooks_are_one_try(self):
        for _webhook in range(10):
            self.jobs._add_work("in", "comparison", 5)
        jobs = self.jobs.search([])
        with patch.object(self.registry["staff.bridge.job"], "_work", side_effect=EnterpriseError("Enterprise said 500: busy")):
            self.jobs._run_queue()
        self.assertEqual((len(jobs), set(jobs.mapped("state")), set(jobs.mapped("tries"))), (10, {"waiting"}, {1}), "a short interruption is no reason to give up")
        jobs.next_try = fields.Datetime.now()
        with patch.object(self.registry["staff.bridge.job"], "_work", return_value="Here"):
            self.jobs._run_queue()
        self.assertEqual((set(jobs.mapped("state")), set(jobs.mapped("result"))), ({"done"}, {"Here"}))

    def test_every_job_is_saved_when_it_is_done(self):
        for number in range(1, 4):
            self.jobs._add_work("in", "comparison", number)
        with patch.object(self.registry["staff.bridge.job"], "_work", return_value="Here"):
            self.jobs._run_queue()
        self.assertEqual(self.saved, [(1, None)] * 3 + [(0, 0)])

    def test_no_answer_stops_the_run(self):
        for number in (5, 5, 6, 7):
            self.jobs._add_work("in", "comparison", number)
        with patch.object(self.registry["staff.bridge.job"], "_work", side_effect=EnterpriseError(SILENT)) as work:
            self.jobs._run_queue()
        jobs = self.jobs.search([], order="id")
        self.assertEqual((work.call_count, jobs[2:].mapped("tries"), set(jobs.mapped("state"))), (1, [0, 0], {"waiting"}), "each question waits up to 20 seconds")
        self.assertEqual(self.saved, [(1, None)], "and Odoo doesn't call again right away")

    def test_one_part_cannot_be_compared(self):
        def no_right():
            self.jobs._add_work("in", "comparison", 99)
            raise EnterpriseError("Enterprise said 403")
        parts = {"Contacts": lambda: 2, "Leads": no_right, "Shifts": lambda: 1}
        self.put("staff.bridge.job", "_comparisons", lambda _self: parts)
        self.assertEqual((self.jobs._compare(), self.jobs._compare()), (3, 3), "the others are compared anyway")
        line = self.jobs.search([])
        self.assertEqual((line.kind, line.state, line.result), ("comparison", "failed", "Leads: Enterprise said 403"), "once, and nothing half done")
        told = self.jobs.action_compare()["params"]
        self.assertEqual((told["type"], told["message"]), ("danger", "3 different, now in the queue. Not compared: Leads: Enterprise said 403"))

        line.action_try_again()
        self.jobs._run_queue()
        self.assertEqual((line.state, self.jobs.search([], limit=1).state), ("done", "failed"), "still no right, so there is a new line")
        parts["Leads"] = lambda: 0
        self.assertEqual((self.jobs._compare(), set(self.jobs.search([]).mapped("state"))), (3, {"done"}), "all is well, nobody has to look at it")

    def test_a_web_page_is_no_answer(self):
        """An address that leads somewhere else, or a provider's page while Enterprise is down."""
        page = requests.Response()
        page.status_code, page._content = 200, b"<html>Welcome</html>"
        self.startPatcher(patch.object(requests, "post", lambda *_args, **_more: page))
        for name in ("url", "db", "key"):
            self.env["ir.config_parameter"].set_str(f"staff_bridge.{name}", "https://enterprise.example")
        with self.assertRaisesRegex(EnterpriseError, NO_ANSWER):
            self.env["staff.bridge.enterprise"]._ask("res.users", "context_get")

    def test_no_answer(self):
        self.put("staff.bridge.enterprise", "_me", lambda _self: (_ for _ in ()).throw(EnterpriseError(SILENT)))
        self.put("staff.bridge.job", "_comparisons", lambda _self: self.fail("nobody has to wait for an answer that won't come"))
        self.assertEqual(self.jobs._compare(), 0, "no error, because Odoo switches off a job that fails for a week")
        told = self.jobs.action_compare()["params"]
        self.assertEqual((told["type"], told["message"]), ("danger", f"Not compared: {SILENT}"), "and never that both sides match")
        self.assertEqual(self.jobs.search([]).mapped("result"), [SILENT])


@tagged("post_install", "-at_install")
class TestHook(HttpCase):

    def test_two_packages_hear_about_the_same_message(self):
        jobs = self.env["staff.bridge.job"]
        jobs.search([]).unlink()
        self.env["ir.config_parameter"].set_str("staff_bridge.secret", "abc")
        kinds = {"mail.message": ["comparison", "contact"]}
        with patch.object(self.registry["staff.bridge.job"], "_hook_jobs", lambda _self, model: kinds.get(model, [])):
            for message in ({"_model": "mail.message", "_id": 5}, {"_model": "mail.message", "_id": "5"}, {"_model": "crm.stage", "_id": 5}, ["mail.message", 5]):
                self.url_open("/bridge/hook/abc", data=json.dumps(message), headers={"Content-Type": "application/json"})
        self.assertEqual(sorted(jobs.search([]).mapped(lambda job: (job.kind, job.number))), [("comparison", 5), ("contact", 5)])
