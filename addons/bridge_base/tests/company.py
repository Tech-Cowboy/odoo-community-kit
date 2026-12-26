from odoo.tests import new_test_user


def check_companies(test, record):
    """What came over the bridge belongs to one company. Whoever works only in another one sees nothing of it, HR included."""
    ours, other = test.env.user._bridge_company(), test.env["res.company"].create({"name": "Juniper Lane Shop"})
    for login, companies, may in (("other", other, False), ("both", other | ours, True), ("ours", ours, True)):
        boss = new_test_user(test.env, f"boss_{login}", "hr.group_hr_user", company_id=companies[0].id, company_ids=[(6, 0, companies.ids)])
        theirs = record.with_user(boss)
        with test.subTest(login):
            test.assertEqual(theirs.search([("id", "in", record.ids)]), record if may else record.browse())
            test.assertEqual(theirs.has_access("read"), may)
            if not may:
                test.assertFalse(any(theirs.has_access(what) for what in ("write", "create", "unlink")))
            if login == "both":  # and has switched to the other one
                test.assertFalse(theirs.with_context(allowed_company_ids=other.ids).search([]))
