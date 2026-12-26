"""Reporting something from the phone, and what a person without rights sees and can't do."""
import base64
import io

from PIL import Image

from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged
from odoo.tools import html2plaintext

from .common import Nursery


@tagged("post_install", "-at_install")
class TestReport(Nursery):
    def test_one_line_is_enough(self):
        request = self.report(text="  Water drips\nSince this morning  ")
        self.assertEqual((request.name, request.equipment_id, request.reporter_id, request.maintenance_team_id), ("Water drips", self.pump, self.lena, self.team))
        self.assertIn("Since this morning", request.description)
        self.assertEqual((request.state, request.priority, request.maintenance_type), ("normal", "0", "corrective"))
        self.assertFalse(request.schedule_date, "nobody planned it yet")

    def test_nothing_written(self):
        with self.assertRaises(UserError):
            self.report(text="  \n ")

    def test_not_on_the_list(self):
        request = self.report(thing=self.env["maintenance.equipment"], about="Gate at the parking lot", urgent=True)
        self.assertEqual((request.about, request.equipment_id.id, request.priority), ("Gate at the parking lot", False, "3"))
        self.assertTrue(request.maintenance_team_id, "somebody has to look after it")

    def test_sent_twice_is_one_report(self):
        self.assertEqual(self.report(), self.report())
        self.assertNotEqual(self.report(), self.report(who=self.theo), "two people may see the same")
        self.assertNotEqual(self.report(), self.report(text="It is loud too"))

    def test_sent_again_because_it_got_worse(self):
        """The answer got lost, or a minute later they know more. It stays one report, and nothing of it is thrown away."""
        first = self.report(text="Smells like gas\nNear the valve, see https://pump.example/?a=1&b=2")
        again = self.report(text="Smells like gas\nNear the valve, see https://pump.example/?a=1&b=2\n\nSince noon", urgent=True, photo=self.photo())
        self.assertEqual((again, first.priority), (first, "3"))
        self.assertTrue(first.photo)
        self.assertEqual(html2plaintext(first.description, include_references=False), "Near the valve, see https://pump.example/?a=1&b=2\nSince noon")
        before = first.read(["description", "priority", "photo", "message_ids"])
        self.assertEqual(self.report(text="Smells like gas\nSince noon", photo=self.photo()), first)
        self.assertEqual(self.report(text="Smells like gas"), first)
        self.assertEqual(first.read(["description", "priority", "photo", "message_ids"]), before, "nothing new, and nothing less")

    def test_another_photo_is_another_report(self):
        """The same words and another picture: two carts can have a flat wheel."""
        one, other = (self.report(text="Wheel is flat", photo=self.photo(width, 2000)) for width in (3000, 3001))
        self.assertNotEqual(one, other)
        self.assertEqual([self.report(text="Wheel is flat", photo=self.photo(width, 2000)) for width in (3000, 3001)], [one, other])

    def test_photo_is_small_and_the_right_way_up(self):
        request = self.report(photo=self.photo(3000, 2000, turn=6))
        self.assertEqual(Image.open(io.BytesIO(request.photo.content)).size, (1067, 1600))
        self.assertEqual(max(Image.open(io.BytesIO(request.photo_small.content)).size), 480)

    def test_a_broken_photo_keeps_nobody_from_reporting(self):
        answer = self.env["maintenance.request"].with_user(self.lena).easy_report("Smoke", thing=self.pump.id, photo="bm8gcGljdHVyZQ==")
        self.assertTrue(answer["id"] and answer["photo_lost"])
        again = self.env["maintenance.request"].with_user(self.lena).easy_report("Smoke", thing=self.pump.id, photo="bm8gcGljdHVyZQ==")
        self.assertEqual((again["id"], again["photo_lost"]), (answer["id"], True), "it says so the second time, too")

    def test_no_drawings_with_programs_inside(self):
        drawing = base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>').decode()
        self.assertFalse(self.report(photo=drawing).photo)

    def test_everybody_sees_their_own(self):
        mine, other = self.report(), self.report(who=self.theo, text="Pump is loud")
        page = self.env["maintenance.request"].with_user(self.lena).easy_page()
        self.assertEqual([report["id"] for report in page["mine"]], mine.ids)
        self.assertFalse(page["repairs"])
        requests = self.env["maintenance.request"].with_user(self.lena)
        self.assertEqual(requests.search([]), mine)
        with self.assertRaises(AccessError):
            other.with_user(self.lena).read(["name"])

    def test_label_says_what_is_reported_already(self):
        self.report().with_user(self.owen).easy_take()
        thing = self.env["maintenance.request"].with_user(self.theo).easy_page(thing=self.pump.id)["thing"]
        self.assertEqual((thing["name"], thing["place"]), ("Irrigation pump", "Greenhouse 2"))
        self.assertEqual([(report["name"], report["who"]) for report in thing["reported"]], [("Water drips", ["Owen Test"])])
        self.assertEqual(set(thing["reported"][0]), {"id", "name", "since", "who", "urgent"}, "not who reported it, and not the photo")
        self.pump.active = False
        self.assertEqual(self.env["maintenance.request"].with_user(self.theo).easy_page(thing=self.pump.id)["thing"], {"id": False})

    def test_finding_a_machine(self):
        find = self.env["maintenance.request"].with_user(self.lena).easy_things
        self.assertEqual([thing["id"] for thing in find("green pump")], self.pump.ids, "words from the name and the place, in any order")
        self.assertFalse(find("green pump nowhere"))

    def test_not_through_the_back_door(self):
        """Odoo lets whoever made a request, or follows it, change and delete it."""
        request = self.report()
        theirs = request.with_user(self.lena)
        self.assertTrue(theirs.has_access("write"), "Odoo's own rule: that is why we need ours")
        for values in ({"state": "done"}, {"stage_id": self.env.ref("maintenance.stage_3").id}, {"user_ids": [(4, self.lena.id)]}, {"schedule_date": "2030-01-01"}, {"reporter_id": self.owen.id}):
            with self.assertRaises(AccessError, msg=str(values)):
                theirs.write(values)
        for step in ("easy_take", "easy_done", "easy_not_needed", "easy_give_back"):
            with self.assertRaises(AccessError, msg=step):
                getattr(theirs, step)()
        with self.assertRaises(AccessError):
            theirs.unlink()
        theirs.write({"name": "Water runs", "priority": "3"})  # to say it better, or that it got worse, is fine

    def test_odoos_own_way_when_switched_off(self):
        self.env["ir.config_parameter"].set_bool("easy_repairs.steps", False)
        request = self.report()
        request.with_user(self.lena).state = "done"
        self.assertEqual((request.state, request.stage_id), ("done", self.env.ref("maintenance.stage_0")))

    def test_somebody_elses_machine(self):
        """Who uses a machine and who reports something about it are two people."""
        if "employee_id" in self.pump._fields:
            theo = self.env["hr.employee"].create({"name": "Theo Test", "user_id": self.theo.id})
            self.pump.write({"equipment_assign_to": "employee", "employee_id": theo.id})
        else:
            self.pump.owner_user_id = self.theo
        request = self.report()
        self.assertEqual((self.pump.with_user(self.lena).used_by, request.reporter_id), ("Theo Test", self.lena))
        request.with_user(self.owen).easy_done()
        self.assertEqual((self.heard(self.lena, request), self.heard(self.theo, request)), (["Fixed: Water drips"], []))

    def test_customers_can_not_report(self):
        portal = new_test_user(self.env, "customer@garden.example", "base.group_portal")
        with self.assertRaises(AccessError):
            self.env["maintenance.request"].with_user(portal).easy_report("Hello")
        with self.assertRaises(AccessError):
            self.env["maintenance.request"].with_user(portal).easy_page()

    def test_reporter_is_not_lost(self):
        """Requests from Odoo's own form too, with and without the Employees app."""
        request = self.env["maintenance.request"].with_user(self.dana).create({"name": "Loose belt", "equipment_id": self.pump.id})
        self.assertEqual(request.reporter_id, self.dana)
