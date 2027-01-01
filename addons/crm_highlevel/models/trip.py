"""What travels between both sides: the list of what waits to go out, and a diary of what went."""
from datetime import timedelta

from odoo import api, fields, models

AGAIN = (1, 5, 15, 60)  # minutes until the next try
KEEP = 30  # days in the diary


class Trip(models.Model):
    _name = "highlevel.trip"
    _description = "What travelled between Odoo and GoHighLevel"
    _order = "id desc"
    _rec_name = "about"

    way = fields.Selection([("in", "To Odoo"), ("out", "To GoHighLevel")], required=True, default="out", readonly=True)
    kind = fields.Selection(
        [("lead", "Lead"), ("gone", "Lead deleted here"), ("note", "Note"), ("task", "Follow-up"), ("task_gone", "Follow-up taken off here"),
         ("look", "Look")], required=True, readonly=True)
    number = fields.Integer("Record", readonly=True)  # the lead, message or follow-up here
    code = fields.Char("Number in GoHighLevel", readonly=True)  # for what isn't here any more
    lead_id = fields.Many2one("crm.lead", ondelete="set null", index="btree_not_null", readonly=True)
    about = fields.Char("Lead name", readonly=True)
    words = fields.Char("What", readonly=True)
    state = fields.Selection(
        [("wait", "On its way"), ("done", "Arrived"), ("stuck", "Needs you"), ("dropped", "Not sent")],
        required=True, default="wait", readonly=True, index=True)
    why = fields.Char("Why not yet", readonly=True)
    tries = fields.Integer(readonly=True)
    next_try = fields.Datetime(readonly=True)
    allowed = fields.Boolean(readonly=True)  # an administrator said yes to a lot at once
    company_id = fields.Many2one("res.company", readonly=True, default=lambda self: self.env["highlevel.account"]._the_one().company_id)

    @api.model
    def _add(self, kind, record=None, lead=None, code=False, about=False, later=0):
        """Something changed here. One trip that has not left yet is enough for a record: it takes along whatever is different when it leaves."""
        number, when = record.id if record else 0, fields.Datetime.now() + timedelta(minutes=later)
        about_it = [("kind", "=", kind), ("number", "=", number), ("code", "=", code)]
        if ready := self.search([*about_it, ("state", "=", "wait"), ("tries", "=", 0)], limit=1):
            if ready.next_try <= when:
                return
            ready.next_try = when
        else:
            self.search([*about_it, ("state", "=", "stuck")]).state = "dropped"  # a new change is a new try
            self.create({
                "kind": kind, "number": number, "code": code, "lead_id": lead.id if lead else False, "about": about or (lead.name if lead else ""),
                "next_try": when})
        self.env.ref("crm_highlevel.cron").sudo()._trigger(when if later else None)

    @api.model
    def _note(self, kind, lead, words, about=False, way="in"):
        """A line in the diary, for what has arrived."""
        self.create({
            "way": way, "kind": kind, "lead_id": lead.id, "about": about or lead.name, "words": words[:1].upper() + words[1:], "state": "done"})

    def _same(self):
        """All that wait for the same record. What goes out for one goes out for all of them."""
        return self | self.search([("kind", "=", self.kind), ("number", "=", self.number), ("code", "=", self.code), ("state", "=", "wait")])

    def _arrived(self, words):
        """Without words, there was nothing to do: somebody changed something and changed it back. That is no line in the diary."""
        if words:
            self._same().write({"state": "done", "words": words[:1].upper() + words[1:], "why": False})
        else:
            self._same().unlink()

    def _later(self, why):
        """Not now. Whoever opens the lead sees it."""
        wait = AGAIN[min(self.tries, len(AGAIN)) - 1]
        self.write({"why": why, "next_try": fields.Datetime.now() + timedelta(minutes=wait)})
        self.env.ref("crm_highlevel.cron").sudo()._trigger(self.next_try)

    @api.autovacuum
    def _gc_diary(self):
        self.search([("state", "in", ("done", "dropped")), ("create_date", "<", fields.Datetime.now() - timedelta(days=KEEP))]).unlink()


class Twin(models.Model):
    """The other half of a note or a follow-up. Odoo keeps these in tables that every app uses, so what we have to know about them stands here."""
    _name = "highlevel.twin"
    _description = "A note or follow-up that is on both sides"

    kind = fields.Selection([("note", "Note"), ("task", "Follow-up"), ("gone", "Lead that was deleted here")], required=True)
    number = fields.Integer("Message or follow-up", index=True)
    code = fields.Char("Number in GoHighLevel", required=True)
    contact = fields.Char("Contact in GoHighLevel")
    agreed = fields.Json()  # as at the lead, see values.py
    company_id = fields.Many2one("res.company", default=lambda self: self.env["highlevel.account"]._the_one().company_id)

    _once = models.UniqueIndex("(kind, code)")

    @api.model
    def _of(self, kind, numbers):
        return self.search([("kind", "=", kind), ("number", "in", numbers)])
