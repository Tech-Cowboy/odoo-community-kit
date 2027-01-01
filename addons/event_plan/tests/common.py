from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from odoo.fields import Command
from odoo.tests import TransactionCase, new_test_user

from ..clock import local, utc

CHICAGO = ZoneInfo("America/Chicago")


class PlanCase(TransactionCase):
    """Dana runs events and has no rights in Project. Owen and Lena only work here. The server and its company think in UTC, the event is in Chicago."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tz="UTC", tracking_disable=False))
        cls.dana = new_test_user(cls.env, "dana", groups="base.group_user,event.group_event_user", name="Dana Whitlock", tz="America/Chicago")
        cls.owen = new_test_user(cls.env, "owen", groups="base.group_user", name="Owen Pryce", tz="America/Chicago")
        cls.lena = new_test_user(cls.env, "lena", groups="base.group_user,project.group_project_user", name="Lena Marsh", tz="America/Chicago")
        cls.eva = new_test_user(cls.env, "eva", groups="base.group_user,event.group_event_manager", name="Eva Stone", tz="America/Chicago")
        cls.Plan = cls.env["event.plan"].with_user(cls.dana)
        cls.house = cls.env["event.plan.checklist"].search([("name", "=", "Open house")], limit=1)

    def overview(self):
        """Dana looks from Chicago. The page counts from the day of whoever looks, and late in the evening that isn't the day in UTC any more."""
        return self.Plan.with_context(tz="America/Chicago").overview()

    @classmethod
    def at(cls, text, zone=CHICAGO):
        """ "2027-03-06 10:00" on the clock at the event, as Odoo keeps it."""
        return utc(datetime.fromisoformat(text), zone)

    @classmethod
    def make_event(cls, ahead=70, start="10:00", hours=6, name="Spring open house", zone="America/Chicago", **more):
        day = (datetime.now(CHICAGO) + timedelta(days=ahead)).date()
        begin = utc(datetime.fromisoformat(f"{day} {start}"), ZoneInfo(zone))
        return cls.env["event.event"].with_user(cls.dana).create({
            "name": name, "date_begin": begin, "date_end": begin + timedelta(hours=hours), "date_tz": zone, "user_id": cls.dana.id, **more})

    @classmethod
    def small_list(cls, **more):
        """Four tasks: ten days before, two before, on the day, three after."""
        return cls.env["event.plan.checklist"].create({"name": "Small", "line_ids": [Command.create({
            "name": name, "days": days, "side": side, **more.get(name, {})}) for name, days, side in (
            ("Early", 10, "before"), ("Close", 2, "before"), ("Day", 0, "before"), ("After", 3, "after"))]})

    def lines(self, event):
        moments = event.sudo().plan_moment_ids.sorted(lambda one: (one.start, one.id))
        return [(f"{local(one.start, CHICAGO):%m-%d %H:%M}", one.minutes, one.name) for one in moments]

    def line(self, event, text, name, minutes=0, **more):
        return self.env["event.plan.moment"].with_user(self.dana).create(
            {"event_id": event.id, "start": self.at(text), "name": name, "minutes": minutes, **more})
