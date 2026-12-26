"""The two directions, and the comparison.

Only what changed is written, never the whole lead. If the same thing changed on both sides, ours wins: whoever follows up on a lead is here.
Everything in this file runs in the queue, with from_bridge in the context, so nothing is sent back where it came from."""
from datetime import timedelta

from odoo import _, api, fields, models

from .names import NAMED
from .talk import TALK

MANY = 20  # leads missing at once: more than anybody deletes by hand
DAYS = 60  # how long the comparison looks after a lead that is closed
NOTHING = [None, None]


class Lead(models.Model):
    _inherit = "crm.lead"

    # ------------------------------------------------------------ Enterprise -> Community
    @api.model
    def _bridge_in(self, number):
        rows, lead = self._bridge_read([number]), self.search([("bridge_lead", "=", number)])
        if not rows:
            return lead._bridge_gone() if lead else "Not there any more"
        if not lead:
            return self._bridge_add(rows[0])
        theirs, agreed, ours = rows[0]["values"], lead.bridge_agreed or {}, lead._bridge_ours()
        news = {}
        for name, value in theirs.items():
            their_last, our_last = agreed.get(name, NOTHING)
            if value != their_last and (ours[name] == our_last or ours[name] == value):
                news[name] = value
        if lead.bridge_with and self._bridge_login(theirs["user_id"]):  # whoever has it there got a login here
            news["user_id"] = theirs["user_id"]
        if news:
            lead._bridge_take(news, rows[0])
        return f"{lead.name}. " + (", ".join(news) or "No change")

    @api.model
    def _bridge_add(self, row):
        """A lead we don't have yet."""
        theirs = row["values"]
        if theirs["status"] != "open":
            return f"{theirs['name']}. Closed, stays there"
        if not self._bridge_wanted(theirs["team_id"]):
            return f"{theirs['name']}. Stays there, by the setting"
        if self.search_count([("bridge_lead", "=", 0), ("name", "=", theirs["name"])]) and row["made_by"] == self.env["staff.bridge.enterprise"]._me():
            return f"{theirs['name']}. Made here, its number follows"
        # Odoo looks up new leads at a paid service, with their email address. Enterprise does that itself if it should, so not once more from here.
        looked_up = {"iap_enrich_done": True} if "iap_enrich_done" in self._fields else {}
        lead = self.create({**self._bridge_to_here(theirs, row), "bridge_lead": row["number"], **looked_up})
        lead._bridge_agree(theirs, theirs)
        lead._bridge_hear(self._bridge_talk([("res_id", "=", row["number"])]))
        for todo in self.env["mail.activity"]._bridge_read([("res_id", "=", row["number"]), ("active", "=", True)]):
            self.env["mail.activity"]._bridge_in(todo["number"])
        return f"{lead.name}. Added"

    def _bridge_take(self, news, row):
        """Write their news here. Losing and reopening are more than a value, so Odoo's own buttons do that."""
        state, values = news.get("status"), self._bridge_to_here(news, row)
        if state in ("open", "won") and not self.active:
            self.action_restore()
        self.write(values)
        if state == "lost":  # everyday work, so the Safety net doesn't count it as a removal (bridge_ended). Archiving counts.
            self.with_context(bridge_ended=True).action_set_lost(lost_reason_id=values.get("lost_reason_id", self.lost_reason_id.id))
        elif state == "archived":
            self.action_archive()
        self._bridge_agree(news, row["values"])

    def _bridge_agree(self, names, theirs):
        """Remember how both sides look now, for these names."""
        ours = self._bridge_ours()
        self.bridge_agreed = {**(self.bridge_agreed or {}), **{name: [theirs[name], ours[name]] for name in names}}

    # ------------------------------------------------------------ Community -> Enterprise
    @api.model
    def _bridge_out(self, number):
        lead = self.browse(number).exists()
        if not lead:
            return "Deleted in the meantime"
        if not lead._bridge_travels() or not lead.bridge_lead and not lead.active:
            return f"{lead.name}. Stays here"
        if not lead.bridge_lead:
            return lead._bridge_make_there()
        rows = self._bridge_read([lead.bridge_lead])
        if not rows:
            return lead._bridge_gone()
        agreed, ours = lead.bridge_agreed or {}, lead._bridge_ours()
        news = {name: value for name, value in ours.items() if value != agreed.get(name, NOTHING)[1]}
        return lead._bridge_send(news, rows[0]) if news else f"{lead.name}. No change"

    def _bridge_make_there(self):
        """If an earlier try broke off halfway, the lead is there already. Then only its number is missing."""
        there, since = self.env["staff.bridge.enterprise"], self.create_date - timedelta(hours=1)
        same = [("create_uid", "=", there._me()), ("name", "=", self.name), ("create_date", ">=", fields.Datetime.to_string(since))]
        found = there._ask("crm.lead", "search", domain=same, context={"active_test": False})
        known = self.search([("bridge_lead", "in", found)]).mapped("bridge_lead")
        found = [number for number in found if number not in known]
        ours = self._bridge_ours()
        if found:
            self.bridge_lead = found[0]
            return self._bridge_send(ours, self._bridge_read(found[:1])[0])
        values, missing = self._bridge_to_there(ours, {"tags": [], "staff": [], "values": {"type": self.type}})
        self.bridge_lead = there._ask("crm.lead", "create", vals_list=[{**values, "type": self.type}], context={"mail_create_nosubscribe": True})[0]
        self._bridge_agree(ours, self._bridge_read([self.bridge_lead])[0]["values"])
        for todo in self.activity_ids:  # what was planned before this lead travelled
            self.env["staff.bridge.job"]._add_work("out", "lead_todo", todo.id, once=True)
        return f"{self.name}. Made there" + self._bridge_note(ours, missing)

    def _bridge_send(self, news, row):
        there, lead, before = self.env["staff.bridge.enterprise"], [row["number"]], row["values"]["status"]
        values, missing = self._bridge_to_there(news, row)
        state = news.get("status")
        if state in ("open", "won") and before in ("lost", "archived"):
            there._ask("crm.lead", "action_restore", ids=lead)
        if values:
            there._ask("crm.lead", "write", ids=lead, vals=values)
        if state == "lost":
            there._ask("crm.lead", "action_set_lost", ids=lead, lost_reason_id=values.get("lost_reason_id", False))
        elif state == "archived":
            there._ask("crm.lead", "action_archive", ids=lead)
        after = self._bridge_read(lead)
        if after:  # what Enterprise made of it, for example of a phone number
            self._bridge_agree(news, after[0]["values"])
        return f"{self.name}. {', '.join(news)} sent" + self._bridge_note(news, missing)

    def _bridge_note(self, news, missing):
        """A stage, a team or a reason that Enterprise doesn't have, and that the bridge user may not make. The lead says so."""
        if NAMED.keys() & news.keys():
            self.bridge_missing = ", ".join(missing) or False
        return f". Not there: {', '.join(missing)}" if missing else ""

    # ------------------------------------------------------------ gone on one side
    def _bridge_gone(self):
        """Deleted in Enterprise, or merged with another lead. A merged lead takes its conversation along, and that shows where it went."""
        said = self.env["mail.message"].search([("model", "=", self._name), ("res_id", "=", self.id), ("message_type", "in", TALK)])
        moved = [("message_id", "in", said.mapped("message_id")), ("model", "=", self._name)]
        rows = self.env["staff.bridge.enterprise"]._ask("mail.message", "search_read", domain=moved, fields=["res_id"], limit=1) if said else []
        kept = self.browse()
        if rows:
            self._bridge_in(rows[0]["res_id"])
            kept = self.search([("bridge_lead", "=", rows[0]["res_id"])])
        self.write({"active": False, "bridge_lead": 0, "bridge_agreed": False, "bridge_with": False})
        if not kept:
            self._message_log(body=_("This lead was deleted in Enterprise, so it was archived here."))
            return f"{self.name}. Deleted there, archived here"
        said.write({"res_id": kept.id})
        said.attachment_ids.filtered(lambda file: file.res_model == self._name).write({"res_id": kept.id})
        self.activity_ids.write({"res_id": kept.id})
        self._message_log(body=_("This lead was merged with “%s” in Enterprise. Its conversation is there now.", kept.name))
        return f"{self.name}. Merged there with {kept.name}"

    @api.model
    def _bridge_archive_there(self, number):
        there = self.env["staff.bridge.enterprise"]
        if not there._ask("crm.lead", "search_count", domain=[("id", "=", number), ("active", "=", True)]):
            return "Not open there any more"
        there._ask("crm.lead", "action_archive", ids=[number])
        return "Deleted here, archived there"

    # ------------------------------------------------------------ the safety net
    @api.model
    def _bridge_compare(self):
        """Read both sides, and queue whatever is different or was missed. This is also what brings the first leads over."""
        teams, jobs = self._bridge_teams(), self.env["staff.bridge.job"]
        if teams is None:
            return 0
        recent = fields.Datetime.now() - timedelta(days=DAYS)
        ours = self.search(["|", "&", ("active", "=", True), ("won_status", "!=", "won"), ("write_date", ">=", recent)])._bridge_travels()
        here = {lead.bridge_lead: lead for lead in ours if lead.bridge_lead}
        there = {row["number"]: row for row in self._bridge_read(domain=["|", ("id", "in", sorted(here)), *self._bridge_open_there(teams)])}
        missing = here.keys() - there.keys()
        if len(missing) > MANY:
            text = f"{len(missing)} leads are missing in Enterprise at once. They are kept here. Check the address and what the bridge user may see."
            if not jobs.search_count([("kind", "=", "lead"), ("result", "=", text)], limit=1):
                jobs.create({"direction": "in", "kind": "lead", "number": 0, "contact": 0, "state": "failed", "result": text})
            missing = set()
        into, out = set(missing), self.browse()
        waits = {number: row["values"]["user_id"] for number, row in there.items() if number in here and here[number].bridge_with}
        logins = {who for who in set(waits.values()) if self._bridge_login(who)}
        for number, row in there.items():
            agreed = here[number].bridge_agreed or {} if number in here else {}
            if any(value != agreed.get(name, NOTHING)[0] for name, value in row["values"].items()) or waits.get(number) in logins:
                into.add(number)
        for lead in ours:
            agreed = lead.bridge_agreed or {}
            if lead.bridge_lead not in there and lead.bridge_lead:
                continue
            changed = any(value != agreed.get(name, NOTHING)[1] for name, value in lead._bridge_ours().items())
            if changed if lead.bridge_lead else lead.active and lead.won_status != "won":
                out |= lead
        for number in into:
            jobs._add_work("in", "lead", number, once=True)
        for lead in out:
            jobs._add_work("out", "lead", lead.id, once=True)
        both = sorted(here.keys() & there.keys())
        said = self._bridge_missed(both)
        for number in said:
            jobs._add_work("in", "lead_message", number, once=True)
        todos = self.env["mail.activity"].with_context(active_test=False)._bridge_compare(self.browse([here[number].id for number in both]))
        return len(into) + len(out) + len(said) + todos

    @api.model
    def _bridge_open_there(self, teams):
        """The open leads of Enterprise that travel, as a search. "Open" is neither won, lost nor archived."""
        there = self.env["staff.bridge.enterprise"]
        open_ones = [("active", "=", True), ("won_status", "!=", "won")]
        if not teams:
            return ["&", *open_ones]
        rows = there._ask("crm.team", "search_read", domain=[], fields=["name"])
        return ["&", ("team_id", "in", [row["id"] for row in rows if row["name"].strip().lower() in teams]), "&", *open_ones]
