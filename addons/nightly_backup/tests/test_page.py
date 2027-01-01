from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from odoo.addons.mail.tests.common import MockEmail
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from ..engine import notes, plan, sheet
from ..models.backup import NightlyBackup


@tagged("post_install", "-at_install")
class TestPage(TransactionCase, MockEmail):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.backups, cls.params = cls.env["nightly.backup"], cls.env["ir.config_parameter"]
        cls.backups.search([]).unlink()
        cls.params.search([("key", "=like", "nightly_backup.%")]).unlink()
        cls.startClassPatcher(patch.object(NightlyBackup, "_wake", lambda self: None))
        cls.env.ref("base.group_system").all_user_ids.write({"email": False})
        for name in ("alex", "dana"):
            new_test_user(cls.env, f"{name}-test", "base.group_system", email=f"{name}@juniperlane.example")

    def setUp(self):
        super().setUp()
        self.helper = True
        self.startPatcher(patch.object(NightlyBackup, "_helper_is_there", lambda _self: self.helper))
        self.now = datetime.now(timezone.utc)
        # The planned hour is five hours ago. So last night's backup should be there by now, wherever and whenever this test runs.
        self.night = (self.now - timedelta(hours=5)).replace(minute=0, second=0, microsecond=0)
        self.set(place="folder", folder="/backups", hour=str(self.night.hour), zone="UTC", encrypt="True", passphrase="maple-river-stone-lantern")

    def set(self, **values):
        for name, value in values.items():
            self.params.set_str(f"nightly_backup.{name}", value)

    def line(self, state, nights=0, minutes=0, **values):
        started = self.night - timedelta(days=nights) + timedelta(minutes=minutes)
        return self.backups.create({"name": started.strftime(plan.STAMP), "place": "/backups", "state": state, "started": started.replace(tzinfo=None),
                                    "series": notes.settings_of(self.env.cr)["series"], "finished": started.replace(tzinfo=None), "tries": 1, "database_size": 3e9, "files_size": 5e8, **values})

    def page(self):
        return self.backups.overview()

    # ------------------------------------------------------------ one glance
    def test_one_glance(self):
        self.set(place=None)
        self.assertEqual((self.page()["title"], self.page()["last"]), ("There is no backup yet", None))
        self.set(place="folder")
        self.assertEqual(self.page()["kind"], "busy", "the first one begins in a moment")
        good = self.line("good")
        self.assertEqual((self.page()["kind"], self.page()["last"]["size"]), ("good", "3.5 GB"))
        self.helper = False
        self.assertEqual((self.page()["kind"], self.page()["title"]), ("bad", "The helper isn't running"))
        self.helper = True
        good.write({"started": good.started - timedelta(days=2), "name": "2020-01-01_000000Z"})
        self.assertEqual((self.page()["kind"], self.page()["title"]), ("bad", "Nothing was backed up, and nothing was even tried"))
        self.line("failed", problem={"what": "key", "said": "SignatureDoesNotMatch"})
        page = self.page()
        self.assertEqual((page["kind"], page["title"], page["said"]), ("bad", "The bucket refuses the key", "SignatureDoesNotMatch"))
        self.assertIn("Settings > Nightly Backup", page["text"], "it says what to do")
        self.assertGreater(datetime.fromisoformat(page["next"]), self.now - timedelta(minutes=1))
        self.params.set_str("database.is_neutralized", "true")
        self.assertEqual((self.page()["kind"], self.page()["title"]), ("quiet", "This is a copy"))
        with self.assertRaises(UserError):
            self.backups.back_up_now()

    def test_the_first_one_waits_for_the_helper(self):
        """Right after it was set up, or after a click. The page says that it begins in a moment, so the red mark must not say that nothing was tried."""
        self.backups.back_up_now()
        self.assertEqual((self.page()["kind"], self.backups.trouble(), self.mails()), ("busy", None, []))
        self.assertFalse(self.params.get_str("nightly_backup.told"), "an email about something real can still go out today")
        self.helper = False
        self.assertEqual((self.page()["title"], self.backups.trouble()), ("The helper isn't running",) * 2)
        self.helper = True
        waiting = self.backups.search([("state", "=", "waiting")])
        self.env.flush_all()
        self.env.cr.execute("UPDATE nightly_backup SET write_date = write_date - interval '4 hours' WHERE id = %s", [waiting.id])
        self.assertEqual((self.page()["title"], self.backups.trouble()), ("Nothing was backed up, and nothing was even tried",) * 2, "but it doesn't wait for ever")

    def test_a_trial_begins_in_a_moment(self):
        self.line("good", trial={"asked": True})
        self.assertEqual(self.page()["kind"], "busy", "whoever has clicked sees that something happens")

    def test_a_trial_that_failed_is_red(self):
        self.line("good", tried=self.now.replace(tzinfo=None), trial={"problem": {"what": "fewer", "said": "res_partner: 3 instead of 4"}})
        self.assertEqual(self.page()["kind"], "bad")
        self.assertIn("3 instead of 4", self.page()["said"])
        self.assertIn("could not be brought back", self.mails()[0][1])
        newer = self.line("good", 0, minutes=30)
        self.assertEqual((self.page()["kind"], self.page()["broken"]), ("bad", True), "a new backup alone proves nothing")
        self.assertFalse(self.mails(), "so nobody hears that all is well again")
        newer.write({"tried": self.now.replace(tzinfo=None), "trial": {"records": 4}})
        self.assertEqual((self.page()["kind"], self.page()["broken"]), ("good", False))
        self.assertIn("is backed up again", self.mails()[0][1])

    def test_no_room_to_try_it_out(self):
        """The backup is fine, and only this server is too small for a second one next to it. Nobody has to be woken up for that, but it isn't hidden."""
        skipped = {"skipped": {"what": "small", "needed": "563 MB", "free": "440 MB"}}
        line = self.line("good", tried=self.now.replace(tzinfo=None), trial=skipped)
        page = self.page()
        self.assertEqual((page["kind"], page["broken"], page["lines"][0]["trial"], self.backups.trouble(), self.mails()), ("good", False, False, None, []))
        self.assertEqual(page["skipped"]["title"], "There isn't enough room to bring it back: 563 MB needed, 440 MB free")
        self.assertIn("The backup itself isn't the problem", page["skipped"]["text"])
        line.trial = {**skipped, "problem": {"what": "fewer"}}
        self.assertEqual((self.page()["kind"], self.page()["broken"]), ("bad", True), "this one really didn't come back before")
        self.assertEqual(self.backups.try_it_out()["kind"], "busy")
        self.assertEqual((line.trial["problem"], bool(self.backups.trouble())), ({"what": "fewer"}, True), "a click alone makes nothing well")
        self.line("good", minutes=30, tried=self.now.replace(tzinfo=None), trial={"records": 4})
        line.trial = skipped
        self.assertEqual((self.page()["kind"], self.page()["skipped"]), ("good", None), "the newest one could be tried")

    def test_files_are_gone(self):
        """The number is always there. When it is higher than before, everybody hears about it, and somebody has to say what now."""
        line = self.line("good", missing=3)
        self.assertEqual((self.page()["kind"], self.page()["last"]["missing"]), ("good", 3), "it has been like that all the time")
        line.write({"missing": 47, "lost": 44})
        page = self.page()
        self.assertEqual((page["kind"], page["title"], page["lost"]), ("bad", "44 of Odoo's files are gone", True))
        self.assertEqual([subject for _to, subject in self.mails()], [f"Look at the backups of {self.env.cr.dbname}: 44 of Odoo's files are gone"] * 2)
        self.assertEqual(self.backups.go_on_without_them()["kind"], "good")
        self.assertEqual((line.missing, line.lost), (47, 0))

    def test_another_server(self):
        self.line("good", 1)
        failed = self.line("failed", problem={"what": "other"})
        self.assertEqual((self.page()["other"], self.page()["title"]), (True, "Another server makes its backups here"))
        self.assertEqual(self.backups.take_over()["kind"], "busy")
        self.assertEqual((failed.state, self.params.get_str("nightly_backup.takeover")), ("waiting", "True"))

    def test_older_ones_could_not_be_cleared_away(self):
        self.line("good", uncleared={"what": "rights", "bucket": "nursery-backup", "said": "AccessDenied"})
        page = self.page()
        self.assertEqual((page["kind"], page["uncleared"]["title"]), ("good", "The key works, but it isn't allowed to do this"))

    def test_nights(self):
        self.line("good", 4)
        self.line("failed", 2, problem={"what": "away", "host": "s3.example"})
        self.line("good", 1)
        self.line("good", 0, minutes=40)
        self.assertEqual([night["state"] for night in self.page()["nights"]][-6:], ["before", "good", "missing", "failed", "good", "good"])
        self.assertEqual(len(self.page()["nights"]), 30)
        self.set(days="7")
        self.assertEqual(len(self.page()["nights"]), 7, "older ones are cleared away, and would look as if they had been missing")

    # ------------------------------------------------------------ buttons
    def test_two_clicks_are_one_backup(self):
        self.line("good", 1)
        self.backups.back_up_now()
        self.backups.back_up_now()
        self.assertEqual(self.backups.search_count([("state", "=", "waiting")]), 1)

    def test_trying_again_goes_into_the_same_line(self):
        failed = self.line("failed", problem={"what": "away", "host": "s3.example"}, tries=3)
        self.backups.back_up_now()
        self.assertEqual((failed.state, self.backups.search_count([])), ("waiting", 1))
        with patch.object(notes, "now", lambda: self.now.replace(tzinfo=None)):
            self.env.flush_all()
            self.assertEqual(notes.begin(self.env.cr, self.now.strftime(plan.STAMP), self.night), failed.id)
        self.env.invalidate_all()
        self.assertEqual((failed.state, failed.tries, failed.problem), ("running", 4, False))

    # ------------------------------------------------------------ emails
    def mails(self):
        with self.mock_mail_gateway():
            self.backups._watch()
        return [(mail["email_to"][0], mail["subject"]) for mail in self._mails]

    def test_one_email_a_day(self):
        self.line("good", 2)
        self.line("failed", problem={"what": "key", "said": "SignatureDoesNotMatch"})
        subject = f"No backup of {self.env.cr.dbname}: The bucket refuses the key"
        self.assertEqual([subject for _to, subject in self.mails()], [subject] * 2, "both administrators, and nobody else")
        self.assertIn("The last good backup is 2 days old", self._mails[0]["body"])
        self.assertIn("Make a new one where your bucket is", self._mails[0]["body"], "it says what to do")
        self.assertIn("It is tried again every hour", self._mails[0]["body"])
        self.assertFalse(self.mails(), "an hour later: not again on the same day")
        self.params.set_str("nightly_backup.told", "2020-01-01")
        self.line("good", 1)
        self.assertEqual(len(self.mails()), 2, "the next day: once more")
        self.assertIn("The last good backup is 1 day old", self._mails[0]["body"])
        self.line("good", 0, minutes=90)
        self.assertEqual([subject for _to, subject in self.mails()], [f"{self.env.cr.dbname} is backed up again"] * 2)
        self.assertFalse(self.mails())

    def test_an_email_that_did_not_go_out(self):
        """The mail server is off as well. Then nobody has been told, and it is tried again an hour later."""
        self.line("good", 2)
        self.line("failed", problem={"what": "key"})
        connect = patch.object(type(self.env["ir.mail_server"]), "_connect__", side_effect=OSError("nobody answers"))
        with connect, mute_logger("odoo.addons.mail.models.mail_mail"):
            self.backups._watch()
        self.assertFalse(self.params.get_str("nightly_backup.told"))
        self.assertFalse(self.env["mail.mail"].search([("subject", "like", "No backup of")]), "and they don't pile up")
        self.assertEqual(len(self.mails()), 2)
        self.assertFalse(self.mails())

    def test_no_email_for_what_gets_well_by_itself(self):
        soon = self.now - timedelta(hours=1)
        self.set(hour=str(soon.hour))
        self.line("good", 1, minutes=300)
        self.backups.create({"name": soon.strftime(plan.STAMP), "place": "/backups", "series": notes.settings_of(self.env.cr)["series"], "state": "failed", "started": soon.replace(tzinfo=None),
                             "problem": {"what": "away", "host": "s3.example"}})
        self.assertFalse(self.mails(), "it has been trying for less than three hours")
        self.set(place=None)
        self.assertFalse(self.mails(), "nobody has set it up yet")

    def test_the_helper_is_gone(self):
        self.helper = False
        self.line("good", 3)
        self.assertIn("The helper isn't running", self.mails()[0][1])
        self.assertIn("docker compose up -d backup", self._mails[0]["body"])

    def test_the_watch_never_fails(self):
        """Odoo switches off a scheduled job that has been failing for a week, and this one has to go on."""
        with patch.object(type(self.backups), "_trouble", side_effect=ValueError("something")), self.assertLogs("odoo.addons.nightly_backup", "ERROR"):
            self.backups._watch()

    # ------------------------------------------------------------ settings and sheet
    def save(self, **values):
        self.env["res.config.settings"].create({f"nightly_backup_{name}": value for name, value in values.items()}).execute()

    def test_settings(self):
        self.params.search([("key", "=like", "nightly_backup.%")]).unlink()
        self.save()
        self.assertFalse(self.params.get_str("nightly_backup.passphrase"), "saving other settings does nothing here")
        self.assertFalse(self.backups.search([]))
        self.save(place="folder", folder="/backups ")
        self.assertRegex(self.params.get_str("nightly_backup.passphrase"), r"^([a-z2-9]{4}-){5}[a-z2-9]{4}$", "a strong one was made")
        self.assertEqual(self.backups.search([]).mapped("state"), ["waiting"], "and the first backup begins")
        self.backups.search([]).state = "good"
        self.save(days=10)
        self.assertEqual(self.backups.search([]).mapped("state"), ["good"], "nothing about the place has changed")
        with self.assertRaises(UserError):
            self.save(passphrase="short")

    def test_the_secret_does_not_linger_in_the_settings_row(self):
        """The real secret key is kept where the engine reads it, not left in the transient settings row, where a copy would carry it out."""
        self.save(place="folder", folder="/tmp/b", secret="SUPERSECRETVALUE")
        self.assertEqual(self.params.get_str("nightly_backup.secret"), "SUPERSECRETVALUE", "kept where it belongs")
        self.env.cr.execute("SELECT count(*) FROM res_config_settings WHERE nightly_backup_secret IS NOT NULL OR nightly_backup_passphrase IS NOT NULL")
        self.assertEqual(self.env.cr.fetchone()[0], 0, "nothing secret is left in the scratch table")

    def test_an_earlier_passphrase_is_not_lost(self):
        """The older backups still need it."""
        self.save(passphrase="another-long-passphrase")
        self.assertEqual(self.params.get_str("nightly_backup.passphrase").splitlines(), ["another-long-passphrase", "maple-river-stone-lantern"])
        self.save(encrypt=False)
        self.env.flush_all()
        settings = notes.settings_of(self.env.cr)
        self.assertEqual(notes.passphrase(settings), "", "new backups are not encrypted")
        self.assertIn("maple-river-stone-lantern", settings["passphrase"], "but the older ones can still be opened")

    def test_the_sheet(self):
        self.assertEqual(self.page()["sheet"], "", "nobody has saved it")
        text = self.backups.emergency_sheet()["text"]
        self.assertEqual(self.page()["sheet"], "saved")
        found, settings = sheet.read(text), notes.settings_of(self.env.cr)
        self.assertEqual(found, {name: settings[name] for name in ("place", "folder", "passphrase", "series", "zone")}, "all of it comes back out of the text")
        self.assertEqual(sheet.read("\ufeff" + text.replace("\n", "\r\n")), found, "also when Windows has saved it")
        self.save(passphrase="another-long-passphrase")
        self.assertEqual(self.page()["sheet"], "old", "it has to be saved again")

    def test_taking_it_off(self):
        """The keys don't stay behind."""
        from .. import uninstall_hook
        uninstall_hook(self.env)
        self.assertFalse(self.params.search([("key", "=like", "nightly_backup.%")]))
