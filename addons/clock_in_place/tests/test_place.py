from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, tagged

from .common import AT_HOME, AT_WORK, ClockCase


@tagged("post_install", "-at_install")
class TestPlace(ClockCase):

    def test_coordinates(self):
        """Two numbers, or the address of a map. Everything else is refused in plain words."""
        for text, spot in {
            "39.828, -98.579": (39.828, -98.579),
            " 39.828 -98.579 ": (39.828, -98.579),
            "https://maps.example/@39.828,-98.579,17z": (39.828, -98.579),
            "-33.857, 151.215": (-33.857, 151.215),
        }.items():
            self.nursery.point = text
            self.assertEqual((self.nursery.latitude, self.nursery.longitude), spot, text)
        for text in ("Juniper Lane 1", "39, -98", "98.579, 39.828, 1", "39.828", "39.828, -198.579"):
            with self.assertRaises(ValidationError, msg=text):
                self.nursery.point = text

    def test_pin(self):
        """In the address of a map, the pin counts, and not the middle of the screen. The page draws its circle around the same point."""
        for address in (
            "https://www.google.com/maps/place/Juniper+Lane/@39.830,-98.582,17z/data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d39.828!4d-98.579!16s?entry=ttu",
            "https://www.google.com/maps/search/?api=1&query=39.828%2C-98.579",
            "https://maps.google.com/?ll=39.830,-98.582&q=39.828,+-98.579&z=17",
            "https://www.openstreetmap.org/?mlat=39.828&mlon=-98.579#map=15/39.830/-98.590",
            "https://maps.apple.com/place?span=0.011,0.014&coordinate=39.828,-98.579&name=Juniper%20Lane",
        ):
            form = Form(self.nursery)
            form.point = address
            self.assertEqual((form.latitude, form.longitude), (39.828, -98.579), address)

    def test_reach(self):
        """A circle that is smaller than what phones can tell would only annoy people."""
        self.nursery.reach = 100
        with self.assertRaises(ValidationError):
            self.nursery.reach = 90
        self.nursery.write({"unit": "meters", "reach": 30})
        with self.assertRaises(ValidationError):
            self.nursery.reach = 29

    def test_distance_in_words(self):
        for meters, feet, metric in ((2, "10 feet", "5 meters"), (21, "70 feet", "20 meters"), (152, "500 feet", "150 meters"), (290, "1000 feet", "290 meters"),
                                     (2890, "1.8 miles", "2.9 km"), (40234, "25 miles", "40 km"), (3218690, "2,000 miles", "3,219 km")):
            self.assertEqual(self.nursery._in_words(meters), feet)
            self.assertEqual(self.nursery.new({"unit": "meters"})._in_words(meters), metric)

    def test_judge(self):
        """Here, away, or not sure. North of the middle, one thousandth of a degree is 111 meters."""
        def answer(meters, accuracy):
            return self.nursery._judge(39.828 + meters / 111195, -98.579, accuracy)[0]
        self.assertEqual(answer(0, 5), "here")
        self.assertEqual(answer(150, 5), "here")
        self.assertEqual(answer(180, 40), "here", "28 meters outside, but the phone may be 40 meters off")
        self.assertEqual(answer(180, 20), "away")
        self.assertEqual(answer(0, 151), "rough", "could be across town")
        self.assertEqual(answer(400, 1000), "rough")
        self.assertEqual(answer(50000, 1000), "away", "far away, however wrong the phone is")

    def test_nearest(self):
        """Any of the workplaces counts. If none does, the answer names the nearest."""
        market = self.nursery.create({"name": "Market stand", "point": "39.900, -98.579", "reach": 300})
        both = self.nursery | market
        self.assertEqual(both._judge(39.9001, -98.579, 10)[:2], ("here", market))
        self.assertEqual(both._judge(AT_WORK["latitude"], AT_WORK["longitude"], 10)[:2], ("here", self.nursery))
        self.assertEqual(both._judge(39.95, -98.579, 10)[:2], ("away", market))

    def test_try_here(self):
        """The button on the page of a workplace uses what the form says, saved or not."""
        Place, form = self.env["clock.place"].with_user(self.dana_user), {"point": "39.828, -98.579", "reach": 500, "unit": "feet"}
        self.assertEqual(Place.try_here(form, **AT_WORK), {"answer": "here", "far": "70 feet", "sure": "40 feet"})
        self.assertEqual(Place.try_here(form, **AT_HOME)["answer"], "away")
        self.assertEqual(Place.try_here({**form, "reach": 15000}, **AT_HOME)["answer"], "here")

    def test_who_sees_workplaces(self):
        with self.assertRaises(AccessError):
            self.nursery.with_user(self.owen_user).point
        self.dana_user.group_ids = [(3, self.env.ref("hr_attendance.group_hr_attendance_manager").id), (4, self.env.ref("hr_attendance.group_hr_attendance_officer").id)]
        self.assertTrue(self.nursery.with_user(self.dana_user).point)
        with self.assertRaises(AccessError):
            self.nursery.with_user(self.dana_user).reach = 900

    def test_only_for_the_own_company(self):
        """Dana can't put a workplace into a company that isn't hers. Whoever works for both can."""
        other, nursery = self.env["res.company"].create({"name": "Cedar Street Nursery"}), self.nursery.with_user(self.dana_user)
        with self.assertRaises(AccessError):
            nursery.company_id = other
        self.dana_user.company_ids |= other
        nursery.with_context(allowed_company_ids=self.dana_user.company_ids.ids).company_id = other
        self.assertEqual(self.nursery.company_id, other)
