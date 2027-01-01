from odoo.exceptions import AccessError
from odoo.tests import HttpCase, JsonRpcException, new_test_user, tagged
from odoo.tools import mute_logger

SECRET, PASSPHRASE = "the-secret-half-of-the-key", "maple-river-stone-lantern"


@tagged("post_install", "-at_install")
class TestRights(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name, value in {"place": "bucket", "address": "https://s3.example", "bucket": "nursery", "key": "K1", "secret": SECRET, "encrypt": "True",
                            "passphrase": PASSPHRASE}.items():
            cls.env["ir.config_parameter"].set_str(f"nightly_backup.{name}", value)
        cls.env["nightly.backup"].create({"name": "2027-01-13_080000Z", "place": "/backups", "state": "good", "started": "2027-01-13 08:00:00"})
        # Owen is an ordinary employee. Dana may manage the users and their rights, but not the settings. Alex may do everything.
        for login, groups in (("owen-test", "base.group_user"), ("dana-test", "base.group_erp_manager"), ("alex-test", "base.group_system")):
            new_test_user(cls.env, login, f"base.group_user,{groups}", password=login)

    def call(self, login, model, method, *args, **more):
        self.env.flush_all()
        self.authenticate(login, login)
        with mute_logger("odoo.http"):  # it writes down every refusal, and most of these are meant to be refused
            return self.make_jsonrpc_request("/web/dataset/call_kw", {"model": model, "method": method, "args": args, "kwargs": more})

    def test_nobody_else_gets_near_the_backups(self):
        """Every method without an underscore can be called over the web, by everybody who can log in. So each one is called."""
        methods = ("overview", "back_up_now", "try_it_out", "take_over", "go_on_without_them", "emergency_sheet", "trouble")
        for login in ("owen-test", "dana-test"):
            for method in methods:
                with self.assertRaises(JsonRpcException, msg=f"{login} calls {method}") as refused:
                    self.call(login, "nightly.backup", method)
                self.assertIn("AccessError", str(refused.exception))
            one = self.env["nightly.backup"].search([], limit=1).ids
            for method, args in (("search_read", [[]]), ("read", [one]), ("web_search_read", [[], {"name": {}}])):
                with self.assertRaises(JsonRpcException, msg=f"{login} calls {method}"):
                    self.call(login, "nightly.backup", method, *args)
        self.assertFalse(self.env["nightly.backup"].search([("state", "=", "waiting")]), "and nothing was started by it")

    def test_not_even_an_administrator_writes_into_the_list(self):
        backup = self.env["nightly.backup"].search([], limit=1)
        for method, args in (("write", [backup.ids, {"name": "2020-01-01_000000Z"}]), ("create", [[{"name": "x", "state": "good", "started": "2027-01-13"}]]),
                             ("unlink", [backup.ids])):
            with self.assertRaises(JsonRpcException, msg=method):
                self.call("alex-test", "nightly.backup", method, *args)

    def test_what_begins_with_an_underscore_stays_inside(self):
        for method in ("_ask", "_watch", "_wake", "_write_to_admins"):
            with self.assertRaises(JsonRpcException, msg=method):
                self.call("alex-test", "nightly.backup", method)

    def test_the_settings_never_give_the_secrets_back(self):
        """An administrator can put them in. They come out only on the emergency sheet, and not by just looking at the settings."""
        names = [name for name in self.env["res.config.settings"]._fields if name.startswith("nightly_backup_")]
        found = str(self.call("alex-test", "res.config.settings", "onchange", [], {}, [], {name: {} for name in names}))
        self.assertIn("https://s3.example", found)
        self.assertNotIn(SECRET, found)
        self.assertNotIn(PASSPHRASE, found)
        page = str(self.call("alex-test", "nightly.backup", "overview"))
        self.assertNotIn(SECRET, page)
        self.assertNotIn(PASSPHRASE, page)
        sheet = self.call("alex-test", "nightly.backup", "emergency_sheet")["text"]
        self.assertIn(f"secret = {SECRET}", sheet)
        self.assertIn(f"passphrase = {PASSPHRASE}", sheet)
        for login in ("owen-test", "dana-test"):
            with self.assertRaises(JsonRpcException, msg=login):
                self.call(login, "res.config.settings", "onchange", [], {}, [], {name: {} for name in names})

    def test_nobody_else_switches_the_backups_off(self):
        """Saving the settings is a method like any other. Called without a record, it would empty all of them."""
        for login in ("owen-test", "dana-test"):
            for method in ("set_values", "execute"):
                with self.assertRaises(JsonRpcException, msg=f"{login} calls {method}"):
                    self.call(login, "res.config.settings", method, [])
        self.env["ir.config_parameter"].invalidate_model()
        self.assertEqual(self.env["ir.config_parameter"].get_str("nightly_backup.place"), "bucket")
        self.assertEqual(self.env["ir.config_parameter"].get_str("nightly_backup.secret"), SECRET)

    def test_the_mark_in_the_top_bar(self):
        with self.assertRaises(AccessError):
            self.env["nightly.backup"].with_user(self.env["res.users"].search([("login", "=", "owen-test")])).trouble()
        self.assertTrue(self.call("alex-test", "nightly.backup", "trouble"), "the last backup is ages ago")
