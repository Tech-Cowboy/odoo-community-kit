"""A few bookings for today and tomorrow, to look at the pages without an Enterprise. Run it like timebar.py. Delete them before you connect a real one."""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

zone = ZoneInfo(env["res.users"].browse(2).tz or env.company.partner_id.tz or "UTC")
today = datetime.now(zone).date()
bookings = env["staff.booking"].with_context(from_bridge=True)
kinds = {name: env["staff.booking.type"].create({"name": name}).id for name in ("Garden design visit", "Planting workshop")}
for name, kind, day, hour, hours, seats, phone, answers in (
        ("Nora Field", "Garden design visit", 0, 9, 1, 1, "0141", "How big is the garden? About 40 by 60 feet"),
        ("Sam Ortega", "Planting workshop", 0, 10, 2, 3, "0142", False), ("June Abbott", "Planting workshop", 0, 10, 2, 2, "0143", False),
        ("Cal Reed", "Garden design visit", 0, 13, 1, 1, "0144", "How big is the garden? A small front yard"),
        ("Max Dunn", "Planting workshop", 1, 13, 2, 4, "0146", False)):
    start = datetime.combine(today + timedelta(days=day), time(hour), zone).astimezone(UTC).replace(tzinfo=None)
    bookings.create({"name": name, "type_id": kinds[kind], "start": start, "stop": start + timedelta(hours=hours), "seats": seats,
                     "phone": f"(555) 555-{phone}", "email": f"{name.split()[0].lower()}@juniperlane.example", "answers": answers})

env.cr.commit()
print("Ready. Open Bookings > Check-in")
