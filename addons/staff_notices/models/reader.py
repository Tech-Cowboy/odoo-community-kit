"""One line for every person and every wording: who has read what, and when. It also holds the key to the person's own small page."""
import re
import secrets

from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.orm.models import NO_ACCESS

from .words import pieces


class StaffNoticeReader(models.Model):
    _name = "staff.notice.reader"
    _inherit = "staff.notice.reach"
    _description = "Reader of a Notice"
    _order = "read_on desc nulls first, id"

    # Only for managers: its name is what stands on their sheet, and that can be a change nobody has been sent yet
    notice_id = fields.Many2one("staff.notice", "Notice", required=True, readonly=True, index=True, ondelete="cascade", groups="hr.group_hr_user")
    version_id = fields.Many2one("staff.notice.version", "Wording", required=True, readonly=True, index=True, ondelete="cascade")
    employee_id = fields.Many2one("hr.employee", "Who", required=True, readonly=True, index=True, ondelete="cascade")
    current = fields.Boolean("The wording that counts", default=True, readonly=True)
    changed = fields.Boolean("This changed", readonly=True)
    # Whoever has this key can read this notice, confirm it as this person, and end their texts. Nothing else. So nobody gets to see it, not even a manager.
    key = fields.Char(required=True, copy=False, index=True, groups=NO_ACCESS, default=lambda self: secrets.token_urlsafe(16))
    told_on = fields.Datetime("Told", readonly=True)
    reminders = fields.Integer("Reminders", readonly=True)
    read_on = fields.Datetime("Read", readonly=True)
    read_how = fields.Selection([("odoo", "In Odoo"), ("link", "With the link")], "How", readonly=True)
    read_as = fields.Char("With this login", readonly=True, groups="hr.group_hr_user")
    read_where = fields.Char("How they confirmed", compute="_compute_read_where", groups="hr.group_hr_user")
    link_sent = fields.Boolean("A link was sent to them", compute="_compute_read_where", groups="hr.group_hr_user")
    message_ids = fields.One2many("staff.notice.message", "reader_id", groups="hr.group_hr_user")
    # The words come through here, so that nobody needs a right to the notice itself, with its drafts and with everybody else's lines
    name = fields.Char(related="version_id.name")
    body = fields.Text(related="version_id.body")
    picture = fields.Image(related="version_id.picture")
    file = fields.Binary(related="version_id.file")
    number = fields.Integer(related="version_id.number")
    author = fields.Char("From", related="notice_id.author_id.name")
    since = fields.Datetime("Sent", compute="_compute_since", compute_sudo=True)
    until = fields.Datetime(related="notice_id.until")
    state = fields.Selection([("open", "Please read"), ("read", "Read"), ("old", "Old words"), ("over", "Over")], compute="_compute_state", compute_sudo=True)
    told_how = fields.Char("How they were told", compute="_compute_told", groups="hr.group_hr_user")
    trouble = fields.Char("Trouble", compute="_compute_told", groups="hr.group_hr_user")

    _one = models.UniqueIndex("(notice_id, employee_id) WHERE current")
    _once = models.UniqueIndex("(version_id, employee_id)")

    @api.depends("notice_id.start", "version_id.create_date")
    def _compute_since(self):
        for reader in self:
            reader.since = max(reader.notice_id.start or reader.version_id.create_date, reader.version_id.create_date)

    @api.depends("read_on", "current", "notice_id.state", "notice_id.start", "notice_id.until", "employee_id.active")
    def _compute_state(self):
        """Whoever has confirmed "We close at 4 PM" must not find that as "Read" next to the 3 PM that counts now."""
        for reader in self:
            reader.state = "old" if not reader.current else "read" if reader.read_on else "open" if reader._is_open() else "over"

    @api.depends("read_how", "read_as", "employee_id.user_id.login", "message_ids.state", "message_ids.address")
    def _compute_read_where(self):
        """For the manager: whether it was really this person. A link can be sent to an address that isn't theirs, and a login can be put
        behind somebody else's file. So the address and a strange login stand next to it, where everybody who manages people sees them."""
        lines = self.env["staff.notice.message"].sudo().search([
            ("reader_id.notice_id", "in", self.notice_id.ids), ("reader_id.employee_id", "in", self.employee_id.ids), ("address", "!=", False)], order="id")
        sent = lines.grouped(lambda line: (line.reader_id.notice_id, line.reader_id.employee_id))
        for reader in self:
            # A new wording keeps the old link, so the addresses of the earlier ones count as well
            messages = sent.get((reader.notice_id, reader.employee_id), lines.browse()).filtered(lambda line: line.version_id.number <= reader.number)
            reader.link_sent = bool(messages)
            if reader.read_how == "link":
                addresses = ", ".join(dict.fromkeys(messages.filtered(lambda line: line.state == "sent").mapped("address")))
                reader.read_where = _("With the link, sent to %s", addresses) if addresses else _("With the link")
            elif reader.read_how == "odoo":
                other = reader.read_as if reader.read_as != reader.employee_id.user_id.login else False
                reader.read_where = _("In Odoo, as %s", other) if other else _("In Odoo")
            else:
                reader.read_where = False

    @api.depends("message_ids.state", "message_ids.at", "notice_id.until", "employee_id.user_id.active", "employee_id.user_id.share")
    def _compute_told(self):
        """For the manager: by which ways it went to this person, and what didn't work."""
        zone = self._zone(self.env.user, self.env.company)
        for reader in self:
            ways, trouble = [], []
            last = {message.way: message for message in reader._messages()}
            if reader._is_in_odoo():
                ways.append(_("in Odoo"))
            for way, name in (("email", _("email")), ("text", _("text"))):
                if not (message := last.get(way)):
                    continue
                if message.state == "failed":
                    trouble.append(_("The %(way)s didn't get out: %(why)s", way=name, why=message.why))
                elif message._comes_too_late():
                    trouble.append(_("The text has to wait until %s, and the notice is over by then.", self._clock(message.at, zone)))
                elif message.state == "waiting" and message.at > fields.Datetime.now():
                    ways.append(_("text on %s", self._clock(message.at, zone)))
                elif message.state in ("waiting", "sent"):
                    ways.append(name)
                elif message.state == "practice":
                    ways.append(_("text (practice)"))
            if not ways and not trouble and not reader.read_on:
                trouble.append(_("Nothing reaches them. Tell them yourself."))
            told = ", ".join(ways)
            reader.told_how, reader.trouble = told[:1].upper() + told[1:], " ".join(trouble)

    def _messages(self):
        """The emails and texts to this person about this wording, the latest one of each way last."""
        return self.message_ids.filtered(lambda one: one.version_id == self.version_id).sorted("number")

    def _is_in_odoo(self):
        return bool(self._login_of(self.employee_id)) and self.notice_id.company_id.notice_bar

    def _was_told_after(self, moment):
        """Whether anything has reached them since. What didn't get out counts for nothing, and neither does what would come too late."""
        self.ensure_one()
        if not self.told_on or self.told_on <= moment:
            return False
        return self._is_in_odoo() or any(message._gets_there() for message in self._messages().filtered(lambda one: one.number == self.reminders))

    def _compute_display_name(self):
        for reader in self:
            reader.display_name = reader.name

    # ---- what still asks ----------------------------------------------------------------------------------------------------------------
    @api.model
    def _open(self):
        return Domain("current", "=", True) & Domain("read_on", "=", False) & Domain("employee_id.active", "=", True) & Domain("notice_id", "any", self.env["staff.notice"]._running())

    def _is_open(self):
        """Not over, not taken down, and the person still works here."""
        self.ensure_one()
        return self.current and self.employee_id.active and self.notice_id._is_running()

    @api.model
    def _find(self, key):
        """The line behind a link. When the notice is over, the link leads nowhere."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", key or ""):
            return self.browse()
        reader = self.sudo().search([("key", "=", key), ("current", "=", True)], limit=1)
        return reader if reader and reader._is_open() else self.browse()

    def _tell(self, again=False):
        """In Odoo at once. By email and as a text a moment later, in the background. Whom nothing reaches hasn't been told, and for whom this
        is the first word it is no reminder."""
        nobody = self.notice_id._ways(self.employee_id)[-1]
        for reader in self:
            again_now = again and (reader.told_on or reader._messages())
            reader.write({"told_on": reader.employee_id not in nobody and fields.Datetime.now(), "reminders": reader.reminders + 1 if again_now else 0})
        self.flush_recordset()  # first of all, as in _first_come: two managers who remind at the same moment send one reminder
        self.env["staff.notice.message"]._put(self)
        self.employee_id.user_id._bus_send("staff_notices.waiting", {})

    # ---- reading and confirming --------------------------------------------------------------------------------------------------------
    @api.model
    def waiting(self):
        """What this person still has to read, for the strip at the top. Of all their companies, whichever is chosen at the moment."""
        mine = self.sudo().search(self._open() & Domain("employee_id.user_id", "=", self.env.uid), order="id desc")
        zone = self._zone(self.env.user, self.env.company)
        return [{
            "id": reader.id, "number": reader.number, "title": reader.name, "pieces": pieces(reader.body), "author": reader.author or "",
            "since": self._clock(reader.since, zone), "until": self._clock(reader.until, zone), "changed": reader.changed, "reminder": bool(reader.reminders),
            "picture": reader.picture.checksum if reader.picture else False, "file": bool(reader.file),
        } for reader in mine if reader.notice_id.company_id.notice_bar]

    def confirm(self, seen):
        """"I've read this", pressed in Odoo. Only the login says who somebody is. seen: the number of the wording they had before them."""
        self.ensure_one()
        reader = self.sudo().exists()
        if not reader or reader.employee_id.user_id != self.env.user:
            raise AccessError(_("Only the person it was meant for can confirm a notice."))
        return reader._confirm(seen, "odoo", self.env.user.login)

    def action_confirm(self):
        """The same button on the page of a notice."""
        told = {
            "done": {"type": "success", "message": _("Thank you. It is noted that you have read this.")},
            "changed": {"type": "warning", "message": _("This notice was changed a moment ago. Please read it again.")},
            "over": {"type": "info", "message": _("This notice is over.")},
        }[self.confirm(self.env.context.get("seen"))]
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {**told, "next": {"type": "ir.actions.client", "tag": "soft_reload"}}}

    def _confirm(self, seen, how, login=False):
        """The one place where somebody confirms, and only for the words they had before them. Pressing twice counts once."""
        self.ensure_one()
        if self.read_on:
            return "done"
        if not self._is_open():
            return "over"
        if self.number != seen:
            return "changed"
        self.write({"read_on": fields.Datetime.now(), "read_how": how, "read_as": login})
        self.employee_id.user_id._bus_send("staff_notices.waiting", {})  # their other windows
        company = self.notice_id.company_id
        managers = self.env.ref("hr.group_hr_user").sudo().all_user_ids.filtered(lambda user: company in user.company_ids)
        managers._bus_send("staff_notices.read", {"notice": self.notice_id.id})
        return "done"

    # ---- the small page and the email --------------------------------------------------------------------------------------------------
    def _link(self):
        return f"{self.get_base_url()}/notice/{self.key}"

    def _subject(self, reminder):
        return _("Reminder: %s", self.name) if reminder else _("Changed: %s", self.name) if self.changed else self.name

    def _page_values(self):
        """What stands on the small page and in the email, and nothing more."""
        self.ensure_one()
        company, person = self.notice_id.company_id, self.employee_id
        zone = self._zone(person, company, self.notice_id.author_id)
        return {
            "reader": self, "company": company.name, "person": person.name, "author": self.author or "", "title": self.name, "pieces": pieces(self.body),
            "since": self._clock(self.since, zone), "until": self._clock(self.until, zone), "read_on": self._clock(self.read_on, zone), "link": self._link(),
            "texts": bool(self._number_of(person)),
        }

    def action_new_link(self):
        """If a link got into the wrong hands: the old one stops at once."""
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group("hr.group_hr_user"):
            raise AccessError(_("Only managers can do this."))
        rows = self.sudo().search([("notice_id", "=", self.notice_id.id), ("employee_id", "=", self.employee_id.id)])
        rows.write({"key": secrets.token_urlsafe(16)})
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {
            "type": "success", "message": _("The old link of %s doesn't work any more. The next reminder brings the new one.", self.employee_id.name)}}
