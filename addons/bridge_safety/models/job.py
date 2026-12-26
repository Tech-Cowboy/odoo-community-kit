from datetime import timedelta

from odoo import api, fields, models

from .removal import Removal

MANY = 5  # removals at once that need no yes
SETTLE = timedelta(minutes=1)  # time for the others to arrive, so that all of them are counted together
ABOUT = "About to remove: "
KEEP = timedelta(days=30)  # how long finished jobs stay
LEFT = "Left in Enterprise"  # these stay for good: the shift would come back if nobody remembered that it was deleted here
GAVE_UP = [("state", "=", "failed"), ("kind", "!=", "comparison")]  # what couldn't be compared is told separately, see _compare_safely


class Job(models.Model):
    _inherit = "staff.bridge.job"

    state = fields.Selection(selection_add=[("held", "Waiting for your yes")], ondelete={"held": "set failed"})  # see uninstall_hook
    removal = fields.Selection([("seen", "Would remove something"), ("ok", "Few enough"), ("held", "Held back"), ("yes", "Somebody said yes")], readonly=True)
    found = fields.Boolean("Found by the comparison", readonly=True)  # and not announced by a webhook

    @api.model_create_multi
    def create(self, vals_list):
        found = bool(self.env.context.get("bridge_compare"))
        return super().create([{"found": found, **vals} for vals in vals_list])

    def _record(self):
        return self.direction, self.kind, self.contact, self.number

    def _others(self, *domain):
        """Other jobs for the same record."""
        return self.search([("id", "!=", self.id), *zip(("direction", "kind", "contact", "number"), "====", self._record()), *domain])

    # ------------------------------------------------------------ the queue
    @api.model
    def _add(self, direction, contact):
        """Before version 20.0.1.1.0, the Staff Bridge adds nothing if a job for this contact is waiting. But that one may be running right now,
        with the old values already read, and then the change would be lost until the next comparison. So every change gets its own job, and
        _run does those that wait together in one go."""
        if self.env.context.get("bridge_compare"):  # finds the same thing again and again, there one is enough
            return super()._add(direction, contact)
        self.create({"direction": direction, "contact": contact})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger()

    @api.model
    def _run_queue(self):
        safety = self.env["staff.bridge.safety"]
        if safety._get("trouble") and self.search_count([("state", "=", "waiting")], limit=1) and safety._reach():
            return  # one question instead of a hundred failing jobs
        self._judge()
        super(Job, self.with_context(bridge_look=True))._run_queue()
        if failed := self.search_count(GAVE_UP):
            safety._tell("failed", f"{failed} could not be sent", "The bridge gave up on them after many tries. The page says why.")
        else:
            safety._over("failed")
        if not self.search_count(["|", ("state", "=", "held"), "&", ("state", "=", "waiting"), ("removal", "in", ("seen", "held"))], limit=1):
            safety._over("held")

    def _run(self):
        if self.state != "waiting":
            return None  # went along with an earlier one
        same = self._others(("state", "=", "waiting")) if self.kind == "contact" else self.browse()  # bridge_base does it for the others
        self._run_guarded() if self.env.context.get("bridge_look") else super()._run()
        if self.state == "done":
            same.write({"state": "done", "result": self.result})

    def _run_guarded(self):
        safety = self.env["staff.bridge.safety"]
        if safety._get("trouble"):
            return None  # it broke off a moment ago: the rest waits, and nobody's tries are used up
        tries = self.tries
        try:
            super(Job, self.with_context(bridge_look=self.removal not in ("ok", "yes")))._run()
        except Removal as removal:
            self.tries = tries
            return self._put_aside(str(removal))
        if self.state in ("done", "failed"):
            self._others(("state", "=", "failed"), ("kind", "!=", "comparison")).unlink()  # this one says how it is now
        elif safety._connection_problem(self.result):
            (self | self._others(("state", "=", "waiting"))).write({"tries": tries, "next_try": fields.Datetime.now()})
            safety._lost(self.result)

    # ------------------------------------------------------------ removals
    def _put_aside(self, what):
        """Not done yet. First we wait a minute and count."""
        held = self._others(("removal", "=", "held"), ("state", "in", ("held", "waiting")))
        if held or self.removal == "held":  # known already, for example because the comparison found it again
            held.filtered(lambda job: job.state == "held").unlink()
            self.write({"state": "held", "removal": "held", "result": what})
            return
        later = fields.Datetime.now() + SETTLE
        self.write({"removal": "seen", "next_try": later, "result": ABOUT + what})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger(later)

    @api.model
    def _judge(self):
        """A few removals are everyday work. Many at once are more likely a lost right or a wrong click, so somebody has to say yes."""
        now = fields.Datetime.now()
        seen = self.search([("state", "=", "waiting"), ("removal", "=", "seen")])
        due = seen.filtered(lambda job: job.next_try <= now)
        if not due:
            return
        # What went a moment ago counts, and so does what is held already: the last few of a big removal must not slip through alone.
        lately = self.search(["|", "&", ("removal", "=", "ok"), ("write_date", ">", now - timedelta(minutes=10)), "&", ("removal", "=", "held"), ("state", "in", ("held", "waiting"))])
        many = self.env["ir.config_parameter"].sudo().get_int("bridge_safety.many", MANY)  # 0 means: ask every time
        if len({job._record() for job in seen | lately}) <= many:
            due.removal = "ok"
            return
        once = {job._record(): job for job in seen}  # a webhook may have come twice
        (seen - self.union(once.values())).unlink()
        for job in once.values():
            job.write({"state": "held", "removal": "held", "result": (job.result or "").removeprefix(ABOUT)})
        self.env["staff.bridge.safety"]._tell("held", f"{len(once)} removals are held back", "That many at once may be a mistake, so none of them went through. Look at the list, and say yes if it is right.")

    def action_yes(self):
        """Somebody looked at it: remove them after all. Each job still reads first how things are now."""
        self.check_access("write")
        self.filtered(lambda job: job.state == "held").write({"state": "waiting", "removal": "yes", "tries": 0, "next_try": fields.Datetime.now()})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger()

    def action_leave(self):
        """Deleted here, but it stays in Enterprise. The other way round there is nothing to leave: the comparison would find it again."""
        self.check_access("write")
        self.filtered(lambda job: job.state == "held" and job.direction == "out").write({"state": "done", "result": LEFT})

    # ------------------------------------------------------------ the comparison
    @api.model
    def _compare_safely(self):
        """Compare, and note how it went. Returns how many are different and what went wrong."""
        safety = self.env["staff.bridge.safety"]
        # Those held back are looked at again. Whatever was put right in the meantime leaves the list by itself.
        self.search([("state", "=", "held")]).write({"state": "waiting", "next_try": fields.Datetime.now()})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger()
        count = self.with_context(bridge_compare=True)._compare()  # never fails. What it couldn't compare stands in the queue
        troubles = self._troubles().mapped("result")
        if lost := next(filter(safety._connection_problem, troubles), None):
            safety._lost(lost)
            return count, f"Not compared: {lost}"
        safety._found()
        problem = f"Not compared: {' '.join(troubles)}" if troubles else None
        safety._set("compare_problem", problem)
        if problem:
            safety._tell("compare", "The comparison did not finish", problem)
        else:
            safety._over("compare")
        safety._set("compared", {"at": fields.Datetime.to_string(self.env.cr.now()), "count": count})  # the very moment its jobs were made
        safety._check_key()
        return count, problem

    def _work(self):
        if self.kind == "comparison":  # somebody pressed Try again: then the page and the managers want to know how it went as well
            return f"Compared again: {self._compare_safely()[0]} different"
        return super()._work()

    @api.model
    def action_compare(self):
        self.check_access("write")
        count, problem = self.sudo()._compare_safely()
        found = f"{count} different, now in the queue." if count else ""
        if problem:
            return self._say(f"{found} {problem}".strip(), "danger")
        return self._say(found or "Both sides match.", "warning" if count else "success")

    @api.model
    def _say(self, message, kind, then=None):
        params = {"title": "Staff Bridge", "message": message, "type": kind, "sticky": True}
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {**params, "next": then} if then else params}

    # ------------------------------------------------------------ tidy up
    @api.autovacuum
    def _gc_done(self):
        self.search([("state", "=", "done"), ("result", "!=", LEFT), ("write_date", "<", fields.Datetime.now() - KEEP)]).unlink()
