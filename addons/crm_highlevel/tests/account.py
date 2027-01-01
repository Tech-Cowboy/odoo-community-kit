"""A made-up account that answers the way HighLevel's documentation says its API does (version v4, read in December 2026).

Only Python's standard library, and nothing of Odoo, so you can also put it behind an address of your own. It keeps
what is written to it, is as strict as the documentation (a field it doesn't know is refused), and can be told to be down, slow, late or
busy.

Some of it was seen on a real account on December 31, 2026, and is different from the documentation: a single contact has firstName and
lastName instead of name, and nothing at all for what is empty. Lists are 0.9 to 1.9 seconds late, the search for contacts even longer."""
import html
import random
import re
import string
import time
import uuid
from datetime import datetime, timedelta, timezone

EVERYTHING = {
    "opportunities.readonly", "opportunities.write", "contacts.readonly", "contacts.write", "notes.readonly", "notes.write",
    "locations/tasks.readonly", "users.readonly", "locations.readonly"}
OPPORTUNITY = {"pipelineId", "name", "pipelineStageId", "status", "monetaryValue", "assignedTo", "source", "lostReasonId", "forecastExpectedCloseDate"}
CONTACT = {"firstName", "lastName", "name", "email", "phone", "companyName", "source", "assignedTo", "tags", "country"}
TASK = {"title", "body", "dueDate", "completed", "assignedTo"}


class No(Exception):
    """An answer that isn't yes."""

    def __init__(self, status, message, code="", **more):
        super().__init__(message)
        self.status, self.body = status, {"statusCode": status, "message": message, **({"code": code} if code else {}), **more}


def number(length=20):
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


class Account:
    def __init__(self, key="made-up-key", name="Juniper Lane Nursery", zone="America/Chicago"):
        self.key, self.may, self.duplicates = key, set(EVERYTHING), False
        self.location = {"id": number(), "name": name, "companyId": number(), "timezone": zone, "country": "US"}
        self.users, self.pipelines, self.reasons = {}, [], {}
        self.contacts, self.opportunities, self.notes, self.tasks = {}, {}, {}, {}
        self.calls = []  # (method, path) of everything that was asked
        self.down = self.slow = 0  # answers to refuse with 503, seconds before each answer
        self.busy, self.today_left = 0, 200_000  # answers to refuse with 429, calls that are left for today
        self.late, self.old = 0, {}  # seconds until lists show a change, and how a record looked before
        self.shift = timedelta()  # moves this account's clock, for tests

    # ------------------------------------------------------------ what people do there
    def now(self):
        return (datetime.now(timezone.utc) + self.shift).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _ago(self, seconds):
        return (datetime.now(timezone.utc) + self.shift - timedelta(seconds=seconds)).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def user(self, name, email):
        one = {"id": number(), "name": name, "email": email, "deleted": False}
        self.users[one["id"]] = one
        return one["id"]

    def pipeline(self, name, *steps):
        one = {"id": number(), "name": name, "locationId": self.location["id"], "position": len(self.pipelines),
               "stages": [{"id": str(uuid.uuid4()), "name": step, "position": place} for place, step in enumerate(steps)]}
        self.pipelines.append(one)
        return one

    def reason(self, name):
        code = uuid.uuid4().hex[:24]
        self.reasons[code] = {"id": code, "name": name, "deleted": False}
        return code

    def contact(self, name="", email="", phone="", company="", **more):
        one = {"id": number(), "name": name, "email": email or None, "phone": self._phone(phone) if phone else None, "companyName": company or None,
               "dateAdded": self.now(), "locationId": self.location["id"], **more}
        self.contacts[one["id"]] = one
        return one["id"]

    def opportunity(self, contact, pipeline, step=0, name="", worth=0, status="open", **more):
        """What a form, an ad or a person puts into a pipeline."""
        one = {"id": number(), "name": name or (self.contacts[contact]["name"] if contact else "Lead"), "pipelineId": pipeline["id"], "contactId": contact,
               "pipelineStageId": pipeline["stages"][step]["id"], "monetaryValue": worth, "status": status, "assignedTo": None, "source": "",
               "lostReasonId": None, "createdAt": self.now(), "updatedAt": self.now(), "lastStatusChangeAt": self.now(), **more}
        self.opportunities[one["id"]] = one
        return one["id"]

    def change(self, code, **news):
        """Somebody changes an opportunity there."""
        one = self.opportunities[code]
        self.old[code] = (time.monotonic(), dict(one))
        if news.get("status", one["status"]) != one["status"]:
            news["lastStatusChangeAt"] = self.now()
        one.update(news, updatedAt=self.now())

    def note(self, contact, text, writer=None, opportunity=None, **more):
        about = [{"objectKey": "contact", "recordId": contact}] + ([{"objectKey": "opportunity", "recordId": opportunity}] if opportunity else [])
        one = {"id": number(), "body": text, "title": None, "pinned": False, "relations": about, "userId": writer,
               "createdBy": {"userId": writer, "source": "WEB_USER"}, "dateAdded": self.now(), "dateUpdated": self.now(),
               "locationId": self.location["id"], **more}
        self.notes[one["id"]] = one
        return one["id"]

    def merge(self, stays, goes):
        """Somebody merges two contacts there. What hangs at the second one moves to the first, and the second one is deleted."""
        kept, gone = self.contacts[stays], self.contacts.pop(goes)
        kept.update({name: gone[name] for name in ("email", "phone", "companyName") if not kept[name]})
        for one in [*self.opportunities.values(), *self.tasks.values()]:
            one["contactId"] = stays if one["contactId"] == goes else one["contactId"]
        for about in (about for note in self.notes.values() for about in note["relations"]):
            about["recordId"] = stays if about["recordId"] == goes else about["recordId"]

    def task(self, contact, title, due, who=None, text="", done=False):
        one = {"id": number(), "title": title, "body": text, "dueDate": due, "completed": done, "assignedTo": who, "contactId": contact}
        self.tasks[one["id"]] = one
        return one["id"]

    # ------------------------------------------------------------ the API
    def answer(self, method, path, query, body, headers):
        """(status, headers, answer) for one call."""
        self.calls.append((method, path))
        if self.slow:
            time.sleep(self.slow)
        about = {"X-RateLimit-Max": "100", "X-RateLimit-Remaining": "90", "X-RateLimit-Interval-Milliseconds": "10000",
                 "X-RateLimit-Limit-Daily": "200000", "X-RateLimit-Daily-Remaining": str(self.today_left), "X-RateLimit-Daily-Reset": "3600000"}
        if self.down:
            self.down -= 1
            return 503, {}, {"statusCode": 503, "message": "Service Unavailable"}
        if self.busy:
            self.busy -= 1
            return 429, about, {"statusCode": 429, "message": "Too Many Requests"}
        try:
            given = {name.lower(): value for name, value in headers.items()}
            if given.get("authorization") != f"Bearer {self.key}":
                raise No(401, "Invalid Private Integration token", error="Unauthorized")
            if given.get("version") != "v4":
                raise No(401, "version header is invalid")
            for pattern, handler, permission in self._routes():
                verb, _space, address = pattern.partition(" ")
                if verb == method and (found := re.fullmatch(address, path)):
                    if permission not in self.may:
                        raise No(401, "The token is not authorized for this scope.", error="Unauthorized")
                    if "locationId" in (body or {}):
                        raise No(422, ["property locationId should not exist"], error="Unprocessable Entity")
                    status, data = handler(*found.groups(), query=query or {}, body=body or {})
                    return status, about, data
            raise No(404, f"Cannot {method} {path}", error="Not Found")
        except No as no:
            return no.status, about, no.body

    def _routes(self):
        one = r"([\w-]+)"
        return [
            ("GET /opportunities/pipelines", self._pipelines, "opportunities.readonly"),
            ("GET /opportunities/lost-reason", self._reasons, "opportunities.readonly"),
            ("POST /opportunities/lost-reason", self._add_reason, "opportunities.write"),
            ("POST /opportunities/search", self._search, "opportunities.readonly"),
            ("POST /opportunities/", self._add_opportunity, "opportunities.write"),
            (f"GET /opportunities/{one}", self._opportunity, "opportunities.readonly"),
            (f"PUT /opportunities/{one}", self._change_opportunity, "opportunities.write"),
            ("GET /contacts/lookup", self._lookup, "contacts.readonly"),
            ("POST /contacts/search", self._search_contacts, "contacts.readonly"),
            ("POST /contacts", self._add_contact, "contacts.write"),
            (f"GET /contacts/{one}", self._contact, "contacts.readonly"),
            (f"PATCH /contacts/{one}", self._change_contact, "contacts.write"),
            (f"GET /contacts/{one}/tasks", self._tasks_of, "contacts.readonly"),
            (f"POST /contacts/{one}/tasks", self._add_task, "contacts.write"),
            (f"GET /contacts/{one}/tasks/{one}", self._task, "contacts.readonly"),
            (f"PATCH /contacts/{one}/tasks/{one}", self._change_task, "contacts.write"),
            (f"PATCH /contacts/{one}/tasks/{one}/completed", self._change_task, "contacts.write"),
            (f"DELETE /contacts/{one}/tasks/{one}", self._delete_task, "contacts.write"),
            ("POST /tasks/search", self._search_tasks, "locations/tasks.readonly"),
            ("POST /notes/search", self._search_notes, "notes.readonly"),
            ("POST /notes/", self._add_note, "notes.write"),
            (f"PATCH /notes/{one}", self._change_note, "notes.write"),
            ("GET /users/search", self._users, "users.readonly"),
            (f"GET /locations/{one}", self._location, "locations.readonly"),
        ]

    @staticmethod
    def _only(body, known, needed=()):
        wrong = [f"property {name} should not exist" for name in body if name not in known]
        if wrong := wrong + [f"{name} should not be empty" for name in needed if body.get(name) in (None, "")]:
            raise No(422, wrong, error="Unprocessable Entity")

    @staticmethod
    def _phone(value):
        digits = re.sub(r"\D", "", value)
        if len(digits) not in (10, 11):
            raise No(422, "Invalid phone number", error="Unprocessable Entity")
        return f"+{digits}" if len(digits) == 11 else f"+1{digits}"

    def _shown(self, code, one):
        """How a list shows a record: a change takes a while to get there."""
        when, before = self.old.get(code, (0, one))
        return before if self.late and time.monotonic() - when < self.late else one

    def _row(self, one):
        person = self.contacts.get(one["contactId"]) or {}
        # Lists give names in small letters, as the account's own search does.
        return {**one, "contact": {"id": person.get("id"), "name": (person.get("name") or "").lower(), "companyName": person.get("companyName"),
                                   "email": person.get("email"), "phone": person.get("phone"), "tags": []}, "sort": [one["createdAt"], one["id"]]}

    # ---- pipelines, people, the account
    def _pipelines(self, query, body):
        return 200, {"pipelines": self.pipelines}

    def _reasons(self, query, body):
        return 200, {"lostReasons": list(self.reasons.values())}

    def _add_reason(self, query, body):
        self._only(body, {"name"}, ["name"])
        return 201, {"lostReason": self.reasons[self.reason(body["name"])]}

    def _users(self, query, body):
        if query.get("companyId") != self.location["companyId"]:
            raise No(400, "companyId is not valid")
        return 200, {"users": list(self.users.values()), "count": len(self.users)}

    def _location(self, code, query, body):
        if code != self.location["id"]:
            raise No(403, "The token does not have access to this location.")
        return 200, {"location": self.location}

    # ---- opportunities
    def _search(self, query, body):
        self._only(body, {"limit", "page", "searchAfter", "filters", "sort", "query"}, ["limit"])
        if not 1 <= body["limit"] <= 500:
            raise No(422, "limit must not be greater than 500")
        rows = sorted((self._row(self._shown(code, one)) for code, one in self.opportunities.items()), key=lambda row: row["sort"])
        for rule in body.get("filters", []):
            name = {"pipeline_id": "pipelineId", "contact_id": "contactId"}.get(rule["field"])
            if not name or rule["operator"] != "eq":
                raise No(422, f"Invalid filter {rule['field']}")
            wanted = rule["value"] if isinstance(rule["value"], list) else [rule["value"]]
            rows = [row for row in rows if row[name] in wanted]
        after = body.get("searchAfter")
        return 201, {"opportunities": [row for row in rows if not after or row["sort"] > after][:body["limit"]], "total": len(rows)}

    def _find(self, code):
        if code not in self.opportunities:
            raise No(404, "Opportunity not found", "OPPORTUNITY_NOT_FOUND")
        return self.opportunities[code]

    def _opportunity(self, code, query, body):
        return 200, {"opportunity": self._find(code)}

    def _check(self, body, one=None):
        self._only(body, OPPORTUNITY | (set() if one else {"contactId"}), [] if one else ["pipelineId", "name", "status"])
        one = one or {"id": None, "pipelineId": None, "contactId": body.get("contactId")}
        if len(body.get("name") or "") > 255 or (body.get("monetaryValue") or 0) < 0:
            raise No(422, "name or monetaryValue is not valid")
        if body.get("status") not in (None, "open", "won", "lost", "abandoned"):
            raise No(422, "status must be one of open, won, lost, abandoned")
        if body.get("assignedTo") and body["assignedTo"] not in self.users:
            raise No(400, "assignedTo is not a user of this location")
        if body.get("pipelineStageId"):
            steps = [step["id"] for line in self.pipelines if line["id"] == body.get("pipelineId", one["pipelineId"]) for step in line["stages"]]
            if body["pipelineStageId"] not in steps:
                raise No(400, "The pipeline stage id is invalid", "OPPORTUNITY_INVALID_STAGE")
        line = body.get("pipelineId")
        if line and line != one["pipelineId"] and one["contactId"] and not self.duplicates:
            same = [other["id"] for other in self.opportunities.values() if other["contactId"] == one["contactId"] and other["pipelineId"] == line]
            if same:
                raise No(400, "Can not create duplicate opportunity for the contact.", "OPPORTUNITY_NO_DUPLICATE", meta={"existingId": same[0]})
        news = dict(body)
        if body.get("lostReasonId") and body["lostReasonId"] not in self.reasons:
            news["lostReasonId"] = None
        if body.get("status") and body["status"] != "lost":
            news["lostReasonId"] = None
        if "monetaryValue" in news and news["monetaryValue"] is None:
            del news["monetaryValue"]
        return news

    def _add_opportunity(self, query, body):
        news, line = self._check(body), next((line for line in self.pipelines if line["id"] == body["pipelineId"]), None)
        if not line or body.get("contactId") and body["contactId"] not in self.contacts:
            raise No(400, "The pipeline or contact id is invalid")
        code = self.opportunity(body.get("contactId"), line)
        self.opportunities[code].update(news)
        return 201, {"opportunity": self.opportunities[code]}

    def _change_opportunity(self, code, query, body):
        self.change(code, **self._check(body, self._find(code)))
        return 200, {"opportunity": self.opportunities[code]}

    # ---- contacts
    @staticmethod
    def _single(one):
        """How a contact looks when it doesn't come with an opportunity: its name in two parts, and nothing for what is empty."""
        first, _space, last = (one["name"] or "").partition(" ")
        rest = {name: value for name, value in one.items() if name != "name"}
        return {name: value for name, value in {**rest, "firstName": first, "lastName": last}.items() if value not in (None, "")}

    def _lookup(self, query, body):
        [(name, value)] = [(name, query[name]) for name in ("email", "phone") if query.get(name)]
        return 200, {"contacts": [self._single(one) for one in self.contacts.values() if (one[name] or "").lower() == value.lower()]}

    def _search_contacts(self, query, body):
        self._only(body, {"pageLimit", "page", "searchAfter", "query", "filters", "sort"}, ["pageLimit"])
        size, page = body["pageLimit"], body.get("page", 1)
        there = [self._single(one) for one in self.contacts.values() if not self.late or one["dateAdded"] < self._ago(self.late)]
        return 200, {"contacts": there[size * (page - 1):size * page], "total": len(there)}

    def _check_contact(self, body, own=None):
        self._only(body, CONTACT)
        news = {name: (self._phone(value) if name == "phone" and value else value) for name, value in body.items()}
        for name in ("email", "phone"):
            if news.get(name) == "":
                raise No(422, f"{name} must not be empty")
            for one in self.contacts.values():
                if news.get(name) and one["id"] != own and (one[name] or "").lower() == news[name].lower():
                    raise No(400, "This location does not allow duplicated contacts.", error={
                        "code": "DUPLICATE_CONTACT", "message": "This location does not allow duplicated contacts.",
                        "details": {"contactId": one["id"], "matchingField": name}})
        return news

    def _add_contact(self, query, body):
        news = self._check_contact(body)
        code = self.contact(news.pop("name", ""))
        self.contacts[code].update(news)
        return 201, {"contact": self._single(self.contacts[code])}

    def _contact(self, code, query, body):
        if code not in self.contacts:
            raise No(404, "Contact not found")
        return 200, {"contact": self._single(self.contacts[code])}

    def _change_contact(self, code, query, body):
        self._contact(code, query, body)
        self.contacts[code].update({name: value for name, value in self._check_contact(body, code).items() if (name, value) != ("name", None)})
        return 200, {"contact": self._single(self.contacts[code])}

    # ---- tasks
    def _search_tasks(self, query, body):
        self._only(body, {"completed", "limit", "skip", "contactId", "assignedTo", "query"})
        rows = [one for one in self.tasks.values() if "completed" not in body or one["completed"] == body["completed"]]
        rows = [{**{name: value for name, value in one.items() if name != "id"}, "_id": one["id"], "deleted": False} for one in rows]
        return 201, {"tasks": rows[body.get("skip", 0):][:min(body.get("limit", 25), 100)]}

    def _tasks_of(self, contact, query, body):
        return 200, {"tasks": [one for one in self.tasks.values() if one["contactId"] == contact]}

    def _add_task(self, contact, query, body):
        self._only(body, TASK, ["title", "dueDate", "completed"])
        if contact not in self.contacts:
            raise No(400, "Contact not found")
        return 201, {"task": self.tasks[self.task(contact, body["title"], body["dueDate"], body.get("assignedTo"), body.get("body", ""), body["completed"])]}

    def _task(self, contact, code, query, body):
        if code not in self.tasks or self.tasks[code]["contactId"] != contact:
            raise No(400, "Task not found")
        return 200, {"task": self.tasks[code]}

    def _change_task(self, contact, code, query, body):
        self._task(contact, code, query, body)
        self._only(body, TASK)
        self.tasks[code].update(body)
        return 200, {"task": self.tasks[code]}

    def _delete_task(self, contact, code, query, body):
        self._task(contact, code, query, body)
        if query.get("deleteTask") != "true":
            raise No(400, "This would only take the task off the contact")
        del self.tasks[code]
        return 200, {"success": True}

    # ---- notes
    @staticmethod
    def _plain(note):
        lines = re.sub(r"<br\s*/?>|</p>\s*<p>", "\n", note["body"])
        return {**note, "bodyText": html.unescape(re.sub(r"<[^>]+>", "", lines))}

    def _search_notes(self, query, body):
        self._only(body, {"relations", "limit", "skip", "sortBy", "sortOrder", "count", "query"}, ["relations"])
        if not 1 <= len(body["relations"]) <= 200:
            raise No(422, "relations must contain 1 to 200 elements")
        about = {one["recordId"] for one in body["relations"]}
        rows = [self._plain(note) for note in self.notes.values() if about & {one["recordId"] for one in note["relations"]}]
        rows.sort(key=lambda note: note[body.get("sortBy", "dateAdded")], reverse=body.get("sortOrder") == "desc")
        rows.sort(key=lambda note: not note["pinned"])  # pinned ones always come first
        return 200, {"notes": rows[body.get("skip", 0):][:min(body.get("limit", 10), 100)], "total": len(rows)}

    def _add_note(self, query, body):
        self._only(body, {"body", "relations", "userId", "title", "color", "pinned"}, ["body", "relations"])
        if body.get("userId") and body["userId"] not in self.users:
            raise No(400, "userId is not a user of this location")
        about = {one["objectKey"]: one["recordId"] for one in body["relations"]}
        return 201, self._plain(self.notes[self.note(about.get("contact"), body["body"], body.get("userId"), about.get("opportunity"))])

    def _change_note(self, code, query, body):
        if code not in self.notes:
            raise No(404, "Note not found")
        self._only(body, {"body", "title", "color", "pinned"})
        if "body" in body and not (body["body"] or "").strip():
            raise No(422, "body should not be empty")
        self.notes[code].update(body, dateUpdated=self.now())
        return 200, self._plain(self.notes[code])
