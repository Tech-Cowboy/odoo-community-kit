from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from .common import ME, BridgeCase


@tagged("post_install", "-at_install")
class TestApplicants(BridgeCase):

    def test_several_companies(self):
        """Somebody who applied for our job isn't shown to another company that has a job of the same name, and theirs stay here."""
        ours, other = self.env.user._bridge_company(), self.env["res.company"].create({"name": "Juniper Lane Shop"})
        job = self.env["hr.job"].create({"name": "Greenhouse Helper", "company_id": other.id})
        boss = new_test_user(self.env, "shop_boss", "hr_recruitment.group_hr_recruitment_manager", company_id=other.id, company_ids=[(6, 0, other.ids)])
        _number, applicant = self.arrive()
        self.assertEqual((applicant.company_id, applicant.job_id.company_id), (ours, ours))
        shop = self.env["hr.applicant"].with_user(boss)
        self.assertFalse(shop.search([("id", "=", applicant.id)]))
        theirs = shop.create({"partner_name": "Ida Berg", "job_id": job.id}).sudo()
        self.run_queue()
        self.assertEqual((theirs.bridge_on, theirs.bridge_number, self.compare()), (False, 0, 0))

    def test_somebody_applies(self):
        tag = self.there.add("hr.applicant.category", name="Weekends")
        number, casey = self.arrive(partner_phone="555-0110", priority="2", linkedin_profile="https://linkedin.example/casey", availability="2027-01-04",
                                    applicant_notes="<p>Called on Monday</p>", categ_ids=[tag], stage_id=2)
        self.assertEqual((casey.partner_name, casey.email_from, casey.partner_phone, casey.priority), ("Casey Moreno", "casey@mail.example", "555-0110", "2"))
        self.assertEqual((casey.job_id.name, casey.stage_id.name, casey.categ_ids.name), ("Greenhouse Helper", "First Interview", "Weekends"))
        self.assertEqual((str(casey.availability), str(casey.create_date)), ("2027-01-04", "2026-11-03 09:15:00"))
        self.assertIn("Called on Monday", casey.applicant_notes)
        self.assertEqual((casey.attachment_ids.name, casey.attachment_ids.raw.content), ("resume.pdf", b"%PDF-1.4 my resume"))
        self.assertEqual(casey.message_main_attachment_id, casey.attachment_ids)
        self.hear(number)
        self.assertEqual((self.applicants.search_count([("bridge_number", "=", number)]), len(casey.attachment_ids)), (1, 1))
        self.assertFalse(self.jobs.search([("direction", "=", "out")]), "What came from there must not go back")

    def test_a_web_page_as_resume_is_only_text_here(self):
        _number, casey = self.arrive(resume=b"<html><script>alert(1)</script></html>", file="resume.html")
        self.assertEqual(casey.attachment_ids.mimetype, "text/plain")

    def test_both_sides_change(self):
        number, casey = self.arrive()
        casey.write({"priority": "3", "stage_id": self.env["hr.recruitment.stage"].search([("name", "=", "First Interview")], limit=1).id})
        self.there.row(number).update(partner_phone="555-0111", priority="1")
        self.hear(number)  # hears about their change before ours is sent
        self.assertEqual((casey.partner_phone, casey.priority), ("555-0111", "3"))
        self.assertEqual((self.there.row(number)["priority"], self.there.row(number)["stage_id"]), ("3", 2))
        self.assertEqual(self.there.row(number)["partner_phone"], "555-0111")

    def test_new_names_are_made_once(self):
        number, casey = self.arrive()
        job, tag = self.env["hr.job"].create({"name": "Night Watering"}), self.env["hr.applicant.category"].create({"name": "Own tools"})
        casey.write({"job_id": job.id, "categ_ids": [(4, tag.id)]})
        self.run_queue()
        there = self.there.row(number)
        self.assertEqual((self.there.row(there["job_id"], "hr.job")["name"], self.there.row(there["categ_ids"][0], "hr.applicant.category")["name"]),
                         ("Night Watering", "Own tools"))
        other = self.there.add("hr.job", name="SEED sorting 100%_a")
        there["job_id"] = other
        self.hear(number)
        self.assertEqual(casey.job_id.name, "SEED sorting 100%_a")
        self.hear(self.there.apply(name="Noor Haddad", job_id=other))
        self.assertEqual(self.env["hr.job"].search_count([("name", "=", "SEED sorting 100%_a")]), 1)

    def test_recruiters_that_only_one_side_knows(self):
        number, casey = self.arrive()
        casey.recruiter_id = self.env["hr.employee"].create({"name": "Dana Whitlock"})
        self.run_queue()
        self.assertFalse(self.there.row(number)["recruiter_id"])
        self.there.row(number)["recruiter_id"] = self.there.add("hr.employee.public", name="Somebody in the office")
        self.hear(number)
        self.assertEqual(casey.recruiter_id.name, "Dana Whitlock")
        self.assertEqual(self.compare(), 0)

    def test_typed_in_here(self):
        rosa = self.applicants.create({"partner_name": "Rosa Delgado", "email_from": "rosa@mail.example", "priority": "1"})
        self.env["ir.attachment"].with_user(self.dana).create({"name": "paper.png", "raw": b"a photo", "res_model": "hr.applicant", "res_id": rosa.id})
        self.run_queue()
        there = self.there.row(rosa.bridge_number)
        self.assertEqual((there["partner_name"], there["email_from"], there["priority"], there["create_uid"]), ("Rosa Delgado", "rosa@mail.example", "1", ME))
        [file] = self.there.all("ir.attachment")
        self.assertEqual((file["name"], file["raw"], file["res_id"]), ("paper.png", b"a photo", rosa.bridge_number))
        # An earlier try broke off before the numbers got here: nothing is made twice, from either side.
        number = rosa.bridge_number
        rosa.sudo().with_context(from_bridge=True).write({"bridge_number": 0, "bridge_agreed": False})
        rosa.attachment_ids.sudo().bridge_file = 0
        self.jobs._add_work("in", "applicant", number)
        self.jobs._add_work("out", "applicant", rosa.id)
        self.run_queue()
        self.hear(number)
        self.assertEqual((rosa.bridge_number, len(rosa.attachment_ids)), (number, 1))
        self.assertEqual((len(self.there.all("hr.applicant")), len(self.there.all("ir.attachment"))), (1, 1))
        rosa.unlink()
        self.run_queue()
        self.assertFalse(self.there.all("hr.applicant"))

    def test_a_duplicate_goes_there_and_a_talent_does_not(self):
        rosa = self.applicants.create({"partner_name": "Rosa Delgado", "email_from": "rosa@mail.example"})
        self.assertTrue(rosa.copy().bridge_on)  # Odoo passes an empty list of talent pools along
        pool = self.env["hr.talent.pool"].create({"name": "Maybe next spring"})
        talent = self.env["talent.pool.add.applicants"].create({"applicant_ids": rosa.ids, "talent_pool_ids": pool.ids})._add_applicants_to_pool()
        self.assertEqual((talent.talent_pool_ids, talent.bridge_on), (pool, False))

    def test_deleted_there(self):
        number, casey = self.arrive()
        file = casey.attachment_ids
        with self.assertRaises(UserError):
            casey.unlink()
        with self.assertRaises(UserError):
            file.unlink()
        self.there.tables["hr.applicant"].pop(number)
        self.hear(number)
        self.assertFalse(casey.exists() or file.exists(), "The copy and the resume go as well")
        self.assertFalse(self.jobs.search([("result", "ilike", "Casey")]), "And the name in the queue")

    def test_deleted_there_while_refused_here(self):
        number, casey = self.arrive()
        self.there.row(number).update(active=False, refuse_reason_id=1)
        self.hear(number)
        self.assertEqual((casey.active, self.compare()), (False, 0))
        self.there.tables["hr.applicant"].pop(number)  # and nobody told us
        self.assertEqual(self.compare(), 1)
        self.run_queue()
        self.assertFalse(casey.exists())

    def test_a_deleted_file_disappears_on_both_sides(self):
        number, casey = self.arrive()
        mine = self.env["ir.attachment"].with_user(self.dana).create({"name": "test.txt", "raw": b"Trial day", "res_model": "hr.applicant", "res_id": casey.id})
        self.run_queue()
        self.assertEqual(len(self.there.all("ir.attachment")), 2)
        mine.unlink()
        self.run_queue()
        [resume] = self.there.all("ir.attachment")
        self.there.tables["ir.attachment"].clear()
        self.assertEqual(self.compare(), 1, "Nobody told us, the comparison finds it")
        self.run_queue()
        self.assertFalse(casey.attachment_ids)
        self.assertEqual(resume["name"], "resume.pdf")

    def test_what_got_lost_is_found(self):
        number, casey = self.arrive()
        self.assertEqual(self.compare(), 0)
        self.there.apply(name="Noor Haddad")
        self.there.row(number)["priority"] = "3"
        self.there.add("mail.message", res_id=number, body="<p>Asked for a trial day</p>", date=str(fields.Datetime.now()))
        self.applicants.create({"partner_name": "Rosa Delgado"})
        self.jobs.search([]).unlink()
        self.assertEqual(self.compare(), 3)
        self.run_queue()
        self.assertEqual((casey.priority, len(self.there.all("hr.applicant"))), ("3", 3))
        self.assertIn("Asked for a trial day", casey.message_ids[0].body)
        self.assertEqual(self.compare(), 0)

    def test_many_missing_at_once_are_kept(self):
        numbers = [self.there.apply(name=f"Person {number}", resume=None) for number in range(25)]
        self.compare()
        self.run_queue()
        rows = {number: self.there.tables["hr.applicant"].pop(number) for number in numbers}
        self.assertEqual(self.compare(), 25, "Nothing is removed, but the two sides don't match")
        ask = self.jobs.search([("kind", "=", "applicant_check")])
        self.assertEqual((ask.state, ask.number, self.applicants.search_count([("bridge_number", "in", numbers)])), ("failed", 25, 25))
        self.compare()
        self.assertEqual(self.jobs.search_count([("kind", "=", "applicant_check")]), 1, "It asks once, not every hour")
        self.there.tables["hr.applicant"].update({number: rows[number] for number in numbers[:3]})
        ask.action_try_again()
        self.run_queue()
        self.run_queue()
        self.assertEqual(self.applicants.search_count([("bridge_number", "in", numbers)]), 3)

    def test_a_trouble_that_is_over_needs_nobody(self):
        checks = [("kind", "=", "applicant_check")]
        numbers = [self.there.apply(name=f"Person {number}", resume=None) for number in range(25)]
        theirs = self.there.tables["hr.applicant"]
        self.compare()
        self.run_queue()
        rows = {number: theirs.pop(number) for number in numbers}
        self.compare()
        first = self.jobs.search(checks)
        self.assertEqual(first.state, "failed")
        theirs.update(rows)
        self.assertEqual((self.compare(), first.state), (0, "done"))
        self.arrive(name="Noor Haddad")
        for number in numbers:
            del theirs[number]
        self.compare()
        self.assertEqual(self.jobs.search([], limit=1).state, "failed", "The newest are on top, so a new trouble gets a new line")
        self.assertEqual(self.jobs.search_count(checks), 2)

    def test_the_safety_net_only_asks_about_removals(self):
        """The package Safety net holds back more than five removals at once. Refusing people is everyday work."""
        if "staff.bridge.safety" not in self.env:
            self.skipTest("Only with the package Safety net")
        self.startPatcher(patch.object(self.registry["ir.cron"], "_commit_progress", lambda *_args, **_more: None))  # the queue saves after every job
        self.env["ir.config_parameter"].set_int("bridge_safety.many", 5)

        def hear(**values):
            for number in numbers:
                self.there.row(number).update(values)
                self.jobs._add_work("in", "applicant", number)
            self.jobs._run_queue()
            return self.jobs.search_count([("removal", "!=", False)]), set(people.mapped("active"))

        numbers = [self.arrive(name=f"Person {number}", resume=None)[0] for number in range(7)]
        people = self.applicants.search([("bridge_number", "in", numbers)])
        self.assertEqual(hear(active=False, refuse_reason_id=1, refuse_date="2026-11-05 08:00:00"), (0, {False}))
        self.assertEqual(hear(active=True, refuse_reason_id=False, refuse_date=False), (0, {True}))
        self.assertEqual(hear(active=False), (7, {True}), "Archived without a reason: seen, and counted first")
        self.jobs.search([("state", "=", "waiting")]).next_try = fields.Datetime.now() - timedelta(seconds=1)
        self.jobs._run_queue()
        self.assertEqual((self.jobs.search_count([("state", "=", "held")]), set(people.mapped("active"))), (7, {True}))

    def test_only_some_jobs(self):
        self.env["ir.config_parameter"].set_str("staff_bridge.applicant_jobs", "greenhouse helper, Cashier")
        office = self.there.add("hr.job", name="Bookkeeper")
        self.assertFalse(self.arrive(job_id=office)[1])
        number, casey = self.arrive(name="Casey Moreno")
        self.assertTrue(casey)
        job = self.env["hr.job"].create({"name": "Bookkeeper"})
        here = self.applicants.create({"partner_name": "Rosa Delgado", "job_id": job.id})
        self.assertFalse(here.bridge_on)
        self.there.row(number)["job_id"] = office
        self.hear(number)
        self.assertFalse(casey.exists())

    def test_those_from_before_stay_here(self):
        self.env["ir.config_parameter"].set_str("staff_bridge.key", "")
        rosa = self.applicants.create({"partner_name": "Rosa Delgado"})
        self.env["ir.config_parameter"].set_str("staff_bridge.key", "test")
        rosa.priority = "2"
        self.assertEqual(self.compare(), 0)
        self.assertFalse(self.jobs.search([]) or self.there.all("hr.applicant"))

    def test_enterprise_is_down(self):
        _number, casey = self.arrive()
        self.there.down = True
        casey.priority = "3"  # the click works
        job = self.jobs.search([("state", "=", "waiting")])
        job._run()
        self.assertEqual((job.state, job.tries), ("waiting", 1))

    def test_hired(self):
        number, casey = self.arrive(partner_phone="555-0110")
        casey.action_hire()
        self.assertTrue(casey.stage_id.hired_stage)
        self.run_queue()
        there = self.there.row(number)
        contact = self.there.row(there["partner_id"], "res.partner")
        self.assertEqual((there["stage_id"], contact["x_studio_staff"], contact["function"], contact["phone"]), (3, True, "Greenhouse Helper", "555-0110"))
        employee = casey.sudo().employee_id
        self.assertEqual((employee.name, employee.job_title, employee.work_email), ("Casey Moreno", "Greenhouse Helper", "casey@mail.example"))
        self.assertEqual((employee.bridge_contact, employee.job_id), (contact["id"], casey.job_id))
        self.assertNotIn("hr.employee", self.there.tables, "No employee is made there")
        # Hired again, or the contact comes once more: still one employee.
        casey.action_hire()
        self.jobs._add("in", contact["id"])
        self.run_queue()
        self.assertEqual(self.env["hr.employee"].search_count([("name", "=", "Casey Moreno")]), 1)
        self.assertEqual(self.compare(), 0)

    def test_hired_with_the_email_of_somebody_else(self):
        number, casey = self.arrive()
        self.there.row(self.there.row(number)["partner_id"], "res.partner")["name"] = "Jordan Moreno"  # the family shares an address
        casey.action_hire()
        self.run_queue()
        self.assertEqual(casey.sudo().employee_id.name, "Casey Moreno")
        self.assertEqual([row["name"] for row in self.there.all("res.partner") if row["x_studio_staff"]], ["Casey Moreno"])

    def test_who_may_see_and_hire(self):
        _number, casey = self.arrive()
        lena = new_test_user(self.env, "lena.test", name="Lena Marsh", groups="base.group_user")
        with self.assertRaises(AccessError):
            casey.with_user(lena).read(["partner_name"])
        with self.assertRaises(AccessError):
            casey.attachment_ids.with_user(lena).read(["raw"])
        owen = new_test_user(self.env, "owen.test", name="Owen Pryce", groups="base.group_user,hr_recruitment.group_hr_recruitment_interviewer")
        casey.interviewer_ids = owen
        self.assertEqual(casey.with_user(owen).attachment_ids.name, "resume.pdf")
        with self.assertRaises(UserError):
            casey.with_user(owen).action_hire()
        # Which applicant this is over there, whether they travel and whether they are hired, only the bridge says, also over the API.
        for name, value in {"bridge_number": 7, "bridge_on": False, "bridge_hire": True, "bridge_contact": 7}.items():
            for wrong in (lambda: casey.write({name: value}), lambda: self.applicants.create({"partner_name": "Rosa Delgado", name: value})):
                with self.subTest(field=name), self.assertRaises(AccessError):
                    wrong()
        with self.assertRaises(AccessError):
            casey.attachment_ids.bridge_file = 7
