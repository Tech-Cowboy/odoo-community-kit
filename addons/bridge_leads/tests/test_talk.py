import base64

from odoo.exceptions import UserError
from odoo.tests import tagged

from .there import BridgeCase


@tagged("post_install", "-at_install")
class TestTalk(BridgeCase):

    def setUp(self):
        super().setUp()
        self.number, self.lead = self.arrive()
        self.customer = self.env["res.partner"].create({"name": "Rosa Delgado", "email": "rosa@delgado.example"})
        self.mails = self.env["mail.mail"].search([])

    def answer(self, body="Yes, 40 are ready on Friday.", user=None, **values):
        """What the "Send message" button does."""
        return self.lead.with_user(user or self.owen).message_post(
            body=body, message_type="comment", subtype_xmlid="mail.mt_comment", partner_ids=self.customer.ids, **values)

    def emails(self):
        """What left Community, or is about to."""
        return self.env["mail.mail"].search([("state", "!=", "cancel")]) - self.mails

    def test_a_note(self):
        note = self.lead.with_user(self.owen).message_post(body="Called her. She wants <white> ones", message_type="comment", subtype_xmlid="mail.mt_note")
        self.lead.with_user(self.dana).message_post(body="Try the wholesaler", message_type="comment", subtype_xmlid="mail.mt_note")
        self.run_queue()
        mine, danas = self.there.said(self.number)
        self.assertEqual((mine["subtype_id"], mine["author_id"], mine["message_id"]), (2, 70, note.message_id))
        self.assertIn("<b>Owen Pryce:</b>", mine["body"])
        self.assertIn("&lt;white&gt;", mine["body"])
        self.assertEqual(danas["author_id"], 80, "She has a login there, so it's her note there too")
        self.assertNotIn("Dana", danas["body"])
        self.assertFalse(self.there.sent)
        self.assertFalse(self.emails())

    def test_an_answer_is_sent_by_enterprise_only_and_once(self):
        self.lead.message_subscribe(self.customer.ids)  # somebody made her a follower: still nothing from here
        message = self.answer()
        self.assertFalse(self.emails(), "Community doesn't write to customers")
        self.assertFalse(message.notification_ids.filtered(lambda one: one.res_partner_id == self.customer))
        self.run_queue()
        [(sender, to, body)] = self.there.sent
        self.assertEqual((sender, to), ('"Owen Pryce (Juniper Lane Nursery)" <hello@juniperlane.example>', "rosa@delgado.example"))
        self.assertIn("40 are ready", body)
        self.assertIn("Owen Pryce", body)
        # The answer of Enterprise got lost on the way, so the job runs again. Its webhook comes back as well.
        self.jobs._add_work("out", "lead_message", message.id)
        self.jobs._add_work("in", "lead_message", max(self.there.tables["mail.message"]))
        self.run_queue()
        self.assertEqual(len(self.there.sent), 1)
        self.assertEqual(len(self.lead.message_ids.filtered(lambda one: one.message_type == "comment")), 1)
        self.assertEqual(self.leads._bridge_compare(), 0)

    def test_an_answer_that_nobody_got_says_so(self):
        self.there.down = True
        self.answer()
        self.run_queue(state="waiting")
        self.assertIn("no customer got it", self.trouble(self.lead))
        self.there.down = False
        self.run_queue()
        self.assertFalse(self.trouble(self.lead))
        self.assertEqual(len(self.there.sent), 1)
        # Deleted over there in the meantime: that must not look as if it was sent.
        self.answer()
        self.there.tables["crm.lead"].pop(self.number)
        self.run_queue(state="waiting")
        self.assertIn("nobody got this", self.jobs.search([("state", "=", "waiting")]).result)

    def test_somebody_who_may_not_make_contacts_can_answer(self):
        self.assertFalse(self.owen.has_group("base.group_partner_manager"))
        _number, lead = self.arrive(contact_name="Ben Okafor", email_from="ben@okafor.example")
        # This is what the "Send message" button asks for. Odoo would find nobody, and the answer would go nowhere.
        ben = lead.with_user(self.owen)._partner_find_from_emails_single(["ben@okafor.example"], no_create=True)
        self.assertEqual((ben.name, ben.email), ("Ben Okafor", "ben@okafor.example"))
        self.setting("bridge_leads.which", "none")
        self.assertFalse(lead.with_user(self.owen)._partner_find_from_emails_single(["other@okafor.example"], no_create=True), "Switched off, it's plain Odoo")

    def test_an_answer_at_a_lead_that_is_not_there_yet(self):
        self.lead = self.leads.with_user(self.owen).create({"name": "By phone", "email_from": "rosa@delgado.example"}).with_user(self.env.user)
        self.jobs.search([]).unlink()
        self.answer()
        self.assertFalse(self.emails())
        self.run_queue()
        self.assertEqual(len(self.there.sent), 1)
        self.assertTrue(self.lead.bridge_lead)

    def test_the_customer_writes(self):
        self.lead.user_id = self.owen
        self.run_queue()
        self.owen.notification_type = "email"
        mail = self.there.add(
            "mail.message", res_id=self.number, email_from='"Rosa Delgado" <rosa@delgado.example>',
            body='<p>Can you deliver? <img src="/web/image/5?access_token=x"></p>')
        self.jobs._add_work("in", "lead_message", mail)
        self.jobs._add_work("in", "lead_message", mail)
        self.run_queue()
        [message] = self.lead.message_ids.filtered(lambda one: one.message_type == "email")
        self.assertEqual((message.author_id, message.subtype_id), (self.customer, self.env.ref("mail.mt_comment")))
        self.assertIn('src="https://enterprise.example/web/image/5?access_token=x"', str(message.body))
        self.assertEqual(self.emails().recipient_ids, self.owen.partner_id, "Owen has no login there, so he hears about it from here")
        self.assertEqual(len(self.there.said(self.number)), 1, "And it doesn't go back")
        # Dana hears about her leads from Enterprise already.
        self.lead.user_id = self.dana
        self.run_queue()
        before = self.emails()
        self.jobs._add_work("in", "lead_message", self.there.add("mail.message", res_id=self.number, email_from="rosa@delgado.example", body="<p>Hello?</p>"))
        self.run_queue()
        self.assertEqual(self.emails(), before)

    def test_what_was_said_before_comes_along(self):
        number = self.there.add("crm.lead", name="A hedge")
        self.there.add("mail.message", res_id=number, email_from="ben@okafor.example", body="<p>12 meters</p>")
        self.there.add(
            "mail.message", res_id=number, message_type="comment", author_id=80, email_from="dana@juniperlane.example",
            subtype_id=2, body="<p>Good customer</p>")
        lead = self.changed(number)
        said = lead.message_ids.filtered(lambda one: one.message_type in ("email", "comment")).sorted("id")
        self.assertEqual(said.mapped(lambda one: one.author_id.name or one.email_from), ["ben@okafor.example", "Dana Whitlock"])
        self.assertEqual(said[1].subtype_id, self.env.ref("mail.mt_note"))
        missed = self.there.add("mail.message", res_id=number, email_from="ben@okafor.example", body="<p>Or 15</p>")
        self.assertEqual(self.leads._bridge_compare(), 1)
        self.run_queue()
        self.assertIn(self.there.tables["mail.message"][missed]["message_id"], lead.message_ids.mapped("message_id"))

    def test_files(self):
        plan = self.env["ir.attachment"].create({"name": "plan.txt", "raw": b"three rows", "res_model": "crm.lead", "res_id": self.lead.id})
        big = self.env["ir.attachment"].create({"name": "film.mp4", "raw": b"x", "res_model": "crm.lead", "res_id": self.lead.id})
        self.env.flush_all()
        self.env.cr.execute("UPDATE ir_attachment SET file_size = %s WHERE id = %s", [40 * 1024 * 1024, big.id])
        big.invalidate_recordset()
        self.lead.message_post(body="See the plan", message_type="comment", subtype_xmlid="mail.mt_note", attachment_ids=[plan.id, big.id])
        self.run_queue()
        [message] = self.there.said(self.number)
        [file] = [self.there.tables["ir.attachment"][number] for number in message["attachment_ids"]]
        self.assertEqual((file["name"], base64.b64decode(file["raw"])), ("plan.txt", b"three rows"))
        self.assertIn("film.mp4 (40.00 Mb)", message["body"])
        with self.assertRaises(UserError):  # better now than an answer without its file
            self.answer(attachment_ids=[big.id])
        raw = {"content": base64.b64encode(b"green").decode(), "filename": "garden.txt"}
        photo = self.there.add("ir.attachment", name="garden.txt", mimetype="text/plain", file_size=5, raw=raw)
        huge = self.there.add("ir.attachment", name="tour.mov", mimetype="video/quicktime", file_size=99 * 1024 * 1024, raw=False)
        self.jobs._add_work("in", "lead_message", self.there.add("mail.message", res_id=self.number, body="<p>My garden</p>", attachment_ids=[photo, huge]))
        self.run_queue()
        message = self.lead.message_ids.sorted("id")[-1]
        self.assertEqual((message.attachment_ids.name, message.attachment_ids.raw.content), ("garden.txt", b"green"))
        self.assertIn("tour.mov (99.00 Mb)", str(message.body))

    def test_no_way_around(self):
        composer = self.env["mail.compose.message"].with_user(self.dana).create({
            "model": "crm.lead", "res_ids": str(self.lead.ids), "composition_mode": "mass_mail", "subject": "Spring sale", "body": "<p>Hello</p>"})
        with self.assertRaises(UserError):
            composer._action_send_mail()
        about = {"model": "crm.lead", "res_id": self.lead.id}
        mail = self.env["mail.mail"].create({**about, "email_to": "rosa@delgado.example", "body_html": "<p>From a rule</p>"})
        self.assertEqual(mail.state, "cancel")
        inside = self.env["mail.mail"].create({**about, "recipient_ids": [(4, self.owen.partner_id.id)], "body_html": "<p>For Owen</p>"})
        self.assertEqual(inside.state, "outgoing")

    def test_switched_off_it_is_plain_odoo(self):
        self.setting("bridge_leads.which", "none")
        self.answer()
        self.assertEqual(self.emails().recipient_ids, self.customer)
        self.assertFalse(self.jobs.search_count([("state", "=", "waiting")]))
