"""The nursery in Odoo and in GoHighLevel. The other side is the made-up account from account.py, so no test ever leaves this computer."""
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, new_test_user

from ..models.api import HighLevel
from .account import Account


class Nursery(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "tz" in cls.env.company._fields:
            cls.env.company.tz = "UTC"  # as it is when nobody ever set it
        cls.boss, cls.dana, cls.lena = (new_test_user(
            cls.env, f"{name}@juniperlane.example", groups, name=f"{name.title()} Test", email=f"{name}@juniperlane.example", tz="America/Chicago",
            notification_type="inbox")
            for name, groups in [
                ("alex", "base.group_user,base.group_system,sales_team.group_sale_manager"),
                ("dana", "base.group_user,sales_team.group_sale_salesman_all_leads"),
                ("lena", "base.group_user,sales_team.group_sale_salesman")])

    def setUp(self):
        super().setUp()
        self.there = Account()
        self.dana_there = self.there.user("Dana Whitlock", "Dana@JuniperLane.example")
        self.sam_there = self.there.user("Sam Reed", "sam@juniperlane.example")
        self.yard = self.there.pipeline("Landscaping", "New lead", "Site visit", "Quote sent")
        self.shop = self.there.pipeline("Wholesale", "New lead", "Samples sent")
        self.price = self.there.reason("Too expensive")
        self.saved = 0

        def answer(_api, method, path, body, query, headers):
            return self.there.answer(method, path, {name: str(value) for name, value in query.items()}, body, headers)

        def save(_account):
            self.env.flush_all()
            self.saved += 1

        self.startPatcher(patch.object(HighLevel, "_send", answer))
        self.startPatcher(patch.object(self.registry["highlevel.account"], "_save", save))
        self.startPatcher(patch.object(self.registry["highlevel.account"], "_undo", lambda _account: None))
        self.startPatcher(patch("odoo.addons.crm_highlevel.models.api.time.sleep", lambda _seconds: None))
        self.accounts = self.env["highlevel.account"].with_user(self.boss)
        self.leads = self.env["crm.lead"].with_context(active_test=False)

    # ------------------------------------------------------------ getting there
    def start(self, *pipelines, closed=True):
        """What an administrator does on the page, and the first look."""
        self.accounts.connect("made-up-key")
        self.accounts.start([line["id"] for line in pipelines or [self.yard]], closed)
        self.round()
        self.there.calls.clear()

    def round(self):
        """The scheduled job, now."""
        self.env.flush_all()
        self.env["highlevel.account"]._run()
        self.env.flush_all()
        self.env.invalidate_all()

    def look(self):
        """The same, when it is time to look."""
        self.account.last_look = fields.Datetime.now() - timedelta(hours=1)
        self.round()

    @property
    def account(self):
        return self.env["highlevel.account"].sudo()._the_one()

    @property
    def trips(self):
        return self.env["highlevel.trip"].sudo().search([("kind", "!=", "look")])

    def comes_in(self, name="Ivy Calder", step=0, worth=1200, pipeline=None, email=None, phone="+13125550142", opportunity="", **more):
        """Somebody fills in a form there. Returns the number of the opportunity."""
        contact = self.there.contact(name, email if email is not None else f"{name.split()[0].lower()}@calder.example", phone)
        return self.there.opportunity(contact, pipeline or self.yard, step, opportunity or f"Patio for {name}", worth, **more)

    def lead(self, code):
        return self.leads.search([("highlevel_id", "=", code)])

    def older(self, *leads):
        """In step for a while already."""
        for lead in leads or self.leads.search([("highlevel_id", "!=", False)]):
            lead.sudo().highlevel_since = fields.Datetime.now() - timedelta(days=1)

    def stage(self, name, pipeline=None):
        return self.env["crm.stage"].search([("name", "=", name), ("highlevel_id", "like", (pipeline or self.yard)["id"])])

    def asked(self, verb=None):
        """The calls that were made since the start, without those that only read."""
        return [(method, path) for method, path in self.there.calls if (method == verb if verb else method != "GET" and not path.endswith("/search"))]
