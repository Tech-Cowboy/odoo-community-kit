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
HERE = 50  # how many of them for whoever answers several at once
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
    def show(self, more=None):
        """All that is on the page. One count and one read for each kind, however much waits. `more` is the part with more rows than usual."""
        self._managers_only()
        areas, shown = self.env["manager.area"].search([]), defaultdict(list)
        for part in self._parts():
            if found := self._show(part, HERE if part._name == more else FEW):
                shown[areas._of(part)].append(found)
        mine = areas._mine()
        mine_first = areas.sorted(lambda area: self.env.user not in area.user_ids)
        return {
            "areas": [{"id": area.id, "name": area.name, "icon": area.icon, "mine": area in mine,
                       "people": area._managers().mapped("name"), "parts": shown[area]} for area in mine_first if shown[area]],
            "ready": bool(areas._in_use()),
            **self.env["manager.day"]._load(),
        }

    def _show(self, part, limit=FEW):
        """One kind with its number and its first rows. If it breaks, then only this one says so, and the others are still there."""
        shown = {"name": part._name, "icon": part._icon, "title": part._description}
        try:
            with self.env.cr.savepoint():
                if not part._may():
                    return None
                waiting, records = part._answerable(), part._find(limit=limit)
                count = len(records) if len(records) < limit else self.env[part._waits_in].search_count(waiting)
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
            return {"late": True, "say": self._changed()}
        say, before, _offered = self._press(part, record, button, given)
        answer = {"say": one_end(say), "gone": not part._find(number)}
        if before and record.has_access("read"):
            answer["undo"] = {"before": before[0], "stamp": part._stamp(record)}
        return answer

    def _changed(self):
        return _("This has changed since you opened the page. Please look at it once more.")

    def _press(self, part, record, button, given, several=False):
        """What the button does, what it says, and what Undo needs."""
        offered = next((one for one in part._buttons(record) if one["name"] == button and (one.get("many") or not several)), None)
        if not offered:
            raise UserError(_("That isn't possible here. Open it to see why."))
        done = getattr(part, f"_do_{button}")(record, part._given(record, offered, given))
        self.env.flush_all()  # what the app has against it, it says now, and not after the page was told that it worked
        self.env.invalidate_all()
        self.env.transaction.invalidate_access_cache()  # and whoever gave something away may not be allowed to see it any more
        say, *before = done if isinstance(done, tuple) else (done,)
        return say, before, offered

    @api.model
    def answer_many(self, part, rows, button, given=None):
        """The same button for several rows, each as if it were pressed alone. What can't be answered is named, and holds up none of the others.
        rows: the number of each, and what they were looking at."""
        self._managers_only()
        part, waiting, failed, said, half, undo, sentence, who = self._part(part), [], [], {}, [], [], "", ""
        for number, seen in rows[:HERE]:  # all of them are looked at and held before the first one is answered
            record, gone = part._take(number)
            if gone or seen != part._stamp(record):
                failed.append({"id": number, "say": one_end(gone or self._changed())})
            else:
                waiting.append(record.id)
        for number in waiting:
            try:
                with self.env.cr.savepoint():
                    if not (record := part._find(number)):  # one of the others has settled it
                        raise UserError(part._gone(number))
                    who = who or next((one["name"] for one in part._people(record) if one["id"] == given), "")
                    say, before, offered = self._press(part, record, button, given, several=True)
            except UserError as error:
                failed.append({"id": number, "say": one_end(error.args[0])})
                continue
            said[number], sentence = one_end(say), offered["many"]
            half += filter(None, [part._half(record)])
            if before:
                undo.append((record, before[0]))
        still = part._find_all(said)
        if len(said) > 1:
            words = [one_end(sentence % {"count": len(said) - len(half), "who": who})] if len(said) > len(half) else []
            words += [one_end(one % {"count": half.count(one)}) for one in dict.fromkeys(half)]
        else:
            words = list(said.values())
        if still and len(said) > 1 and not half:
            words.append(_("%(count)s still wait: %(why)s", count=len(still), why=said[still[0].id]))
        return {"say": " ".join(words), "failed": failed, "gone": [number for number in said if number not in still.ids],
                "undo": [[record.id, before, part._stamp(record)] for record, before in undo if record.has_access("read")]}

    @api.model
    def people(self, part, number):
        """Who could get this one. With several numbers: who could get all of them."""
        self._managers_only()
        part, shared = self._part(part), None
        for one in number if isinstance(number, list) else [number]:
            if record := part._find(one):
                people = part._people(record)
                shared = people if shared is None else [person for person in shared if person["id"] in {other["id"] for other in people}]
            elif one == number:
                return {"gone": True, "late": True, "say": one_end(part._gone(number))}
        return {"people": shared or []}

    @api.model
    def undo(self, part, number, button, before=None, stamp=None):
        """Back to how it was, as long as nobody has changed it since. Only for whoever answered it: the stamp is right, so the last change was
        the answer."""
        self._managers_only()
        part = self._part(part)
        record = self._undoable(part, number, button, stamp)
        return {"say": one_end(getattr(part, f"_undo_{button}")(record, before) or _("Undone. It waits again."))}

    def _undoable(self, part, number, button, stamp):
        record = self.env[part._waits_in].browse(int(number)).exists()
        if not record or not hasattr(part, f"_undo_{button}") or not record.has_access("read"):
            raise UserError(_("That can't be undone here."))
        who = part._last_by(record)
        if not record.try_lock_for_update() or stamp != part._stamp(record):
            raise UserError(_("%s has changed it since. Please open it and have a look.", who.name) if who.active and who != self.env.user else
                            _("This has changed since. Please open it and have a look."))
        if who != self.env.user:
            raise UserError(_("Only %s can take that back here.", who.name))
        return record

    @api.model
    def undo_many(self, part, rows, button):
        """All of them back. rows: the number of each, how it was before, and its stamp. Who changed one since keeps what they did."""
        self._managers_only()
        part, ready, failed, done, told = self._part(part), [], [], 0, False
        for number, before, stamp in rows[:HERE]:
            try:
                ready.append((self._undoable(part, number, button, stamp), before))
            except UserError as error:
                failed.append({"id": number, "say": error.args[0]})
        for record, before in ready:
            try:
                with self.env.cr.savepoint():
                    told = bool(getattr(part, f"_undo_{button}")(record, before)) or told
                    self.env.flush_all()
                done += 1
            except UserError as error:
                failed.append({"id": record.id, "say": error.args[0]})
        words = [_("Undone. %s wait again.", done)] if done > 1 else [_("Undone. It waits again.")] if done else []
        if told:
            words.append(_("Whoever had heard of it got a message."))
        return {"say": " ".join(words), "failed": failed}
