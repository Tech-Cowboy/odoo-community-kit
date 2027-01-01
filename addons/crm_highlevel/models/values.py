"""How each side says the same, and what changed since both agreed.

For every record we keep what both sides last agreed on: {what: [how it looked there, how it looked here]}. What differs from it was changed
since, on that side. So only changes travel, and nobody's change is written over by an old value from the other side.

A list in HighLevel can show an old value for a while after we changed it. So a change that we sent keeps, for ten minutes, what was there
before: [there, here, before, until]. If the list shows that one, it is late, and nobody changed it back."""
import re
from datetime import datetime, timedelta, timezone

LATE = timedelta(minutes=10)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def stamp(moment):
    return moment.isoformat(timespec="seconds")


def moment(text):
    """A date and time of HighLevel, like 2026-12-26T19:20:06.000Z, the way Odoo keeps it."""
    if not text:
        return False
    found = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return (found.astimezone(timezone.utc) if found.tzinfo else found).replace(tzinfo=None, microsecond=0)


def digits(phone):
    """The part of a phone number that stays the same, however it is written."""
    return re.sub(r"\D", "", phone or "")[-10:]


def spelled(name):
    """Lists of HighLevel give names in small letters. "ivy calder" is Ivy Calder, and "Ivy McKay" stays as she is."""
    name = " ".join((name or "").split())
    return re.sub(r"(^|[\s'-])(\w)", lambda found: found[1] + found[2].upper(), name) if name == name.lower() else name


def plain(name, value):
    """A value without what makes no difference."""
    if name == "phone":
        return digits(value)
    if name == "worth":
        return round(float(value or 0), 2)
    if isinstance(value, str):
        value = " ".join(value.split())
        return value.lower() if name in ("person", "company", "email") else value
    return value or ""


def same(name, one, other):
    return plain(name, one) == plain(name, other)


def changes(agreed, theirs, ours):
    """(what to take from there, what to send there). Where both changed the same thing, Odoo wins."""
    take, send = [], []
    for name, value in ours.items():
        pair = agreed.get(name)
        if pair is None:
            continue
        if not same(name, value, pair[1]):
            send.append(name)
        elif name in theirs and not same(name, theirs[name], pair[0]):
            late = len(pair) > 2 and same(name, theirs[name], pair[2]) and stamp(now()) < pair[3]
            if not late:
                take.append(name)
    return take, send


def agree(agreed, names, theirs, ours, sent=False):
    """Both sides are at one about these now. "theirs" is what is there after our change, if we made one."""
    agreed = dict(agreed or {})
    for name in names:
        before = (agreed.get(name) or [None])[0]
        agreed[name] = [theirs.get(name, before), ours.get(name)] + ([before, stamp(now() + LATE)] if sent else [])
    return agreed


def of_opportunity(row):
    """What we want to know about an opportunity. A list brings the contact along, a single one may not."""
    found = {
        "name": row.get("name") or "",
        "step": f"{row.get('pipelineId')}/{row.get('pipelineStageId')}",
        "status": row.get("status") or "open",
        "worth": float(row.get("monetaryValue") or 0),
        "owner": row.get("assignedTo") or "",
        "reason": row.get("lostReasonId") or "",
    }
    if row.get("contact"):
        found.update(of_contact(row["contact"]))
    return found


def unfilled(agreed):
    """What one side lacks since both were linked. It is stored as [theirs, None] until it has gone there. Nobody changed anything."""
    return {name for name, pair in (agreed or {}).items() if len(pair) > 1 and pair[1] is None}


def different(agreed):
    """What both sides have, and not the same. It was so when they were linked, and nobody has changed it since."""
    return [name for name, pair in (agreed or {}).items() if name in ("name", "worth", "person", "company", "email", "phone")
            and len(pair) > 1 and plain(name, pair[0]) and plain(name, pair[1]) and not same(name, *pair[:2])]


def contact_of(row):
    """The number of the contact at an opportunity. A list brings the whole contact along, a single one may only have its number."""
    return (row.get("contact") or {}).get("id") or row.get("contactId") or False


def who(person):
    """What people would call them: a company can be a contact without anybody's name."""
    return person.get("person") or person.get("company") or ""


def called(person, other):
    """The name for a sentence about two people. If both have the same one, their email or phone tells them apart."""
    if not who(person) or same("person", who(person), who(other)):
        return ", ".join(part for part in (who(person), person.get("email") or person.get("phone") or "") if part) or "?"
    return who(person)


def same_person(one, other):
    """Whether these are the details of one person: True when that is sure, False when something speaks against it, None when nobody can tell.

    Another name speaks against it, whatever else is the same, because couples, families and whole companies share an email or a number. With the
    same name, the same email or phone makes it sure, and so does nothing that is different. Without a name on one side, the same email or phone
    makes it sure, if nothing is different. An address is no name: Odoo calls a customer that way when it knows nothing else."""
    one, other = ({**person, "person": "" if "@" in (person.get("person") or "") else person.get("person")} for person in (one, other))
    if who(one) and same("person", who(one), who(other)):
        named = True
    elif one.get("person") and other.get("person"):
        return False
    else:
        named = None  # one of them has no name, or only the one of a company
    known = [name for name in ("email", "phone", "company") if plain(name, one.get(name)) and plain(name, other.get(name))]
    fits = [name for name in known if same(name, one[name], other[name])]
    proof = "email" in fits or "phone" in fits
    if named or fits == known:
        return True if proof or named and fits == known else None
    return False


def of_contact(contact):
    """A list has the name in one piece. A contact that is asked for by itself has it in two, and nothing at all for what is empty."""
    name = contact.get("name") or " ".join(contact.get(part) or "" for part in ("firstName", "lastName"))
    return {
        "person": spelled(name), "company": contact.get("companyName") or "",
        "email": contact.get("email") or "", "phone": contact.get("phone") or ""}
