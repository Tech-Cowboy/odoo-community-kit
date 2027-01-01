"""One look: read everything in the chosen pipelines, take in what is new, and put on the list what has to go out.

It reads whole lists instead of asking what changed since the last time. That is 500 leads with one call, and nothing can be missed, however
long Odoo was away. Whatever is cut short begins again, and finds what is already done."""
import logging
from datetime import timedelta

from psycopg2.errors import SerializationFailure

from odoo import _, api, fields, models
from odoo.tools import split_every

from .account import Tired
from .api import HighLevelError
from .values import changes, contact_of, digits, moment, of_contact, of_opportunity, plain, same_person, unfilled

_logger = logging.getLogger(__name__)

ONE_BY_ONE = 50  # leads that are missing in the list are looked up one at a time, and not more than this many in one look
AT_ONCE = 50  # new leads that are saved together
NAMED = 20  # up to this many new leads get a line each in the diary


class Account(models.Model):
    _inherit = "highlevel.account"

    # ------------------------------------------------------------ out: what waits
    def _send(self, api):
        trips = self.env["highlevel.trip"]
        due = trips.search([("way", "=", "out"), ("kind", "!=", "look"), ("state", "=", "wait"), ("next_try", "<=", fields.Datetime.now())], order="id")
        leads = due.filtered(lambda trip: trip.kind in ("lead", "gone") and not trip.allowed and not trip.tries)
        if not self._ask_first("going", len(leads), leads.mapped("about")):
            return
        leads.allowed = True
        self._all_done("going")
        for trip in due:
            if trip.exists() and trip.state == "wait":  # it may have gone along with an earlier one
                self._send_one(trip, api)
                self._breathe()

    def _send_one(self, trip, api):
        again, trip.tries = trip.tries > 0, trip.tries + 1
        self._save()  # if it breaks off now, the next try knows that something may have arrived already
        try:
            send = {"lead": self._lead_out, "gone": self._gone_out, "note": self._note_out, "task": self._task_out, "task_gone": self._task_gone_out}
            words = send[trip.kind](trip, api, again)
        except HighLevelError as error:
            if error.kind != "no" and error.kind != "gone":
                trip._later(str(error))
                self._save()
                raise
            trip._same().write({"state": "stuck", "why": str(error)})
        except (Tired, SerializationFailure):
            raise  # not about this one lead: the whole look stops and is tried again
        except Exception as error:  # one bad lead must not stall the bridge, in either direction
            _logger.exception("A lead could not go to GoHighLevel")
            trip._same().write({"state": "stuck", "why": _("Something went wrong in Odoo: %s", str(error)[:200])})
        else:
            trip._arrived(words)

    def _lead_out(self, trip, api, again):
        lead = self.env["crm.lead"].browse(trip.number).exists()
        if not lead._highlevel_travels():
            return _("Not needed any more")
        known = lead.highlevel_id and not lead.highlevel_gone
        words, needs = lead._highlevel_send(self, api) if known else lead._highlevel_send_new(self, api, again)
        if needs:  # the rest went along, and gets its line in the diary
            if words:
                self.env["highlevel.trip"]._note("lead", lead, words, way="out")
            raise HighLevelError(" ".join(needs))
        return words

    def _gone_out(self, trip, api, again):
        try:
            api.call("PUT", f"/opportunities/{trip.code}", {"status": "abandoned"})
        except HighLevelError as error:
            if error.kind != "gone":
                raise
        return _("Deleted here, so it is given up there")

    # ------------------------------------------------------------ in: the look
    def _look(self, api):
        """Everything, once. True when it got to the end."""
        asked = self._asked_for()
        asked.tries = 1  # who asks from now on, wants one more look
        self._look_at_lists(api)
        chosen = self.env["crm.team"]._highlevel_chosen()
        rows = api.opportunities(chosen.mapped("highlevel_id"))
        leads = self.env["crm.lead"].search([("highlevel_id", "!=", False)])
        there = {row["id"]: row for row in rows}
        missing = self._missing(leads, there, chosen)
        if not self._ask_first("missing", len(missing), missing.mapped("name"), out_of=len(leads)):
            return False
        self, news = self._start_the_clock(), []
        for lead in leads.filtered(lambda lead: lead.highlevel_id in there):
            row = there[lead.highlevel_id]
            if contact_of(row) and contact_of(row) != lead.highlevel_contact:
                lead._highlevel_follow_contact(row)
            theirs = of_opportunity(row)
            news.append((lead, theirs, *changes(lead.highlevel_agreed or {}, theirs, lead._highlevel_ours())))
        coming = [lead for lead, _theirs, take, _send in news if take and not lead.highlevel_gone]
        if not self._ask_first("coming", len(coming), [lead.name for lead in coming]):
            return False
        stuck = self.env["highlevel.trip"].search([("kind", "=", "lead"), ("state", "=", "stuck")]).grouped("number")
        for lead, theirs, take, send in news:
            nobodys = set(send) <= unfilled(lead.highlevel_agreed)
            if lead.highlevel_gone:
                if not lead.active:  # back again, in a pipeline that travels. If somebody restored it here, it goes there as a new one
                    send = lead._highlevel_back(theirs, self)
            elif take:
                send = lead._highlevel_take(theirs, take, self)  # a rule of somebody's may have changed more
            if send and not lead.highlevel_gone:
                lead._highlevel_tell_again(allowed=nobodys)
            elif not send and lead.id in stuck:  # somebody has put it right
                stuck[lead.id].unlink()
            if take:
                self._breathe()
        self._all_done("coming")
        self._put_away(missing, api)
        if len(missing) > ONE_BY_ONE:
            self._ask_for_a_look()  # the rest goes on right away
        else:
            self._all_done("missing")
        known = set(leads.mapped("highlevel_id"))
        self._bring([row for row in rows if row["id"] not in known], chosen)
        self._look_for_new_here(chosen)
        self._notes_in(api)
        self._tasks_in(api)
        asked.unlink()
        self.write({"last_look": fields.Datetime.now(), "last_calls": api.calls, "progress": False})
        self._let_knocks_rest()
        return True

    def _missing(self, leads, there, chosen):
        """Leads that the lists should show, and don't. What we made there ourselves a moment ago may take a while to get into them."""
        lately, pipelines = fields.Datetime.now() - timedelta(minutes=10), chosen.mapped("highlevel_id")
        leads = leads.filtered(lambda lead: not lead.highlevel_gone and lead.highlevel_id not in there and lead.highlevel_since < lately)
        return leads.filtered(lambda lead: lead._highlevel_pipeline() in pipelines)

    def _look_at_lists(self, api):
        """Pipelines, lost reasons and people. The names that people gave them can change at any time."""
        pipelines = api.call("GET", "/opportunities/pipelines")["pipelines"]
        chosen = self.env["crm.team"]._highlevel_chosen().mapped("highlevel_id")
        self.env["crm.team"]._highlevel_follow([line for line in pipelines if line["id"] in chosen], self.company_id)
        self.env["crm.lost.reason"]._highlevel_follow(api.call("GET", "/opportunities/lost-reason", limit=100)["lostReasons"])
        self.people = self._read_people(api)

    def _read_people(self, api):
        users, some = [], [1]
        while some:
            some = api.call("GET", "/users/search", companyId=self.business, locationId=self.location, limit=100, skip=len(users))["users"]
            users += some
            if len(some) < 100:
                break
        return {user["id"]: [user.get("name") or "", (user.get("email") or "").strip().lower()] for user in users if not user.get("deleted")}

    def _put_away(self, leads, api):
        """What is missing in the list was deleted there, or moved to a pipeline that Odoo doesn't follow. Or the list is late."""
        for lead in leads[:ONE_BY_ONE]:
            try:
                row = api.call("GET", f"/opportunities/{lead.highlevel_id}")["opportunity"]
            except HighLevelError as error:
                if error.kind != "gone":
                    raise
                lead._highlevel_put_away(_("Deleted in GoHighLevel, so it is archived here."))
            else:
                if row["pipelineId"] not in self.env["crm.team"]._highlevel_chosen().mapped("highlevel_id"):
                    lead._highlevel_put_away(_("Moved in GoHighLevel to a pipeline that Odoo doesn't follow, so it is archived here."))
            self._breathe()

    def _look_for_new_here(self, teams):
        """Leads that somebody made here while nobody was listening."""
        new = [("team_id", "in", teams.ids), ("active", "=", True), ("type", "=", "opportunity"), ("highlevel_kept", "=", False)]
        for lead in self.env["crm.lead"].search([*new, "|", ("highlevel_id", "=", False), ("highlevel_gone", "=", True)]):
            lead._highlevel_tell_again()

    # ------------------------------------------------------------ leads that aren't here yet
    def _wanted(self, rows, closed):
        """Not those that somebody deleted here, unless they are open again. And if only open ones are wanted, not what was closed before."""
        deleted = set(self.env["highlevel.twin"].search([("kind", "=", "gone")]).mapped("code"))

        def wanted(row):
            if row.get("status") == "open":
                return True
            when = moment(row.get("lastStatusChangeAt") or row.get("updatedAt"))
            return row["id"] not in deleted and (closed or bool(self.started and when and when >= self.started))
        return [row for row in rows if wanted(row)]

    def _bring(self, rows, teams):
        """New leads. In the first look at a pipeline, a lead that is here already is joined with the one that fits, instead of coming twice."""
        rows = self._wanted(rows, self.closed)
        self.env["highlevel.twin"].search([("kind", "=", "gone"), ("code", "in", [row["id"] for row in rows])]).unlink()
        new, quiet = teams.filtered(lambda team: not team.highlevel_filled), self._brings()
        old = [row for row in rows if row["pipelineId"] in new.mapped("highlevel_id")]
        fits, _unclear = self._fits(old)
        for row in [row for row in old if row["id"] in fits]:
            fits[row["id"]].with_context(**quiet)._highlevel_join(row, self)
            self.with_context(**quiet).env.flush_all()
            self._breathe()
        old, later, of = [], [], teams.grouped("highlevel_id")
        for row in [row for row in rows if row["id"] not in fits]:
            (old if self._is_old(of.get(row["pipelineId"], teams[:0]), row.get("createdAt")) else later).append(row)
        fresh, done = old + later, 0
        for context, some in [*((quiet, some) for some in split_every(AT_ONCE, old)), *((self._happens(), some) for some in split_every(AT_ONCE, later))]:
            leads = self.env["crm.lead"]._highlevel_create(some, self, context)
            done += len(leads)
            self.progress = [done, len(fresh)] if len(fresh) > AT_ONCE else False
            for lead in leads if len(fresh) <= NAMED else []:
                self.env["highlevel.trip"]._note("lead", lead, _("New lead"))
            self._tell_pages()
            self._breathe()
        if len(fresh) > NAMED:
            self.env["highlevel.trip"]._note("lead", self.env["crm.lead"], _("%s leads came", len(fresh)), about=", ".join(teams.mapped("name")))
        new.highlevel_filled = True

    @api.model
    def _fits(self, rows):
        """({number there: the lead here}, rows that are unclear). It fits when exactly one open lead is surely the same person, and the other way
        round. Closed ones are history, and come as they are."""
        mail, call, found = {}, {}, {}
        free = [("highlevel_id", "=", False), ("active", "=", True), ("won_status", "=", "pending"), ("company_id", "in", (False, self.company_id.id))]
        for lead in self.env["crm.lead"].sudo().search(free):
            for book, value in ((mail, plain("email", lead.email_normalized)), (call, digits(lead.phone_sanitized or lead.phone))):
                if value:
                    book.setdefault(value, set()).add(lead.id)
        for row in rows:
            person = of_contact(row.get("contact") or {})
            near = mail.get(plain("email", person["email"]), set()) | call.get(digits(person["phone"]), set())
            if near and row.get("status") == "open":
                found[row["id"]] = {number for number in near if same_person(person, self.env["crm.lead"].browse(number)._highlevel_person())}
        wanted = [number for fits in found.values() for number in fits]
        sure = {code: self.env["crm.lead"].browse(fits) for code, fits in found.items() if len(fits) == 1 and wanted.count(*fits) == 1}
        return sure, [row for row in rows if row["id"] in found and row["id"] not in sure]
