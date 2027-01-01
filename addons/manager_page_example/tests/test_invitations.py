from datetime import date, datetime, timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.tests import tagged

from odoo.addons.manager_page.tests.common import ManagerCase


@tagged("post_install", "-at_install")
class TestInvitations(ManagerCase):
    """The example from the docs, from the row to the answer in the calendar."""

    def setUp(self):
        super().setUp()
        self.meeting, self.hers = self.invite("A second greenhouse?", fields.Datetime.now() + timedelta(days=2))

    def invite(self, name, start, **more):
        """Lena invites Dana."""
        meeting = self.env["calendar.event"].with_context(no_mail_to_attendees=True).with_user(self.users["lena"]).create({
            "name": name, "start": start, "stop": start + timedelta(hours=1), "partner_ids": [(6, 0, (self.users["dana"] | self.users["lena"]).partner_id.ids)],
            **more})
        hers = meeting.sudo().attendee_ids.filtered(lambda one: one.partner_id == self.users["dana"].partner_id)
        hers.state = "needsAction"
        return meeting, hers

    def test_yes_and_undo(self):
        self.assertEqual((self.part("dana", "invitations")["count"], self.part("owen", "invitations")["count"]), (1, 0))
        self.assertEqual(self.row("dana", "invitations", self.hers)["title"], "A second greenhouse?")
        before = self.hers.read()[0]
        answer = self.press("dana", "invitations", self.hers, "yes")
        self.assertEqual((self.hers.state, answer["gone"]), ("accepted", True))
        self.assertEqual(answer["say"], "You said yes: A second greenhouse?")
        self.undo("dana", "invitations", self.hers, "yes", answer)
        self.assertEqual((self.hers.state, self.part("dana", "invitations")["count"]), ("needsAction", 1))
        self.assertEqual({**self.hers.read()[0], "write_date": None, "write_uid": None}, {**before, "write_date": None, "write_uid": None})

    def test_the_meeting_moved_in_the_meantime(self):
        """Nobody says yes to the old time."""
        seen = self.row("dana", "invitations", self.hers)["seen"]
        self.as_a_colleague("lena", self.meeting, {"start": self.meeting.start + timedelta(days=1), "stop": self.meeting.stop + timedelta(days=1)})
        self.assertIn("changed since", self.press("dana", "invitations", self.hers, "yes", seen=seen)["say"])
        self.assertEqual(self.hers.state, "needsAction")
        self.assertIn("You said yes", self.press("dana", "invitations", self.hers, "yes", seen=self.row("dana", "invitations", self.hers)["seen"])["say"])

    def test_no(self):
        self.assertNotIn("undo", self.press("dana", "invitations", self.hers, "no"))
        self.assertEqual(self.hers.state, "declined")

    def test_the_next_one_first_and_a_tap_opens_the_meeting(self):
        self.invite("Later", fields.Datetime.now() + timedelta(days=9))
        soon, _hers = self.invite("Soon", fields.Datetime.now() + timedelta(days=1))
        rows = self.part("dana", "invitations")["rows"]
        self.assertEqual([row["title"] for row in rows], ["Soon", "A second greenhouse?", "Later"])
        self.assertEqual(rows[0]["open"], ("calendar.event", soon.id))

    @freeze_time("2026-06-10 15:00:00")
    def test_a_whole_day_has_no_time(self):
        """Odoo keeps it from eight to six in UTC. In Honolulu that would be the evening before."""
        day = date(2026, 7, 1)
        _meeting, hers = self.invite("Garden fair", datetime(2026, 7, 1, 8), allday=True, start_date=day, stop_date=day)
        for zone in ("America/Chicago", "Pacific/Honolulu"):
            page = self.by("dana").with_context(tz=zone)
            row = page.env["manager.part.invitations"]._row(hers.with_env(page.env))
            self.assertEqual((row["day"], row["text"].replace("\N{NO-BREAK SPACE}", " ")), ("2026-07-01", "Wed, Jul 1"), zone)

    def test_what_repeats_is_answered_in_the_calendar(self):
        self.invite("Every Monday", fields.Datetime.now() + timedelta(days=3), recurrency=True, rrule_type="weekly", interval=1, count=32,
                    end_type="count", mon=True)
        self.assertGreater(self.env["calendar.attendee"].search_count([
            ("event_id.name", "=", "Every Monday"), ("partner_id", "=", self.users["dana"].partner_id.id)]), 30)
        self.assertEqual([row["title"] for row in self.part("dana", "invitations")["rows"]], ["A second greenhouse?"])

    def test_not_what_was_called_off(self):
        self.meeting.sudo().active = False
        self.assertEqual(self.part("dana", "invitations")["count"], 0)

    def test_not_what_is_over(self):
        self.meeting.sudo().write({"start": fields.Datetime.now() - timedelta(days=2), "stop": fields.Datetime.now() - timedelta(days=1)})
        self.assertEqual(self.part("dana", "invitations")["count"], 0)
