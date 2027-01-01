"""What the page reads and sends: one half is for everybody and their phone, the other half for whoever repairs.

A normal employee has no rights to change repairs, and no way to read what others reported. So the first half looks things up with the
rights of the system, but only what is written out here, and only about the person who asks."""
import base64
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import html2plaintext, plaintext2html
from odoo.tools.image import ImageProcess, image_process

from .request import CANT_WAIT, OPEN

MINE_SHOWN = 20
DONE_FOR_DAYS = 7


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    # ---- for everybody: report something -------------------------------------------------------------------------------------------------

    @api.model
    def _only_employees(self):
        if not self.env.user._is_internal():  # customers can have a login too
            raise AccessError(self.env._("Only people who work here can report repairs."))

    @api.model
    def easy_page(self, thing=False):
        """What the page needs when it opens. "thing" is the machine whose label was scanned."""
        self._only_employees()
        mine = self.sudo().search([("reporter_id", "=", self.env.uid), ("maintenance_type", "!=", "preventive")], limit=MINE_SHOWN)
        return {
            "repairs": self._repairs_something(),
            "thing": self._thing_scanned(thing) if thing else False,
            "mine": [request._for_reporter() for request in mine],
        }

    @api.model
    def _repairs_something(self):
        user = self.env.user
        return user.has_group("maintenance.group_equipment_manager") or bool(self.env["maintenance.team"].sudo().search_count([("member_ids", "in", user.id)], limit=1))

    @api.model
    def _things(self):
        """Machines of all companies this person works for. A label hangs where it hangs, whatever is ticked at the top of the screen.

        No sudo: what belongs to other companies, or was taken off the list, is not found."""
        return self.env["maintenance.equipment"].with_context(allowed_company_ids=self.env.user._get_company_ids())

    @api.model
    def _thing_scanned(self, thing):
        found = self._things().search([("id", "=", thing)])
        return found._for_page(reported=True) if found else {"id": False}

    @api.model
    def easy_things(self, text=""):
        """Machines to choose from, by name, place, model or serial number."""
        names = ("name", "place", "model", "serial_no", "category_id.name")
        domain = Domain.AND(Domain.OR(Domain(name, "ilike", word) for name in names) for word in (text or "").split())
        return [thing._for_page() for thing in self._things().search(domain, order="name", limit=8)]

    @api.model
    def easy_thing(self, thing):
        return self._thing_scanned(thing)

    @api.model
    def easy_report(self, text, thing=False, about="", urgent=False, photo=False):
        """Report something. Goes to the team that looks after this machine, in the company it belongs to."""
        self._only_employees()
        text = (text or "").strip()
        if not text:
            raise UserError(self.env._("Please write what is wrong."))
        equipment = self._things().search([("id", "=", thing)])
        picture = self._photo_or_nothing(photo)
        report = self.sudo()._report(text, equipment, equipment.company_id or self.env.company, "" if equipment else (about or "").strip(), urgent, picture, {"reporter_id": self.env.uid})
        return {**report._for_reporter(), "photo_lost": bool(photo) and not picture}

    @api.model
    def _report(self, text, equipment, company, about, urgent, picture, who):
        """The one place where a report is written, or added to one that was sent a moment ago. who: the person, with or without a login."""
        name, _line, more = text.strip().partition("\n")
        if again := self._sent_before(name, equipment, about, picture, who):
            again._add_what_is_new(more, urgent, picture)
            return again
        return self.create({
            "name": name,
            "description": plaintext2html(more.strip()) if more.strip() else False,
            "equipment_id": equipment.id,
            "about": about,
            "company_id": company.id,
            "maintenance_team_id": (equipment.maintenance_team_id or self._first_team(company)).id,
            "priority": CANT_WAIT if urgent else "0",
            "photo": picture,
            **who,
            **({name: False for name in ("owner_user_id", "employee_id") if name in self._fields} if who.get("guest") else {}),
            # Odoo writes the present moment here, as if somebody had planned it for right now.
            "schedule_date": False,
            "schedule_end": False,
        })

    @api.model
    def _sent_before(self, name, equipment, about, photo, who):
        """With a bad connection the answer may get lost, and people press "Send" again. So the same words within ten minutes are the same report.

        With another photo they aren't: two carts can have a flat wheel."""
        reports = self.search([
            *((field, "=", value) for field, value in who.items()), ("name", "=", name), ("equipment_id", "=", equipment.id), ("about", "=", about or False),
            ("state", "in", OPEN), ("create_date", ">", fields.Datetime.now() - timedelta(minutes=10)),
        ])
        return reports.filtered(lambda report: not photo or not report.photo or report._is_photo(photo))[:1]

    def _is_photo(self, photo):
        """Odoo makes a large picture smaller before it keeps it. This one goes through the same before it's compared."""
        field = self._fields["photo"]
        return self.photo.content == image_process(base64.b64decode(photo), (field.max_width, field.max_height), verify_resolution=True)

    def _add_what_is_new(self, more, urgent, photo):
        """Sent again, but now it can't wait, or there is a photo, or they wrote more. The very same changes nothing, and nobody hears about it twice."""
        known, said = (html2plaintext(text or "", include_references=False).splitlines() for text in (self.description, plaintext2html(more)))
        added = "\n".join(line for line in said if line and line not in known)
        new = {
            **({"priority": CANT_WAIT} if urgent and self.priority != CANT_WAIT else {}),
            **({"photo": photo} if photo and not self.photo else {}),
            **({"description": (self.description or "") + plaintext2html(added)} if added else {}),
        }
        if new:
            self.write(new)

    @api.model
    def _photo_or_nothing(self, photo):
        """A picture that can't be read must not keep anybody from reporting that something is broken.

        Drawings (SVG) can hold programs, and Odoo takes them from admins only. Here everybody sends pictures, so they are left out too."""
        try:
            return photo if photo and ImageProcess(base64.b64decode(photo)).image else False
        except (UserError, ValueError):
            return False

    @api.model
    def _first_team(self, company):
        """For what no team looks after: the first team of this company, or one that belongs to no company. Never the team of another company.

        Odoo only makes a team for the first company. In every other one the first report makes it, and as it has no members, the managers hear."""
        teams = self.env["maintenance.team"].with_context(mail_create_nosubscribe=True)
        return (teams.search([("company_id", "=", company.id)], limit=1) or teams.search([("company_id", "=", False)], limit=1)
                or teams.create({"name": self.env._("Repairs"), "company_id": company.id}))

    def _for_reporter(self):
        self.ensure_one()
        return {
            "id": self.id, "name": self.name, "thing": self.equipment_id.name or self.about or "", "place": self.equipment_id.place or "",
            "photo": bool(self.photo_small), "version": self.write_date.timestamp(), "thing_photo": self.equipment_id.id if self.equipment_id.photo_small else False,
            "urgent": self.priority == CANT_WAIT, "state": "open" if self.state in OPEN else self.state,
            "who": self.user_ids.mapped("name"), "told": (self.told_ids - self.reporter_id).mapped("name"),
            "reported": fields.Datetime.to_string(self.create_date),
            "planned": fields.Datetime.to_string(self._planned()), "closed": fields.Date.to_string(self.close_date),
        }

    # ---- for whoever repairs: the board ----------------------------------------------------------------------------------------------------

    @api.model
    def easy_board(self):
        """All that is open and what was closed lately, with the rights of whoever asks."""
        mine = Domain("maintenance_team_id.member_ids", "in", self.env.uid) | Domain("user_ids", "in", self.env.uid)
        if self.env.user.has_group("maintenance.group_equipment_manager"):
            mine = Domain.TRUE
        lately = fields.Datetime.now() - timedelta(days=DONE_FOR_DAYS)
        requests = self.search(mine & Domain("state", "in", OPEN), order="create_date desc, id desc")
        closed = self.search(mine & Domain("state", "not in", OPEN) & Domain("write_date", ">=", lately), order="write_date desc, id desc", limit=30)
        return {"cards": [request._for_board() for request in requests | closed], "teams": len(requests.maintenance_team_id)}

    def _for_board(self):
        self.ensure_one()
        request = self.sudo()
        return {
            **request._for_reporter(),
            "care": request.maintenance_type == "preventive", "rhythm": request.rhythm or "",
            "reporter": self.env._("%s, without a login", request.guest) if request.guest else request.reporter_id.name or "",
            "hears": bool(request.reporter_id) and request.reporter_id != self.env.user, "team": request.maintenance_team_id.name or "",
            "mine": self.env.user in request.user_ids, "more": bool(request.description or request.instruction_text),
            "told": request.told_ids.mapped("name"),
        }

    def _planned(self):
        """Nothing when nobody planned it: Odoo's own form fills in the moment in which the request was written."""
        by_itself = self.schedule_date and abs(self.schedule_date - self.create_date) < timedelta(minutes=2)
        return False if by_itself and self.maintenance_type != "preventive" else self.schedule_date
