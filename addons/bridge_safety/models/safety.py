"""What the bridge knows about itself: is Enterprise there, does the key work, and what did we already tell the managers."""
import json
import re
from datetime import timedelta

import requests
from markupsafe import Markup

from odoo import api, fields, models
from odoo.tools import format_date

from odoo.addons.staff_bridge.models.enterprise import EnterpriseError

PATIENCE = timedelta(minutes=30)  # Enterprise may just be restarting
WARN = timedelta(days=14)  # before the key runs out


class Safety(models.AbstractModel):
    _name = "staff.bridge.safety"
    _description = "Safety net of the Staff Bridge"

    # ------------------------------------------------------------ small notes, kept as JSON
    @api.model
    def _get(self, name):
        return json.loads(self.env["ir.config_parameter"].sudo().get_str(f"bridge_safety.{name}") or "null")

    @api.model
    def _set(self, name, value):
        self.env["ir.config_parameter"].sudo().set_str(f"bridge_safety.{name}", json.dumps(value) if value else "")

    # ------------------------------------------------------------ is Enterprise there?
    @api.model
    def _connection_problem(self, text):
        """'key' or 'down' if nothing works at the moment, None if only this one record has a problem.
        The bridge gives us the error as text, so that is what we read. The comparison says first what it was about: "Shifts: ..."."""
        found = re.match(r"(?:[\w ]+: )?Enterprise (did not answer|said (?:401|502|503|504)\b)", text or "")
        return found and ("key" if found[1].endswith("401") else "down")

    @api.model
    def _lost(self, text):
        """Enterprise can't be used. Remember since when, and tell the managers once."""
        now, before = fields.Datetime.now(), self._get("trouble")
        kind = self._connection_problem(text) or "down"
        since = before["since"] if before and before["kind"] == kind else str(now)
        self._set("trouble", {"kind": kind, "since": since, "text": text})
        if kind == "key":
            self._tell("connection", "Enterprise refuses the API key", "The key is wrong or has expired. Make a new one as the bridge user, and enter it under Settings > Staff Bridge. Changes wait until then, nothing is lost.")
        elif fields.Datetime.to_datetime(since) <= now - PATIENCE:
            self._tell("connection", "Enterprise does not answer", "Changes wait until it is back, nothing is lost. If this goes on, check the address under Settings > Staff Bridge.")

    @api.model
    def _found(self):
        """Enterprise answered. What had to wait goes out now, not at its next turn hours later."""
        self._set("reached", str(fields.Datetime.now()))
        if not self._get("trouble"):
            return
        self._set("trouble", None)
        self._over("connection", "Enterprise answers again", "What was waiting is being sent now.")
        self.env["staff.bridge.job"].sudo().search([("state", "=", "waiting"), ("removal", "!=", "seen")]).next_try = fields.Datetime.now()
        for name in ("cron_queue", "cron_compare"):  # webhooks may have been missed as well
            self.env.ref(f"staff_bridge.{name}").sudo()._trigger()

    @api.model
    def _reach(self):
        """One harmless question. Returns what is wrong, or nothing."""
        try:
            self.env["staff.bridge.enterprise"]._me()
        except EnterpriseError as error:
            self._lost(str(error))
            return str(error)
        self._found()

    @api.model
    def _door(self):
        """Knock at our own public address, the way Enterprise does. A wrong secret gets a polite no, and that is all we want to hear."""
        address = self.env["ir.config_parameter"].sudo().get_str("staff_bridge.public_url").strip().rstrip("/")
        if not address:
            return "Our public address is missing, so Enterprise can't tell us about changes."
        try:
            answer = requests.post(f"{address}/bridge/hook/knock", json={}, timeout=10)
            if answer.status_code == 404 and answer.json().get("status") == "wrong address":
                return None
        except (requests.RequestException, ValueError):
            pass
        return "Our own public address does not answer, so changes in Enterprise may only arrive with the hourly comparison."

    @api.model
    def _check_key(self):
        """When does the key run out? A user may read that about their own keys."""
        there = self.env["staff.bridge.enterprise"]
        try:
            keys = there._ask("res.users.apikeys", "search_read", domain=[("user_id", "=", there._me())], fields=["expiration_date"])
        except EnterpriseError:
            keys = []  # nice to know, no reason to stop
        # Which of several keys is ours, nobody tells us. The one that runs out first is the careful guess.
        now = str(fields.Datetime.now())
        until = min((key["expiration_date"] for key in keys if key["expiration_date"] and key["expiration_date"] > now), default=None)
        self._set("key_until", until)
        if until and fields.Datetime.to_datetime(until) < fields.Datetime.now() + WARN:
            self._tell("expiry", f"The API key runs out on {format_date(self.env, until[:10])}", "Make a new one in Enterprise as the bridge user, and enter it under Settings > Staff Bridge.")
        else:
            self._over("expiry")

    # ------------------------------------------------------------ tell the managers, once
    @api.model
    def _tell(self, topic, title, text):
        """Once per topic, until it is over."""
        told = self._get("told") or []
        if topic not in told:
            self._set("told", told + [topic])
            self._notify(title, text)

    @api.model
    def _over(self, topic, title=None, text=None):
        told = self._get("told") or []
        if topic in told:
            self._set("told", [one for one in told if one != topic])
            if title:
                self._notify(title, text)

    @api.model
    def _notify(self, title, text):
        """In Odoo or by email, whatever each of them chose in their preferences."""
        managers = self.env.ref("hr.group_hr_manager").sudo().all_user_ids.filtered(lambda user: user.active and not user.share)
        body = Markup('<p><b>%s.</b> %s</p><p><a href="/odoo/action-bridge_safety.action_health">Staff Bridge &gt; Health</a></p>') % (title, text)
        self.env["mail.thread"].sudo().message_notify(
            partner_ids=managers.partner_id.ids, author_id=self.env.ref("base.partner_root").id, subject=f"Staff Bridge: {title}", body=body)
