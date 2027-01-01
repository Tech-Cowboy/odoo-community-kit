"""Four people: Dana may do everything in every app, Owen only something in some of them, both have the page. Lena is an ordinary user, and
Alex has the settings.

And a part that only exists while the tests run: contacts without a phone number wait for one. So the page itself can be tested on a database
that has nothing but Odoo's messages."""
import json

from odoo import models
from odoo.orm.model_classes import add_to_registry
from odoo.tests import HttpCase, new_test_user
from odoo.tools.json import json_default

PAGE = "manager_page.group_manager"
ALL = ["hr.group_hr_user", "hr_holidays.group_hr_holidays_user", "hr_attendance.group_hr_attendance_user", "sales_team.group_sale_salesman_all_leads",
       "project.group_project_manager", "purchase.group_purchase_manager", "maintenance.group_equipment_manager"]


class NoPhone(models.AbstractModel):
    _module = None  # so that it belongs to no module, and is gone after the tests
    _name = "manager.part.no_phone"
    _inherit = ["manager.part"]
    _description = "Contacts without a phone number"
    _waits_in, _area, _urgent = "res.partner", "manager_page.area_customers", 1

    def _title(self):
        return "Contacts without a phone number"

    def _waiting(self):
        return [("ref", "=", "waits"), ("phone", "=", False)]

    def _buttons(self, partner):
        return [{"name": "fill", "label": "Fill it in"}, {"name": "ask", "label": "Ask", "ask": "why", "must": True},
                {"name": "who", "label": "Give", "ask": "who"},
                {"name": "when", "label": "When", "ask": "when", "from": "2026-03-01T08:00", "to": "2026-03-01T18:00"}]

    def _people(self, partner):
        return self._users("base.group_user")

    def _do_fill(self, partner, given):
        partner.write({"phone": "555-0100", "comment": (partner.comment or "") + "once "})
        return "Filled in", "before"

    def _undo_fill(self, partner, before):
        assert before == "before"
        partner.phone = False

    def _do_ask(self, partner, why):
        partner.phone = why
        return "Asked"

    def _do_who(self, partner, user):
        partner.write({"user_id": user, "phone": "555-0101"})
        return "Given"

    def _do_when(self, partner, moment):
        partner.write({"function": str(moment), "phone": "555-0102"})
        return "Planned"

    def _do_secret(self, partner, given):
        raise AssertionError("This button isn't offered")


class ManagerCase(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.users = {}
        cls.join("dana", PAGE, *ALL)  # looks after everything
        cls.join("owen", PAGE, "project.group_project_user", "maintenance.group_equipment_manager")  # after half of it
        cls.join("lena")  # is no manager
        cls.join("alex", PAGE, "base.group_system")  # the admin
        cls.env.company.partner_id.tz = "UTC"  # like in every new Odoo

    @classmethod
    def join(cls, name, *groups):
        """One more person, with those of these rights that are there."""
        groups = [group for group in ("base.group_user", "base.group_partner_manager", *groups) if cls.env.ref(group, raise_if_not_found=False)]
        cls.users[name] = new_test_user(
            cls.env, f"{name}-test", ",".join(groups), name=f"{name.title()} Test", email=f"{name}@test.example", password=f"{name}-test",
            tz="America/Chicago", notification_type="inbox")
        return cls.users[name]

    @classmethod
    def add_part(cls, part):
        """Like installing a module with this part. Take it off again at the end, or the next tests have it as well."""
        add_to_registry(cls.registry, part)
        cls.registry._setup_models__(cls.env.cr, [])

    @classmethod
    def remove_part(cls, name):
        for parent in ("manager.part", "base"):
            cls.registry[parent]._inherit_children.discard(name)
        del cls.registry.models[name]

    def setUp(self):
        super().setUp()
        self.companies = self.env.company  # the ones that are ticked at the top right

    def by(self, who):
        """The page the way this person has it, with nothing remembered from the click before."""
        self.env.flush_all()
        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()
        context = {"tz": "America/Chicago", "lang": "en_US", "allowed_company_ids": self.companies.ids}
        env = self.env(user=self.users[who].id, context=context)
        # Like each request from a browser: what Odoo works out is saved under this name, and not under the first one of the whole test.
        env.transaction.default_env = env
        env.cr.cache.pop("store__version", None)
        return env["manager.page"]

    def part(self, who, name):
        """One part of the page as somebody sees it. Nothing there: a number of 0."""
        for area in self.by(who).show()["areas"]:
            for part in area["parts"]:
                if part["name"] == f"manager.part.{name}":
                    return part
        return {"count": 0, "rows": []}

    def row(self, who, name, record):
        return next(row for row in self.part(who, name)["rows"] if row["id"] == record.id)

    def press(self, who, name, record, button, given=None, **more):
        return self.by(who).answer(f"manager.part.{name}", record.id, button, given, **more)

    def undo(self, who, name, record, button, answer):
        """With what the page sent along, the way it comes back from a browser: a date is a text then, and so is the number of a line."""
        given = json.loads(json.dumps(answer["undo"], default=json_default))
        return self.by(who).undo(f"manager.part.{name}", record.id, button, **given)

    def later(self, *records, seconds=1):
        """As if some time had gone by: in a test everything happens at the same moment, and nobody could tell a change from the one before.
        Less than 0: as if these had been there before."""
        self.env.flush_all()
        for record in records:
            self.env.cr.execute(f'UPDATE "{record._table}" SET write_date = write_date + %s * interval \'1 second\' WHERE id = %s', [seconds, record.id])
        self.env.invalidate_all()

    def as_a_colleague(self, who, record, values):
        """Somebody else corrects it in the app itself, a moment later."""
        record = record.with_env(self.by(who).env)
        record.write(values)
        record.env.flush_all()
        self.later(record)

    def needs(self, *models):
        missing = [model for model in models if model not in self.env]
        if missing:
            self.skipTest(f"Not installed here: {', '.join(missing)}")

    @property
    def shifts(self):
        """Where the week schedule keeps its shifts. With the Staff Bridge next to it, that is another model than week.shift."""
        self.needs("week.schedule")
        return self.env[self.env["week.schedule"]._shift_model()]

    def employee(self, who, **more):
        return self.env["hr.employee"].create({"name": self.users[who].name, "user_id": self.users[who].id, "tz": "America/Chicago", **more})

    def told(self, user, record):
        """The messages about something that somebody got in their inbox, as text."""
        return self.env["mail.message"].search([
            ("model", "=", record._name), ("res_id", "=", record.id), ("partner_ids", "in", user.partner_id.ids)], order="id").mapped("body")
