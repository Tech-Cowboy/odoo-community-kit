from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, HttpCase, tagged
from odoo.tools import file_open

from .account import Account
from .common import Nursery

KEY = "made-up-key"


@tagged("post_install", "-at_install")
class TestPage(Nursery):
    def everything(self):
        """How much of everything there is, to see that nothing was written."""
        models = ("crm.lead", "crm.team", "crm.stage", "crm.lost.reason", "res.partner", "mail.message", "mail.activity", "highlevel.trip", "highlevel.twin")
        return {model: self.env[model].sudo().with_context(active_test=False).search_count([]) for model in models}

    # ------------------------------------------------------------ the key
    def test_a_wrong_key(self):
        with self.assertRaises(UserError) as no:
            self.accounts.connect("something else")
        self.assertIn("does not accept the key", str(no.exception))
        self.assertNotIn("something else", str(no.exception))
        self.assertEqual((self.accounts.page()["state"], self.account.key), ("new", False))

    def test_what_the_key_may_not_do_yet(self):
        self.there.may -= {"notes.write", "users.readonly"}
        self.assertEqual(self.accounts.connect(KEY)["missing"], ["notes.write", "users.readonly"])
        self.assertEqual(self.accounts.page()["missing"], ["notes.write", "users.readonly"], "Also after the page was closed")
        with self.assertRaisesRegex(UserError, "notes.write, users.readonly"):
            self.accounts.start([self.yard["id"]])
        self.there.may |= {"notes.write", "users.readonly"}
        self.assertEqual(self.accounts.connect(), {"missing": []}, "The same key, tried again")
        self.assertEqual((self.accounts.page()["state"], self.accounts.page()["name"]), ("choose", "Juniper Lane Nursery"))
        self.assertFalse(self.asked("DELETE"))
        self.assertFalse(self.there.opportunities or self.there.contacts or self.there.notes or self.there.tasks, "Trying a key writes nothing there")

    def test_a_key_that_may_do_nothing(self):
        self.there.may = set()
        permissions = [name for line in self.accounts.page()["permissions"] for name in line["names"]]
        self.assertEqual(len(permissions), 9)
        self.assertEqual(self.accounts.connect(KEY)["missing"], permissions)
        self.assertEqual(self.accounts.page()["state"], "new")
        self.there.may = set(permissions)
        self.assertEqual(self.accounts.connect(), {"missing": []})

    def test_the_key_never_comes_out(self):
        with self.assertLogs("odoo.addons.crm_highlevel", "INFO") as log:
            self.start()
            self.there.down = 1
            self.look()
            self.there.key = "another"
            self.account.wait_until = False
            self.look()
        self.assertNotIn(KEY, "\n".join(log.output))
        self.assertNotIn(KEY, str(self.accounts.page()))
        self.assertNotIn(KEY, str(self.env["mail.message"].sudo().search([("subject", "like", "GoHighLevel")]).mapped("body")))
        account = self.account.with_user(self.boss)
        for name in ("key", "secret"):
            with self.assertRaises(AccessError):
                account.read([name])
            with self.assertRaises(AccessError):
                account.search([(name, "=like", "m%")])
        self.assertFalse({"key", "secret"} & set(account.read()[0]))
        self.assertFalse({"key", "secret"} & set(account.fields_get()))
        self.assertNotIn("highlevel_agreed", self.leads.with_user(self.boss).fields_get())

    def test_another_account(self):
        code = self.comes_in()
        self.start()
        old, self.there = self.there, Account(key="second-key", name="Second Garden")
        self.there.pipeline("Landscaping", "New")
        self.assertEqual(self.accounts.connect("second-key"), {"other": {"old": "Juniper Lane Nursery", "new": "Second Garden", "leads": 1}})
        self.assertEqual(self.account.location, old.location["id"], "Nothing happens before somebody says yes")
        self.assertEqual(self.accounts.connect("second-key", other=True), {"missing": []})
        self.assertFalse(self.lead(code))
        self.assertEqual(self.leads.search([("email_from", "=", "ivy@calder.example")]).name, "Patio for Ivy Calder", "The lead itself stays")
        self.assertEqual(self.accounts.page()["state"], "choose")

    def test_disconnect_and_go_on(self):
        code = self.comes_in()
        self.start()
        self.accounts.disconnect()
        self.assertEqual((self.accounts.page()["state"], self.account.key), ("new", False))
        self.lead(code).with_user(self.dana).expected_revenue = 1500
        self.round()
        self.assertFalse(self.there.calls)
        self.start()
        self.assertEqual(self.there.opportunities[code]["monetaryValue"], 1500)
        self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 1)

    # ------------------------------------------------------------ the preview
    def test_the_preview_writes_nothing_and_says_what_happens(self):
        for name in ("Ivy Calder", "June Albrecht", "Rosa Delgado"):
            self.comes_in(name, phone="", assignedTo=self.sam_there if name == "Ivy Calder" else self.dana_there)
        self.comes_in("Nora Finch", phone="", status="won")
        self.comes_in("Tessa Moon", pipeline=self.shop)
        here = self.leads.create([
            {"name": "June called", "email_from": "June@Calder.example", "type": "opportunity"},
            {"name": "Rosa, front", "email_from": "rosa@calder.example", "type": "opportunity"},
            {"name": "Rosa, back", "email_from": "rosa@calder.example", "type": "opportunity"}])
        self.accounts.connect(KEY)
        before, written = self.everything(), self.asked("POST")
        seen = self.accounts.preview([self.yard["id"]])
        self.assertEqual(self.everything(), before)
        self.assertFalse([call for call in self.asked("POST")[len(written):] if not call[1].endswith("/search")])
        self.assertEqual(seen["lines"], [{"name": "Landscaping", "open": 3, "won": 1, "lost": 0, "abandoned": 0}])
        self.assertEqual(seen["joined"], [{"there": "Patio for June Albrecht", "here": "June called"}])
        self.assertEqual((seen["unclear"], seen["owners"], seen["new"], seen["known"]), (["Patio for Rosa Delgado"], ["Sam Reed"], 3, 0))
        self.assertEqual(self.accounts.preview([self.yard["id"]], closed=False)["new"], 2)
        # And then exactly that happens.
        self.accounts.start([self.yard["id"]])
        self.round()
        self.assertEqual(self.leads.search_count([("highlevel_id", "!=", False)]), 4)
        self.assertTrue(here[0].highlevel_id)
        self.assertFalse(here[1].highlevel_id or here[2].highlevel_id)
        self.assertEqual((here[0].name, here[0].stage_id.name, here[0].team_id.name), ("June called", "New lead", "Landscaping"))
        self.assertEqual(self.accounts.preview([self.yard["id"]])["new"], 0)

    def test_only_open_ones(self):
        self.comes_in("Nora Finch", status="won", lastStatusChangeAt="2025-03-01T10:00:00.000Z")
        code = self.comes_in("Ivy Calder")
        self.start(closed=False)
        self.assertEqual(self.leads.search([("highlevel_id", "!=", False)]).highlevel_id, code)
        self.there.change(code, status="won")
        self.look()
        self.assertEqual(self.lead(code).won_status, "won", "What is closed from now on is no old story")

    # ------------------------------------------------------------ while it runs
    def test_pause(self):
        code = self.comes_in()
        self.start()
        self.accounts.pause()
        self.lead(code).with_user(self.dana).expected_revenue = 900
        self.look()
        self.assertFalse(self.there.calls)
        self.accounts.go_on()
        self.round()
        self.assertEqual(self.there.opportunities[code]["monetaryValue"], 900)

    def test_what_can_be_set(self):
        self.start()
        self.accounts.save_settings(15, " https://crm.agency.example/ ")
        code = self.comes_in()
        for minutes, comes in ((10, 0), (15, 1)):
            self.account.last_look = fields.Datetime.now() - timedelta(minutes=minutes)
            self.round()
            self.assertEqual(len(self.lead(code)), comes, f"{minutes} minutes later")
        address = self.lead(code).with_user(self.dana).action_highlevel_open()["url"]
        contact = self.there.opportunities[code]["contactId"]
        self.assertEqual(address, f"https://crm.agency.example/v2/location/{self.there.location['id']}/contacts/detail/{contact}")
        self.accounts.save_settings(0, "")
        self.assertEqual((self.account.minutes, self.account.site), (1, "https://app.gohighlevel.com"))
        for wrong in ("javascript:alert(1)", "app.gohighlevel.com", "https://a.example/b?c"):
            with self.assertRaises(UserError):
                self.accounts.save_settings(5, wrong)

    def test_a_copy_of_the_database(self):
        """Somebody copies the database to try something. The copy must not write into the real GoHighLevel."""
        self.start()
        self.env["ir.config_parameter"].set_str("database.uuid", "another-one")
        self.leads.create({"name": "Only a try", "email_from": "try@calder.example", "type": "opportunity", "team_id": self.stage("New lead").team_ids.id})
        self.look()
        self.assertFalse(self.there.calls)
        self.assertEqual((self.account.state, self.account.key), ("new", False))
        self.assertIn("copy", self.accounts.page()["trouble"]["words"])
        self.accounts.connect(KEY)  # unless somebody connects it on purpose
        self.assertFalse(self.accounts.page()["trouble"])

    def test_a_neutralized_copy(self):
        self.start()
        self.accounts.disconnect()
        self.assertFalse(self.env.ref("crm_highlevel.cron").active)
        self.env["ir.config_parameter"].set_bool("database.is_neutralized", True)
        with file_open("crm_highlevel/data/neutralize.sql") as sql:
            self.env.cr.execute(sql.read())
        self.accounts.connect(KEY)
        with self.assertRaises(UserError):
            self.accounts.start([self.yard["id"]])

    def test_somebody_asks_in_the_middle_of_a_look(self):
        """Then it looks once more, because this look may have passed by already."""
        self.start()
        notes_in = self.registry["highlevel.account"]._notes_in

        def meanwhile(account, api):
            account._ask_for_a_look()
            return notes_in(account, api)

        with patch.object(self.registry["highlevel.account"], "_notes_in", meanwhile):
            self.look()
        self.assertTrue(self.account._look_is_due())
        self.round()
        self.assertFalse(self.account._look_is_due())

    def test_the_line_in_the_settings(self):
        self.start()
        self.assertEqual(Form(self.env["res.config.settings"].with_user(self.boss)).highlevel_state, "on")

    # ------------------------------------------------------------ who may do what
    def test_only_administrators(self):
        self.comes_in()
        self.start()
        for user in (self.dana, self.lena):
            accounts = self.env["highlevel.account"].with_user(user)
            for method, words in {
                    "page": [], "connect": ["x"], "pipelines": [], "preview": [[]], "start": [[]], "look_now": [], "pause": [], "go_on": [], "decide": [True],
                    "try_again": [1], "save_settings": [5, ""], "new_address": [], "disconnect": []}.items():
                with self.assertRaises(AccessError, msg=method):
                    getattr(accounts, method)(*words)
            for model in ("highlevel.account", "highlevel.trip", "highlevel.twin"):
                with self.assertRaises(AccessError):
                    self.env[model].with_user(user).search_read([])
        for model in ("highlevel.account", "highlevel.trip", "highlevel.twin"):  # and an administrator goes through the page
            records = self.env[model].with_user(self.boss)
            self.assertEqual([records.has_access(what) for what in ("read", "write", "create", "unlink")], [True, False, False, False])

    def test_the_numbers_belong_to_the_bridge(self):
        """Whoever could write them would reach every record that the key reaches."""
        code, other = self.comes_in(), self.comes_in("Nora Finch", pipeline=self.shop, phone="")
        self.start()
        lead = self.lead(code)
        for user in (self.dana, self.boss):
            for values in ({"highlevel_id": other}, {"highlevel_contact": "x"}, {"highlevel_agreed": {}}, {"highlevel_kept": True}):
                with self.assertRaises(AccessError):
                    lead.with_user(user).write(values)
            tricky = self.leads.with_user(user).with_context(default_highlevel_id=other, default_highlevel_contact="x")
            made = tricky.create({"name": "Tricky", "type": "opportunity"})
            self.assertFalse(made.highlevel_id or made.highlevel_contact)
            with self.assertRaises(AccessError):
                self.leads.with_user(user).create({"name": "Tricky", "highlevel_id": other})
        self.assertFalse(lead.copy().highlevel_id)  # not as one of them: other apps have fields at a lead that not everybody may read
        team = self.env["crm.team"].with_user(self.boss).search([("highlevel_on", "=", True)])
        with self.assertRaises(AccessError):
            team.highlevel_id = self.shop["id"]

    def test_a_salesperson_sees_own_leads_only(self):
        """Odoo's own rules stay as they are: somebody with only their own documents works on those, and they travel."""
        mine, other = self.comes_in(), self.comes_in("Nora Finch", phone="")
        self.start()
        self.lead(mine).user_id = self.lena
        self.round()
        leads = self.leads.with_user(self.lena).search([("team_id.highlevel_on", "=", True)])
        self.assertNotIn(self.lead(other).id, leads.filtered("user_id").ids)
        lead = self.lead(mine).with_user(self.lena)
        self.assertEqual(lead.highlevel_line, "In step with GoHighLevel")
        lead.stage_id = self.stage("Quote sent")
        self.round()
        self.assertEqual(self.there.opportunities[mine]["pipelineStageId"], self.yard["stages"][2]["id"])

    def test_a_company_that_somebody_does_not_work_for(self):
        self.start()
        other = self.env["res.company"].create({"name": "Second Garden"})
        self.boss.write({"company_ids": [(6, 0, other.ids)], "company_id": other.id})
        with self.assertRaises(AccessError):
            self.accounts.with_context(allowed_company_ids=other.ids).page()
        self.assertFalse(self.env["highlevel.account"].with_user(self.boss).with_context(allowed_company_ids=other.ids).search([]))


@tagged("post_install", "-at_install")
class TestAddress(HttpCase):
    """The address that a workflow calls."""

    def test_the_address(self):
        account = self.env["highlevel.account"].create({"secret": "a-long-secret", "state": "on"})
        looks = [("kind", "=", "look")]
        self.assertEqual(self.url_open("/highlevel/look/a-wrong-secret", data="{}").status_code, 404)
        self.assertEqual(self.url_open("/highlevel/look/a-long-secret").status_code, 405, "Opening it in a browser does nothing")
        self.assertFalse(self.env["highlevel.trip"].search_count(looks))
        answer = self.url_open("/highlevel/look/a-long-secret", data='{"contact_id": "x"}', headers={"Content-Type": "application/json"})
        self.assertEqual((answer.status_code, answer.text), (200, "Thank you"))
        self.assertEqual(self.env["highlevel.trip"].search_count(looks), 2, "Now, and once more in a minute")
        for _once in range(3):
            self.url_open("/highlevel/look/a-long-secret", data="{}")
        self.assertEqual(self.env["highlevel.trip"].search_count(looks), 2, "However often somebody calls")
        account.with_user(self.env.ref("base.user_admin")).new_address()
        self.assertEqual(self.url_open("/highlevel/look/a-long-secret", data="{}").status_code, 404)
        account.secret = False
        self.assertEqual(self.url_open("/highlevel/look/False", data="{}").status_code, 404)
