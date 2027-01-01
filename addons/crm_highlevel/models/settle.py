"""One lead and its opportunity: what each side says, and bringing both to the same."""
from datetime import timezone

from odoo import _, api, fields, models
from odoo.tools import format_date, formatLang

from .person import OF_CONTACT
from .rules import CHANGE
from .steps import WON
from .values import agree, changes, contact_of, moment, of_opportunity, plain


class Lead(models.Model):
    _inherit = "crm.lead"

    # ------------------------------------------------------------ how it looks here
    def _highlevel_status(self):
        if self.won_status in ("won", "lost"):
            return self.won_status
        return "open" if self.active else "abandoned"

    def _highlevel_ours(self):
        """In Odoo's own words: numbers of steps, users and reasons. values.py keeps both words side by side, so nobody has to translate."""
        return {
            "name": self.name or "", "step": self.stage_id.id, "status": self._highlevel_status(), "worth": self.expected_revenue, "owner": self.user_id.id,
            "reason": self.lost_reason_id.id, "person": self.contact_name or (self.partner_id.name if not self.partner_id.is_company else "") or "",
            "company": self.partner_name or "", "email": self.email_normalized or self.email_from or "", "phone": self.phone or ""}

    # ------------------------------------------------------------ there -> here
    @api.model
    def _highlevel_create(self, rows, account, context):
        """New leads, the way they are there: with the day they came in, and the day they were won or lost. "context" says whether rules rest."""
        values, all_theirs = [], []
        for row in rows:
            theirs = of_opportunity(row)
            stage, more = self._highlevel_place(theirs)
            source = (row.get("source") or "").strip()
            values.append({
                "type": "opportunity", "name": theirs["name"] or theirs.get("person") or _("Lead"), "team_id": stage.team_ids[:1].id, "stage_id": stage.id,
                "company_id": account.company_id.id, "expected_revenue": theirs["worth"], **more, **account._owner_here(theirs["owner"]),
                **{name: theirs.get(ours) or False for ours, name in OF_CONTACT.items()},
                **({"source_id": self._find_or_create_record("utm.source", source).id} if source else {}),
                **({"iap_enrich_done": True} if "iap_enrich_done" in self._fields else {}),  # nobody pays Odoo for looking up these
                **({"date_closed": moment(row.get("lastStatusChangeAt"))} if theirs["status"] in ("won", "lost") else {}),
                "highlevel_id": row["id"], "highlevel_contact": contact_of(row), "highlevel_since": fields.Datetime.now()})
            all_theirs.append(theirs)
        self.env.flush_all()
        leads, bodies = self.with_context(**context).create(values), {}
        leads.env.flush_all()
        leads = leads.with_env(self.env)
        left, touched = leads.exists(), {number for _rule, number in context.get(CHANGE, ())}
        for lead, row, theirs, written in zip(leads, rows, all_theirs, values):
            if lead not in left:  # a rule of somebody's sorts out what nobody needs
                continue
            ours = lead._highlevel_ours()
            lead.highlevel_agreed = agree({}, ours, theirs, self._highlevel_written(ours, written, theirs) if lead.id in touched else ours)
            if changes(lead.highlevel_agreed, {}, ours)[1]:  # a rule of somebody's has changed it already
                lead._highlevel_tell_again(allowed=True)
            when = moment(row.get("createdAt")) or lead.create_date
            # Odoo writes this day by itself, and reports would show years of leads as new today.
            self.env.cr.execute("UPDATE crm_lead SET create_date = %s WHERE id = %s", [when, lead.id])
            day = when.replace(tzinfo=timezone.utc).astimezone(account._zone()).date()  # as people there would say it
            bodies[lead.id] = _(
                "From GoHighLevel, pipeline %(pipeline)s. It came in there on %(day)s.", pipeline=lead.team_id.name, day=format_date(self.env, day))
        left.invalidate_recordset(["create_date"])
        left._message_log_batch(bodies=bodies)
        return left

    @api.model
    def _highlevel_written(self, ours, values, theirs):
        """How a lead was when these values had been written, in the words of _highlevel_ours(). A rule of somebody's may have changed it right
        after that. That is their change, and has to go to GoHighLevel. So it is not what both sides agree on."""
        here = {"name": "name", "step": "stage_id", "worth": "expected_revenue", "owner": "user_id", "reason": "lost_reason_id", **OF_CONTACT}
        here = {name: values[field] for name, field in here.items() if field in values and (name != "step" or values[field])}
        return {**ours, **here, **({"status": theirs["status"]} if "active" in values else {})}

    @api.model
    def _highlevel_place(self, theirs):
        """(the step here, what else says whether it is open, won, lost or given up)."""
        stages, status = self.env["crm.stage"], theirs["status"]
        stage = stages._highlevel_step(f"{theirs['step'].partition('/')[0]}/{WON}" if status == "won" else theirs["step"])
        reason = self.env["crm.lost.reason"]
        if status == "lost" and theirs["reason"]:
            reason = reason.search([("highlevel_id", "=", theirs["reason"])], limit=1)
        return stage, {
            "won": {"active": True, "probability": 100, "lost_reason_id": False},
            "lost": {"active": False, "probability": 0, "automated_probability": 0, "lost_reason_id": reason.id},
            "abandoned": {"active": False, "probability": 1, "lost_reason_id": False},  # archived. With 0 % it would be a lost one
        }.get(status, {"active": True, "lost_reason_id": False})

    def _highlevel_take(self, theirs, names, account, said=""):
        """What changed there, and only that. A customer's own record in Odoo is nobody's to change from outside: it may be on invoices, and if
        it has a login, Odoo sends new passwords to its email. So then the lead only says what is different there. Returns what somebody's
        rule has changed here because of it, and GoHighLevel has to hear of."""
        names, was, moved = set(names), self._highlevel_status(), False
        kept = names & set(OF_CONTACT) and (self.partner_id or not self._highlevel_is(theirs))
        values = {field: theirs[name] for name, field in (("name", "name"), ("worth", "expected_revenue")) if name in names}
        if "owner" in names:
            values["user_id"] = account._owner_here(theirs["owner"])["user_id"]
        if not kept:
            values.update({field: theirs[name] or False for name, field in OF_CONTACT.items() if name in names})
        if names & {"step", "status", "reason"}:
            stage, more = self._highlevel_place(theirs)
            if not stage:  # a step that was made this minute. The next look knows it
                names -= {"step", "status", "reason"}
            else:
                moved = theirs["status"] != was or theirs["status"] == "won" and not self.active
                values.update(more if moved else {"lost_reason_id": more["lost_reason_id"]}, team_id=stage.team_ids[:1].id, stage_id=stage.id)
        before, here = self._highlevel_ours(), self._convert_to_write({field: self[field] for field in values})
        news = {field: value for field, value in values.items() if value != here[field] or moved and field in more}
        touched = bool(news) and self._highlevel_change(news, theirs["step"].partition("/")[0])
        if news.get("active") and was != "open" and self._highlevel_status() == "open":
            self._compute_probabilities()  # as Odoo does when somebody restores a lead: how likely it is, is worked out again
            self.probability = self.automated_probability
            self.env.flush_all()  # in here, where rules rest
        if "owner" in names:
            self._highlevel_show_owner(theirs["owner"], account)
        settled = names | ({"step", "status", "reason"} if "stage_id" in values else set())  # one brings the others along: won is a step here
        written = self._highlevel_written(before, values, theirs) if touched else self._highlevel_ours()
        self.highlevel_agreed = agree(self.highlevel_agreed, settled, theirs, written)
        if words := said or self._highlevel_words(names, theirs, account):
            if kept and not said:
                words = _("%s. The customer in Odoo was not changed", words)
            self._message_log(body=said or _("In GoHighLevel: %s", words))
            self.env["highlevel.trip"]._note("lead", self, words)
        return changes(self.highlevel_agreed, {}, self._highlevel_ours())[1]

    def _highlevel_words(self, names, theirs, account):
        """What changed, for people to read."""
        said, status = [], theirs.get("status")
        if "status" in names:
            reason = self.lost_reason_id.name if status == "lost" else ""
            said.append({"won": _("won"), "lost": _("lost (%s)", reason) if reason else _("lost"), "abandoned": _("given up")}.get(status) or _("open again"))
        elif "reason" in names and self.lost_reason_id:
            said.append(_("reason %s", self.lost_reason_id.name))
        if "step" in names and status == "open":
            said.append(_("moved to %s", self.stage_id.name))
        if "worth" in names:
            said.append(_("worth %s", formatLang(self.env, self.expected_revenue, currency_obj=self.company_currency)))
        if "owner" in names:
            said.append(_("with %s", account._name_of(theirs["owner"]) or _("nobody")))
        if "name" in names:
            said.append(_("name %s", self.name))
        labels = {"person": _("contact"), "company": _("company"), "email": _("email"), "phone": _("phone")}
        return ", ".join(said + [f"{label} {theirs.get(name) or '-'}" for name, label in labels.items() if name in names])

    def _highlevel_join(self, row, account):
        """A lead that was here already, and the opportunity that fits. Nothing is written over: each side gets what it lacks. Only the step
        comes from there, because the lead moves into that pipeline."""
        theirs, ours = of_opportunity(row), self._highlevel_ours()
        self.write({
            "highlevel_id": row["id"], "highlevel_contact": contact_of(row), "highlevel_since": fields.Datetime.now(), "highlevel_heard": False,
            "highlevel_chosen": False, **({"type": "opportunity", "date_conversion": fields.Datetime.now()} if self.type == "lead" else {})})
        self.highlevel_agreed = agree({}, ours, theirs, ours)
        lacks = {name for name in ours if plain(name, theirs.get(name)) and not plain(name, ours[name])}
        sure = self._highlevel_is(theirs)
        self._highlevel_take(theirs, {"step", "status", *lacks}, account, said=_("Linked with “%s”, which is in GoHighLevel already", theirs["name"]))
        self._highlevel_show_owner(theirs["owner"], account)
        if missing := {name for name in ours if plain(name, ours[name]) and not plain(name, theirs.get(name))} - {"status", "step"} - (set() if sure else set(OF_CONTACT)):
            self.highlevel_agreed = {**self.highlevel_agreed, **{name: [theirs.get(name), None] for name in missing}}  # counts as changed here
            self._highlevel_tell_again(allowed=True)  # nobody changed anything: it is what an administrator started

    def _highlevel_show_owner(self, code, account):
        """If somebody else has it there, the lead says so. Also if that is somebody without a login here."""
        user = account._user_of(code) if code else self.user_id
        self.highlevel_owner = account._name_of(code) if code and (not user or user != self.user_id) else False

    def _highlevel_put_away(self, why):
        values = {"active": False, "highlevel_gone": True}
        if self.won_status == "pending" and not 0 < self.probability < 100:
            values["probability"] = 1  # archived. With 0 % it would be a lost one
        self._highlevel_change(values, self._highlevel_pipeline())
        self._message_log(body=why)
        self.env["highlevel.trip"]._note("lead", self, why)

    def _highlevel_back(self, theirs, account):
        self.highlevel_gone = False
        return self._highlevel_take(theirs, ["step", "status", "worth", "owner"], account)
