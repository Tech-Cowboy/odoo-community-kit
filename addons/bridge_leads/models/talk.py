"""The conversation at a lead.

A message has the same Message-Id on both sides. Before one is written anywhere, its id is looked up, so nothing arrives twice, and a
customer's answer finds its way back to the lead in Enterprise. An answer to a customer is only handed over: Enterprise sends it."""
from datetime import timedelta

from lxml import html
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import formataddr
from odoo.tools.misc import human_size

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

from .names import STAFF

TALK = ["comment", "email", "email_outgoing"]  # what people write. "Stage changed" and the like, each side says for itself
FILE = 10 * 1024 * 1024  # files up to this size travel
DAYS = 14  # how far back the comparison looks for messages that were missed


class Lead(models.Model):
    _inherit = "crm.lead"

    # ------------------------------------------------------------ something was written here
    def _message_post_after_hook(self, message):
        result = super()._message_post_after_hook(message)
        if message.message_type in TALK and not self.env.context.get("from_bridge") and self._bridge_travels():
            size = sum(message.sudo().attachment_ids.mapped("file_size"))
            if self._bridge_outside(message) and size > FILE:
                raise UserError(_("These files are too big to send: %(size)s. The limit is %(limit)s.", size=human_size(size), limit=human_size(FILE)))
            self.env["staff.bridge.job"].sudo()._add_work("out", "lead_message", message.id)
        return result

    def _partner_find_from_emails_single(self, emails, no_create=False, **kwargs):
        """Odoo leaves out a customer who has no contact yet if the person who writes may not make contacts: the answer would go to nobody,
        without a word. So at a lead that travels, the contact is made for them."""
        if no_create and not self.env.su and self._bridge_travels():
            return super(Lead, self.sudo())._partner_find_from_emails_single(emails, no_create=False, **kwargs).sudo(False)
        return super()._partner_find_from_emails_single(emails, no_create=no_create, **kwargs)

    @api.model
    def _bridge_outside(self, message):
        """The people outside of the company that a message is for. A note is for nobody outside, whoever is mentioned in it."""
        message = message.sudo()
        if not message.subtype_id or message.subtype_id.internal:
            return message.partner_ids.browse()
        return (message.partner_ids | message.partner_cc_ids).filtered("partner_share")

    def _notify_get_recipients(self, message, **kwargs):
        """Community never writes to the customer of a lead that travels, follower or not. Enterprise does, once."""
        recipients = super()._notify_get_recipients(message, **kwargs)
        if self and self._bridge_travels():
            recipients = [one for one in recipients if one["uid"] and not one["share"]]
        return recipients

    def _notify_thread_with_out_of_office(self, message, recipients_data, **kwargs):
        if self and self._bridge_travels():
            return self.env["mail.message"]  # an absence note would go to the customer as well
        return super()._notify_thread_with_out_of_office(message, recipients_data, **kwargs)

    @api.model
    def _bridge_clean(self, body, here=False):
        """A text for the other side. Links to records would lead to somebody else's there, and pictures need the whole address."""
        if not body:
            return Markup()
        settings = self.env["ir.config_parameter"].sudo()
        base = (settings.get_str("staff_bridge.public_url") or settings.get_str("web.base.url") if here else settings.get_str("staff_bridge.url")).rstrip("/")
        tree = html.fragment_fromstring(str(body), create_parent="div")
        for link in tree.xpath(".//a[@data-oe-model or starts-with(@href, '/odoo') or starts-with(@href, '#')]"):
            link.drop_tag()
        for name in ("src", "href"):
            for node in tree.xpath(f".//*[starts-with(@{name}, '/')]"):
                node.set(name, base + node.get(name))
        return Markup((tree.text or "").replace("<", "&lt;") + "".join(html.tostring(part, encoding="unicode") for part in tree))

    # ------------------------------------------------------------ Community -> Enterprise
    @api.model
    def _bridge_talk_out(self, number):
        there, message = self.env["staff.bridge.enterprise"], self.env["mail.message"].browse(number).exists()
        lead = self.browse(message.res_id if message.model == self._name else 0).exists()
        if not lead:
            return "Deleted in the meantime"
        if not lead.bridge_lead:
            self._bridge_out(lead.id)
        rows = there._ask("crm.lead", "read", ids=[lead.bridge_lead], fields=["company_id"]) if lead.bridge_lead else []
        if not rows:  # an answer must never look as if it was sent when it wasn't
            raise EnterpriseError(_("“%s” isn't in Enterprise, so nobody got this.", lead.name))
        if there._ask("mail.message", "search_count", domain=[("message_id", "=", message.message_id)]):
            return f"{lead.name}. Already there"

        outside, author = self._bridge_outside(message), message.author_id
        name, body = author.name or message.email_from or _("Somebody"), self._bridge_clean(message.body, here=True)
        [me] = there._ask("res.users", "read", ids=[there._me()], fields=["partner_id", "company_id", "email"])
        login = self._bridge_login_there(author.main_user_id._bridge_address())
        [person] = there._ask("res.users", "read", ids=[login], fields=["partner_id"]) if login else [me]
        files, left = lead._bridge_files_there(message.attachment_ids)
        if left:
            body += Markup("<p>%s</p>") % _("Files that stayed in Community: %s", ", ".join(left))
        values = {"message_type": "comment", "message_id": message.message_id, "attachment_ids": files, "body_is_html": True, "email_add_signature": False}
        if outside:
            company = (rows[0]["company_id"] or me["company_id"])[0]
            [company] = there._ask("res.company", "read", ids=[company], fields=["name", "email"])
            values.update(
                body=body + Markup("<div>--<br/>%s</div>") % (author.main_user_id.signature or name), subtype_xmlid="mail.mt_comment",
                partner_ids=[lead._bridge_customer_there(partner) for partner in outside],
                email_from=formataddr((f"{name} ({company['name']})", company["email"] or me["email"])), author_id=person["partner_id"][0])
        elif login:
            values.update(body=body, subtype_xmlid="mail.mt_note", author_id=person["partner_id"][0], date=fields.Datetime.to_string(message.date))
        else:  # no login there: the bridge user writes it down, with the name in front
            values.update(body=Markup("<p><b>%s:</b></p>") % name + body, subtype_xmlid="mail.mt_note", date=fields.Datetime.to_string(message.date))
        # Without this, the author would become a follower there, and get an email about everything that happens to this lead.
        there._ask("crm.lead", "message_post", ids=[lead.bridge_lead], context={"mail_post_autofollow_author_skip": True}, **values)
        return f"{lead.name}. " + (f"Answer handed over, for {', '.join(outside.mapped('email'))}" if outside else "Note written there")

    def _bridge_customer_there(self, partner):
        """The contact to write to. Answering somebody new makes one, like it does when the answer is written in Enterprise."""
        there, email = self.env["staff.bridge.enterprise"], partner.email_normalized
        if not email:
            raise EnterpriseError(_("%s has no email address, so nobody got this.", partner.name))
        found = there._ask("res.partner", "search", domain=[("email_normalized", "=", email)], limit=1)
        if not found:
            phone = self.phone if email == self.email_normalized else False
            found = there._ask("res.partner", "create", vals_list=[{"name": partner.name, "email": partner.email, "phone": phone}])
        return found[0]

    def _bridge_files_there(self, files):
        """Copy the files. If an earlier try broke off, they are there already."""
        there, numbers, left = self.env["staff.bridge.enterprise"], [], []
        for file in files:
            if file.file_size > FILE:
                left.append(f"{file.name} ({human_size(file.file_size)})")
                continue
            about = [("res_model", "=", self._name), ("res_id", "=", self.bridge_lead)]
            found = there._ask("ir.attachment", "search", domain=[*about, ("checksum", "=", file.checksum), ("name", "=", file.name)], limit=1)
            numbers += found or there._ask("ir.attachment", "create", vals_list=[{
                "name": file.name, "raw": file.raw.to_base64(), "res_model": self._name, "res_id": self.bridge_lead}])
        return numbers, left

    # ------------------------------------------------------------ Enterprise -> Community
    @api.model
    def _bridge_talk(self, domain):
        """What was written at leads in Enterprise."""
        there, about = self.env["staff.bridge.enterprise"], [("model", "=", self._name), ("message_type", "in", TALK)]
        names = ["message_id", "res_id", "message_type", "author_id", "email_from", "subject", "body", "date", "attachment_ids"]
        rows = there._ask("mail.message", "search_read", domain=[*about, *domain], fields=names, order="id")
        if not rows:
            return []
        same = [("id", "in", [row["id"] for row in rows])]
        notes = there._ask("mail.message", "search", domain=[*same, "|", ("subtype_id", "=", False), ("subtype_id.internal", "=", True)])
        outside = there._ask("mail.message", "search", domain=[*same, "|", ("author_id", "=", False), ("author_id.partner_share", "=", True)])
        return [{**row, "note": row["id"] in notes, "outside": row["id"] in outside} for row in rows]

    @api.model
    def _bridge_talk_in(self, number):
        rows = self._bridge_talk([("id", "=", number)])
        if not rows:
            return "Nothing that somebody wrote at a lead"
        lead = self.search([("bridge_lead", "=", rows[0]["res_id"])])
        if not lead:
            return self._bridge_in(rows[0]["res_id"])  # brings its conversation along
        count = lead._bridge_hear(rows, tell=True)
        return f"{lead.name}. " + ("Written down here" if count else "Already here")

    def _bridge_hear(self, rows, tell=False):
        """Write down here what was written there. No email goes out for it, except the notice below."""
        Message = self.env["mail.message"]
        known = Message.search([("message_id", "in", [row["message_id"] for row in rows])]).mapped("message_id")
        rows = [row for row in rows if row["message_id"] not in known]
        for row in rows:
            files, left = self._bridge_files_here(row["attachment_ids"])
            body = self._bridge_clean(row["body"])
            if left:
                body += Markup("<p>%s</p>") % _("Files that stayed in Enterprise: %s", ", ".join(left))
            author = self.env["mail.thread"]._partner_find_from_emails_single([row["email_from"]], no_create=True) if row["email_from"] else Message.author_id
            Message.create({
                "model": self._name, "res_id": self.id, "message_id": row["message_id"], "message_type": row["message_type"], "date": row["date"],
                "subtype_id": self.env.ref("mail.mt_note" if row["note"] else "mail.mt_comment").id, "subject": row["subject"], "body": body,
                "author_id": author.id, "email_from": row["email_from"] or (row["author_id"] or [0, _("Enterprise")])[1], "attachment_ids": [(6, 0, files.ids)],
            })
            if tell and row["outside"] and not row["note"]:
                self._bridge_notice(author.name or row["email_from"], body)
        return len(rows)

    def _bridge_notice(self, name, body):
        """The customer wrote. Whoever has this lead and has no login in Enterprise hears about it from here, the others from there."""
        theirs = ((self.bridge_agreed or {}).get("user_id") or [""])[0] or ""
        if self.user_id and theirs.startswith(STAFF):
            hint = _("Please answer at the lead in Odoo, not to this email.")
            self.message_notify(
                partner_ids=self.user_id.partner_id.ids, subject=_("%(who)s wrote about “%(lead)s”", who=name, lead=self.name),
                body=body + Markup("<p><i>%s</i></p>") % hint, email_from=self.env.company.email_formatted or None, force_send=False)
            self.env.ref("mail.ir_cron_mail_scheduler_action").sudo()._trigger()  # now, and not with the next hourly round

    def _bridge_files_here(self, numbers):
        there, files, left = self.env["staff.bridge.enterprise"], self.env["ir.attachment"], []
        for row in there._ask("ir.attachment", "read", ids=numbers, fields=["name", "mimetype", "file_size"]) if numbers else []:
            if row["file_size"] > FILE:
                left.append(f"{row['name']} ({human_size(row['file_size'])})")
                continue
            [content] = there._ask("ir.attachment", "read", ids=[row["id"]], fields=["raw"])
            files += files.create({"name": row["name"], "mimetype": row["mimetype"], "raw": content["raw"], "res_model": self._name, "res_id": self.id})
        return files, left

    @api.model
    def _bridge_missed(self, numbers):
        """Messages of the last days that never arrived here, for example because this server was off."""
        since = fields.Datetime.to_string(fields.Datetime.now() - timedelta(days=DAYS))
        about = [("model", "=", self._name), ("message_type", "in", TALK), ("res_id", "in", numbers), ("create_date", ">=", since)]
        rows = self.env["staff.bridge.enterprise"]._ask("mail.message", "search_read", domain=about, fields=["message_id"]) if numbers else []
        known = set(self.env["mail.message"].search([("message_id", "in", [row["message_id"] for row in rows])]).mapped("message_id"))
        return [row["id"] for row in rows if row["message_id"] not in known]
