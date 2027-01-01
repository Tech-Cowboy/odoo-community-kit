"""The manager page: one request that shows all that waits, and one for each press on a button.

Nothing here has rules of its own. A button does what the same button in the app does, with the rights of whoever presses it. So there is no
sudo() in this module: what somebody may not do in the app, they can't do here either."""
import logging
from collections import defaultdict

from odoo import _, api, models
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain

from .words import one_end

FEW = 4  # how many rows of a part are shown. "See all" has the others
_logger = logging.getLogger(__name__)


class ManagerPage(models.AbstractModel):
    _name = "manager.page"
    _description = "What waits for a manager"

    def _managers_only(self):
        if not self.env.user.has_group("manager_page.group_manager"):
            raise AccessError(_("Only managers have this page."))

    def _parts(self):
        """Every model that says it is a part, of this module and of all others, the most urgent first."""
        names = set(self.env.registry.descendants(["manager.part"], "_inherit")) - {"manager.part"}
        return sorted((self.env[name] for name in names), key=lambda part: (part._urgent, part._name))

    def _part(self, name):
        """The part with a name that came from the browser, if there is one like that and this person may use it."""
        part = next((part for part in self._parts() if part._name == name), None)
        if part is None or not part._may():
            raise UserError(_("That isn't on your page."))
        return part

    # ------------------------------------------------------------ showing
    @api.model
    def show(self):
        """All that is on the page. One count and one read for each kind, however much waits."""
        self._managers_only()
        areas, shown = self.env["manager.area"].search([]), defaultdict(list)
        for part in self._parts():
            if found := self._show(part):
                shown[areas._of(part)].append(found)
        mine = areas._mine()
        mine_first = areas.sorted(lambda area: self.env.user not in area.user_ids)
        return {
            "areas": [{"id": area.id, "name": area.name, "icon": area.icon, "mine": area in mine,
                       "people": area._managers().mapped("name"), "parts": shown[area]} for area in mine_first if shown[area]],
            "ready": bool(areas._in_use()),
            **self.env["manager.day"]._load(),
        }

    def _show(self, part):
        """One kind with its number and its first rows. If it breaks, then only this one says so, and the others are still there."""
        shown = {"name": part._name, "icon": part._icon, "title": part._description}
        try:
            with self.env.cr.savepoint():
                if not part._may():
                    return None
                waiting, records = part._answerable(), part._find(limit=FEW)
                count = len(records) if len(records) < FEW else self.env[part._waits_in].search_count(waiting)
                if not count:
                    return None
                rows = [{"id": record.id, "seen": part._stamp(record), "open": part._open(record), **self._well_put(row, "text"),
                         "buttons": [self._well_put(button, "help") for button in part._buttons(record)]}
                        for record, row in zip(records, part._rows(records))]
                return {**shown, "title": part._title(), "count": count, "rows": rows, "all": {"model": part._waits_in, "domain": list(waiting)}}
        except Exception:
            _logger.exception("The part %s of the manager page is broken", part._name)
            return {**shown, "broken": True, "count": 0, "rows": []}

    def _well_put(self, thing, name):
        return {**thing, name: one_end(thing[name])} if thing.get(name) else thing

    # ------------------------------------------------------------ answering
    @api.model
    def answer(self, part, number, button, given=None, seen=None):
        """One press on a button. `given` is what they wrote or chose in the small window, `seen` is what they were looking at."""
        self._managers_only()
        part = self._part(part)
        record, gone = part._take(number)
        if gone:
            return {"gone": True, "late": True, "say": one_end(gone)}
        if seen and seen != part._stamp(record):
            return {"late": True, "say": _("This has changed since you opened the page. Please look at it once more.")}
        offered = next((one for one in part._buttons(record) if one["name"] == button), None)
        if not offered:
            raise UserError(_("That isn't possible here. Open it to see why."))
        done = getattr(part, f"_do_{button}")(record, part._given(record, offered, given))
        self.env.flush_all()  # what the app has against it, it says now, and not after the page was told that it worked
        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()  # and whoever gave something away may not be allowed to see it any more
        say, *before = done if isinstance(done, tuple) else (done,)
        answer = {"say": one_end(say), "gone": not part._find(number)}
        if before and record.has_access("read"):
            answer["undo"] = {"before": before[0], "stamp": part._stamp(record)}
        return answer

    @api.model
    def people(self, part, number):
        """Who could get this one."""
        self._managers_only()
        part = self._part(part)
        record = part._find(number)
        return {"people": part._people(record)} if record else {"gone": True, "late": True, "say": one_end(part._gone(number))}

    @api.model
    def undo(self, part, number, button, before=None, stamp=None):
        """Back to how it was, as long as nobody has changed it since. Only for whoever answered it: the stamp is right, so the last change was
        the answer."""
        self._managers_only()
        part = self._part(part)
        record, undo = self.env[part._waits_in].browse(int(number)).exists(), getattr(part, f"_undo_{button}", None)
        if not record or not undo or not record.has_access("read"):
            raise UserError(_("That can't be undone here."))
        who = part._last_by(record)
        if not record.try_lock_for_update() or stamp != part._stamp(record):
            raise UserError(_("%s has changed it since. Please open it and have a look.", who.name) if who.active and who != self.env.user else
                            _("This has changed since. Please open it and have a look."))
        if who != self.env.user:
            raise UserError(_("Only %s can take that back here.", who.name))
        return {"say": one_end(undo(record, before) or _("Undone. It waits again."))}
