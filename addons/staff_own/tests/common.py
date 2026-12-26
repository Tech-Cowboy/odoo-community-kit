import base64
import re

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, JsonRpcException, new_test_user
from odoo.tools import mute_logger

NO = (AccessError, UserError)


class StaffCase(HttpCase):
    """Two managers (Alex is the admin as well), two people, and Theo without a login. The helpers do things the way each of them would.
    A HttpCase, because what somebody may not see on the screen, they may not get over the web either."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.users, cls.people = {}, {"Theo": cls.env["hr.employee"].create({"name": "Theo Test"})}
        for name, groups in (("Dana", "hr.group_hr_user"), ("Alex", "hr.group_hr_manager,base.group_system"), ("Owen", "base.group_user"), ("Lena", "base.group_user")):
            login = f"{name.lower()}-test"
            cls.users[name] = new_test_user(cls.env, login, f"{groups},base.group_allow_export", name=f"{name} Test", email=f"{login}@example.com",
                                            password=login, tz="America/Chicago", notification_type="inbox")
            cls.people[name] = cls.env["hr.employee"].create({"name": f"{name} Test", "user_id": cls.users[name].id})

    def by(self, who, records):
        """The same records with the rights of somebody, and nothing remembered from before, like after a new click."""
        self.env.flush_all()
        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()
        return records.with_user(self.users[who])

    def written_to(self, records):
        """Who got messages about these, one name for each message."""
        return self.env["mail.message"].search([("model", "=", records._name), ("res_id", "in", records.ids)], order="id").mapped(lambda one: ", ".join(one.partner_ids.mapped("name")))

    # ------------------------------------------------------------ over the web, like the browser does it
    def rpc(self, who, records, method, *args, **more):
        self.env.flush_all()
        self.authenticate(self.users[who].login, self.users[who].login)
        first = [records.ids] if records else []
        with mute_logger("odoo.http"):  # it writes down every refusal, and most of these are meant to be refused
            return self.make_jsonrpc_request("/web/dataset/call_kw", {"model": records._name, "method": method, "args": [*first, *args], "kwargs": more})

    def file(self, who, url):
        self.env.flush_all()
        self.authenticate(self.users[who].login, self.users[who].login)
        return self.url_open(url)

    def typed(self, who, record, values, *shown, **more):
        """What the form gets back when somebody sends these values along, whether they may change them or not. As one text, files as well."""
        self.env.flush_all()
        asked = [self.rpc(who, record, "onchange", *([] if record else [[]]), dict(values), names, {name: {} for name in shown} | more) for names in (list(values), [])]
        found = str(asked)
        for piece in re.findall(r"[A-Za-z0-9+/=]{16,}", found):
            try:
                found += base64.b64decode(piece).decode("latin1")
            except ValueError:
                pass
        return found

    def assertHidden(self, who, records, field):
        """Nothing about these records gets out to somebody who knows their numbers."""
        with self.assertRaises(NO):
            self.by(who, records).read([field])
        with self.assertRaises(NO):
            self.by(who, records).export_data([field])
        self.assertFalse(self.by(who, records).search([("id", "in", records.ids)]))
        self.assertFalse(self.by(who, records).search_count([(field, "!=", False), ("id", "in", records.ids)]))
        self.assertFalse(self.by(who, records)._read_group([("id", "in", records.ids)], ["employee_id"], ["__count"]))
        for method, values in (("read", {"fields": [field]}), ("web_read", {"specification": {field: {}}}), ("export_data", {"fields_to_export": [field]})):
            with self.assertRaises(JsonRpcException):
                self.rpc(who, records, method, **values)
