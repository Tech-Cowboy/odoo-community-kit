from datetime import datetime, timedelta

from odoo import fields
from odoo.tests import tagged

from .common import Nursery


@tagged("post_install", "-at_install")
class TestNotes(Nursery):
    def setUp(self):
        super().setUp()
        self.code = self.comes_in()
        self.contact = self.there.opportunities[self.code]["contactId"]
        self.there.note(self.contact, "Wants <b>native</b> plants", self.dana_there, dateAdded="2026-11-03T15:00:00.000Z")
        self.start()
        self.mine = self.lead(self.code).with_user(self.dana)

    def notes(self, lead=None):
        return (lead or self.mine).message_ids.filtered(lambda message: message.message_type == "comment").sorted("id")

    def write_note(self, text, user=None):
        """What the button "Log note" does."""
        lead = self.mine.with_user(user).sudo() if user else self.mine
        return lead.message_post(body=text, message_type="comment", subtype_xmlid="mail.mt_note", author_id=(user or self.dana).partner_id.id)

    def test_a_note_there(self):
        [note] = self.notes()
        self.assertEqual((note.author_id, note.date), (self.dana.partner_id, datetime(2026, 11, 3, 15)))
        self.assertEqual(note.subtype_id, self.env.ref("mail.mt_note"), "A note, and no message to the customer")
        self.assertIn("Wants native plants", note.body)
        self.there.note(self.contact, "Prefers <script>alert(1)</script> mornings", self.sam_there)
        self.look()
        note = self.notes()[-1]
        self.assertEqual((note.author_id.id, note.email_from), (False, "Sam Reed"))
        self.assertNotIn("<script", note.body)
        self.look()
        self.assertEqual(len(self.notes()), 2, "Once is enough")
        self.assertFalse(self.asked())

    def test_look_now_takes_along_what_waits(self):
        """After an hour of trouble, a note would have to wait for its next try. Not when somebody clicks "Look now"."""
        self.there.down = 1
        self.write_note("Bring the plan.")
        self.round()
        [waits] = self.trips.filtered(lambda trip: trip.state == "wait")
        waits.next_try = fields.Datetime.now() + timedelta(hours=1)
        self.accounts.look_now()
        self.round()
        self.assertEqual((waits.state, len(self.there.notes)), ("done", 2))

    def test_a_note_here(self):
        self.write_note("Called, she wants\nit by May")
        self.round()
        note = list(self.there.notes.values())[-1]
        self.assertEqual((note["userId"], note["body"]), (self.dana_there, "Called, she wants\nit by May"))
        self.assertEqual({one["objectKey"]: one["recordId"] for one in note["relations"]}, {"contact": self.contact, "opportunity": self.code})
        self.look()
        self.assertEqual(len(self.notes()), 2, "It doesn't come back")
        self.write_note("Width < 3 m & paved", self.lena)
        self.round()
        note = list(self.there.notes.values())[-1]
        self.assertEqual(note["userId"], None)
        self.assertIn("Lena Test wrote in Odoo", note["body"])
        self.assertEqual(self.there._plain(note)["bodyText"], "Lena Test wrote in Odoo: Width < 3 m & paved")

    def test_what_goes_to_a_customer_is_no_note(self):
        customer = self.env["res.partner"].create({"name": "Ivy Calder", "email": "ivy@calder.example"})
        self.mine.message_post(body="Your quote is ready", message_type="comment", partner_ids=customer.ids, subtype_xmlid="mail.mt_comment")
        self.round()
        self.assertEqual(len(self.there.notes), 1)

    def test_a_note_is_changed(self):
        self.write_note("Call in May")
        self.round()
        code = list(self.there.notes)[-1]
        self.mine._message_update_content(self.notes()[-1], body="Call in June")
        self.round()
        self.assertEqual(self.there.notes[code]["body"].strip(), "Call in June")
        self.there.notes[code].update(body="Call in July", dateUpdated=self.there.now())
        self.look()
        self.assertIn("Call in July", self.notes()[-1].body)
        self.there.notes[code].update(body="Call in August", dateUpdated=self.there.now())
        self.mine._message_update_content(self.notes()[-1], body="Call in September")
        self.round()
        self.look()
        self.assertEqual(self.there.notes[code]["body"].strip(), "Call in September", "Odoo wins")
        self.assertEqual(len(self.there.notes), 2)

    def test_a_note_of_another_opportunity(self):
        """A note that belongs to an opportunity in a pipeline that nobody chose stays there."""
        self.there.duplicates = True
        other = self.there.opportunity(self.contact, self.shop)
        self.there.note(self.contact, "About the big order", opportunity=other)
        second = self.there.opportunity(self.contact, self.yard, name="Hedge")
        self.there.note(self.contact, "About the hedge", opportunity=second)
        self.look()
        self.assertEqual(len(self.notes()), 1)
        self.assertIn("About the hedge", self.notes(self.lead(second)).body)

    def test_it_arrived_but_the_answer_did_not(self):
        self.write_note("Only once, please")
        self.there.note(self.contact, "Only once, please", self.dana_there)
        self.assertEqual((self.trips[0].kind, self.trips[0].state), ("note", "wait"))
        self.trips[0].tries = 1
        self.round()
        self.look()
        self.assertEqual([note["body"] for note in self.there.notes.values()].count("Only once, please"), 1)
        self.assertEqual(len(self.notes()), 2)

    def test_many_notes(self):
        """More than one page, and pinned ones first, whatever their date is."""
        for number in range(120):
            self.there.note(self.contact, f"Line {number}", dateUpdated=f"2099-01-01T00:{number // 60:02}:{number % 60:02}.000Z")
        self.there.note(self.contact, "Pinned long ago", pinned=True, dateUpdated="2020-01-01T00:00:00.000Z")
        self.look()
        self.assertEqual(len(self.notes()), 121)
