"""What the page under CRM, Configuration, GoHighLevel can do. Every method begins with _mine(), which lets nobody but administrators in."""
import re
import secrets
from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .account import SITE
from .api import NOWHERE, HighLevel, HighLevelError
from .values import changes, of_opportunity, unfilled

SHOWN = 30  # lines of the diary on the page


class Account(models.Model):
    _inherit = "highlevel.account"

    @api.model
    def page(self):
        """Everything the page shows. The key isn't part of it."""
        account, trips = self._mine(), self.env["highlevel.trip"].sudo()
        here = [("highlevel_id", "!=", False), ("highlevel_gone", "=", False)]
        leads = self.env["crm.lead"].sudo().with_context(active_test=False).search_count(here)
        base = self.env["ir.config_parameter"].sudo().get_str("web.base.url")
        waiting = trips.search([("way", "=", "out"), ("kind", "!=", "look"), ("state", "in", ("wait", "stuck"))], order="state, id", limit=SHOWN)
        diary = trips.search([("kind", "!=", "look"), ("state", "=", "done")], order="write_date desc, id desc", limit=SHOWN)
        again = fields.Datetime.to_string(account.wait_until) if account.wait_until else False
        return {
            "state": account.state, "name": account.name or "", "permissions": self._permissions(), "missing": account.missing or [],
            "leads": leads, "minutes": account.minutes,
            "teams": [{"id": team.id, "name": team.name} for team in self.env["crm.team"]._highlevel_chosen()],
            "site": account.site or SITE, "address": f"{base}/highlevel/look/{account.secret}",
            "local": (urlsplit(base).hostname or "") in ("localhost", "127.0.0.1", "0.0.0.0") or not base.startswith("https"),
            "last": fields.Datetime.to_string(account.last_look) if account.last_look else False, "calls": account.last_calls,
            "looking": bool(account._asked_for()),
            "progress": account.progress or False, "question": account.question or False,
            "trouble": {"words": account.trouble, "kind": account.trouble_kind, "again": again} if account.trouble else False,
            "waiting": [trip._for_page() for trip in waiting], "diary": [trip._for_page() for trip in diary],
        }

    @api.model
    def _permissions(self):
        """What the key has to be allowed, and what for. The names are those that HighLevel writes behind its own words for them."""
        return [
            {"what": _("Leads"), "names": ["opportunities.readonly", "opportunities.write"]},
            {"what": _("Contacts"), "names": ["contacts.readonly", "contacts.write"]},
            {"what": _("Notes"), "names": ["notes.readonly", "notes.write"]},
            {"what": _("Follow-ups"), "names": ["locations/tasks.readonly"]},
            {"what": _("Who has a lead"), "names": ["users.readonly"]},
            {"what": _("Name and time zone"), "names": ["locations.readonly"]}]

    def _asking(self, ask):
        """Ask HighLevel for somebody who waits in front of the page, and tell them what went wrong."""
        try:
            return ask()
        except HighLevelError as error:
            raise UserError(str(error)) from None

    # ------------------------------------------------------------ connect
    @api.model
    def connect(self, key="", other=False):
        """Try a key, and keep it if it opens an account. Without a key, the one we have is tried again: permissions can be added to it there."""
        account = self._mine()
        key = re.sub(r"\s", "", key or "") or account.key
        if not key:
            raise UserError(_("Paste the key first."))
        found = self._asking(lambda: account._try(HighLevel(self.env, key)))
        place = found["location"]
        if "opportunities.readonly" in found["missing"]:
            if account.state == "new":
                account.write({"key": key, "missing": found["missing"]})  # which account it opens can't be known yet
            return {"missing": found["missing"]}
        if not place:
            raise UserError(_("This account has no pipeline yet. Make one in GoHighLevel under Opportunities, Pipelines, and connect again."))
        leads = self.env["crm.lead"].sudo().with_context(active_test=False).search([("highlevel_id", "!=", False)])
        if account.location and place["id"] != account.location and leads:
            if not other:
                return {"other": {"old": account.name, "new": place.get("name") or _("another account"), "leads": len(leads)}}
            account._forget_everything()
        account.write({
            "key": key, "location": place["id"], "name": place.get("name") or account.name or _("GoHighLevel"), "business": place.get("companyId"),
            "zone": place.get("timezone"), "country": place.get("country"), "user_id": self.env.uid, "people": found["people"],
            "database": self.env["ir.config_parameter"].sudo().get_str("database.uuid"), "missing": found["missing"], "trouble": False,
            "wait_until": False, "told": False})
        if account.state == "new":
            account.state = "choose"
            if not self.env["crm.team"].sudo().with_context(active_test=False).search_count([("highlevel_id", "!=", False)], limit=1):
                account.company_id = self.env.company  # else it stays with the company that its teams belong to
        elif account.state == "on":
            account._look_at_once()
        return {"missing": found["missing"]}

    def _try(self, api):
        """What this key opens, and what it may not do yet. Writing is tried on a record that doesn't exist, so nothing changes there."""
        missing = []

        def may(method, path, body=None, **query):
            try:
                return api.call(method, path, body, **query)
            except HighLevelError as error:
                if error.kind == "scope":
                    missing.append(error.scope)
                elif error.kind in ("key", "down", "busy"):
                    raise
                return {}

        pipelines = may("GET", "/opportunities/pipelines").get("pipelines") or []
        location = next((line["locationId"] for line in pipelines if line.get("locationId")), None)
        may("PUT", f"/opportunities/{NOWHERE}", {"name": "-"})
        may("GET", "/contacts/lookup", email="nobody@example.com")
        may("PATCH", f"/contacts/{NOWHERE}", {"companyName": "-"})
        may("POST", "/notes/search", {"relations": [{"objectKey": "contact", "recordId": NOWHERE}], "limit": 1})
        may("PATCH", f"/notes/{NOWHERE}", {"body": "-"})
        may("POST", "/tasks/search", {"limit": 1})
        place = may("GET", f"/locations/{location or NOWHERE}").get("location") or {}
        users = may("GET", "/users/search", companyId=place.get("companyId") or NOWHERE, locationId=location or NOWHERE, limit=100).get("users") or []
        return {
            "location": {**place, "id": location} if location else None,
            "missing": [name for line in self._permissions() for name in line["names"] if name in missing],
            "people": {user["id"]: [user.get("name") or "", (user.get("email") or "").strip().lower()] for user in users}}

    # ------------------------------------------------------------ choose, look at what would happen, start
    @api.model
    def pipelines(self):
        account = self._mine()
        chosen = self.env["crm.team"]._highlevel_chosen().mapped("highlevel_id")
        rows = self._asking(lambda: account._api().call("GET", "/opportunities/pipelines"))["pipelines"]
        return [{"id": row["id"], "name": row["name"], "steps": [step["name"] for step in row["stages"]], "chosen": row["id"] in chosen} for row in rows]

    @api.model
    def preview(self, pipelines, closed=True):
        """What would happen. Nothing is written, neither here nor there."""
        account = self._mine()
        api = account._api()
        rows = self._asking(lambda: api.opportunities(list(pipelines)))
        names = {row["id"]: row["name"] for row in self._asking(lambda: api.call("GET", "/opportunities/pipelines"))["pipelines"]}
        known = set(self.env["crm.lead"].sudo().with_context(active_test=False).search([("highlevel_id", "!=", False)]).mapped("highlevel_id"))
        fresh = account._wanted([row for row in rows if row["id"] not in known], closed)
        teams = self.env["crm.team"]._highlevel_chosen()
        filled = (teams - account._begins(teams)).mapped("highlevel_id")
        fits, unclear = account._fits([row for row in fresh if row["pipelineId"] not in filled])
        owners = {row["assignedTo"] for row in fresh if row.get("assignedTo") and not account._user_of(row["assignedTo"])}
        count = {"open": 0, "won": 0, "lost": 0, "abandoned": 0}
        lines = {code: {"name": names.get(code, ""), **count} for code in pipelines}
        for row in rows:
            lines[row["pipelineId"]][row.get("status") or "open"] += 1
        return {
            "lines": list(lines.values()), "new": len(fresh) - len(fits), "known": len(known & {row["id"] for row in rows}),
            "joined": [{"there": row["name"], "here": fits[row["id"]].name} for row in fresh if row["id"] in fits],
            "unclear": [row["name"] for row in unclear], "owners": sorted(account._name_of(code) or _("Somebody") for code in owners), "calls": api.calls,
            "rules": self._rules()}

    @api.model
    def start(self, pipelines, closed=True):
        """From now on these pipelines are the same on both sides. The leads come with the first look, a moment later."""
        account = self._mine()
        rows = self._asking(lambda: account._api().call("GET", "/opportunities/pipelines"))["pipelines"]
        chosen = [row for row in rows if row["id"] in pipelines]
        if account.missing:
            raise UserError(_("The key may not do everything yet. Missing: %s", ", ".join(account.missing)))
        if not chosen:
            raise UserError(_("Choose at least one pipeline."))
        teams = self.env["crm.team"]._highlevel_follow(chosen, account.company_id)
        account._begins(teams).write({"highlevel_filled": False, "highlevel_started": fields.Datetime.now()})
        (self.env["crm.team"]._highlevel_chosen() - teams).highlevel_on = False
        teams.write({"highlevel_on": True, "active": True})
        account.write({"state": "on", "closed": bool(closed), "started": account.started or fields.Datetime.now(), "trouble": False, "wait_until": False})
        account._switch()
        account._look_at_once()

    def _begins(self, teams):
        """Those that are brought over from the beginning: new ones, those that were away for a while, and all of them after Disconnect."""
        runs = self.state in ("on", "paused")
        return teams.filtered(lambda team: not (runs and team.highlevel_on and team.active and team.highlevel_filled))

    def _switch(self):
        """The scheduled job is on while there is something to do. Odoo's own way to say that: in a neutralized copy, it stays off."""
        if self.state == "on" and self.env["ir.config_parameter"].sudo().get_bool("database.is_neutralized"):
            raise UserError(_("This database is a neutralized copy, in which no scheduled job runs. Use another one."))
        self.env.ref("crm_highlevel.cron").sudo().toggle("highlevel.account", [("state", "in", ("on", "paused"))])

    # ------------------------------------------------------------ while it runs
    @api.model
    def look_now(self):
        self._mine()._look_at_once()

    @api.model
    def pause(self):
        self._mine().state = "paused"

    @api.model
    def go_on(self):
        account = self._mine()
        account.state = "on"
        account._look_at_once()

    @api.model
    def decide(self, yes):
        """The answer to a question. No, for what waits to go out, means that these leads become again what they are in GoHighLevel."""
        account = self._mine().with_context(**self._quiet())
        what = (account.question or {}).get("what")
        account.write({"question": False, "allowed": what if yes else False})
        if what == "going" and not yes:
            account._take_back()
        account._look_at_once()

    def _take_back(self):
        trips = self.env["highlevel.trip"].search([("kind", "in", ("lead", "gone")), ("state", "=", "wait"), ("allowed", "=", False), ("tries", "=", 0)])
        self.env["highlevel.twin"].search([("kind", "=", "gone"), ("code", "in", trips.filtered("code").mapped("code"))]).unlink()  # they come again
        for lead in self.env["crm.lead"].browse(trips.filtered(lambda trip: trip.kind == "lead").mapped("number")).exists():
            if lead.highlevel_id and not lead.highlevel_gone:
                agreed = lead.highlevel_agreed
                gaps = unfilled(agreed)  # what only Odoo has is no change, and nothing to take back
                theirs = {**of_opportunity({}), **{name: pair[0] for name, pair in agreed.items() if name not in gaps}}
                lead._highlevel_take(theirs, set(changes(agreed, {}, lead._highlevel_ours())[1]) - gaps, self)
            else:
                lead.highlevel_kept = True
        trips.state = "dropped"

    @api.model
    def try_again(self, trip):
        """Send once more what GoHighLevel refused."""
        self._mine()
        trip = self.env["highlevel.trip"].sudo().search([("id", "=", trip), ("state", "in", ("wait", "stuck"))])
        trip.write({"state": "wait", "why": False, "next_try": fields.Datetime.now()})
        self.env.ref("crm_highlevel.cron").sudo()._trigger()

    @api.model
    def save_settings(self, minutes, site):
        account, site = self._mine(), (site or SITE).strip().rstrip("/")
        if not re.fullmatch(r"https?://[\w.-]+(:\d+)?", site):
            raise UserError(_("The address of GoHighLevel looks like https://app.gohighlevel.com, without anything behind it."))
        account.write({"minutes": min(max(int(minutes or 0), 1), 1440), "site": site})

    @api.model
    def new_address(self):
        """The old address for the workflow stops working at once."""
        self._mine().secret = secrets.token_urlsafe(24)

    @api.model
    def disconnect(self):
        """Forget the key. The leads stay here, and the opportunities there. With the same account again, everything goes on where it stopped."""
        account = self._mine()
        account.write({"key": False, "state": "new", "missing": False, "trouble": False, "wait_until": False, "question": False, "progress": False})
        self.env["highlevel.trip"].sudo().search([("state", "in", ("wait", "stuck"))]).state = "dropped"
        account._switch()

    def _forget_everything(self):
        """Another account: what stands at our records about the old one would lead to somebody else's records in the new one."""
        self = self.with_context(**self._quiet())
        for model in ("crm.lead", "crm.team", "crm.stage", "crm.lost.reason"):
            names = [name for name, field in self.env[model]._fields.items() if name.startswith("highlevel_") and field.store]
            self.env[model].search([("highlevel_id", "!=", False)]).write(dict.fromkeys(names, False))
        self.env["highlevel.twin"].search([]).unlink()
        self.env["highlevel.trip"].search([]).unlink()
        self.write({"state": "new", "started": False, "last_look": False, "notes_since": False})


class Trip(models.Model):
    _inherit = "highlevel.trip"

    def _for_page(self):
        return {
            "id": self.id, "way": self.way, "kind": self.kind, "lead": self.lead_id.id, "about": self.about or "", "words": self.words or "",
            "state": self.state, "why": self.why or "", "when": fields.Datetime.to_string(self.write_date)}
