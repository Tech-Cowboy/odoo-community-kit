"""Made-up people of Juniper Lane Nursery, to try the texts with. Only for a test database, and only in practice mode.
The numbers are not real. Three people have said yes, Owen and Lena have not answered yet.

docker compose exec -T odoo sh -c 'odoo shell --db_host=$HOST -r $USER -w $PASSWORD -d staff --http-port 8099' < demo/texts.py
"""
from datetime import datetime, timedelta

assert not env["ir.config_parameter"].get_bool("bridge_texts.live"), "Texts are really sent from this database. Turn that off first."
env.company.write({"name": "Juniper Lane Nursery", "tz": "America/Chicago"})
for number, (name, job, days) in enumerate((("Dana Whitlock", "Nursery manager", 6), ("Owen Pryce", "Greenhouse lead", 0), ("Lena Marsh", "Cashier", 0),
                                            ("Theo Banks", "Delivery driver", 5), ("Priya Nand", "Plant care", 2)), 1):
    person = env["hr.employee"].search([("name", "=", name)], limit=1) or env["hr.employee"].create({"name": name, "job_title": job, "work_phone": f"(555) 555-010{number}"})
    person.write({"text_number": f"+1555555010{number}" if days else False, "text_since": datetime.utcnow().replace(microsecond=0) - timedelta(days=days) if days else False})
env.cr.commit()
