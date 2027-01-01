"""A repair is a request of Odoo's own Maintenance app. This file adds what a report from a phone needs, and the steps of whoever
repairs it: I'll take it, give it back, done, not needed."""
from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError

OPEN = ("normal", "changes_requested", "approved")
CANT_WAIT = "3"  # the highest of Odoo's four priorities
# What somebody who only reported a repair may change about it. The rest is up to whoever repairs it.
REPORTER_MAY_CHANGE = {"name", "description", "about", "photo", "priority"}
# Nobody types these in. "Open again" deletes the next one, so whoever could point it at somebody else's repair could delete that.
FILLED_IN_HERE = {"next_id", "told_ids", "guest"}
# When one of these changes, the boards that are open somewhere load again.
ON_THE_BOARD = {"name", "about", "photo", "priority", "state", "stage_id", "user_ids", "equipment_id", "schedule_date", "maintenance_team_id"}


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    photo = fields.Image("Photo", max_width=1600, max_height=1600)
    photo_small = fields.Image("Small Photo", related="photo", max_width=480, max_height=480, store=True)
    about = fields.Char("What It Is About", help="In words, for what is not on the list of equipment.")
    reporter_id = fields.Many2one("res.users", "Reported By", compute="_compute_reporter_id", store=True, readonly=False, index="btree_not_null")
    can_repair = fields.Boolean(compute="_compute_can_repair")

    def _switched_on(self, what):
        """Each thing this app changes about Odoo's Maintenance can be switched off in its settings: "tell", "care" and "steps"."""
        return self.env["ir.config_parameter"].sudo().get_bool(f"easy_repairs.{what}", True)

    def _get_reporter_fields(self):
        return ["owner_user_id"] + (["employee_id.user_id"] if "employee_id" in self._fields else [])

    @api.depends(lambda self: [*self._get_reporter_fields(), "guest"])
    def _compute_reporter_id(self):
        # With the Employees app, Odoo empties "Created by" unless the machine belongs to one person. Who reported it must not get lost.
        for request in self:
            employee = request.sudo().employee_id if "employee_id" in request._fields else request.browse()
            request.reporter_id = not request.guest and (request.owner_user_id or (employee and employee.user_id) or request.reporter_id or request.create_uid)

    @api.depends_context("uid")
    @api.depends("maintenance_team_id.member_ids", "user_ids")
    def _compute_can_repair(self):
        manager = self.env.user.has_group("maintenance.group_equipment_manager")
        for request in self:
            request.can_repair = manager or self.env.user in request.sudo().maintenance_team_id.member_ids | request.sudo().user_ids

    # ---- what follows from a change ------------------------------------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        requests = super().create(vals_list)
        requests._check_may_change({name for name in FILLED_IN_HERE if any(request[name] for request in requests)})
        for request in requests.sudo().filtered("reporter_id.active"):
            request.message_subscribe(partner_ids=request.reporter_id.partner_id.ids)
        requests._tell_about_new()
        requests._refresh_boards()
        return requests

    def write(self, vals):
        """One place for all that follows: who may, the column on Odoo's board, the next date of regular care, and who hears about it."""
        self._check_may_change(vals.keys())
        vals = self._keep_in_step(vals)
        before = self._what_people_know()
        finished = self._regular_care_finished_by(vals)
        result = super(MaintenanceRequest, self.with_context(easy_repairs_no_copy=self._switched_on("care"))).write(vals)
        if vals.get("state") == "cancelled" and self._switched_on("steps"):
            super().write({"close_date": fields.Date.context_today(self)})  # Odoo keeps the day only for what was done
        finished._plan_next()
        self._tell_about_changes(before)
        if ON_THE_BOARD & vals.keys():
            self._refresh_boards()
        return result

    def _check_may_change(self, names):
        """Odoo lets people change everything about a request they made, also close it. Here that is up to whoever repairs it."""
        if names & FILLED_IN_HERE and not self.env.su:
            raise AccessError(self.env._("Odoo fills this in by itself."))
        if self.env.su or not self._switched_on("steps"):
            return
        messages = self.env["mail.thread"]._fields.keys() | self.env["mail.activity.mixin"]._fields.keys()
        if names - REPORTER_MAY_CHANGE - messages:
            for request in self:
                if not request.can_repair:
                    raise AccessError(self.env._("“%s” is up to the people who repair it. You can write them a message.", request.name))

    @api.ondelete(at_uninstall=False)
    def _unlink_only_by_whoever_repairs(self):
        self._check_may_change({"active"})

    def _keep_in_step(self, vals):
        """Odoo knows two things about how far a request is, its column and its state, and lets them say different things."""
        if not self._switched_on("steps"):
            return vals
        repaired, scrap = self._stage("stage_3"), self._stage("stage_4")
        stage, state = vals.get("stage_id"), vals.get("state")
        if stage and not state:
            if stage == scrap.id:
                return {**vals, "state": "cancelled", "recurring_maintenance": False}  # the machine is gone, and its regular care too
            return {**vals, "state": "done" if stage == repaired.id else "normal"}
        if state == "done" and not stage and repaired:
            return {**vals, "stage_id": repaired.id}
        if state in OPEN and not stage and self.stage_id and self.stage_id <= repaired | scrap:
            return {**vals, "stage_id": self.env["maintenance.stage"].search([], limit=1).id}
        return vals

    @api.model
    def _stage(self, name):
        """One of the columns Odoo comes with. A company may have deleted it and use its own, then nothing is moved."""
        return self.env.ref(f"maintenance.{name}", raise_if_not_found=False) or self.env["maintenance.stage"]

    def _refresh_boards(self):
        """Tell the pages that are open right now to load again."""
        requests = self.sudo()
        people = requests.maintenance_team_id.member_ids | requests.user_ids | requests.reporter_id | self._managers()
        people.filtered("active")._bus_send("easy_repairs.changed", {})

    def _managers(self):
        """The managers who work for the company of this repair. What breaks in another company is not their business."""
        everybody = self.env.ref("maintenance.group_equipment_manager").sudo().all_user_ids.filtered("active")
        return everybody.filtered(lambda user: user.company_ids & self.sudo().company_id)

    # ---- the steps, one for each button on the board ----------------------------------------------------------------------------------

    def _check_open(self):
        self.ensure_one()
        if self.state not in OPEN:
            raise UserError(self.env._("“%s” is closed already.", self.name))

    def _move(self, start, to):
        """From one column to another, for a request that is in the first of the two."""
        start, to = self._stage(start), self._stage(to)
        return {"stage_id": to.id} if start and to and self.stage_id == start and self._switched_on("steps") else {}

    def easy_take(self):
        self._check_open()
        if others := self.sudo().user_ids - self.env.user:
            raise UserError(self.env._("%s has it already.", ", ".join(others.mapped("name"))))
        self.write({"user_ids": [Command.link(self.env.uid)], **self._move("stage_0", "stage_1")})

    def easy_give_back(self):
        self._check_open()
        alone = self.sudo().user_ids <= self.env.user
        self.write({"user_ids": [Command.unlink(self.env.uid)], **(self._move("stage_1", "stage_0") if alone else {})})

    def easy_done(self):
        self._check_open()
        nobody_had_it = not self.sudo().user_ids
        self.write({"state": "done"})
        if nobody_had_it:  # The history says who it was. Not before it's done, or the next one of regular care would be theirs as well.
            self.write({"user_ids": [Command.link(self.env.uid)]})

    def easy_not_needed(self, why=""):
        """Of regular care only this one is left out: it comes up again on its next date."""
        self._check_open()
        self.with_context(easy_repairs_why=why.strip()).write({"state": "cancelled"})
        if why.strip():
            self._message_log(body=why.strip())

    def easy_open_again(self):
        self.ensure_one()
        stage = self._stage("stage_1") if self.sudo().user_ids else self._stage("stage_0")
        self._forget_next()
        self.write({"state": "normal", **({"stage_id": stage.id} if stage and self._switched_on("steps") else {})})

    def easy_plan(self, start):
        """For which moment it is planned. Nothing: no day yet."""
        self._check_open()
        self.write({"schedule_date": start or False, **({} if start else {"schedule_end": False})})
