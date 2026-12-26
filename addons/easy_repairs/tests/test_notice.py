"""Who hears what: the right people, never about what they did themselves, and nothing twice."""
from unittest.mock import patch

from odoo import Command
from odoo.tests import tagged
from odoo.tools import html2plaintext

from .common import Nursery


@tagged("post_install", "-at_install")
class TestNotice(Nursery):
    def everybody(self, request):
        return {name: self.heard(person, request) for name, person in [("owen", self.owen), ("dana", self.dana), ("lena", self.lena), ("theo", self.theo)] if self.heard(person, request)}

    def test_from_the_report_to_the_repair(self):
        request = self.report()
        self.assertEqual(self.everybody(request), {"owen": ["To repair: Water drips"]})
        self.assertEqual(request.told_ids, self.owen)
        message = self.env["mail.notification"].sudo().search([("res_partner_id", "=", self.owen.partner_id.id)]).mail_message_id
        self.assertEqual(html2plaintext(message.body), "*To repair.* Irrigation pump, Greenhouse 2", "a phone shows only the first words")
        request.with_user(self.owen).easy_take()
        request.with_user(self.owen).easy_done()
        self.assertEqual(self.everybody(request), {"owen": ["To repair: Water drips"], "lena": ["Fixed: Water drips"]})
        self.assertIn("told to Lena Test", " ".join(request.message_ids.mapped("body")), "it stays in the history")

    def test_can_not_wait(self):
        self.assertEqual(self.everybody(self.report(urgent=True)), {"owen": ["Can't wait: Water drips"], "dana": ["Can't wait: Water drips"]})

    def test_a_manager_in_the_team_hears_it_once(self):
        self.team.member_ids = [Command.link(self.dana.id)]
        self.assertEqual(self.heard(self.dana, self.report(urgent=True)), ["Can't wait: Water drips"])

    def test_it_gets_worse(self):
        request = self.report()
        request.with_user(self.lena).priority = "3"
        self.assertEqual(self.everybody(request), {"owen": ["To repair: Water drips", "Can't wait: Water drips"], "dana": ["Can't wait: Water drips"]})
        request.with_user(self.owen).priority = "3"
        self.assertEqual(len(self.heard(self.owen, request)), 2)

    def test_sent_again_because_it_got_worse(self):
        """Everybody who would hear about a new one that can't wait, and once: also whoever has it already without being in the team."""
        self.pump.technician_user_id = self.theo
        request = self.report()
        for _press in range(2):
            self.assertEqual(self.report(urgent=True), request)
        self.assertEqual(self.everybody(request), {
            "theo": ["For you: Water drips", "Can't wait: Water drips"], "owen": ["To repair: Water drips", "Can't wait: Water drips"], "dana": ["Can't wait: Water drips"],
        })

    def test_not_about_what_you_did_yourself(self):
        request = self.report(who=self.owen, urgent=True)
        self.assertEqual(self.everybody(request), {"dana": ["Can't wait: Water drips"]})
        request.with_user(self.owen).easy_done()
        self.assertEqual(self.everybody(request), {"dana": ["Can't wait: Water drips"]})

    def test_not_needed_with_the_reason(self):
        request = self.report()
        request.with_user(self.owen).easy_not_needed("It was only unplugged")
        self.assertEqual(self.heard(self.lena, request), ["Not needed: Water drips"])
        message = self.env["mail.notification"].sudo().search([("res_partner_id", "=", self.lena.partner_id.id)], limit=1).mail_message_id
        self.assertIn("It was only unplugged", message.body)

    def test_opened_again(self):
        request = self.report()
        request.with_user(self.owen).easy_done()
        request.with_user(self.owen).easy_open_again()
        self.assertEqual(self.heard(self.lena, request), ["Fixed: Water drips", "Open again: Water drips"])

    def test_dragged_on_odoos_board(self):
        """Odoo writes to everybody who follows when the column changes. That would be a second message about the same thing."""
        request = self.report()
        request.with_user(self.owen).stage_id = self.env.ref("maintenance.stage_3")
        self.env.flush_all()
        self.env.cr.precommit.run()
        self.assertEqual(self.heard(self.lena, request), ["Fixed: Water drips"])

    def test_given_to_somebody(self):
        request = self.report()
        request.with_user(self.dana).user_ids = self.theo
        self.assertEqual(self.heard(self.theo, request), ["For you: Water drips"])
        message = self.env["mail.notification"].sudo().search([("res_partner_id", "=", self.theo.partner_id.id)]).mail_message_id
        self.assertIn("Reported by Lena Test", message.body, "Dana sent it, so he has to read who can tell him more")
        request.with_user(self.dana).write({"user_ids": [Command.link(self.theo.id)]})
        self.assertEqual(self.heard(self.theo, request), ["For you: Water drips"], "he knows")

    def test_a_machine_with_somebody_who_looks_after_it(self):
        self.pump.technician_user_id = self.theo
        self.assertEqual(self.everybody(self.report()), {"theo": ["For you: Water drips"], "owen": ["To repair: Water drips"]})

    def test_another_team(self):
        request = self.report()
        request.with_user(self.dana).maintenance_team_id = self.env["maintenance.team"].create({"name": "Vehicles", "member_ids": [Command.set((self.theo | self.owen).ids)]})
        self.assertEqual(self.everybody(request), {"owen": ["To repair: Water drips"], "theo": ["To repair: Water drips"]})

    def test_a_team_without_people(self):
        self.team.member_ids = False
        self.assertEqual(self.everybody(self.report()), {"dana": ["To repair: Water drips"]})

    def test_somebody_who_left(self):
        self.owen.active = False
        self.assertEqual(self.everybody(self.report()), {"dana": ["To repair: Water drips"]})

    def test_importing_a_list_tells_nobody(self):
        request = self.env["maintenance.request"].with_user(self.dana).with_context(import_file=True).create({"name": "Old one", "maintenance_team_id": self.team.id})
        self.assertFalse(self.everybody(request))

    def test_email_goes_out_once(self):
        """The same for people who chose email. Whoever reported it follows the request, and still gets one."""
        (self.owen | self.lena).notification_type = "email"
        with patch.object(self.env.registry["mail.mail"], "send", lambda mails, *args, **values: None):
            request = self.report()
            request.with_user(self.owen).easy_done()
            self.env.flush_all()
            self.env.cr.precommit.run()
        mails = self.env["mail.notification"].sudo().search([("mail_message_id.res_id", "=", request.id), ("mail_message_id.model", "=", request._name), ("notification_type", "=", "email")])
        self.assertEqual(sorted((mail.res_partner_id.name, mail.mail_message_id.subject) for mail in mails), [("Lena Test", "Fixed: Water drips"), ("Owen Test", "To repair: Water drips")])

    def test_where_the_link_leads(self):
        request = self.report().sudo()
        self.assertEqual(request._get_access_action(access_uid=self.lena.id)["url"], f"/odoo/easy-repairs?report={request.id}")
        self.assertEqual(request._get_access_action(access_uid=self.owen.id)["type"], "ir.actions.act_window")

    def test_switched_off(self):
        self.env["ir.config_parameter"].set_bool("easy_repairs.tell", False)
        request = self.report(urgent=True)
        self.assertFalse(self.everybody(request) or request.told_ids)

    def test_open_pages_load_again(self):
        sent = []
        with patch.object(self.env.registry["res.users"], "_bus_send", lambda users, kind, *args, **values: sent.append((kind, users))):
            request = self.report()
            kind, people = sent[-1]
            self.assertEqual(kind, "easy_repairs.changed")
            self.assertEqual(people & (self.owen | self.lena | self.dana | self.theo), self.owen | self.lena | self.dana)
            sent.clear()
            request.with_user(self.owen).easy_take()
        self.assertTrue(sent)
