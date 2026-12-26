import json
from datetime import timedelta
from unittest.mock import patch

import requests

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

from .. import uninstall_hook
from ..models.job import MANY


class Answer:
    def __init__(self, status, content):
        self.status_code, self.content, self.text = status, content, json.dumps(content)

    def json(self):
        return self.content


class Enterprise:
    """A stand-in for Enterprise behind requests.post: contacts, one key, and a switch for every kind of trouble."""

    def __init__(self):
        self.contacts, self.asked, self.broken, self.expires, self.refused, self.bad = {}, 0, None, "2099-01-01 00:00:00", (), ()

    def add(self, number, **values):
        self.contacts[number] = {"id": number, "name": f"Person {number}", "email": f"p{number}@example.com", "phone": False, "function": False, "active": True, "x_studio_staff": True, **values}

    def __call__(self, url, json=None, **_options):
        self.asked += 1
        model, method = url.rsplit("/", 2)[1:]
        if self.broken == "down":
            raise requests.ConnectionError("no route")
        if self.broken:
            return Answer(self.broken, {"message": "no"})
        if model in self.refused:
            return Answer(403, {"message": "no"})
        if method == "context_get":
            return Answer(200, {"uid": 7})
        if model == "res.users.apikeys":
            return Answer(200, [{"id": 1, "expiration_date": self.expires}])
        if model != "res.partner":
            return Answer(200, [])
        if method == "write":
            if set(json["ids"]) & set(self.bad):
                return Answer(500, {"message": "this one is broken"})
            for number in json["ids"]:
                self.contacts[number].update(json["vals"])
            return Answer(200, True)
        wanted = [number for _name, _is, number in json["domain"]]
        return Answer(200, [row for number, row in self.contacts.items() if not wanted or number in wanted])


class Common:
    def prepare(self):
        self.there = Enterprise()
        self.startPatcher(patch.object(requests, "post", self.there))
        self.jobs, self.safety = self.env["staff.bridge.job"], self.env["staff.bridge.safety"]
        params = self.env["ir.config_parameter"].sudo()
        for name, value in (("url", "https://enterprise.example"), ("db", "x"), ("key", "k"), ("field", "x_studio_staff"), ("secret", "s3cret"), ("public_url", "https://staff.example")):
            params.set_str(f"staff_bridge.{name}", value)
        for name in ("trouble", "told", "compared", "compare_problem", "reached", "key_until"):
            self.safety._set(name, None)
        self.env["hr.employee"].with_context(active_test=False).search([("bridge_contact", ">", 0)]).bridge_contact = 0
        self.jobs.search([]).unlink()
        self.there.add(99, x_studio_staff=False)  # somebody who isn't staff: Enterprise is never empty
        self.told = []
        self.startPatcher(patch.object(self.registry["staff.bridge.safety"], "_notify", lambda _self, title, text: self.told.append(title)))
        self.startPatcher(patch.object(self.registry["ir.cron"], "_commit_progress", lambda *_args, **_more: None))  # the queue saves after every job

    def queue(self, later=False):
        if later:  # the minute that a removal waits, and every pause after a failed try
            self.jobs.search([("state", "=", "waiting")]).next_try = fields.Datetime.now() - timedelta(seconds=1)
        self.jobs._run_queue()

    def staff(self, numbers):
        for number in numbers:
            self.there.add(number)
            self.jobs._add("in", number)
        self.queue()

    def people(self):
        return self.env["hr.employee"].search_count([("bridge_contact", ">", 0)])


@tagged("post_install", "-at_install")
class TestSafety(Common, TransactionCase):

    def setUp(self):
        super().setUp()
        self.prepare()

    # ------------------------------------------------------------ the connection
    def test_wrong_key_is_told_once_and_costs_no_tries(self):
        self.staff(range(1, 13))
        for person in self.env["hr.employee"].search([("bridge_contact", ">", 0)]):
            person.job_title = "Gardener"
        self.there.broken, self.there.asked = 401, 0
        for _ in range(3):
            self.queue()
        self.assertEqual(self.there.asked, 3, "one question each time, not one per job")
        self.assertEqual(self.told, ["Enterprise refuses the API key"])
        waiting = self.jobs.search([("state", "=", "waiting")])
        self.assertEqual((len(waiting), set(waiting.mapped("tries"))), (12, {0}))
        self.there.broken = None
        self.queue()
        self.assertEqual({row["function"] for row in self.there.contacts.values() if row["x_studio_staff"]}, {"Gardener"})
        self.assertEqual(self.told[1:], ["Enterprise answers again"])

    def test_no_answer_is_told_after_half_an_hour(self):
        self.staff([1])
        self.there.broken = "down"
        self.jobs._add("in", 1)
        self.queue()
        self.assertEqual(self.told, [])
        self.safety._set("trouble", {**self.safety._get("trouble"), "since": str(fields.Datetime.now() - timedelta(minutes=31))})
        self.queue()
        self.queue()
        self.assertEqual(self.told, ["Enterprise does not answer"])

    def test_one_bad_record_does_not_stop_the_others(self):
        self.staff([1, 2])
        self.there.bad = [1]
        self.env["hr.employee"].search([("bridge_contact", ">", 0)]).write({"job_title": "Gardener"})
        for _ in range(9):
            self.queue(later=True)
        self.assertEqual(self.there.contacts[2]["function"], "Gardener")
        self.assertFalse(self.safety._get("trouble"))
        self.assertEqual(self.told, ["1 could not be sent"])
        self.there.bad = []
        self.jobs._compare_safely()
        self.queue()
        self.assertEqual(self.there.contacts[1]["function"], "Gardener")
        self.assertFalse(self.jobs.search_count([("state", "=", "failed")]), "the old failure is gone with it")

    def test_new_key_in_the_settings_sends_what_waited(self):
        self.staff([1])
        self.there.broken = 401
        self.env["hr.employee"].search([("bridge_contact", "=", 1)]).job_title = "Gardener"
        self.queue()
        self.there.broken = None
        self.env["res.config.settings"].create({}).action_bridge_test()
        self.assertFalse(self.safety._get("trouble"))
        self.queue()
        self.assertEqual(self.there.contacts[1]["function"], "Gardener")

    def test_key_that_runs_out(self):
        self.there.expires = str(fields.Datetime.now() + timedelta(days=5))[:19]
        self.jobs._compare_safely()
        self.jobs._compare_safely()
        self.assertEqual(len(self.told), 1)
        self.assertIn("runs out", self.told[0])
        self.there.expires = str(fields.Datetime.now() + timedelta(days=90))[:19]
        self.jobs._compare_safely()
        self.assertFalse(self.safety._get("told"))
        self.there.refused = ["res.users.apikeys"]
        self.assertEqual(self.jobs._compare_safely(), (0, None))

    def test_comparison_that_cannot_finish_does_not_say_match(self):
        for broken, refused in ((401, ()), ("down", ()), (None, ["res.partner"])):
            self.there.broken, self.there.refused = broken, refused
            answer = self.jobs.action_compare()["params"]
            self.assertEqual(answer["type"], "danger", answer["message"])
        self.there.broken, self.there.refused = None, ()
        self.assertEqual(self.jobs.action_compare()["params"]["message"], "Both sides match.")

    def test_a_part_that_cannot_be_compared(self):
        parts = {"Contacts": lambda: 2, "Leads": lambda: self.fails("Enterprise said 403: the bridge user may not do this with crm.lead")}
        self.startPatcher(patch.object(self.registry["staff.bridge.job"], "_comparisons", lambda _jobs: parts))
        for _hour in range(2):
            told = self.jobs.action_compare()["params"]
        self.assertEqual((told["type"], told["message"]), ("danger", "2 different, now in the queue. Not compared: Leads: Enterprise said 403: the bridge user may not do this with crm.lead"))
        self.queue()
        page = self.env["staff.bridge.health"].create({})
        self.assertEqual((page.state, page.headline, len(page.failed_ids), page.different), ("bad", "The comparison did not finish", 0, 2))
        self.assertEqual((self.told, self.safety._get("trouble")), (["The comparison did not finish"], None), "told once, and the connection is fine")
        line = self.jobs.search([("kind", "=", "comparison"), ("state", "=", "failed")])
        line.action_try_again()
        self.queue()
        self.assertEqual((line.state, len(self.jobs._troubles())), ("done", 1), "tried again, and there is still one line about it")
        parts["Leads"] = lambda: 0
        self.assertEqual(self.jobs._compare_safely(), (2, None))
        self.assertFalse(self.jobs._troubles() or self.safety._get("told") or self.safety._get("compare_problem"))

    def test_the_connection_breaks_during_the_comparison(self):
        parts = {"Contacts": lambda: 1, "Shifts": lambda: self.fails("Enterprise did not answer (ConnectTimeout). Check the address.")}
        self.startPatcher(patch.object(self.registry["staff.bridge.job"], "_comparisons", lambda _jobs: parts))
        self.assertIn("did not answer", self.jobs._compare_safely()[1])
        self.assertEqual((self.safety._get("trouble")["kind"], self.told), ("down", []), "it may just be restarting")

    def fails(self, text):
        raise EnterpriseError(text)

    def test_the_hourly_job_is_ours(self):
        cron = self.env.ref("staff_bridge.cron_compare")
        self.there.broken = 401
        cron.ir_actions_server_id.sudo().run()  # raises without us
        self.assertEqual(self.safety._get("trouble")["kind"], "key")

    # ------------------------------------------------------------ removals
    def test_a_few_removals_wait_a_minute_and_go(self):
        self.staff(range(1, 13))
        self.there.contacts[1]["x_studio_staff"] = self.there.contacts[2]["active"] = False
        self.jobs._add("in", 1)
        self.jobs._add("in", 2)
        self.queue()
        self.assertEqual(self.people(), 12)
        self.queue(later=True)
        self.assertEqual((self.people(), self.told), (10, []))

    def test_many_are_held_until_somebody_says_yes(self):
        self.staff(range(1, 13))
        for number in range(1, MANY + 2):
            self.there.contacts[number]["x_studio_staff"] = False
            self.jobs._add("in", number)
            self.jobs._add("in", number)
            self.queue()  # they come in one by one, and twice
        for _ in range(3):
            self.queue(later=True)
            self.jobs._compare_safely()  # finds them again every hour
        self.queue()
        held = self.jobs.search([("state", "=", "held")])
        self.assertEqual((self.people(), len(held)), (12, MANY + 1))
        self.assertIn("Person", held[0].result)
        self.assertEqual(len(self.told), 1)
        held.action_yes()
        self.queue()
        self.assertEqual(self.people(), 12 - MANY - 1)
        self.assertFalse(self.safety._get("told"))

    def test_a_lost_right_archives_nobody_and_heals_by_itself(self):
        self.staff(range(1, 13))
        contacts, self.there.contacts = self.there.contacts, {}
        count, problem = self.jobs._compare_safely()  # sees nobody at all: the Staff Bridge stops there
        self.assertTrue(problem)
        self.assertEqual((count, self.people(), self.jobs.search_count([("state", "=", "waiting")])), (0, 12, 0))
        self.there.contacts = {99: contacts[99]}  # sees some, but none of the staff: that is for us
        self.jobs._compare_safely()
        self.queue()
        self.queue(later=True)
        self.assertEqual((self.people(), self.jobs.search_count([("state", "=", "held")])), (12, 12))
        self.there.contacts = contacts
        self.jobs._compare_safely()
        self.queue()
        self.assertEqual((self.people(), self.jobs.search_count([("state", "in", ("held", "waiting"))])), (12, 0))

    def test_held_ones_stay_held_when_few_are_left(self):
        self.staff(range(1, 13))
        for number in range(1, MANY + 2):
            self.there.contacts[number]["x_studio_staff"] = False
        self.jobs._compare_safely()
        self.queue()
        self.queue(later=True)
        for number in range(1, MANY):
            self.there.contacts[number]["x_studio_staff"] = True
        self.jobs._compare_safely()
        for _ in range(3):
            self.queue(later=True)
        self.assertEqual((self.people(), self.jobs.search_count([("state", "=", "held")])), (12, 2))
        self.jobs._add("in", MANY)  # its webhook, late
        self.queue()
        self.queue(later=True)
        self.assertEqual((self.people(), self.jobs.search_count([("state", "=", "held")])), (12, 2))

    def test_a_straggler_joins_those_that_are_held(self):
        self.staff(range(1, 13))
        for number in range(1, MANY + 3):
            self.there.contacts[number]["x_studio_staff"] = number == 1
        self.jobs._compare_safely()
        self.queue()
        self.queue(later=True)
        self.there.contacts[1]["x_studio_staff"] = False
        self.jobs._add("in", 1)
        self.queue()
        self.queue(later=True)
        self.queue(later=True)
        self.assertEqual((self.people(), self.jobs.search_count([("state", "=", "held")])), (12, MANY + 2))
        self.assertEqual(len(self.told), 1)

    def test_the_limit_is_a_setting(self):
        self.env["ir.config_parameter"].sudo().set_int("bridge_safety.many", 1)
        self.staff([1, 2])
        self.there.contacts[1]["active"] = self.there.contacts[2]["active"] = False
        self.jobs._compare_safely()
        self.queue()
        self.queue(later=True)
        self.assertEqual(self.people(), 2)

    def test_none_without_a_yes(self):
        """0 in the settings is an answer, and not the same as nothing."""
        self.env["res.config.settings"].create({"bridge_many": 0}).execute()
        self.assertEqual(self.env["res.config.settings"].create({}).bridge_many, 0)
        self.staff([1, 2])
        self.there.contacts[1]["active"] = False
        self.jobs._compare_safely()
        self.queue()
        self.queue(later=True)
        self.assertEqual((self.people(), self.jobs.search_count([("state", "=", "held")])), (2, 1))

    def test_removals_in_enterprise_are_held_as_well(self):
        """For a kind that deletes over there, the way a deleted shift does."""
        def work(job):
            job.env["staff.bridge.enterprise"]._ask("some.model", "unlink", ids=[job.number])
            return "Deleted there"
        self.startPatcher(patch.object(self.registry["staff.bridge.job"], "_work", work))
        kinds = [kind for kind, _name in self.jobs._fields["kind"].selection if kind != "contact"]
        if not kinds:
            self.skipTest("no other bridge package installed")
        for number in range(1, MANY + 2):
            self.jobs._add_work("out", kinds[0], number)
        self.queue()
        self.queue(later=True)
        held = self.jobs.search([("state", "=", "held")])
        self.assertEqual(len(held), MANY + 1)
        self.assertIn("some.model", held[0].result)
        held[0].action_leave()
        self.assertEqual(held[0].state, "done")
        held[1:].action_yes()
        self.queue()
        self.assertEqual(set(held[1:].mapped("result")), {"Deleted there"})

    def test_uninstalling_forgets_nothing(self):
        """The removals stay in the queue, for everybody to see."""
        held = self.jobs.create([{"direction": "out", "contact": 0, "number": number, "state": "held", "removal": "held", "result": f"planning.slot {number}, in Enterprise"} for number in (1, 2)])
        uninstall_hook(self.env)
        self.assertEqual(held.exists().mapped("state"), ["failed", "failed"])
        self.assertIn("planning.slot 1, in Enterprise", held[0].result)

    def test_what_counts_as_a_removal(self):
        """Archiving in Enterprise with its button counts as well. What ends in an everyday way doesn't, however many there are."""
        for method, more, held in (("action_archive", {}, MANY + 1), ("action_archive", {"bridge_ended": True}, 0), ("unlink", {"bridge_ended": True}, 0), ("action_feedback", {}, 0)):
            self.jobs.search([]).unlink()
            asked = self.there.asked
            work = lambda job: job.env["staff.bridge.enterprise"].with_context(**more)._ask("some.model", method, ids=[job.number]) and "" or "Done there"
            with patch.object(self.registry["staff.bridge.job"], "_work", work):
                for number in range(1, MANY + 2):
                    self.jobs._add_work("out", "comparison", number)
                self.queue()
                self.queue(later=True)
            self.assertEqual((self.jobs.search_count([("state", "=", "held")]), self.there.asked - asked), (held, MANY + 1 - held), (method, more))

    def test_shifts_are_held_as_well(self):
        if "staff.shift" not in self.env:
            self.skipTest("bridge_shifts is not installed")
        start = fields.Datetime.now() + timedelta(days=2)
        shifts = self.env["staff.shift"].with_context(from_bridge=True).create([
            {"name": "Till", "start": start, "stop": start + timedelta(hours=4), "planned": True, "bridge_slot": 900 + number} for number in range(MANY + 1)])
        self.jobs._compare_safely()  # the stand-in has no shifts at all
        self.queue()
        self.queue(later=True)
        held = self.jobs.search([("state", "=", "held")])
        self.assertEqual((len(shifts.exists()), len(held)), (MANY + 1, MANY + 1))
        held.action_yes()
        self.queue()
        self.assertFalse(shifts.exists())

    # ------------------------------------------------------------ webhooks, tidying up, the page
    def test_twice_and_late_does_no_harm(self):
        self.staff([1])
        self.there.contacts[1]["function"] = "Cashier"
        self.jobs._add("in", 1)
        self.jobs._add("in", 1)
        self.queue()
        self.there.contacts[1]["function"] = "Shop lead"
        self.jobs._add("in", 1)
        self.queue()
        self.jobs._add("in", 1)  # the one about Cashier, an hour late: we read how it is now
        self.queue()
        person = self.env["hr.employee"].search([("bridge_contact", "=", 1)])
        self.assertEqual((len(person), person.job_title), (1, "Shop lead"))
        self.assertEqual(self.jobs._compare_safely(), (0, None))

    def test_a_change_during_a_change_is_not_lost(self):
        """One job is waiting, maybe running right now. The next change gets its own, and both are done together if they can be."""
        self.staff([1])
        self.jobs._add("in", 1)
        self.jobs._add("in", 1)
        self.assertEqual(self.jobs.search_count([("state", "=", "waiting")]), 2)
        self.there.asked = 0
        self.queue()
        self.assertEqual((self.there.asked, self.jobs.search_count([("state", "=", "waiting")])), (1, 0))

    def test_old_jobs_go(self):
        self.staff([1, 2, 3])
        old, new, left = self.jobs.search([], order="id")
        left.result = "Left in Enterprise"  # has to be remembered: otherwise the comparison would bring it back here
        self.env.flush_all()
        self.env.cr.execute("UPDATE staff_bridge_job SET write_date = now() - interval '31 days' WHERE id IN %s", [(old.id, left.id)])
        self.jobs.invalidate_model()
        self.jobs._gc_done()
        self.assertEqual((old.exists(), new.exists(), left.exists()), (self.jobs, new, left))

    def test_the_page(self):
        manager = new_test_user(self.env, "safety_manager", "hr.group_hr_manager,base.group_user")
        page = lambda: self.env["staff.bridge.health"].with_user(manager).create({})
        self.assertEqual(page().state, "busy")
        self.staff(range(1, 13))
        self.there.contacts[3]["function"] = "Cashier"
        before = self.jobs.create({"direction": "in", "contact": 99, "found": True, "state": "done"})  # by a comparison half a minute earlier
        self.env.cr.execute("UPDATE staff_bridge_job SET create_date = create_date - interval '30 seconds' WHERE id = %s", [before.id])
        before.invalidate_recordset(["create_date"])
        page().action_compare()
        self.assertEqual((page().different, len(page().found_ids), page().state), (1, 1, "busy"))
        self.queue()
        self.assertEqual((page().state, page().headline), ("good", "Both sides are in step"))
        self.assertEqual(page().key_until.year, 2099)
        self.there.broken = 401
        self.assertEqual(page().action_check()["params"]["type"], "danger")
        self.assertIn("key", page().headline)
        self.there.broken = None
        page().action_check()
        for row in self.there.contacts.values():
            row["x_studio_staff"] = False
        page().action_compare()
        self.queue()
        self.queue(later=True)
        self.assertEqual((page().state, len(page().held_ids)), ("bad", 12))
        page().action_yes()
        self.queue()
        self.assertEqual(self.people(), 0)

    def test_not_for_everybody(self):
        somebody = new_test_user(self.env, "safety_staff", "base.group_user")
        with self.assertRaises(AccessError):
            self.env["staff.bridge.health"].with_user(somebody).create({})
        with self.assertRaises(AccessError):
            self.jobs.with_user(somebody).action_yes()
        with self.assertRaises(AccessError):
            self.jobs.with_user(somebody).action_compare()


@tagged("post_install", "-at_install")
class TestTelling(TransactionCase):

    def test_the_managers_get_it(self):
        manager = new_test_user(self.env, "safety_boss", "hr.group_hr_manager,base.group_user", notification_type="inbox")
        self.env["staff.bridge.safety"]._set("told", None)
        for _ in range(3):
            self.env["staff.bridge.safety"]._tell("connection", "Enterprise refuses the API key", "Make a new one.")
        sent = self.env["mail.message"].search([("subject", "=", "Staff Bridge: Enterprise refuses the API key"), ("notified_partner_ids", "in", manager.partner_id.ids)])
        self.assertEqual(len(sent), 1)
        self.assertIn("action_health", sent.body)
