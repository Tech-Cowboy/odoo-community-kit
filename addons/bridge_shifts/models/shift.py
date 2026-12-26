"""Shifts, both ways.

Enterprise plans what is needed: a role, a time and a note, as an open shift with nobody on it. It shows up here, and people are put on
it here. What goes back is their names, as text at the start of the note: "[Owen Pryce, 1 open] Water everything". No employee is put on
the shift over there. Shifts made here are entered over there in the same way."""
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.sql import escape_like_value

SHARED = ["name", "note", "start", "stop"]  # what travels, besides the names
AHEAD = 60  # days that the comparison looks ahead
MANY = 20  # shifts missing at once: more than anybody takes out by hand
BRACKETS = str.maketrans("[]", "()")


class StaffShift(models.Model):
    _name = "staff.shift"
    _inherit = "bridge.guard"
    _description = "Shift"
    _order = "start, id"

    name = fields.Char("Role", required=True)
    note = fields.Char()
    start = fields.Datetime(required=True)
    stop = fields.Datetime("End", required=True)
    needed = fields.Integer("People needed", default=1, required=True)
    # Without the bypass, a shift would look to staff as if nobody was on it: only HR may read employee records.
    employee_ids = fields.Many2many("hr.employee", string="On this shift", bypass_search_access=True)
    taken_ids = fields.Many2many("hr.employee", "staff_shift_taken_rel", copy=False, readonly=True, bypass_search_access=True)  # who signed up themselves
    open_spots = fields.Integer(compute="_compute_open_spots", store=True)
    is_open = fields.Boolean("Staff may sign up")
    planned = fields.Boolean("Planned in Enterprise", readonly=True, copy=False)
    can_take = fields.Boolean(compute="_compute_mine")
    can_drop = fields.Boolean(compute="_compute_mine")
    color = fields.Integer(compute="_compute_color")

    bridge_slot = fields.Integer("Shift in Enterprise", copy=False, readonly=True, index=True)
    bridge_agreed = fields.Json(copy=False, groups="hr.group_hr_user")  # what both sides last agreed on
    bridge_who = fields.Char(copy=False, groups="hr.group_hr_user")  # the names that stand over there

    _times = models.Constraint("CHECK (stop > start)", "A shift has to end after it starts.")
    _people = models.Constraint("CHECK (needed > 0)", "A shift needs at least one person.")
    _slot_once = models.UniqueIndex("(bridge_slot) WHERE bridge_slot > 0")

    def _who_counts(self):
        """Who is on it. Whoever has left the company stays on the shifts of the past, and doesn't count any more on those ahead."""
        people = self.with_context(active_test=False).employee_ids
        return people if self.start and self.start <= fields.Datetime.now() else people.filtered("active")

    @api.depends("needed", "employee_ids.active")
    def _compute_open_spots(self):
        for shift in self:
            shift.open_spots = max(shift.needed - len(shift._who_counts()), 0)

    @api.depends("name")
    def _compute_color(self):
        for shift in self:
            shift.color = sum(map(ord, (shift.name or "").lower())) % 11 + 1

    @api.depends("name", "employee_ids.name", "employee_ids.active", "open_spots")
    def _compute_display_name(self):
        for shift in self:
            shift.display_name = f"{shift.name or ''}: {shift.sudo()._who() or 'nobody yet'}"

    @api.depends("employee_ids.active", "taken_ids", "is_open", "open_spots", "start")
    @api.depends_context("uid")
    def _compute_mine(self):
        me, now = self.env.user.sudo().employee_id, fields.Datetime.now()
        for shift in self:
            ahead, on_it = bool(me and shift.start and shift.start > now), me in shift.sudo().employee_ids
            shift.can_take = ahead and shift.is_open and shift.open_spots > 0 and not on_it
            shift.can_drop = ahead and on_it and me in shift.sudo().taken_ids

    @api.constrains("employee_ids", "needed")
    def _check_spots(self):
        for shift in self:
            if len(shift._who_counts()) > shift.needed:
                raise ValidationError(f"{shift.name} is full. Raise “People needed” first.")

    # ------------------------------------------------------------ what staff do themselves
    def _mine(self, allowed):
        """Two people taking the last spot, or the bridge sending it right now: the database lets one through, and Odoo asks again for the other."""
        self.ensure_one()
        if not self[allowed]:
            raise UserError("This shift can't be changed any more. Ask your manager.")
        return self.env.user.sudo().employee_id

    def action_take(self):
        me = self._mine("can_take")
        self.sudo().write({"employee_ids": [(4, me.id)], "taken_ids": [(4, me.id)]})

    def action_drop(self):
        me = self._mine("can_drop")
        self.sudo().write({"employee_ids": [(3, me.id)], "taken_ids": [(3, me.id)]})

    # ------------------------------------------------------------ something changed here: tell Enterprise
    @api.model_create_multi
    def create(self, vals_list):
        shifts = super().create(vals_list)
        if not self.env.context.get("from_bridge"):
            shifts._bridge_tell()
        return shifts

    def write(self, vals):
        result = super().write(vals)
        if not self.env.context.get("from_bridge") and {*SHARED, "employee_ids", "needed"} & set(vals):
            self._bridge_tell()
        return result

    def unlink(self):
        ours = [] if self.env.context.get("from_bridge") else self.filtered("bridge_slot").mapped("bridge_slot")
        result = super().unlink()
        for slot in ours:
            self.env["staff.bridge.job"].sudo()._add_work("out", "shift_gone", slot)
        return result

    @api.ondelete(at_uninstall=False)
    def _keep_planned(self):
        if not self.env.context.get("from_bridge") and any(shift.planned for shift in self):
            raise UserError("This shift was planned in Enterprise. Delete it there, and it disappears here as well.")

    def _bridge_tell(self):
        for shift in self:
            self.env["staff.bridge.job"].sudo()._add_work("out", "shift", shift.id)

    # ------------------------------------------------------------ how a shift looks over there
    def _who(self):
        """The names, and how many are still missing if somebody is on it. Square brackets are ours, so nobody has them in their name."""
        names = [name.translate(BRACKETS) for name in self._who_counts().sorted("name").mapped("name")]
        return ", ".join(names + ([f"{self.open_spots} open"] if names and self.open_spots else []))

    def _ours(self):
        return {"name": self.name, "note": self.note or "", "start": str(self.start), "stop": str(self.stop)}

    def _split(self, text):
        """What the bridge has put at the start of a note over there, and the note. Words in brackets that somebody wrote there are a note."""
        text = (text or "").strip()
        who, note = re.fullmatch(r"(?:\[([^\]]*)\])?\s*(.*)", text, re.S).groups()
        ours, agreed = self.bridge_who, (self.bridge_agreed or {}).get("note") or ""
        if who is None or who != ours and agreed.startswith(f"[{who}]"):
            return "", text
        if not ours:  # nobody is on it. But when a week is copied over there, the names of the old shifts are copied as well.
            names = set(re.sub(r", \d+ open$", "", who).split(", "))
            if not names <= set(self.env["hr.employee"].sudo().with_context(active_test=False).search([("name", "in", [*names])]).mapped("name")):
                return "", text
        return who, note  # also if somebody has typed over the names: they are put back

    @api.model
    def _slots(self, domain):
        """Shifts of Enterprise, in our own words."""
        names = ["name", "start_datetime", "end_datetime", "role_id", "resource_ids", "state", "create_uid"]
        found, rows = [], self.env["staff.bridge.enterprise"]._ask("planning.slot", "search_read", domain=domain, fields=names)
        here = {shift.bridge_slot: shift for shift in self.search([("bridge_slot", "in", [row["id"] for row in rows])])}
        for row in rows:
            who, note = here.get(row["id"], self.browse())._split(row["name"])
            found.append({
                "slot": row["id"],
                "for_us": row["state"] == "2_published" and not row["resource_ids"],  # published, and nobody there does it
                "made_by": row["create_uid"][0],
                "who": who,
                "values": {"name": row["role_id"][1] if row["role_id"] else "Shift", "note": note, "start": row["start_datetime"], "stop": row["end_datetime"]},
            })
        return found

    @api.model
    def _role(self, name):
        there = self.env["staff.bridge.enterprise"]
        found = there._ask("planning.role", "search", domain=[("name", "=ilike", escape_like_value(name))], limit=1)
        return (found or there._ask("planning.role", "create", vals_list=[{"name": name}]))[0]

    # ------------------------------------------------------------ the two directions
    @api.model
    def _bridge_in(self, slot):
        """Enterprise -> Community."""
        rows, shift = self._slots([("id", "=", slot)]), self.search([("bridge_slot", "=", slot)])
        if not rows or not rows[0]["for_us"]:
            if not shift:
                return "Not an open, published shift. Nothing to do"
            gone = shift.display_name
            shift.unlink()
            return f"{gone}. Removed"
        theirs = rows[0]["values"]
        if not shift:
            mine = rows[0]["made_by"] == self.env["staff.bridge.enterprise"]._me()
            if mine and (why := self._bridge_why_not_here(slot, theirs)):
                return why
            shift = self.create({**theirs, "planned": not mine, "bridge_slot": slot, "bridge_agreed": theirs, "bridge_who": rows[0]["who"]})
            return f"{shift.display_name}. Added"

        # Take over what changed there, unless it was also changed here. Then ours wins.
        agreed, ours = shift.bridge_agreed or {}, shift._ours()
        news = {name: value for name, value in theirs.items() if value != agreed.get(name) and ours[name] in (agreed.get(name), value)}
        shift.write({**news, "bridge_agreed": {**agreed, **news}})
        if rows[0]["who"] != shift._who():
            shift._bridge_tell()  # somebody typed over the names
        return f"{shift.display_name}. " + (", ".join(news) or "No change")

    @api.model
    def _bridge_why_not_here(self, slot, values):
        """The bridge made this one over there, so it was here once. Nothing to say means: somebody in Enterprise did it for a while, and gave it
        back. Then it is open again, and belongs here."""
        if self.env["staff.bridge.job"].search_count([("kind", "=", "shift_gone"), ("number", "=", slot)], limit=1):
            return "Deleted here, nothing to do"
        new = self.search([("bridge_slot", "in", (0, False)), ("start", "=", values["start"]), ("stop", "=", values["stop"])])
        return "Made here, its number is still on the way" if values["name"].lower() in (one.name.lower() for one in new) else None

    @api.model
    def _bridge_out(self, number):
        """Community -> Enterprise. Only what changed, and the names as text."""
        there, shift = self.env["staff.bridge.enterprise"], self.browse(number).exists()
        if not shift:
            return "Deleted in the meantime"
        ours, who, agreed = shift._ours(), shift._who(), shift.bridge_agreed or {}
        news = {name: value for name, value in ours.items() if value != agreed.get(name)}
        if not shift.bridge_slot:
            if shift.stop < fields.Datetime.now():
                return "Already over, stays here"
            # If an earlier try broke off halfway, the shift is there already. Then only its number is missing. One that is still waiting to be
            # deleted there is another one: somebody deleted a shift here, and added the same one again.
            leaving = self.env["staff.bridge.job"].search([("kind", "=", "shift_gone"), ("state", "!=", "done")])
            known = self.search([("bridge_slot", ">", 0)]).mapped("bridge_slot") + leaving.mapped("number")
            role = self._role(shift.name)
            same = [("start_datetime", "=", ours["start"]), ("end_datetime", "=", ours["stop"]), ("role_id", "=", role), ("create_uid", "=", there._me()), ("id", "not in", known)]
            values = {"role_id": role, "start_datetime": ours["start"], "end_datetime": ours["stop"], "name": self._text(who, ours["note"]), "state": "2_published", "resource_ids": []}
            shift.bridge_slot = (there._ask("planning.slot", "search", domain=same, limit=1) or there._ask("planning.slot", "create", vals_list=[values]))[0]
            shift.write({"bridge_agreed": ours, "bridge_who": who})
            return f"{shift.display_name}. Entered there"
        rows = self._slots([("id", "=", shift.bridge_slot)])
        if not rows or not rows[0]["for_us"]:
            self.env["staff.bridge.job"]._add_work("in", "shift", shift.bridge_slot)
            return f"{shift.display_name}. Changed there, looking again"
        now = {**rows[0]["values"], **news}
        values = {theirs: news[name] for name, theirs in (("start", "start_datetime"), ("stop", "end_datetime")) if name in news}
        if "name" in news:
            values["role_id"] = self._role(shift.name)
        if who != rows[0]["who"] or "note" in news:
            values["name"] = self._text(who, now["note"])
        if values:
            there._ask("planning.slot", "write", ids=[shift.bridge_slot], vals=values)
        shift.write({"bridge_agreed": {**agreed, **news}, "bridge_who": who})
        sent = [*news, *(["names"] if who != rows[0]["who"] else [])]
        return f"{shift.display_name}. " + (", ".join(sent) + " sent" if sent else "No change")

    @api.model
    def _text(self, who, note):
        return f"[{who}] {note}".strip() if who else note

    @api.model
    def _bridge_delete_there(self, slot):
        """Only what the bridge itself made there."""
        there = self.env["staff.bridge.enterprise"]
        ours = there._ask("planning.slot", "search", domain=[("id", "=", slot), ("create_uid", "=", there._me())])
        if ours:
            there._ask("planning.slot", "unlink", ids=ours)
        return "Deleted there" if ours else "Not there any more"

    # ------------------------------------------------------------ the safety net
    @api.model
    def _bridge_compare(self):
        """Read the shifts of both sides, and queue whatever is different."""
        jobs, now = self.env["staff.bridge.job"], fields.Datetime.now()
        window = [str(now), str(now + timedelta(days=AHEAD))]
        there = {row["slot"]: row for row in self._slots([("end_datetime", ">=", window[0]), ("start_datetime", "<=", window[1])]) if row["for_us"]}
        shifts = self.search([("stop", ">=", window[0]), ("start", "<=", window[1])])
        here, me = {shift.bridge_slot: shift for shift in shifts if shift.bridge_slot}, self.env["staff.bridge.enterprise"]._me()
        missing = here.keys() - there.keys()
        if len(missing) > MANY:
            text = f"{len(missing)} shifts are missing in Enterprise at once. They are kept here. Check what the bridge user may see."
            if not jobs.search_count([("kind", "=", "shift"), ("result", "=", text)], limit=1):
                jobs.create({"direction": "in", "kind": "shift", "number": 0, "contact": 0, "state": "failed", "result": text})
            missing = set()
        into = missing | {slot for slot, row in there.items() if (
            row["values"] != here[slot].bridge_agreed if slot in here else row["made_by"] != me or not self._bridge_why_not_here(slot, row["values"]))}
        out = shifts.filtered(lambda shift: not shift.bridge_slot or shift.bridge_slot in there and (shift._ours() != shift.bridge_agreed or shift._who() != there[shift.bridge_slot]["who"]))
        for slot in into:
            jobs._add_work("in", "shift", slot, once=True)
        for shift in out:
            jobs._add_work("out", "shift", shift.id, once=True)
        return len(into) + len(out)
