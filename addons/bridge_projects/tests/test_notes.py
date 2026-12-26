from odoo.tests import tagged

from .common import Case


@tagged("post_install", "-at_install")
class TestNotes(Case):

    def setUp(self):
        super().setUp()
        self.number_of_task = self.make_there("Load the van")
        self.old = self.write_there("The key is under the pot", 1021)
        self.link()
        self.task = self.ours(self.number_of_task)

    def write_there(self, text, partner, **values):
        return self.there.make("mail.message", res_id=self.number_of_task, body=f"<p>{text}</p>", author_id=partner, message_id=f"<{text}@there>", **values)

    def notes(self):
        notes = self.task.message_ids.filtered(lambda note: note.message_type == "comment").sorted("id")
        return [(note.author_id.name or note.email_from, str(note.body)) for note in notes]

    def test_notes_that_are_there_already_come_along(self):
        self.assertEqual(self.notes(), [("Dana Whitlock", "<p>The key is under the pot</p>")])
        self.assertEqual(self.task.message_ids.filtered(lambda note: note.message_type == "comment").author_id, self.dana.partner_id)

    def test_from_there(self):
        note = self.write_there("Mind the step", 1020, attachment_ids=[self.there.make("ir.attachment", name="step.jpg")])
        public = self.write_there("Dear customer", 1020, **{"subtype_id.internal": False})
        self.arrive("note", public)
        self.arrive("note", note)
        self.arrive("note", note)
        self.assertEqual(self.notes()[1:], [
            ("Alex Juniper", "<p>Mind the step</p><p>File, only on the other side: step.jpg</p>")], "once, and not what goes to customers")
        self.assertFalse(self.there.written())
        elsewhere = self.write_there("Secret", 1020)
        self.there.put("mail.message", elsewhere, res_id=self.make_there("Office", project_id=self.there.make("project.project", name="Office only")))
        self.assertEqual(self.arrive("note", elsewhere), ["No new note for a linked task"])

    def test_from_here(self):
        self.task.with_user(self.owen).sudo().message_post(body="Van is <full>", message_type="comment", subtype_xmlid="mail.mt_note")
        self.task.with_user(self.dana).message_post(body="Thanks", message_type="comment", subtype_xmlid="mail.mt_comment")
        self.run_queue()
        notes = [(row["author_id"], row["email_from"], row["body"]) for row in self.there.rows["mail.message"].values()][1:]
        self.assertEqual(notes, [
            (False, "Owen Pryce", "<p>Van is &lt;full&gt;</p>"), (1021, False, "<p>Thanks</p>")], "Dana has a login there, of Owen the name shows")
        for number in list(self.there.rows["mail.message"]):
            self.arrive("note", number)
        self.assertEqual((len(self.notes()), len(self.there.rows["mail.message"])), (3, 3), "nothing comes back as a second note")

    def test_a_note_waits_for_its_task(self):
        task = self.tasks.create({"name": "Buy labels", "project_id": self.task.project_id.id, "user_ids": []})
        task.with_user(self.dana).message_post(body="The big ones", message_type="comment", subtype_xmlid="mail.mt_note")
        self.jobs.search([("kind", "=", "task")]).unlink()
        self.run_queue(fine=False)
        job = self.jobs.search([("kind", "=", "note")])
        self.assertEqual((job.state, "waits for it" in job.result), ("waiting", True))
        self.jobs._add_work("out", "task", task.id)
        self.run_queue()
        self.run_again(job)
        self.assertEqual(job.state, "done")

    def test_the_comparison_finds_lost_notes(self):
        self.write_there("Never arrived", 1020)
        self.task.with_user(self.dana).with_context(from_bridge=True).message_post(body="Never sent", message_type="comment", subtype_xmlid="mail.mt_note")
        self.assertEqual(self.compare(), 2)
        self.run_queue()
        self.assertEqual((len(self.notes()), len(self.there.rows["mail.message"]), self.compare()), (3, 3, 0))

    def test_what_odoo_writes_itself_stays(self):
        self.task.with_user(self.dana).write({"priority": "1"})
        self.task.message_post(body="By the system")
        self.run_queue()
        self.assertEqual(len(self.there.rows["mail.message"]), 1)
