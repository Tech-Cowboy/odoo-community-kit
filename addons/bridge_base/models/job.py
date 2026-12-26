from datetime import timedelta

from psycopg2.errors import SerializationFailure

from odoo import api, fields, models

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError
from odoo.addons.staff_bridge.models.job import TRIES

NO_ANSWER = "Enterprise did not answer"  # how _call and _ask begin when nobody is there
ABOUT = {"direction", "kind", "contact", "number"}  # which record a job is about, and what to do with it


class Job(models.Model):
    """The queue of the Staff Bridge, for more than contacts. A package adds its kind, says in _hook_kinds which webhooks are for it,
    in _work what to do with a job, and in _comparisons how both sides are compared.

    The package "Safety net" counts what a job archives or deletes, and asks before it is a lot. What ends in an everyday way, such as a lead
    that is lost, shouldn't count: do that with bridge_ended=True in the context."""
    _inherit = "staff.bridge.job"

    kind = fields.Selection([("contact", "Contact"), ("comparison", "Comparison")], default="contact", required=True)
    number = fields.Integer("Record number")

    def _has_field_access(self, field, operation):
        """Managers can say "Try again", but not turn a job into another one: it would run with the bridge's key, on any record."""
        return super()._has_field_access(field, operation) and (operation == "read" or self.env.su or field.name not in ABOUT)

    # ------------------------------------------------------------ what comes in
    @api.model
    def _hook_kinds(self):
        """{model in Enterprise: kind}: which webhooks are for us."""
        return {}

    @api.model
    def _hook_jobs(self, model):
        """The kinds of jobs that one webhook makes. Messages and follow-ups hang on many kinds of records, so more than one package can want to
        hear about them. Such a package adds its kind here, and finds out in the job whether it was about one of its own records."""
        kind = self._hook_kinds().get(model)
        return [kind] if kind else []

    # ------------------------------------------------------------ the queue
    def _work(self):
        """Do one job, and say in a few words what happened."""
        if self.kind == "comparison":  # somebody read what was wrong, and pressed Try again
            return f"Compared again: {self._compare()} different"
        raise NotImplementedError(self.kind)

    @api.model
    def _add_work(self, direction, kind, number, once=False):
        """Every change gets its own job. Leaving one out because another is waiting would lose the change if that one is being sent right now.
        The comparison finds the same thing again and again, so there one waiting job is enough."""
        if not once or not self.search_count(self._same(direction, kind, number), limit=1):
            self.create({"direction": direction, "kind": kind, "number": number, "contact": 0})
        self.env.ref("staff_bridge.cron_queue").sudo()._trigger()

    @api.model
    def _same(self, direction, kind, number):
        return [("direction", "=", direction), ("kind", "=", kind), ("number", "=", number), ("state", "=", "waiting")]

    @api.model
    def _run_queue(self):
        """Every job is saved as soon as it is done. Otherwise what it changed would stay locked until Enterprise has answered for all the others.
        If more than 100 are waiting, it goes on right away."""
        due, cron = [("state", "=", "waiting"), ("next_try", "<=", fields.Datetime.now())], self.env["ir.cron"]
        for job in self.search(due, order="id", limit=100):
            job._run()
            cron._commit_progress(1)
            if (job.result or "").startswith(NO_ANSWER):
                return  # each of the others would wait for an answer as well. They go on when this one is tried again.
        cron._commit_progress(remaining=self.search_count(due))

    def _run(self):
        if self.state != "waiting" or self.next_try > fields.Datetime.now():
            return  # went along with an earlier one, or has to wait together with it
        if self.kind == "contact":
            return super()._run()
        # A job reads the latest values, so it does the work of all that wait for the same record. Newer ones, which we can't see yet, stay.
        jobs = self | self.search(self._same(self.direction, self.kind, self.number))
        self.tries += 1
        try:
            with self.env.cr.savepoint():
                result = self._work()
            jobs.write({"state": "done", "result": result})
        except SerializationFailure:  # somebody changed the record while it was being sent: again, with the new values
            self.write({"tries": self.tries - 1, "result": "Changed in the meantime, trying again"})
            self.env.ref("staff_bridge.cron_queue").sudo()._trigger()
        except Exception as error:  # one bad record must not stop the others
            later = fields.Datetime.now() + timedelta(minutes=2 ** self.tries)
            jobs.write({"state": "failed" if self.tries >= TRIES else "waiting", "tries": self.tries, "result": str(error)[:300], "next_try": later})
            self.env.ref("staff_bridge.cron_queue").sudo()._trigger(later)

    # ------------------------------------------------------------ the safety net
    @api.model
    def _comparisons(self):
        """{name: what compares it}. A package adds its own, which puts into the queue what differs, and returns how many that were."""
        return {"Contacts": super()._compare}

    @api.model
    def _compare(self):
        """Each part by itself: if one can't be compared, because its app isn't there or the bridge may not read it, the others still are.
        No error leaves this method, because Odoo switches off a scheduled job that fails for a week. What went wrong stands in the queue."""
        count, troubles = 0, set()
        try:
            self.env["staff.bridge.enterprise"]._me()
        except EnterpriseError as error:  # then none of them can work, and each would wait for an answer
            self._note_troubles({str(error)})
            return count
        for name, compare in self._comparisons().items():
            try:
                with self.env.cr.savepoint():
                    count += compare()
            except Exception as error:
                troubles.add(f"{name}: {error}"[:300])
        self._note_troubles(troubles)
        return count

    @api.model
    def _note_troubles(self, troubles):
        """What couldn't be compared stands in the queue under Needs attention, once and not every hour, until it goes well again."""
        old = self._troubles()
        old.filtered(lambda line: line.result not in troubles).write({"state": "done", "result": "Compared again since"})
        self.create([{"direction": "in", "kind": "comparison", "contact": 0, "state": "failed", "result": text}
                     for text in sorted(troubles - set(old.mapped("result")))])

    @api.model
    def _troubles(self):
        """What couldn't be compared the last time."""
        return self.search([("kind", "=", "comparison"), ("state", "=", "failed")])

    @api.model
    def action_compare(self):
        answer = super().action_compare()
        troubles = self.sudo()._troubles().mapped("result")
        if troubles:
            told = answer["params"]
            found = [told["message"]] if told["type"] == "warning" else []
            told.update(type="danger", message=" ".join([*found, "Not compared:", *troubles]))
        return answer
