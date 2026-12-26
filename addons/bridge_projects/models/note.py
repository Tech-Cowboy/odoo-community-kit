"""Notes at a task go both ways. They keep the same message id on both sides, so none of them shows up twice.

From here, everything somebody of ours writes at a task goes over, as an internal note: customers hear from Enterprise only. From there, only
internal notes come here ("Log note"), not what was written to customers. Nobody gets an email about any of it."""
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models

from .meet import tidy

NOTES = [("model", "=", "project.task"), ("message_type", "=", "comment"), ("subtype_id.internal", "=", True)]
FIELDS = ["res_id", "body", "author_id", "email_from", "date", "message_id", "attachment_ids"]
DAYS = 7  # how far back the comparison looks
MOST = 500  # notes that come along with one portion of a project that was just linked
QUIET = {"mail_post_autofollow_author_skip": True}  # writing a note makes nobody a follower


class ProjectTask(models.Model):
    _inherit = "project.task"

    def _message_post_after_hook(self, message):
        result = super()._message_post_after_hook(message)
        task = self.sudo()
        if message.message_type == "comment" and not self.env.context.get("from_bridge") and task.project_id.bridge_linked and task._bridge_ours_wrote(message):
            self.env["staff.bridge.job"].sudo()._add_work("out", "note", message.id)
        return result

    @api.model
    def _bridge_ours_wrote(self, message):
        """The login of somebody who works here, if that is who wrote it."""
        return message.sudo().author_id.with_context(active_test=False).user_ids.filtered(lambda user: not user.share)[:1]

    # ------------------------------------------------------------ the two directions
    @api.model
    def _bridge_note_out(self, number):
        message = self.env["mail.message"].browse(number).exists()
        task = self.browse(message.res_id).exists() if message else self
        if not task.project_id.bridge_linked:
            return "Not at a linked task. Nothing to do"
        if not task.bridge_number:
            raise ValueError(f"{task.name} is not in Enterprise yet. The note waits for it.")
        if self._bridge_ask("search", "mail.message", domain=[("message_id", "=", message.message_id)]):
            return f"{task.name}. The note is there already"
        user = self._bridge_ours_wrote(message)
        there = user.bridge_user and self._bridge_ask("read", "res.users", ids=[user.bridge_user], fields=["partner_id"])
        # Whoever has a login there is the author there. Of the others only the name shows, without a picture.
        author = {"author_id": there[0]["partner_id"][0]} if there else {"author_id": False, "email_from": message.author_id.name}
        address = self.env["ir.config_parameter"].sudo().get_str("staff_bridge.public_url")
        self._bridge_ask(
            "message_post", ids=[task.bridge_number], body=self._bridge_body(message.body, message.attachment_ids.mapped("name"), address), body_is_html=True,
            message_type="comment", subtype_xmlid="mail.mt_note", message_id=message.message_id, date=str(message.date), context=QUIET, **author)
        return f"{task.name}. Note sent"

    @api.model
    def _bridge_note_in(self, number):
        return self._bridge_note_take(self._bridge_ask("search_read", "mail.message", domain=[("id", "=", number), *NOTES], fields=FIELDS))

    @api.model
    def _bridge_note_take(self, rows):
        """Add notes of Enterprise that we don't have yet."""
        tasks = {task.bridge_number: task for task in self._bridge_find([row["res_id"] for row in rows]) if task.project_id.bridge_linked}
        known = set(self.env["mail.message"].search([("message_id", "in", [row["message_id"] for row in rows])]).mapped("message_id"))
        news = [row for row in rows if row["res_id"] in tasks and row["message_id"] not in known]
        if not news:
            return "No new note for a linked task"
        users = {}
        authors = sorted({row["author_id"][0] for row in news if row["author_id"]})
        if authors:
            people, _crew = self.env["res.users"]._bridge_people()
            there = self._bridge_ask("search_read", "res.users", domain=[("partner_id", "in", authors)], fields=["partner_id"], context={"active_test": False})
            users = {row["partner_id"][0]: people[row["id"]].partner_id.id for row in there if row["id"] in people}
        files = {file for row in news for file in row["attachment_ids"]}
        files = {row["id"]: row["name"] for row in self._bridge_ask(
            "search_read", "ir.attachment", domain=[("id", "in", sorted(files))], fields=["name"])} if files else {}
        address = self.env["staff.bridge.enterprise"]._setting("url")
        for row in sorted(news, key=lambda row: row["id"]):
            author = users.get(row["author_id"] and row["author_id"][0])
            name = row["author_id"][1] if row["author_id"] else row["email_from"] or _("Enterprise")
            tasks[row["res_id"]].with_context(**QUIET).message_post(
                body=Markup(self._bridge_body(row["body"], [files[file] for file in row["attachment_ids"] if file in files], address)),
                message_type="comment", subtype_xmlid="mail.mt_note", message_id=row["message_id"], date=row["date"],
                **({"author_id": author} if author else {"author_id": False, "email_from": name}))
        return f"{', '.join(sorted({tasks[row['res_id']].name for row in news}))}. {len(news)} added"

    @api.model
    def _bridge_body(self, body, files, address):
        """The text of a note. A file stays where it is, but its name goes along, so that nobody wonders."""
        text = Markup(tidy(body, address))
        for name in files:
            text += Markup("<p>%s</p>") % (_("File, only on the other side: %s", name))
        return str(text)

    @api.model
    def _bridge_fetch_notes(self, tasks):
        """The notes that are there already at tasks of a project that was just linked."""
        numbers = tasks.mapped("bridge_number")
        rows = self._bridge_ask(
            "search_read", "mail.message", domain=[("res_id", "in", numbers), *NOTES], fields=FIELDS, limit=MOST, order="id desc") if numbers else []
        self._bridge_note_take(rows)

    @api.model
    def _bridge_compare_notes(self):
        """Notes of the last days that only one side has."""
        jobs, since = self.env["staff.bridge.job"], fields.Datetime.now() - timedelta(days=DAYS)
        there = {row["message_id"]: row for row in self._bridge_ask(
            "search_read", "mail.message", domain=[("date", ">=", str(since)), *NOTES], fields=["message_id", "res_id"])}
        here = self.env["mail.message"].search([("model", "=", "project.task"), ("message_type", "=", "comment"), ("date", ">=", since)])
        linked = self.with_context(active_test=False).search([
            ("id", "in", here.mapped("res_id")), ("project_id.bridge_linked", "=", True), ("bridge_number", ">", 0)]).ids
        known = set(self.env["mail.message"].search([("message_id", "in", list(there))]).mapped("message_id"))
        ours = set(self._bridge_find([row["res_id"] for row in there.values()]).filtered("project_id.bridge_linked").mapped("bridge_number"))
        into = [row["id"] for message, row in there.items() if message not in known and row["res_id"] in ours]
        out = [message.id for message in here if message.res_id in linked and message.message_id not in there and self._bridge_ours_wrote(message)]
        for direction, numbers in (("in", into), ("out", out)):
            for number in numbers:
                jobs._add_work(direction, "note", number, once=True)
        return len(into) + len(out)
