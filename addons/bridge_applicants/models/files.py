"""Resumes and other files of an applicant. Both sides keep a real copy, so here they open like any other file.
Only people who may see the applicant may see their files. That is Odoo's own rule, nothing here changes it."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

LIMIT = 20_000_000  # bytes. Bigger files stay where they are.
FILES = [("res_model", "=", "hr.applicant"), ("res_field", "=", False), ("type", "=", "binary"), ("file_size", "<=", LIMIT)]


class Attachment(models.Model):
    _name = "ir.attachment"
    _inherit = ["ir.attachment", "bridge.guard"]

    bridge_file = fields.Integer("File in Enterprise", copy=False, readonly=True, index="btree_not_null")
    bridge_from_there = fields.Boolean("Came from Enterprise", copy=False, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        files = super().create(vals_list)
        files._bridge_tell()
        return files

    def write(self, vals):
        result = super().write(vals)
        if vals.get("res_id"):  # a file in a message is uploaded first, and gets its place when the message is sent
            self._bridge_tell()
        return result

    def unlink(self):
        ours = [] if self.env.context.get("from_bridge") else self._bridge_on_applicants().filtered("bridge_file").mapped("bridge_file")
        result = super().unlink()
        for number in ours:
            self.env["staff.bridge.job"].sudo()._add_work("out", "applicant_file_gone", number)
        return result

    @api.ondelete(at_uninstall=False)
    def _keep_theirs(self):
        if not self.env.context.get("from_bridge") and any(file.bridge_from_there for file in self._bridge_on_applicants()):
            raise UserError(_("This file came from Enterprise. Delete it there, and it disappears here as well."))

    def _bridge_on_applicants(self):
        """Those that belong to an applicant. When the applicant is being deleted, there is nobody left to ask for."""
        files = self.sudo().filtered(lambda file: file.res_model == "hr.applicant" and file.res_id and not file.res_field)
        there = set(self.env["hr.applicant"].sudo().browse(files.mapped("res_id")).exists().ids) if files else set()
        return files.filtered(lambda file: file.res_id in there)

    def _bridge_tell(self):
        """A new file on an applicant goes along with them."""
        if not self.env.context.get("from_bridge") and (files := self._bridge_on_applicants()):
            self.env["hr.applicant"].browse(files.mapped("res_id"))._bridge_tell()

    def _bridge_files_out(self, number):
        """Give Enterprise a copy of these, for its applicant with this number."""
        ask = self.env["staff.bridge.enterprise"]._ask
        for file in self.filtered(lambda file: not file.bridge_file):
            # If an earlier try broke off halfway, the file is there already.
            same = ask("ir.attachment", "search", domain=[*FILES, ("res_id", "=", number), ("checksum", "=", file.checksum)], limit=1)
            values = {"name": file.name, "raw": file.raw.to_base64(), "res_model": "hr.applicant", "res_id": number}
            file.bridge_file = (same or ask("ir.attachment", "create", vals_list=[values]))[0]


class Applicant(models.Model):
    _inherit = "hr.applicant"

    def _bridge_files(self):
        return self.env["ir.attachment"].search([*FILES, ("res_id", "in", self.ids)])

    def _bridge_files_in(self):
        """Copy the files that are new there, and let go of those that were deleted there. Returns how many are new."""
        ask, ours = self.env["staff.bridge.enterprise"]._ask, self._bridge_files()
        rows = ask("ir.attachment", "search_read", domain=[*FILES, ("res_id", "=", self.bridge_number)], fields=["name", "checksum"], order="id")
        ours.filtered(lambda file: file.bridge_file and file.bridge_file not in [row["id"] for row in rows]).unlink()
        ours, new = ours.exists(), self.env["ir.attachment"]
        for row in rows:
            if row["id"] in ours.mapped("bridge_file"):
                continue
            twin = ours.filtered(lambda file: not file.bridge_file and file.checksum == row["checksum"])[:1]
            if twin:  # one that we sent, and the number got lost on the way
                twin.bridge_file = row["id"]
                continue
            [content] = ask("ir.attachment", "read", ids=[row["id"]], fields=["raw"])
            # Strangers send these. A web page among them must not run as one here, so it becomes plain text.
            new += new.with_context(attachments_mime_plainxml=True).create({
                "name": row["name"], "raw": content["raw"] and content["raw"]["content"], "res_model": "hr.applicant", "res_id": self.id,
                "bridge_file": row["id"], "bridge_from_there": True})
        self._message_set_main_attachment_id(new)  # what the form shows next to the applicant
        return len(new)
