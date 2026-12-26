from datetime import timedelta

from psycopg2.errors import SerializationFailure

from odoo import api, fields, models

from odoo.addons.staff_bridge.models.job import TRIES


class Job(models.Model):
    """The queue of the Staff Bridge, for more than contacts. A package adds its kind, and says in _work what to do with it."""
    _inherit = "staff.bridge.job"

    kind = fields.Selection([("contact", "Contact")], default="contact", required=True)
    number = fields.Integer("Record number")

    @api.model
    def _hook_kinds(self):
        """{model in Enterprise: kind}: which webhooks are for us."""
        return {}

    def _work(self):
        """Do one job, and say in a few words what happened."""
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

    def _run(self):
        if self.kind == "contact":
            return super()._run()
        if self.state != "waiting":
            return  # went along with an earlier one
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
