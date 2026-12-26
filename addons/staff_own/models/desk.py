from odoo import api, models


class StaffDesk(models.AbstractModel):
    """The start page: what waits for whoever opens it. It has no data of its own. Each package looks up its part with the rights of the
    reader, so nobody finds something here that they couldn't open anyway."""
    _name = "staff.desk"
    _description = "Staff Desk"

    @api.model
    def load(self):
        return {"parts": sorted((part for part in self._parts() if part["lines"]), key=lambda part: part["order"]), "buttons": self._buttons()}

    @api.model
    def _parts(self):
        """A list of {"order": place on the page (from 100 on: for managers), "name", "icon", "lines": [{
            "name", "text", "side": in bold on the right, "late": True for the ones to look at first,
            "action" and "id" (or "context", for a list): what a press on the line opens,
            "button", "model", "method", "ids": a button that does something right here, after the question in "confirm" if there is one,
            "seen": what goes along with it, so that the method can tell whether something was changed since}]}"""
        return []

    @api.model
    def _buttons(self):
        """What is started from here: a list of {"name", "icon", "action"}."""
        return []
