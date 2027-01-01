"""Who hears what.

New: everybody in the team, and at once the managers when it can't wait. Given to somebody: that person. Fixed or not needed: whoever
reported it. Nobody hears about what they did themselves, nobody hears the same thing twice, and regular care makes no noise. Messages go
the way each person chose in their profile, by email or in Odoo. What was told to whom stays in the history of the repair."""
from markupsafe import Markup

from odoo import fields, models

from .request import CANT_WAIT, OPEN


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    told_ids = fields.Many2many("res.users", "easy_repairs_told_rel", string="Told", copy=False, readonly=True)

    def _tell(self, people, title, text=""):
        """One message to each of these people. Returns who really got one."""
        self.ensure_one()
        request = self.sudo()
        people = people.sudo().filtered(lambda user: user.active and not user.share) - self.env.user
        # Lists that are imported, and the next date of regular care, are no news.
        quiet = self.env.context.get("import_file") or self.env.context.get("easy_repairs_quiet")
        if not people or quiet or not self._switched_on("tell"):
            return people.browse()
        # A phone shows only the first words of a message, so they say what happened. What it is about stands in the subject.
        where = ", ".join(part for part in (request.equipment_id.name or request.about, request.equipment_id.place) if part)
        lines = [Markup("<b>%s.</b> %s") % (title, where or request.name), text]
        if request.reporter_id and request.reporter_id not in people | self.env.user:
            lines.append(self.env._("Reported by %s", request.reporter_id.name))
        elif request.guest:
            lines.append(self.env._("Reported by %s, without a login", request.guest))
        request.message_notify(
            partner_ids=people.partner_id.ids,
            subject=f"{title}: {request.name}",
            body=Markup("").join(Markup("<p>%s</p>") % line for line in lines if line),
            email_layout_xmlid="mail.mail_notification_layout",
        )
        request._message_log(body=self.env._("“%(title)s” told to %(names)s", title=title, names=", ".join(people.mapped("name"))))
        request.told_ids |= people
        return people

    def _team_or_managers(self):
        """A team without members would mean that nobody hears about it."""
        return self.sudo().maintenance_team_id.member_ids.filtered("active") or self._managers()

    def _tell_about_new(self):
        _ = self.env._
        for request in self.filtered(lambda request: request.state in OPEN):
            given = request.sudo().user_ids
            if request.maintenance_type == "preventive":
                request._tell(given, _("For you"))
            elif request.priority == CANT_WAIT:
                request._tell(given | request._team_or_managers() | request._managers(), _("Can't wait"))
            else:
                request._tell(given, _("For you"))
                request._tell(request._team_or_managers() - given, _("To repair"))

    def _what_people_know(self):
        return {request.id: (request.state in OPEN, request.priority == CANT_WAIT, request.user_ids, request.maintenance_team_id) for request in self.sudo()}

    def _tell_about_changes(self, before):
        _ = self.env._
        for request in self:
            was_open, was_urgent, had_it, team = before[request.id]
            is_open = request.state in OPEN
            reporter = request.sudo().reporter_id if request.maintenance_type != "preventive" else self.env["res.users"]
            if was_open and not is_open:
                request._tell(reporter, _("Fixed") if request.state == "done" else _("Not needed"), self.env.context.get("easy_repairs_why", ""))
            elif is_open and not was_open:
                request._tell(reporter, _("Open again"))
            if not is_open:
                continue
            new = request.sudo().user_ids - had_it
            if request.priority == CANT_WAIT and not was_urgent:
                request._tell(request.sudo().user_ids | request._team_or_managers() | request._managers(), _("Can't wait"))
                continue
            request._tell(new, _("For you"))
            if request.maintenance_team_id != team and request.maintenance_type != "preventive":
                request._tell(request._team_or_managers() - request.sudo().told_ids - new, _("To repair"))

    def _track_log_get_default_subtype(self, track_init_values):
        """A move to another column is only a note in the history. Odoo would write to everybody who follows, on top of our own message."""
        if "stage_id" in track_init_values and self._switched_on("tell"):
            return self.env.ref("mail.mt_note")
        return super()._track_log_get_default_subtype(track_init_values)

    def _get_access_action(self, access_uid=None, force_website=False):
        """Where the button in an email leads: whoever reported something sees it on the page for the phone, not in Odoo's form."""
        user = self.env["res.users"].browse(access_uid) if access_uid else self.env.user
        if not user.share and not force_website and not self.with_user(user).can_repair:
            return {"type": "ir.actions.act_url", "url": f"/odoo/easy-repairs?report={self.id}", "target": "self", "res_id": self.id}
        return super()._get_access_action(access_uid=access_uid, force_website=force_website)
