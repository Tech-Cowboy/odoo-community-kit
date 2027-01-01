"""A talk with somebody: both sides prepare it, and what comes out of it is written down.

A manager plans it. The person answers three questions, and managers can read the answers once they are sent. The manager writes what goes well
and what to work on, a note only for managers, and goals. Once it is done, the person can read all of that except the note. A manager whose own
review it is has no more rights than anybody else."""
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date

from odoo.addons.staff_own.models.own import MANAGERS

QUESTIONS = ("question_1", "question_2", "question_3")
ANSWERS = ("answer_1", "answer_2", "answer_3")
AHEAD = 21  # days before a talk that comes again, when its manager hears about it
WRITTEN = (*ANSWERS, "goes_well", "work_on", "private_note")


def keep(name):
    """How one of the fields below is stored. Each has its own way to be, because while Odoo writes one of them, the ones next to it look empty."""
    def inverse(reviews):
        for review in reviews:
            review.sudo()[f"stored_{name}"] = review[name]
    return inverse


class StaffReview(models.Model):
    _name = "staff.review"
    _inherit = "staff.own"
    _description = "Review"
    _order = "date desc, id desc"

    date = fields.Date("Talk on", required=True, default=lambda self: fields.Date.context_today(self) + timedelta(days=14))
    reviewer_id = fields.Many2one("res.users", "Led by", required=True, default=lambda self: self.env.user)
    state = fields.Selection([("planned", "Planned"), ("asked", "Asked to prepare"), ("ready", "Ready to talk"), ("done", "Done")],
                             default="planned", required=True, readonly=True, copy=False)
    status = fields.Char(compute="_compute_status", help="The state in plain words, as it looks from the reader's side.")
    sent = fields.Boolean("Answers sent", readonly=True, copy=False, help="Only then managers can read them, whatever the state is.")

    # A talk that comes again. The next one is planned when this one is done, and nobody but managers knows about it until somebody asks them to prepare.
    again = fields.Selection([("no", "Only this once"), ("3", "Every 3 months"), ("6", "Every 6 months"), ("12", "Every year")], "Comes again", required=True, default="no")
    next_id = fields.Many2one("staff.review", groups=fields.NO_ACCESS, copy=False, ondelete="set null", index="btree_not_null")
    next_on = fields.Date("Next talk on", compute="_compute_next_on")
    by_itself = fields.Boolean(readonly=True, copy=False, help="Planned by Odoo, because the talk before comes again.")

    # Copied from the settings when somebody is asked, so that old answers keep the questions they belong to.
    question_1 = fields.Char(readonly=True, copy=False)
    question_2 = fields.Char(readonly=True, copy=False)
    question_3 = fields.Char(readonly=True, copy=False)

    # What both sides write is stored in fields that nobody can read, search or export. The fields below them show it to those who may see it now.
    # Rights on a field couldn't do that: they know managers and staff, but not whether this one is about you, or whether it is sent or done.
    stored_answer_1 = fields.Text(groups=fields.NO_ACCESS, copy=False)
    stored_answer_2 = fields.Text(groups=fields.NO_ACCESS, copy=False)
    stored_answer_3 = fields.Text(groups=fields.NO_ACCESS, copy=False)
    stored_goes_well = fields.Text(groups=fields.NO_ACCESS, copy=False)
    stored_work_on = fields.Text(groups=fields.NO_ACCESS, copy=False)
    stored_private_note = fields.Text(groups=fields.NO_ACCESS, copy=False)
    answer_1 = fields.Text("First answer", compute="_compute_answers", inverse=keep("answer_1"))
    answer_2 = fields.Text("Second answer", compute="_compute_answers", inverse=keep("answer_2"))
    answer_3 = fields.Text("Third answer", compute="_compute_answers", inverse=keep("answer_3"))
    goes_well = fields.Text("What goes well", compute="_compute_manager_part", inverse=keep("goes_well"))
    work_on = fields.Text("What to work on", compute="_compute_manager_part", inverse=keep("work_on"))
    private_note = fields.Text("Private note", compute="_compute_manager_part", inverse=keep("private_note"))
    goal_ids = fields.One2many("staff.review.goal", "review_id", "Goals")

    @api.depends("employee_id", "date")
    def _compute_display_name(self):
        for review in self:
            review.display_name = ", ".join(filter(None, [review.employee_id.name, format_date(self.env, review.date, date_format="MMM d, y")]))

    @api.depends("state", "mine", "has_login")
    @api.depends_context("uid")
    def _compute_status(self):
        words = {"planned": _("Planned"), "asked": _("Waiting for answers"), "ready": _("Ready to talk"), "done": _("Done")}
        for review in self:
            asked = _("Your turn") if review.mine else words["asked"] if review.has_login else _("Has no login")
            review.status = asked if review.state == "asked" else words[review.state]

    @api.depends("state", "mine")
    @api.depends_context("uid")
    def _compute_next_on(self):
        manager = self._is_manager()
        for review in self:
            stored = review._stored()
            review.next_on = manager and not stored.mine and stored.next_id.date

    # Who may see it, and what there is to see, both come from what is saved: see staff.own.
    @api.depends("sent", "mine", "stored_answer_1", "stored_answer_2", "stored_answer_3")
    @api.depends_context("uid")
    def _compute_answers(self):
        for review in self:
            stored = review._stored()
            may = self.env.su or stored.mine or stored.sent
            for answer in ANSWERS:
                review[answer] = may and stored[f"stored_{answer}"]

    @api.depends("state", "mine", "stored_goes_well", "stored_work_on", "stored_private_note")
    @api.depends_context("uid")
    def _compute_manager_part(self):
        for review in self:
            stored = review._stored()
            manager = self.env.su or self._is_manager() and not stored.mine
            done = manager or stored.state == "done"
            review.goes_well, review.work_on = done and stored.stored_goes_well, done and stored.stored_work_on
            review.private_note = manager and stored.stored_private_note

    @api.constrains("employee_id", "reviewer_id")
    def _check_two_people(self):
        for review in self.sudo():
            if review.employee_id.user_id == review.reviewer_id:
                raise UserError(_("Nobody talks with themselves. Choose somebody else for the talk."))
            if self.env.ref(MANAGERS) not in review.reviewer_id.all_group_ids:
                raise UserError(_("%s can't open reviews. Choose somebody who manages employees.", review.reviewer_id.name))

    # ------------------------------------------------------------ who writes what
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and {vals.get("employee_id") for vals in vals_list} & set(self.env.user.sudo().employee_ids.ids):
            raise AccessError(_("Somebody else has to plan your own review."))
        new = {"state": "planned", **dict.fromkeys(("sent", *QUESTIONS, *ANSWERS), False)}  # nobody answers for somebody else, whatever was sent along
        return super().create([{**vals, **new} for vals in vals_list])

    def _may_change(self):
        if self.mine:
            return set(ANSWERS)
        return super()._may_change() - {"state", "sent", *QUESTIONS, *ANSWERS} - ({"employee_id"} if self.state != "planned" else set())

    def onchange(self, values, field_names, fields_spec):
        """What somebody has typed and not saved yet stays, also when they choose another person or day after it."""
        answer = super().onchange(values, field_names, fields_spec)
        if self and field_names:
            answer["value"] = {name: value for name, value in answer.get("value", {}).items() if name not in WRITTEN}
        return answer

    def write(self, vals):
        """ir.access.csv says which reviews somebody may change, this says which part of them."""
        names = set(vals)
        if self.env.su:
            return super().write(vals)
        if names & {"state", "sent", *QUESTIONS}:
            raise AccessError(_("Use the buttons for that."))
        for review in self:
            if review.mine and names - set(ANSWERS):
                raise AccessError(_("You can only answer the questions here."))
            if not review.mine and names & set(ANSWERS):
                raise AccessError(_("These are their own words. Only they can change them."))
            if review.state != "planned" and "employee_id" in names:
                raise UserError(_("Plan a new review instead of giving this one to somebody else."))
            if review.state == "done" and names - {"goal_ids", "private_note"}:
                raise UserError(_("This review is done. Open it again to change it."))
        done = super().write(vals)
        if "employee_id" in names:  # Odoo looks before the change who may make it. Here it matters whose it is afterwards.
            if any(review.mine for review in self):
                raise AccessError(_("Somebody else has to plan your own review."))
            self.check_access("write")
        return done

    @api.ondelete(at_uninstall=False)
    def _keep_done(self):
        if any(review.state == "done" for review in self):
            raise UserError(_("This review is done, and the person it is about can read it. So it is kept."))

    # ------------------------------------------------------------ the buttons
    def action_ask(self):
        self._only_managers()
        for review in self.filtered(lambda one: one.state == "planned"):
            person = review.sudo().employee_id
            company = person.company_id.with_context(lang=person.user_id.lang)
            review.sudo().write({"state": "asked", "reminded_on": fields.Date.context_today(self), **{question: company[f"review_{question}"] for question in QUESTIONS}})
            review._tell(person.user_id, "_say_asked")

    def action_send(self):
        """The person is done with the answers. Better late than never: also after the manager went on without them."""
        for review in self:
            if not review.mine or review.sent or review.state not in ("asked", "ready"):
                raise UserError(_("These answers can't be sent any more."))
            if not any(review[answer] for answer in ANSWERS):
                raise UserError(_("Please answer at least one of the questions first."))
            review.sudo().write({"state": "ready", "sent": True})
            lead, managers = review.sudo().reviewer_id, review._managers()
            review._tell(lead if lead in managers else managers, "_say_answered")  # somebody has to take over from a manager who left

    def action_skip(self):
        """Some people would rather talk than write. What they have written and not sent stays theirs."""
        self._only_managers()
        self.filtered(lambda one: one.state in ("planned", "asked")).sudo().state = "ready"

    def action_done(self):
        self._only_managers()
        for review in self.filtered(lambda one: one.state == "ready"):
            if not review.goes_well and not review.work_on:
                raise UserError(_("Write down what goes well or what to work on first. That is what they get to read."))
            review.sudo().state = "done"
            review._plan_next()
            review._tell(review.sudo().employee_id.user_id, "_say_done")

    def action_open_again(self):
        self._only_managers()
        for review in self.filtered(lambda one: one.state == "done"):
            review.sudo().state = "ready"
            review._forget_next()
            review._tell(review.sudo().employee_id.user_id, "_say_opened")

    # ------------------------------------------------------------ the next one
    def _plan_next(self):
        """On the same day of the week, and never in the past, however late this one was finished."""
        self.ensure_one()
        stored, months = self.sudo(), int(self.again) if self.again != "no" else 0
        if not months or stored.next_id or not stored.employee_id.active:
            return
        day, today = self.date + relativedelta(months=months), fields.Date.context_today(self)
        while day <= today:
            day += relativedelta(months=months)
        day += timedelta(days=(self.date.weekday() - day.weekday() + 3) % 7 - 3)
        lead = stored.reviewer_id  # somebody who left, or manages nobody any more, leads no talks. Then it is whoever finishes this one
        lead = lead if lead.active and self.env.ref(MANAGERS) in lead.all_group_ids else self.env.user
        stored.next_id = stored.create({"employee_id": stored.employee_id.id, "reviewer_id": lead.id, "date": day, "again": self.again, "by_itself": True})

    def _forget_next(self):
        """This one wasn't done yet. The next goes again, unless somebody has touched it already."""
        coming = self.sudo().next_id
        if coming.state == "planned" and coming.write_date == coming.create_date and not coming.goal_ids:
            coming.unlink()

    @api.model
    def _cron_comes_again(self):
        """Three weeks before, whoever leads it hears that it comes up. Asking the person stays a decision of theirs."""
        today = fields.Date.context_today(self)
        for review in self.search([("by_itself", "=", True), ("state", "=", "planned"), ("reminded_on", "=", False), ("employee_id.active", "=", True),
                                   ("date", "<=", today + timedelta(days=AHEAD))]):
            managers = review._managers()
            review._tell(review.reviewer_id & managers or managers, "_say_comes_up")
            review.reminded_on = today

    def action_remind(self):
        self._only_managers()
        return self.filtered(lambda one: one.state == "asked")._remind("_say_asked")

    # ------------------------------------------------------------ the messages
    def _day(self):
        return format_date(self.env, self.date, date_format="EEEE, MMMM d")

    def _say_asked(self):
        return (_("Your talk on %s, and a few questions first", self._day()),
                _("%(who)s has planned a talk with you on %(day)s. Until then, there are a few questions to think about.", who=self.reviewer_id.name, day=self._day()),
                _("Answer the questions"))

    def _say_comes_up(self):
        return (_("Your talk with %(who)s on %(day)s", who=self.employee_id.name, day=self._day()),
                _("The talk with %(who)s comes again, and %(day)s is planned for it. Does the day fit? Then ask them to prepare. They don't know about it yet.",
                  who=self.employee_id.name, day=self._day()), _("Look at it"))

    def _say_answered(self):
        return (_("%s is ready to talk", self.employee_id.name),
                _("%(who)s has answered the questions for your talk on %(day)s.", who=self.employee_id.name, day=self._day()), _("Read the answers"))

    def _say_opened(self):
        return (_("Your review is being changed"),
                _("%s has opened your review again. Until it is done, you can't read what was written down. You get a message then.", self.env.user.name), _("Open it"))

    def _say_done(self):
        return _("Your review is done"), _("You can now read what was written down after your talk, and the goals for the time ahead."), _("Read it")
