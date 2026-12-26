from datetime import timedelta

from odoo.tests import new_test_user, tagged

from odoo.addons.bridge_texts.tests.test_texts import TextCase


@tagged("post_install", "-at_install")
class TestShiftTexts(TextCase):

    def setUp(self):
        super().setUp()
        self.shift = self.env["staff.shift"].with_context(from_bridge=True).create({
            "name": "Greenhouse", "start": self.now + timedelta(days=1), "stop": self.now + timedelta(days=1, hours=4)})
        self.start = self.now

    def news(self):
        """What people hear after the short wait."""
        before = self.env["staff.text"].search([])
        self.clock(self.now + timedelta(minutes=3))
        self.run_queue()
        return [text.body.partition(": ")[2] for text in self.env["staff.text"].search([], order="id") - before]

    def test_new_changed_gone(self):
        self.shift.employee_ids = self.owen
        self.assertEqual(self.news(), ["You have a shift: Greenhouse, Wed, Jan 6, 12:00 PM to 4:00 PM"])
        self.shift.note = "Water everything"
        self.shift.stop += timedelta(hours=1)
        self.shift.stop += timedelta(hours=1)
        self.assertEqual(self.news(), ["Your shift has changed. It is now: Greenhouse, Wed, Jan 6, 12:00 PM to 6:00 PM"])
        self.shift.employee_ids = False
        self.assertEqual(self.news(), ["This shift is no longer yours: Greenhouse, Wed, Jan 6, 12:00 PM to 6:00 PM"])

    def test_back_and_forth_is_no_news(self):
        self.shift.employee_ids = self.owen
        self.shift.employee_ids = False
        self.assertEqual(self.news(), [])

    def test_deleted(self):
        self.shift.employee_ids = self.owen
        self.news()
        self.shift.unlink()
        self.assertIn("no longer yours", self.env["staff.text"].search([], limit=1).body)

    def test_whoever_left_hears_nothing(self):
        self.shift.employee_ids = self.owen
        self.news()
        self.owen.active = False
        self.shift.employee_ids = self.lena
        before = self.env["staff.text"].search([])
        self.news()
        self.assertEqual((self.env["staff.text"].search([]) - before).employee_id, self.lena)

    def test_the_usual_week_is_no_news(self):
        """Neither when it is planned, nor when it is changed or taken away as a whole. But a single shift is, when a manager changes it."""
        by_itself = self.env["staff.shift"].with_context(from_usual=True)
        times = [{"name": "Greenhouse", "start": self.now + timedelta(days=day), "stop": self.now + timedelta(days=day, hours=4)} for day in (2, 9, 16)]
        usual = by_itself.create([{**values, "employee_ids": [(4, self.owen.id)]} for values in times])
        self.assertEqual(self.news(), [])
        usual.name = "Till"
        self.assertEqual(self.news(), [])
        first, second, third = usual.with_context(from_usual=False)
        first.stop += timedelta(hours=1)
        self.assertEqual(self.news(), ["Your shift has changed. It is now: Till, Thu, Jan 7, 12:00 PM to 5:00 PM"])
        second.employee_ids = self.lena
        before = self.env["staff.text"].search([])
        self.news()
        self.assertEqual({(text.employee_id.name, text.body.partition(": ")[2].partition(":")[0]) for text in self.env["staff.text"].search([]) - before},
                         {("Owen", "This shift is no longer yours"), ("Lena", "You have a shift")})
        third.unlink()
        self.assertIn("no longer yours: Till, Thu, Jan 21", self.env["staff.text"].search([], limit=1).body)
        count = self.env["staff.text"].search_count([])
        first.with_context(from_usual=True).unlink()
        self.assertEqual(self.env["staff.text"].search_count([]), count)

    def test_what_the_week_schedule_does(self):
        """The same with the real usual week, if it is installed."""
        if "week.usual" not in self.env:
            self.skipTest("week_schedule is not installed")
        self.env["week.usual"].search([]).unlink()
        monday = self.env["week.usual"].create({"employee_id": self.owen.id, "weekday": "0", "hour_from": 9, "hour_to": 12, "name": "Till"})
        shifts = lambda: self.env["staff.shift"].search([("usual_id", "=", monday.id)], order="start")
        planned = shifts()  # how many is for the calendar to say: the clock here is only set for texts
        self.assertEqual((len(planned) > 1, self.news()), (True, []))
        monday.hour_to = 13
        self.assertEqual((len(shifts()), self.news()), (len(planned), []))
        shifts()[0].stop += timedelta(hours=1)
        self.assertEqual(len(self.news()), 1)
        shifts()[1].unlink()
        self.assertIn("no longer yours", self.env["staff.text"].search([], limit=1).body)
        count = self.env["staff.text"].search_count([])
        monday.unlink()
        self.assertEqual((self.news(), self.env["staff.text"].search_count([])), ([], count))

    def test_what_people_do_themselves(self):
        user = new_test_user(self.env, "shift_owen", groups="base.group_user")
        self.owen.user_id = user
        self.shift.is_open = True
        self.shift.with_user(user).action_take()
        self.assertEqual(self.news(), [])
        self.shift.with_user(user).action_drop()
        self.assertEqual(self.news(), [])
