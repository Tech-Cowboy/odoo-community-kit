"""A few repairs next week, for the timeline of the Maintenance app. Run it like timebar.py."""
from datetime import date, datetime, time, timedelta

monday = date.today() + timedelta(days=7 - date.today().weekday())
for thing, name, kind, day, begin, end in (
        ("Greenhouse heater", "Yearly check", "preventive", 1, 9, 13), ("Delivery van", "Change the oil", "preventive", 0, 8, 11),
        ("Delivery van", "Strange noise in front", "corrective", 2, 13, 17), ("Water pump", "Replace the filter", "preventive", 3, 10, 15)):
    tool = env["maintenance.equipment"].search([("name", "=", thing)]) or env["maintenance.equipment"].create({"name": thing})
    begin, end = (datetime.combine(monday + timedelta(days=day), time(hour)) + timedelta(hours=6) for hour in (begin, end))
    env["maintenance.request"].create({"name": name, "equipment_id": tool.id, "maintenance_type": kind, "schedule_date": begin, "schedule_end": end})

env.cr.commit()
print("Ready. Look at the week of", monday.strftime("%B %d"))
