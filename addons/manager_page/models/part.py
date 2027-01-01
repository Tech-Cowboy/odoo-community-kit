"""A part of the page: everything of the same sort that needs an answer, like the late tasks.

Every part is a small model of its own. It says what waits, how a row of it looks, and what its buttons do. The page finds them by itself: a
new one in a module of your own is there as soon as that module is installed. docs/manager-page.md shows a complete one."""
from datetime import datetime, timedelta

from odoo import _, models
from odoo.exceptions import UserError
from odoo.fields import Domain


class ManagerPart(models.AbstractModel):
    _name = "manager.part"
    _inherit = "manager.words"
    _description = "Part of the manager page"

    _waits_in = ""  # the model that the rows come from. While its app isn't installed, this part isn't there either
    _area = "manager_page.area_team"  # where it stands on the page, see data/areas.xml
    _urgent = 50  # the lower, the further up in its area
    _icon = "inbox"
    _first = "id"  # which rows come first

    # ------------------------------------------------------------ what every part says about itself
    def _title(self):
        raise NotImplementedError

    def _waiting(self):
        """What waits for an answer of the person who looks, as a search domain. "See all" opens the same ones."""
        raise NotImplementedError

    def _row(self, record):
        """How it looks: a title, and if you like a text, a quote, a side (an amount), late (in red), chips, and a face or a day in front."""
        return {"title": record.display_name}

    def _buttons(self, record):
        """The one or two buttons that answer it, the usual one first, each with a name and a label. A button "approve" calls _do_approve,
        and "Undo" calls _undo_approve. With "ask", a small window comes first: "sure", "why", "who" or "when". With "many", it can be pressed
        for several rows at once. It is what the page says then, like "Approved: %(count)s." or "Given to %(who)s: %(count)s."."""
        return []

    # ------------------------------------------------------------ what most of them leave as it is
    def _there(self):
        """Is its app installed?"""
        return self._waits_in in self.env

    def _may(self):
        """Does it belong on this person's page? The app is there, and they may change something in it."""
        return self._has(self._waits_in, "write")

    def _answerable(self):
        """What waits, but only what this person may change. In Odoo, many people may read things that aren't theirs to answer, like the tasks of
        an open project. A row with buttons that can't work helps nobody."""
        return Domain(self._waiting()) & Domain("id", "access", "write")

    def _rows(self, records):
        """For all the rows at once, so that a part can look something up with one question instead of one for each row."""
        return [self._row(record) for record in records]

    def _open(self, record):
        """What a tap on the row opens."""
        return record._name, record.id

    def _with_it(self, record):
        """What else its row shows or its buttons change, like the lines of an order. Whoever changes one of those has changed the whole thing,
        so nobody approves or takes back something else than what they have seen."""
        return ()

    def _people(self, record):
        """Who could get it, for a button that asks "who"."""
        return []

    def _half(self, record):
        """When an answer isn't the last word yet, and several were answered at once: what to say about those, with %(count)s in it."""
        return ""

    def _now(self, record):
        """What became of it, for whoever comes too late."""
        state = record._fields.get("state")
        return dict(state._description_selection(self.env)).get(record.state, "") if state else ""

    # ------------------------------------------------------------ finding and holding one of them
    def _find(self, number=None, **how):
        """With the rights of whoever asks, like everything here."""
        only = Domain("id", "=", int(number)) if number is not None else Domain.TRUE
        return self.env[self._waits_in].search(self._answerable() & only, order=self._first, **how)

    def _find_all(self, numbers):
        """Those of them that still wait."""
        return self.env[self._waits_in].search(self._answerable() & Domain("id", "in", list(numbers)), order=self._first)

    def _take(self, number):
        """The one with this number if it still waits, held so that nobody else answers it at the same moment. If not: what happened."""
        record = self._find(number)
        if not record:
            return record, self._gone(number)
        if not record.try_lock_for_update():
            return record.browse(), _("Somebody else is answering this right now.")
        return record, ""

    def _gone(self, number):
        record = self.env[self._waits_in].browse(int(number)).exists()
        if not record or not record.has_access("read"):
            return _("This isn't there any more.")
        if self.env[self._waits_in].search_count(Domain(self._waiting()) & Domain("id", "=", record.id)):
            return _("It still waits, but you may not change it.")
        now, who = self._now(record), self._last_by(record)
        if who == self.env.user or not who.active:
            return _("This is answered already: %s.", now) if now else _("This is answered already.")
        return _("%(who)s was faster: %(now)s.", who=who.name, now=now) if now else _("%s was faster.", who.name)

    def _stamp(self, record):
        """When it was changed last, and everything with it. The page sends it along, so nobody approves something else than what they have read."""
        return " ".join(f"{one.id} {one.write_date}" for one in [record, *self._with_it(record)])

    def _last_by(self, record):
        """Whoever changed it last."""
        return max([record, *self._with_it(record)], key=lambda one: one.write_date).write_uid

    # ------------------------------------------------------------ what somebody chose or wrote in the small window
    def _given(self, record, button, given):
        """Never as it comes: whatever the browser sends is checked here."""
        return getattr(self, f"_given_{button['ask']}")(record, button, given) if button.get("ask") else None

    def _given_sure(self, record, button, given):
        return None

    def _given_why(self, record, button, given):
        words = str(given or "").strip()[:2000]
        if button.get("must") and not words:
            raise UserError(_("Please say in a few words why."))
        return words

    def _given_who(self, record, button, given):
        if given not in [person["id"] for person in self._people(record)]:
            raise UserError(_("That isn't possible with this person any more. Please choose again."))
        return given

    def _given_when(self, record, button, given):
        """The time on the wall, like "2026-12-24T17:30"."""
        try:
            wall = datetime.strptime(str(given)[:16], "%Y-%m-%dT%H:%M")
        except ValueError:
            raise UserError(_("Please choose a day and a time."))
        if not button["from"] <= wall.isoformat()[:16] <= button["to"]:
            raise UserError(_("That can't be. Please choose a time between then and now."))
        return self._moment(wall.date(), wall.time())

    # ------------------------------------------------------------ giving something to somebody, and taking it back
    def _hand_over(self, record, values):
        """Whoever gets something in Odoo follows it from then on. Who that is, is remembered for Undo."""
        followers = record.message_partner_ids
        record.write(values)
        return (record.message_partner_ids - followers).ids

    def _off_again(self, record, user, new_followers, told=True):
        """Undo. As followers they could go on reading it, also in a private project. And Odoo has told them that it's theirs, so they hear
        about this as well."""
        record.message_unsubscribe(new_followers)
        if not told or user == self.env.user:
            return None
        record.message_notify(partner_ids=user.partner_id.ids, subject=_("Not yours after all: %s", record.display_name),
                              body=_("“%s” isn't yours after all. You don't have to do anything about it.", record.display_name))
        return _("It waits again, and %s got a message about it.", user.name)

    # ------------------------------------------------------------ small things that several parts need
    def _users(self, group, busy=None, company=None):
        """The people of one group, for "who". busy says in a few words how much each of them has already. Whoever is off today comes last.

        company is the one the record belongs to, so that with two companies open the list is the people who can work in that one, not
        whichever company happens to be first. Falls back to the current company for a record that belongs to none."""
        companies = company or self.env.company
        users = self.env["res.users"].search([
            ("all_group_ids", "in", self.env.ref(group).ids), ("share", "=", False), ("company_ids", "in", companies.ids)])
        off, busy = self._off_today(users), busy(users) if busy else {}
        rows = [{"id": user.id, "name": user.name, "face": self._face(user), "me": user == self.env.user, "off": user.id in off,
                 "text": self._join(user.id in off and _("Off today"), busy.get(user))} for user in users]
        return sorted(rows, key=lambda row: (row["off"], not row["me"], row["name"].lower()))

    def _off_today(self, users):
        if not self._has("hr.leave.report.calendar"):
            return set()
        today = self._today()
        away = self.env["hr.leave.report.calendar"].search([
            ("user_id", "in", users.ids), ("state", "=", "validate"), ("request_date_from", "<=", today), ("request_date_to", ">=", today)])
        return set(away.user_id.ids)

    def _tomorrow(self, moment):
        """The same time on the wall, but tomorrow. Also over the night when the clocks change."""
        return self._moment(self._today() + timedelta(days=1), self._local(moment).time())
