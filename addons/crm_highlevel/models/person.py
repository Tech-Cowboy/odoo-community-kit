"""The person behind a lead, and the contact in GoHighLevel. The one rule here: nobody's contact is written over with somebody else's details.

In Odoo, the details at a lead follow the customer that is chosen there. So a corrected typo and another customer look the same: a new name, a
new email. Only the first one may go to the contact. And a lead can hang at the contact of somebody else from the beginning, because somebody
typed a wrong email. So before anything goes to a contact, _highlevel_is() is asked whether that is the person at this lead. Without a clear yes
nothing goes there, and the lead says so."""
from odoo import _, api, fields, models
from odoo.tools import formatLang

from odoo.addons.phone_validation.tools.phone_validation import phone_format

from .api import HighLevelError
from .values import called, different, of_contact, plain, same_person

CONTACT = {"person": "name", "company": "companyName", "email": "email", "phone": "phone"}  # what we say, what HighLevel says
OF_CONTACT = {"person": "contact_name", "company": "partner_name", "email": "email_from", "phone": "phone"}  # what we say, what Odoo says


class Lead(models.Model):
    _inherit = "crm.lead"

    highlevel_chosen = fields.Boolean(copy=False, readonly=True)  # another customer was chosen here since both sides agreed on who it is

    def write(self, vals):
        if "partner_id" in vals:
            others = self.sudo().filtered(lambda lead: lead.highlevel_contact and lead.partner_id.id != (vals["partner_id"] or False))
            others.with_context(**self.env["highlevel.account"]._brings()).highlevel_chosen = True
        return super().write(vals)

    # ------------------------------------------------------------ here -> there
    def _highlevel_send_contact(self, names, ours, api):
        """What changed about the person. Returns how the contact is there now."""
        news = {CONTACT[name]: self._highlevel_phone() if name == "phone" else ours[name] or None for name in names}
        there = of_contact(api.call("PATCH", f"/contacts/{self.highlevel_contact}", news)["contact"])
        return {name: there[name] or ours[name] for name in names}

    def _highlevel_phone(self):
        """The number with its country, which is how HighLevel keeps it. Odoo can only add it when it knows a country, so the account helps out."""
        country = self.env["highlevel.account"]._the_one().country
        return self.phone_sanitized or phone_format(self.phone or "", country, None, force_format="E164", raise_exception=False) or None

    def _highlevel_person(self):
        """Who this lead is about. Odoo mixes: what a new customer lacks stays at the lead from the old one. So if there is a customer, only what
        stands at that one counts."""
        if customer := self.partner_id:
            company = customer.name if customer.is_company else customer.commercial_company_name
            return {"person": "" if customer.is_company else customer.name or "", "company": company or "",
                    "email": customer.email_normalized or customer.email or "", "phone": customer.phone or ""}
        ours = self._highlevel_ours()
        return {name: ours[name] for name in CONTACT}

    def _highlevel_is(self, there):
        """Is this contact there the person at this lead? Yes, if both sides meant the same person when they last agreed, and nobody has chosen
        another customer since: then whatever is different now has been corrected. Otherwise the details have to make it sure."""
        pairs = {name: (self.highlevel_agreed or {}).get(name) or ["", ""] for name in CONTACT}
        theirs, ours = ({name: pair[side] or "" for name, pair in pairs.items()} for side in (0, 1))
        if not self.highlevel_chosen and same_person(theirs, ours) is not False:
            return True
        return bool(same_person(there, self._highlevel_person()))

    def _highlevel_somebody_else(self, there):
        """What to tell people then. HighLevel's API can't give an opportunity another contact, so that takes a person."""
        ours = self._highlevel_person()
        return _("The customer here is %(here)s, in GoHighLevel it is %(there)s. That contact was left as it is, everything else goes along. If they are "
                 "one person, give both the same name and email. If not, make a new lead, or choose the other contact in GoHighLevel.",
                 here=called(ours, there), there=called(there, ours))

    def _highlevel_find_contact(self, api):
        """Somebody who is there already is found by email or phone. Only somebody new gets a new contact. Returns (contact, was it there)."""
        ours, person = self._highlevel_ours(), self._highlevel_person()
        name = ours["person"] or ours["company"] or self.name  # a contact there needs some name
        if self.highlevel_contact:  # an earlier try made it, and broke off after that. Or it found somebody else, and that has been put right
            try:
                contact = api.call("GET", f"/contacts/{self.highlevel_contact}")["contact"]
            except HighLevelError as error:
                if error.kind != "gone":
                    raise
            else:
                if same_person(of_contact(contact), {**person, "person": person["person"] or person["company"] or name}):
                    return contact, False
        if ours["email"] and (found := api.call("GET", "/contacts/lookup", email=ours["email"])["contacts"]):
            # GoHighLevel takes an email only once, so this is the one, also if it has another name
            return next((contact for contact in found if same_person(of_contact(contact), person)), found[0]), True
        if phone := self._highlevel_phone():  # two people can share a number
            found = api.call("GET", "/contacts/lookup", phone=phone)["contacts"]
            if found := [contact for contact in found if same_person(of_contact(contact), person)]:
                return found[0], True
        news = {CONTACT[name]: phone if name == "phone" else ours[name] for name in CONTACT if ours[name]}
        return api.call("POST", "/contacts", {**news, "name": name, "source": "Odoo"})["contact"], False

    @api.model
    def _highlevel_gaps(self, ours, theirs):
        """What Odoo knows about somebody, and the contact there doesn't."""
        return {name for name in CONTACT if plain(name, ours[name]) and not plain(name, theirs.get(name))}

    def _highlevel_different(self):
        """For the line at the lead: what GoHighLevel has, where both have something else. "" if nothing is."""
        agreed = self.highlevel_agreed or {}
        theirs = {name: agreed[name][0] for name in different(agreed)}
        labels = {"name": _("name"), "worth": _("worth"), "person": _("contact"), "company": _("company"), "email": _("email"), "phone": _("phone")}
        if "worth" in theirs:
            theirs["worth"] = formatLang(self.env, theirs["worth"], currency_obj=self.company_currency)
        return ", ".join(f"{label} {theirs[name] or '-'}" for name, label in labels.items() if name in theirs)

    # ------------------------------------------------------------ there -> here
    def _highlevel_follow_contact(self, row):
        """The opportunity has another contact there now: two were merged, or somebody chose another one. From now on this lead belongs to that
        one, and what it says about the person counts. Nothing that was written here about the old one goes to the new one. If there is a customer
        here, that one stays, and may be somebody else now."""
        code, ours, there = row["contact"]["id"], self._highlevel_ours(), of_contact(row["contact"])
        before, agreed = self.highlevel_chosen, self.highlevel_agreed or {}
        other = (self.partner_id or before) and not same_person(there, self._highlevel_person())
        self.write({"highlevel_contact": code, "highlevel_heard": False, "highlevel_chosen": bool(other)})  # its notes are read once more, and those we know are known
        pairs = {name: agreed.get(name) or [None, None] for name in CONTACT}
        self.highlevel_agreed = {
            **agreed, **{name: [there[name], pair[1]] if other and before else [pair[0], ours[name]] for name, pair in pairs.items()}}
