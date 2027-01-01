"""A made-up garden center: Dana writes the notices. Owen and Lena have a login, Theo has only an email address, and Caleb has nothing."""
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields

CHICAGO = "America/Chicago"
YES = {"notice_number": "+15125550121", "notice_yes_on": "2026-01-05 15:00:00"}
NOON = datetime(2026, 12, 22, 18, 0)  # noon in Chicago
NIGHT = datetime(2026, 12, 23, 4, 30)  # half past ten in the evening there, on the 22nd


class People:
    """For tests with a browser and for tests without."""

    @classmethod
    def _people(cls):
        cls.env = cls.env(context={**cls.env.context, "tracking_disable": True, "no_reset_password": True})
        # A new company of its own, on UTC like every new one in Odoo. So nothing that is in this database already gets in between.
        cls.company = cls.env["res.company"].create({"name": "Juniper Lane Nursery", "email": "office@juniperlane.example", "country_id": cls.env.ref("base.us").id})
        cls.other = cls.env["res.company"].create({"name": "Juniper Lane Trees"})
        cls.room, cls.shop = cls.env["hr.department"].create([{"name": name, "company_id": cls.company.id} for name in ("Greenhouse", "Shop")])
        cls.inner = cls.env["hr.department"].create({"name": "Seedlings", "parent_id": cls.room.id, "company_id": cls.company.id})
        cls.dana, cls.dana_works = cls._person("Dana Whitlock", cls.shop, "hr.group_hr_user")
        cls.owen, cls.owen_works = cls._person("Owen Pryce", cls.inner, "base.group_user")
        cls.lena, cls.lena_works = cls._person("Lena Marsh", cls.shop, "base.group_user")
        cls.theo_works = cls._employee("Theo Banks", cls.shop, work_email="theo@juniperlane.example")
        cls.caleb_works = cls._employee("Caleb Stone", cls.shop)
        cls.reader = cls.env["staff.notice.reader"]

    @classmethod
    def _employee(cls, name, room, **values):
        return cls.env["hr.employee"].create({"name": name, "company_id": cls.company.id, "department_id": room.id, "tz": CHICAGO, **values})

    @classmethod
    def _person(cls, name, room, group):
        login = f"{name.split()[0].lower()}@juniperlane.example"
        user = cls.env["res.users"].create({
            "name": name, "login": login, "email": login, "password": login, "tz": CHICAGO, "company_id": cls.company.id, "company_ids": [(6, 0, cls.company.ids)],
            "group_ids": [(6, 0, cls.env.ref(group).ids)]})
        return user, cls._employee(name, room, user_id=user.id, work_email=login)

    def setUp(self):
        super().setUp()
        self.saved = []  # after which portions the job has saved
        commit = patch.object(self.registry["ir.cron"], "_commit_progress", lambda _self, done=0, remaining=None: self.saved.append((done, remaining)) or 60)
        self.startPatcher(commit)

    def write_notice(self, user=None, **values):
        values = {"name": "The back gate stays locked", "body": "Please use the front gate.", **values}
        return self.env["staff.notice"].with_user(user or self.dana).with_context(allowed_company_ids=(user or self.dana).company_ids.ids).create(values)

    def sent(self, **values):
        notice = self.write_notice(**values)
        notice.action_send()
        return notice

    def at(self, now):
        """What happens inside happens at this time."""
        return patch.object(fields.Datetime, "now", staticmethod(lambda: now))

    def sent_at(self, now, **values):
        with self.at(now):
            return self.sent(**{"until": now + timedelta(days=5), **values})

    def say_yes(self, *people, number=121):
        """Whoever has a login said it there. The others told Dana."""
        for person in people:
            person.sudo().write({**YES, "notice_number": f"+15125550{number}", "notice_yes_by_id": (person.user_id or self.dana).id})
            number += 1

    def line(self, notice, employee):
        return notice.sudo().reader_ids.filtered(lambda line: line.current and line.employee_id == employee)

    def run_job(self, now=None):
        """The job in the background, at a certain time if it matters."""
        notices = self.env["staff.notice"].sudo().with_user(self.env.ref("base.user_root"))
        if not now:
            return notices._cron_notices()
        with self.at(now):
            return notices._cron_notices()

    def out(self, notice, way):
        return self.env["staff.notice.message"].search([("reader_id.notice_id", "=", notice.id), ("way", "=", way)])


def utc(*parts):
    return datetime(*parts)
