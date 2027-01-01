from datetime import date, datetime

from freezegun import freeze_time

from odoo.tests import tagged

from ..models.words import one_end
from .common import ManagerCase


@tagged("post_install", "-at_install")
class TestWords(ManagerCase):
    """The company is on UTC, whoever looks is in Chicago."""

    def words(self):
        return self.by("dana").env["manager.part"]

    def plain(self, text):
        return text.replace("\N{NO-BREAK SPACE}", " ").replace("\N{NARROW NO-BREAK SPACE}", " ")

    @freeze_time("2026-12-27 03:30:00")  # half past nine in the evening of the 26th in Chicago, and the 27th on the server
    def test_today_is_the_day_behind_the_person(self):
        words = self.words()
        self.assertEqual(words._today(), date(2026, 12, 26))
        self.assertEqual(self.by("dana").show()["today"], "2026-12-26")
        self.assertEqual(words._moment(date(2026, 12, 26)), datetime(2026, 12, 26, 6))
        self.assertEqual([self.plain(words._day(date(2026, 12, day))) for day in (19, 21, 25, 26, 27, 28)],
                         ["Sat, Dec 19", "Monday", "yesterday", "today", "tomorrow", "Monday"])
        self.assertEqual(self.plain(words._day(date(2027, 1, 4))), "Mon, Jan 4")
        self.assertEqual(self.plain(words._day(date(2025, 1, 4))), "Jan 4, 2025")
        self.assertEqual(self.plain(words._time(datetime(2026, 12, 26, 14, 2))), "8:02 AM")
        self.assertEqual([words._late(date(2026, 12, day)) for day in (26, 25, 20)], ["Due today", "1 day late", "6 days late"])

    def test_names_that_end_with_a_sign_of_their_own(self):
        for words, read in (("Done: Ready for spring?.", "Done: Ready for spring?"), ("Hurry!. Lena Test", "Hurry! Lena Test"), ("Cancelled: P7 from Pots Inc..", "Cancelled: P7 from Pots Inc."),
                            ("Done: And then.... It waits.", "Done: And then... It waits."), ("Clock out at ...", "Clock out at ..."), ("Is it? Yes. 1.5", "Is it? Yes. 1.5")):
            self.assertEqual(one_end(words), read)

    def test_a_clock_with_24_hours(self):
        self.env["res.lang"]._activate_lang("fr_FR")
        words = self.words().with_context(lang="fr_FR")
        self.assertEqual([words._time(datetime(2026, 12, 26, hour, 30)) for hour in (6, 14, 23)], ["0:30", "8:30", "17:30"])

    def test_tomorrow_at_the_same_time_when_the_clocks_change(self):
        """Five in the afternoon stays five in the afternoon, also when the night is an hour longer or shorter."""
        for now, before, after in (("2026-03-07 18:00:00", datetime(2026, 3, 5, 23), datetime(2026, 3, 8, 22)),
                                   ("2026-10-31 18:00:00", datetime(2026, 10, 30, 22), datetime(2026, 11, 1, 23))):
            with freeze_time(now):
                words = self.words()
                self.assertEqual(words._local(before).hour, 17)
                self.assertEqual(words._tomorrow(before), after)
                self.assertEqual(words._local(after).hour, 17)
