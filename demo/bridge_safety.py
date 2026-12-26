"""Something to look at on the Health page without an Enterprise: removals that are held back, and a change that could not be sent.
Only for a test database. The jobs are examples. "Remove" and "Try again" would ask Enterprise first, and there is none.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d test --http-port 8099' < demo/bridge_safety.py
"""
params = env["ir.config_parameter"].sudo()
assert not params.get_str("staff_bridge.key"), "This database is connected to an Enterprise. Use a test database."

# An address that can never exist, so nothing leaves this computer.
params.set_str("staff_bridge.url", "https://enterprise.invalid")
params.set_str("staff_bridge.key", "example")
env.ref("staff_bridge.cron_queue").active = env.ref("staff_bridge.cron_compare").active = False

jobs = env["staff.bridge.job"]
for number in range(1, 9):
    jobs.create({"direction": "in", "contact": 1000 + number, "state": "held", "removal": "held", "result": f"Season Helper {number}"})
jobs.create({"direction": "out", "contact": 1010, "state": "failed", "tries": 8, "result": "Enterprise said 403: the bridge user may not do this with res.partner"})
env.cr.commit()
print("Open Staff Bridge > Health.")
