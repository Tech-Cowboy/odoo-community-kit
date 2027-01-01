from datetime import date, datetime, timedelta

from freezegun import freeze_time

from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ManagerCase

NOW = "2026-06-10 15:00:00"  # a Wednesday, ten in the morning in Chicago


@tagged("post_install", "-at_install")
class TestDay(ManagerCase):
    """The next seven days, next to what waits, by the clock of whoever looks."""

    def setUp(self):
        super().setUp()
        self.startClassPatcher(freeze_time(NOW))

    def week(self, who="dana"):
        return [[thing["text"] for thing in day["things"]] for day in self.by(who).show()["week"]]

    def meet(self, name, start, who="dana", **more):
        return self.env["calendar.event"].create({
            "name": name, "start": start, "stop": start + timedelta(hours=1), "partner_ids": [(6, 0, self.users[who].partner_id.ids)], **more})

    def test_seven_days_from_today(self):
        week = self.by("dana").show()["week"]
        self.assertEqual([day["date"] for day in week], [str(date(2026, 6, number)) for number in range(10, 17)])
        self.assertEqual([day["name"] for day in week[:3]], ["Today", "Tomorrow", "Friday"])

    def test_own_meetings(self):
        self.needs("calendar.event")
        self.meet("Late tonight", datetime(2026, 6, 11, 4))  # eleven at night in Chicago, and tomorrow for the server
        self.meet("Garden fair", datetime(2026, 6, 12, 8), allday=True, start_date=date(2026, 6, 12), stop_date=date(2026, 6, 12))
        self.meet("Only Owen", datetime(2026, 6, 11, 18), who="owen")
        self.meet("Without me", datetime(2026, 6, 11, 18)).attendee_ids.state = "declined"
        week = self.week()
        self.assertEqual(week, [["Late tonight"], [], ["Garden fair"], [], [], [], []])
        at = self.by("dana").show()["week"][0]["things"][0]["at"]
        self.assertEqual(at.replace("\N{NARROW NO-BREAK SPACE}", " "), "11:00 PM")

    def test_a_fair_over_three_days(self):
        """It stands on each of its days, with the time on the first. So does one that began before this week."""
        self.needs("calendar.event")
        self.meet("Fair", datetime(2026, 6, 12, 14), stop=datetime(2026, 6, 14, 22))
        self.meet("Since Monday", datetime(2026, 6, 8, 14), stop=datetime(2026, 6, 11, 5))  # until midnight, so tomorrow is free again
        week = self.by("dana").show()["week"]
        self.assertEqual(self.week(), [["Since Monday"], [], ["Fair"], ["Fair"], ["Fair"], [], []])
        self.assertEqual([bool(thing["at"]) for day in week for thing in day["things"]], [False, True, False, False])
        self.assertEqual([thing["next"] for day in week for thing in day["things"]], [False, True, True, True])

    def test_a_full_week(self):
        """However much there is on the first days: the last one is still there, and each says how many more."""
        self.needs("calendar.event")
        for number in range(60):
            self.meet(f"Meeting {number}", datetime(2026, 6, 11, 14) + timedelta(days=number % 6, minutes=number))
        week = self.by("dana").show()["week"]
        self.assertEqual([(len(day["things"]), day["more"]) for day in week], [(0, 0)] + [(4, 6)] * 6)

    def test_what_comes_next(self):
        """Nine o'clock is over at ten, so it isn't what comes next."""
        self.needs("calendar.event")
        self.meet("This morning", datetime(2026, 6, 10, 14))
        self.meet("This afternoon", datetime(2026, 6, 10, 19))
        self.assertEqual([thing["text"] for thing in self.by("dana").show()["week"][0]["things"] if thing["next"]], ["This afternoon"])

    def test_events_and_deliveries(self):
        self.needs("event.event", "purchase.order")
        self.users["dana"].group_ids += self.env.ref("event.group_event_user")
        self.env["event.event"].create({
            "name": "Pruning workshop", "date_begin": datetime(2026, 6, 13, 15), "date_end": datetime(2026, 6, 13, 17), "date_tz": "America/Chicago"})
        shop, pots = self.env["res.partner"].create({"name": "Maple Street Pottery"}), self.env["product.product"].create({"name": "Pots"})
        line = (0, 0, {"product_id": pots.id, "product_qty": 3, "price_unit": 2, "date_planned": datetime(2026, 6, 15, 16)})
        self.env["purchase.order"].create({"partner_id": shop.id, "order_line": [line]}).button_confirm()
        week = self.week()
        self.assertEqual((week[3], week[5]), (["Pruning workshop"], ["Maple Street Pottery"]))
        self.assertNotIn("Maple Street Pottery", str(self.week("owen")), "Owen may not see what is bought")

    def test_many_tasks_are_one_line(self):
        self.needs("project.task")
        project = self.env["project.project"].create({"name": "Spring", "privacy_visibility": "employees"})
        for name, day in (("Sow the basil", 11), ("Water the ferns", 12), ("Sweep the yard", 12)):
            self.env["project.task"].create({"name": name, "project_id": project.id, "date_deadline": datetime(2026, 6, day, 22)})
        week = self.week()
        self.assertEqual((week[1], week[2]), (["Due: Sow the basil"], ["2 tasks due"]))

    def test_what_breaks_is_left_out(self):
        def broken(self, first, last):
            raise ValueError("a mistake")

        self.patch(type(self.env["manager.day"]), "_week_off", broken)
        self.patch(type(self.env["manager.day"]), "_off", lambda self: 1 / 0)
        with mute_logger("odoo.addons.manager_page.models.day"):
            page = self.by("dana").show()
        self.assertEqual((len(page["week"]), page["off"]), (7, None))
