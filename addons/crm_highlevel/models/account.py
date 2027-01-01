"""The connection to one GoHighLevel account: its key, whether it runs, and what somebody has to know or decide."""
import logging
import secrets
import time
from datetime import timedelta

from markupsafe import Markup
from psycopg2.errors import SerializationFailure

from odoo import _, api, fields, models
from odoo.exceptions import AccessError
from odoo.tools.sql import escape_like_value

from .api import HighLevel, HighLevelError

SITE = "https://app.gohighlevel.com"
MINUTES = 5
WORK = 60  # seconds that one round may take. What is left goes on with the next round, right away
MANY = 40  # changes at once that nobody expects
KNOCK = 30  # seconds between two looks, if it is the open address that asks for them
_logger = logging.getLogger(__name__)


class Tired(Exception):
    """Enough for one round."""


class Account(models.Model):
    _name = "highlevel.account"
    _description = "Connection to GoHighLevel"

    key = fields.Char(groups=fields.NO_ACCESS, copy=False)  # goes in, and never comes out again: no page and no API shows it
    secret = fields.Char(groups=fields.NO_ACCESS, copy=False)  # the end of the address that a workflow calls
    state = fields.Selection([("new", "Not connected"), ("choose", "Connected"), ("on", "Running"), ("paused", "Paused")], default="new", required=True)
    name = fields.Char("Account")
    database = fields.Char("Number of this database")  # a copy of it must not go on by itself
    location = fields.Char("Number of the account")
    business = fields.Char("Number of the company")
    zone = fields.Char("Time zone")
    country = fields.Char("Country")  # two letters. Phone numbers without a country are from there
    people = fields.Json()  # {number: [name, email]} of the users there
    missing = fields.Json()  # what the key may not do yet
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    user_id = fields.Many2one("res.users", "Connected by")
    closed = fields.Boolean("Bring closed leads too", default=True)
    minutes = fields.Integer("Look every … minutes", default=MINUTES)
    site = fields.Char("Address of GoHighLevel", default=SITE)
    started = fields.Datetime()
    last_look = fields.Datetime()
    last_calls = fields.Integer()
    notes_since = fields.Char()  # notes that changed since then are read, in the way HighLevel writes a time
    progress = fields.Json()  # [done, all] while many leads are brought over
    wait_until = fields.Datetime()
    trouble = fields.Char()
    trouble_kind = fields.Char()
    trouble_since = fields.Datetime()
    told = fields.Boolean()  # somebody has been told about this trouble
    question = fields.Json()  # {"what", "count", "names"}: it goes on when an administrator has answered
    allowed = fields.Char()  # the answer was yes, for this one time

    @api.model
    def _the_one(self):
        return self.sudo().search([], limit=1)

    @api.model
    def _running(self, paused=False):
        """Whether changes here are of interest. While it is paused, nothing is written down: the next look finds what is different."""
        return bool(self.sudo().search_count([("state", "in", ("on", "paused") if paused else ("on",))], limit=1))

    def _api(self):
        return HighLevel(self.env, self.sudo().key)

    # ------------------------------------------------------------ what both sides call the same person
    def _user_of(self, code):
        """The Odoo user with the same address as this person in GoHighLevel. By login: everybody can change their own email in Odoo, and would
        get somebody else's leads that way."""
        email = ((self.people or {}).get(code) or ["", ""])[1]
        users = self.env["res.users"].sudo()
        return users.search([("login", "=ilike", escape_like_value(email)), ("share", "=", False), ("company_ids", "in", self.company_id.ids)], limit=1) if email else users

    def _person_of(self, user):
        """The number of this Odoo user in GoHighLevel, if there is one."""
        login = (user.sudo().login or "").strip().lower()
        return next((code for code, (_name, email) in (self.people or {}).items() if email == login), "") if login else ""

    def _name_of(self, code):
        return ((self.people or {}).get(code) or [""])[0]

    def _owner_here(self, code):
        """The salesperson here. If nobody here has that login, the lead says who has it there."""
        user = self._user_of(code)
        return {"user_id": user.id, "highlevel_owner": False if user else self._name_of(code) or False}

    def _address_of(self, lead):
        if not self or not lead.highlevel_contact:
            return False
        return f"{(self.site or SITE).rstrip('/')}/v2/location/{self.location}/contacts/detail/{lead.highlevel_contact}"

    # ------------------------------------------------------------ the scheduled job
    @api.model
    def _run(self):
        """Send what waits, then look what is new. No error leaves this method: Odoo switches off a scheduled job that keeps failing."""
        account = self._the_one().with_context(**self._quiet())
        now = fields.Datetime.now()
        if account.state != "on" or account.question or account.wait_until and account.wait_until > now:
            return
        waits = self.env["highlevel.trip"].search_count([("way", "=", "out"), ("state", "=", "wait"), ("next_try", "<=", now)], limit=1)
        if not waits and not account._look_is_due():
            return
        if account.database != self.env["ir.config_parameter"].sudo().get_str("database.uuid"):
            return account._forget_the_key()
        api, account = account._api(), account._start_the_clock()
        try:
            account._send(api)
            if account._look_is_due():
                account._look(api)
                account._send(api)
            account._all_well()
        except Tired:
            self.env.ref("crm_highlevel.cron").sudo()._trigger()
        except SerializationFailure:  # somebody saved the same lead at this very moment. Theirs counts, and we look again
            self._undo()
            self.env.ref("crm_highlevel.cron").sudo()._trigger()
        except HighLevelError as error:
            self._undo()
            account._in_trouble(str(error), error.kind, error.wait)
        except Exception as error:  # one bad record must not stop everything for good
            _logger.exception("The look at GoHighLevel failed")
            self._undo()
            account._in_trouble(_("Something went wrong in Odoo: %s", str(error)[:200]), "odoo")
        self._save()
        came = [("way", "=", "in"), ("create_date", ">", now - timedelta(seconds=5))]
        self._tell_pages(leads=bool(self.env["highlevel.trip"].search_count(came, limit=1)))

    @api.model
    def _quiet(self):
        """Nothing that the bridge writes sends anything to anybody: no email, no notice, no new follower who gets one later."""
        return {"highlevel_quiet": True, "active_test": False, "lang": None, "mail_create_nosubscribe": True, "mail_create_nolog": True,
                "mail_auto_subscribe_no_notify": True, "mail_activity_quick_update": True, "tracking_disable": True}

    def _save(self):
        """Keep what is done. What comes next may take a while, or fail."""
        self.env["ir.cron"]._commit_progress()

    def _undo(self):
        self.env["ir.cron"]._rollback_progress()

    def _start_the_clock(self):
        """Reading a large account can take longer than a round. That doesn't count, or a look would stop where its work begins, every time."""
        return self.with_context(highlevel_until=time.monotonic() + WORK)

    def _breathe(self):
        """Save, and stop when this round took long enough."""
        self._save()
        if time.monotonic() > self.env.context.get("highlevel_until", float("inf")):
            raise Tired

    def _look_is_due(self):
        """When it is time again, or when somebody asked for it."""
        now = fields.Datetime.now()
        return not self.last_look or self.last_look + timedelta(minutes=self.minutes, seconds=-20) <= now or bool(self._asked_for())

    def _asked_for(self):
        """Who asked for a look, and doesn't have to wait any more."""
        return self.env["highlevel.trip"].search([("kind", "=", "look"), ("state", "=", "wait"), ("next_try", "<=", fields.Datetime.now())])

    def _forget_the_key(self):
        """This is a copy of the database, for example for tests. Two of them with the same key would both write into GoHighLevel."""
        self.write({"key": False, "state": "new", "trouble_kind": "copy", "trouble": _(
            "This database is a copy of another one. It forgot the key, so that it can't write into your GoHighLevel by mistake.")})

    @api.model
    def _ask_for_a_look(self):
        """Look soon, and not only when it is time again."""
        self.env["highlevel.trip"].sudo()._add("look", code="now")

    def _knock(self):
        """A workflow there says that something is new. Lists in GoHighLevel can need a few seconds to show it. So Odoo looks now, and once more
        in a minute. The address is open, so it gets one look in 30 seconds, however often it is called: "now" may be a little later."""
        self.env["highlevel.trip"].sudo()._add("look", code="knock")
        self.env["highlevel.trip"].sudo()._add("look", code="knock again", later=1)
        self._let_knocks_rest()

    def _let_knocks_rest(self):
        """Not before 30 seconds after the last look."""
        first = self.last_look and self.last_look + timedelta(seconds=KNOCK)
        if first and first > fields.Datetime.now():
            early = [("kind", "=", "look"), ("state", "=", "wait"), ("code", "=like", "knock%"), ("next_try", "<", first)]
            if knocks := self.env["highlevel.trip"].sudo().search(early):
                knocks.next_try = first
                self.env.ref("crm_highlevel.cron").sudo()._trigger(first)

    def _look_at_once(self):
        """Somebody waits in front of the page. What had to wait for its next try goes along."""
        now = fields.Datetime.now()
        self.wait_until = False
        self.env["highlevel.trip"].search([("way", "=", "out"), ("kind", "!=", "look"), ("state", "=", "wait"), ("next_try", ">", now)]).next_try = now
        self._ask_for_a_look()
        self.env.ref("crm_highlevel.cron").sudo()._trigger()  # also when somebody else asked already, and it had to wait

    @api.model
    def _tell_pages(self, leads=True):
        """Open pages show what is new by themselves. The message says nothing but that."""
        if leads:
            self.env.ref("sales_team.group_sale_salesman").sudo()._bus_send("highlevel.leads", {})
        self.env.ref("base.group_system").sudo()._bus_send("highlevel.changed", {})

    # ------------------------------------------------------------ trouble, and questions
    def _all_well(self):
        if self.trouble or self.wait_until:
            self.write({"trouble": False, "trouble_kind": False, "trouble_since": False, "wait_until": False, "told": False})

    def _in_trouble(self, words, kind, wait=0):
        """Wait, and try again. When only a person can help, or nobody was there for two hours, somebody gets a message, once."""
        now, wait = fields.Datetime.now(), wait or (3600 if kind in ("key", "scope") else 300)
        since = self.trouble_since if self.trouble and self.trouble_since else now
        self.write({"trouble": words, "trouble_kind": kind, "trouble_since": since, "wait_until": now + timedelta(seconds=wait)})
        self.env.ref("crm_highlevel.cron").sudo()._trigger(self.wait_until)
        if not self.told and (kind in ("key", "scope") or since < now - timedelta(hours=2)):
            self.told = True
            self._tell_somebody(_("GoHighLevel and Odoo are not in step"), words)

    def _tell_somebody(self, subject, words):
        """A message to whoever connected both, or to the other administrators. It goes the way that person chose in Odoo, by email or in their inbox."""
        who = self.user_id.filtered(lambda user: user.active and user._is_system())
        if not who:  # that person has left. Then everybody hears it who can do something
            admins = self.env.ref("base.group_system").sudo().all_user_ids
            who = admins.filtered(lambda user: user.active and self.company_id in user.company_ids)
        if who:
            self.env["mail.thread"].sudo().message_notify(
                partner_ids=who.partner_id.ids, subject=subject, email_layout_xmlid="mail.mail_notification_layout",
                body=Markup("<p>%s</p><p>%s</p>") % (words, _("You find it in Odoo under CRM, Configuration, GoHighLevel.")))

    def _many(self, count, out_of=0):
        """A lot at once is rarely what somebody wanted."""
        return count > MANY or bool(out_of) and count > max(9, out_of * 0.3)

    def _ask_first(self, what, count, names, out_of=0):
        """True: go on. If it is a lot, everything waits until an administrator has said yes. That yes counts until _all_done() takes it back,
        because a lot can take more than one round."""
        if not self._many(count, out_of) or self.allowed == what:
            return True
        self.question = {"what": what, "count": count, "names": names[:8]}
        words = {
            "missing": _("%s leads are not in GoHighLevel any more. Odoo waits before it puts them away.", count),
            "coming": _("%s leads changed in GoHighLevel at once. Odoo waits before it takes that over.", count),
            "going": _("%s leads changed in Odoo at once. They wait before they go to GoHighLevel, where each could set off a message to a customer.", count),
        }[what]
        self._tell_somebody(_("GoHighLevel: is this right?"), words)
        return False

    def _all_done(self, what):
        if self.allowed == what:
            self.allowed = False

    # ------------------------------------------------------------ who may do what
    @api.model
    def _mine(self):
        """The connection, for whoever may set it up. Every method of the page begins with this."""
        if not self.env.user._is_system():
            raise AccessError(_("Only administrators connect GoHighLevel."))
        account = self._the_one() or self.sudo().create({"secret": secrets.token_urlsafe(24)})
        if account.company_id not in self.env.user.company_ids:
            raise AccessError(_("GoHighLevel belongs to a company that you do not work for."))
        return account
