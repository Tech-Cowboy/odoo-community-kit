"""Talking to HighLevel: the address, the key, the pace, and what goes wrong, in words that help.

The key goes into one header and nowhere else: not into an error, not into the log."""
import logging
import time

import requests

ADDRESS = "https://services.leadconnectorhq.com"
VERSION = "v4"
NOWHERE = "0" * 24  # a record that doesn't exist, to find out what a key may do without changing anything
PAUSE = 10  # seconds. HighLevel counts the calls in 10 seconds, and allows 100
_logger = logging.getLogger(__name__)


class HighLevelError(Exception):
    """HighLevel said no, or nothing. "kind" says what to do about it:

    down   nobody there, or an error on their side: again later
    busy   too many calls: again after "wait" seconds
    key    the key isn't valid: somebody has to make a new one
    scope  the key may not do this: somebody has to allow "scope"
    gone   this record isn't there any more
    no     refused, and the same again would be refused too"""

    def __init__(self, words, kind="no", code="", wait=0, scope="", details=None):
        super().__init__(words)
        self.kind, self.code, self.wait, self.scope, self.details = kind, code, wait, scope, details or {}


class HighLevel:
    """One key, and one method to call everything."""

    def __init__(self, env, key):
        self.env, self._key, self.calls = env, key, 0
        self.address = (env["ir.config_parameter"].sudo().get_str("crm_highlevel.address") or ADDRESS).rstrip("/")

    def call(self, method, path, body=None, **query):
        """What HighLevel answers. If it is busy, wait once: that's 10 seconds, and nothing is lost by them."""
        try:
            return self._once(method, path, body, query)
        except HighLevelError as error:
            if error.kind != "busy" or error.wait > PAUSE:
                raise
            time.sleep(error.wait)
            return self._once(method, path, body, query)

    def _once(self, method, path, body, query):
        self.calls += 1
        headers = {"Authorization": f"Bearer {self._key}", "Version": VERSION, "Accept": "application/json"}
        try:
            status, about, answer = self._send(method, path, body, query, headers)
        except (requests.RequestException, ValueError) as error:
            _logger.info("HighLevel did not answer %s %s: %s", method, path, type(error).__name__)
            raise HighLevelError(self.env._("GoHighLevel does not answer right now."), "down") from None
        if status < 300:
            if about.get("X-RateLimit-Remaining") == "0":
                time.sleep(PAUSE)  # the next call would be one too many
            return answer
        raise self._no(method, path, status, about, answer)

    def _send(self, method, path, body, query, headers):
        """The only line that leaves this server. The tests put a made-up account in its place."""
        answer = requests.request(method, self.address + path, json=body, params=query, headers=headers, timeout=30, allow_redirects=False)
        found = answer.json() if answer.content else {}
        return answer.status_code, answer.headers, found if isinstance(found, dict) else {}

    def _no(self, method, path, status, about, answer):
        """HighLevel has two ways to say no. Newer calls put everything into "error", older ones don't."""
        _ = self.env._
        inside = answer.get("error") if isinstance(answer.get("error"), dict) else {}
        words = inside.get("message") or answer.get("message") or ""
        words = ", ".join(words) if isinstance(words, list) else str(words)
        code = str(inside.get("code") or answer.get("code") or "")
        _logger.info("HighLevel answered %s to %s %s: %s %s", status, method, path, code, words[:200])
        if status == 429:
            today = about.get("X-RateLimit-Daily-Remaining") == "0"
            wait = int(about.get("X-RateLimit-Daily-Reset") or 3600000) / 1000 if today else PAUSE
            return HighLevelError(_("GoHighLevel says there were too many calls today.") if today else _("GoHighLevel is busy."), "busy", wait=wait)
        if status >= 500:
            return HighLevelError(_("GoHighLevel has a problem right now."), "down")
        if status == 401 and "scope" in words.lower():
            scope = permission(method, path)
            return HighLevelError(_("The key may not do this yet: %s", scope), "scope", scope=scope)
        if status == 401:
            return HighLevelError(_("GoHighLevel does not accept the key."), "key")
        if status == 404 or "not found" in words.lower() or code.endswith("_NOT_FOUND"):
            return HighLevelError(_("This is not in GoHighLevel any more."), "gone", code)
        more = [part for part in (inside.get("details"), answer.get("meta")) if isinstance(part, dict)]  # some errors have a list there
        return HighLevelError(self._refused(code, words), "no", code, details={name: value for part in more for name, value in part.items()})

    def _refused(self, code, words):
        _ = self.env._
        if "duplicate opportunity" in words.lower() or code == "OPPORTUNITY_NO_DUPLICATE":
            return _("This contact has an opportunity in this pipeline already, and your GoHighLevel account allows one. "
                     "To allow more, switch on Duplicate opportunities in its settings. It is also called Allow Multiple Opportunities per Contact.")
        if "duplicated contact" in words.lower():
            return _("Another contact in GoHighLevel has this email or phone number already.")
        if code == "OPPORTUNITY_NO_OWNER_PERMISSION":
            return _("This salesperson may not see the pipeline in GoHighLevel.")
        return _("GoHighLevel said: %s", words[:200] or code or _("no"))

    # ------------------------------------------------------------ lists
    def opportunities(self, pipelines):
        """Every opportunity of these pipelines, the oldest first. 500 with one call."""
        rows, after = [], None
        while pipelines:
            of_these, oldest_first = {"field": "pipeline_id", "operator": "eq", "value": pipelines}, {"field": "date_added", "direction": "asc"}
            body = {"limit": 500, "filters": [of_these], "sort": [oldest_first], **({"searchAfter": after} if after else {})}
            some = self.call("POST", "/opportunities/search", body)["opportunities"]
            rows += some
            if len(some) < 500:
                break
            after = some[-1]["sort"]
        return rows

    def notes(self, contacts, since=None):
        """The notes of these contacts, 200 contacts with one call. With "since", only what was written or changed after it."""
        for place in range(0, len(contacts), 200):
            about, skip = [{"objectKey": "contact", "recordId": code} for code in contacts[place:place + 200]], 0
            while True:
                newest_first = {"sortBy": "dateUpdated", "sortOrder": "desc"}
                some = self.call("POST", "/notes/search", {"relations": about, "limit": 100, "skip": skip, **newest_first})["notes"]
                yield from (note for note in some if not since or (note.get("dateUpdated") or note["dateAdded"]) >= since)
                last = some[-1] if some else None
                # Pinned notes come first, whatever their date is. So only one that isn't pinned says that the rest is older.
                if len(some) < 100 or since and not last.get("pinned") and (last.get("dateUpdated") or last["dateAdded"]) < since:
                    break
                skip += 100

    def open_tasks(self):
        """All tasks of the account that are not done, 100 with one call."""
        skip = 0
        while True:
            some = self.call("POST", "/tasks/search", {"completed": False, "limit": 100, "skip": skip})["tasks"]
            yield from ({**task, "id": task.get("id") or task.get("_id")} for task in some if not task.get("deleted"))
            if len(some) < 100:
                break
            skip += 100


def permission(method, path):
    """Which permission a call needs, the way HighLevel writes it."""
    if path.startswith("/tasks/"):
        return "locations/tasks.readonly"
    reads = method == "GET" or path.endswith("/search")
    return f"{path.split('/')[1]}.{'readonly' if reads else 'write'}"
