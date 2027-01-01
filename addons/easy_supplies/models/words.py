"""How the page says it: "1½ bags", "about 9 days". The same words stand on the page, in messages and on what gets copied."""
import re

from odoo import api, models

PARTS = {0.25: "¼", 0.5: "½", 0.75: "¾"}
# Short signs like kg, L and oz stay as they are, and so does everything that isn't English or has a number in it.
PLAIN_WORD = re.compile(r"^[A-Za-z][a-z]{2,}$")


class EasySupplies(models.AbstractModel):
    _name = "easy.supplies"
    _description = "Supplies: What the Page Reads and Sends"

    # What a browser may keep in the context of a call. The page says what to ask, never how the system does it under sudo(): a poisoned
    # context (default_* values, picking_ids_not_to_backorder, pickings_to_detach, force_period_date and the like) could otherwise steer
    # a transfer, a count or an entry in the books. Every door into these pages starts with self = self._safe().
    _SAFE_KEYS = ("lang", "tz", "uid", "allowed_company_ids")

    @api.model
    def _safe(self):
        kept = {name: value for name, value in self.env.context.items() if name in self._SAFE_KEYS}
        return self.with_env(self.env(context=kept))

    @api.model
    def _number(self, quantity):
        """2, 1½, 0.3"""
        quantity = round(quantity, 2)
        whole, part = int(quantity), round(quantity % 1, 2)
        if part in PARTS:
            return f"{whole or ''}{PARTS[part]}"
        return f"{quantity:g}" if quantity < 100000 else f"{quantity:.0f}"

    @api.model
    def _unit_word(self, name, quantity=1):
        """Odoo's units are names, like "Bag" or "Units". In a line of text that becomes "2 bags" and "1 unit"."""
        if not PLAIN_WORD.match(name) or not (self.env.lang or "en").startswith("en"):
            return name
        one = name.lower()
        if one.endswith("s") and not one.endswith(("ss", "us")):
            one = re.sub(r"(?<=x|h|s)es$|s$", "", one)
        if 0 < quantity <= 1:
            return one
        return one + ("es" if one.endswith(("s", "x", "ch", "sh")) else "s")

    @api.model
    def _amount(self, quantity, unit):
        return f"{self._number(quantity)} {self._unit_word(unit, quantity)}"

    @api.model
    def _how_long(self, days):
        """Days in words. Nobody needs "about 43 days": the longer it is, the rounder."""
        _ = self.env._
        if days < 1:
            return _("not even a day")
        if days < 14:
            return _("about 1 day") if int(days) == 1 else _("about %s days", int(days))
        if days < 75:
            return _("about %s weeks", round(days / 7))
        if days < 365:
            return _("about %s months", round(days / 30.4))
        return _("more than a year")
