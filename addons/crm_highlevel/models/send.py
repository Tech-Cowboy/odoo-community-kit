"""One lead on its way to GoHighLevel. It is read there first, so that nobody's change over there is lost."""
from odoo import _, models

from .api import HighLevelError
from .person import CONTACT
from .values import agree, changes, contact_of, of_contact, of_opportunity, plain, same, who


class Lead(models.Model):
    _inherit = "crm.lead"

    def _highlevel_send(self, account, api):
        """Bring this lead and its opportunity to the same. Returns (what was done, what only a person can settle)."""
        try:
            row = api.call("GET", f"/opportunities/{self.highlevel_id}")["opportunity"]
        except HighLevelError as error:
            if error.kind != "gone":
                raise
            self._highlevel_put_away(_("Deleted in GoHighLevel, so it is archived here."))
            return _("Not there any more"), []
        if contact_of(row) and contact_of(row) != self.highlevel_contact:
            row["contact"] = row.get("contact") or api.call("GET", f"/contacts/{contact_of(row)}")["contact"]
            self._highlevel_follow_contact(row)
        theirs = of_opportunity(row)
        take, send = changes(self.highlevel_agreed or {}, theirs, self._highlevel_ours())
        if take:
            send = self._highlevel_take(theirs, take, account)
        ours = self._highlevel_ours()
        body, left = self._highlevel_body(send, account, api)
        if body:
            theirs.update(of_opportunity(api.call("PUT", f"/opportunities/{self.highlevel_id}", body)["opportunity"]))
        needs = [left.pop("step")] if "step" in left else []  # that isn't agreed on
        done = [name for name in send if name not in CONTACT and not (name == "step" and needs)]
        self.highlevel_agreed = agree(self.highlevel_agreed, done, theirs, ours, sent=True)
        self._highlevel_show_owner(theirs["owner"], account)
        account._save()  # the contact is a call of its own, and may be refused
        person = [name for name in send if name in CONTACT]
        there = {name: theirs.get(name, (self.highlevel_agreed.get(name) or [""])[0]) for name in CONTACT}
        chosen, known = self.highlevel_chosen, self._highlevel_is(there)
        if person and not known and self.highlevel_contact:  # it may have been put right there
            there = of_contact(api.call("GET", f"/contacts/{self.highlevel_contact}")["contact"])
            known = self._highlevel_is(there)
        if known:
            self.highlevel_chosen = False
        if person and not self.highlevel_contact:
            needs.append(_("GoHighLevel has no contact for this lead, so there is no place for it."))
        elif person and not known:
            needs.append(self._highlevel_somebody_else(there))
        elif person:
            news = [name for name in person if ours[name] or not chosen]  # Odoo empties the names when a customer is taken off. The contact keeps its own
            if news:
                there.update(self._highlevel_send_contact(news, ours, api))
            self.highlevel_agreed = agree(self.highlevel_agreed, person, there, ours, sent=True)
            done += news
        words = self._highlevel_words([name for name in done if name not in left], {**ours, **theirs, **{name: ours[name] for name in CONTACT}}, account)
        return ". ".join(part for part in (words, *left.values()) if part), needs

    def _highlevel_body(self, names, account, api):
        """({what HighLevel gets}, {what it can't get: why})."""
        body, left, step = {}, {}, (self.stage_id.highlevel_id or "").partition("/")
        status = self._highlevel_status()
        if "name" in names and self.name:
            body["name"] = self.name[:255]
        if "worth" in names:
            body["monetaryValue"] = max(self.expected_revenue, 0)
        if "step" in names and not self.stage_id.is_won:
            if step[2]:
                body.update(pipelineId=step[0], pipelineStageId=step[2])
            else:
                left["step"] = _("GoHighLevel has no step “%s”, so there it is still in another one.", self.stage_id.name)
        if "status" in names or "reason" in names and status == "lost":
            body["status"] = status
            if status == "lost" and self.lost_reason_id:
                body["lostReasonId"] = self.lost_reason_id._highlevel_there(api)
        if "owner" in names:
            if person := account._person_of(self.user_id):
                body["assignedTo"] = person
            else:
                left["owner"] = _("%s has no login in GoHighLevel, so the owner there stays", self.user_id.name) if self.user_id else _("The owner there stays")
        return body, left

    # ------------------------------------------------------------ a lead that isn't there yet
    def _highlevel_send_new(self, account, api, again):
        """It gets its contact, an old one or a new one, and an opportunity in the pipeline of its team. Returns the same as _highlevel_send."""
        contact, known = self._highlevel_find_contact(api)
        self.write({"highlevel_contact": contact["id"], "highlevel_gone": False, "highlevel_chosen": False})
        account._save()
        row = self._highlevel_find_again(contact, api) if again else None
        body, left = self._highlevel_body(["name", "worth", "status", "owner", "step"], account, api)
        if not row:
            if "pipelineStageId" not in body:
                # Won is no step there, and one that somebody added in Odoo isn't either. So it begins at the first one that GoHighLevel has.
                first = self._stage_find(domain=[("is_won", "=", False), ("highlevel_id", "!=", False)]).highlevel_id
                if first:
                    body.update(pipelineId=first.partition("/")[0], pipelineStageId=first.partition("/")[2])
            about = {"name": self.name[:255], "contactId": contact["id"], "source": self.source_id.name or "Odoo"}
            row = api.call("POST", "/opportunities/", {**body, **about})["opportunity"]
        theirs, ours = {**of_opportunity(row), **of_contact(contact)}, self._highlevel_ours()
        self.write({"highlevel_id": row["id"], "highlevel_since": self.create_date, "highlevel_heard": False})
        self.highlevel_agreed = agree({}, ours, theirs, ours)
        sure = self._highlevel_is(theirs)  # the email can belong to somebody else. Then each side keeps what it has
        gaps = self._highlevel_gaps(ours, theirs) if sure else set()
        open_ends = {name: [theirs.get(name), None] for name in gaps | ({"step"} & left.keys())}  # counts as changed here, until it is there
        self.highlevel_agreed = {**self.highlevel_agreed, **open_ends}
        self._highlevel_show_owner(theirs["owner"], account)
        self._message_log(body=_("This lead is in GoHighLevel now, pipeline %s.", self.team_id.name))
        lacks = {name for name in CONTACT if plain(name, theirs[name]) and not plain(name, ours[name]) and not same("person", theirs[name], who(ours))}
        if known and sure and lacks and not self.partner_id:  # somebody who was there already, and of whom GoHighLevel knows more
            self._highlevel_take(theirs, lacks, account)
        if gaps:  # somebody who was there already, and of whom Odoo knows more
            account._save()  # it is a call of its own, and may be refused
            self.highlevel_agreed = agree(self.highlevel_agreed, gaps, self._highlevel_send_contact(gaps, ours, api), ours, sent=True)
        return _("New there"), [left["step"]] if "step" in left else []

    def _highlevel_find_again(self, contact, api):
        """The last try broke off, so nobody knows whether it arrived. If it did, it is there without a lead here."""
        wanted = {"contact_id": contact["id"], "pipeline_id": self.team_id.highlevel_id}
        filters = [{"field": name, "operator": "eq", "value": value} for name, value in wanted.items()]
        rows = api.call("POST", "/opportunities/search", {"limit": 100, "filters": filters})["opportunities"]
        known = self.search([("highlevel_id", "in", [row["id"] for row in rows])]).mapped("highlevel_id")
        return next((row for row in rows if row["id"] not in known and plain("name", row["name"]) == plain("name", self.name[:255])), None)
