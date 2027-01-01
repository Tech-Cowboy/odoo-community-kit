"""Tells the administrators when a night is missing: with a red mark in the top bar, and with one email a day."""
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo

from odoo import _, api, models

from ..engine import notes, plan, problems

_logger = logging.getLogger(__name__)
PATIENCE = timedelta(hours=3)  # until then the helper has tried it five times. What gets well by itself isn't worth an email.
TOLD = "nightly_backup.told"


class NightlyBackup(models.Model):
    _inherit = "nightly.backup"

    def _is_waiting(self, now, lines):
        """Somebody has set it up or clicked on the button, and the helper comes within a minute. If it doesn't for hours, something is wrong with it."""
        return self._helper_is_there() and any(line["state"] == "waiting" and now - line["write_date"] < PATIENCE for line in lines)

    def _trouble(self):
        """What an administrator has to know about, as in engine/problems.py, or nothing."""
        now, settings, lines = self._facts()
        if notes.is_a_copy(self.env.cr) or not settings.get("place"):
            return None
        good = next((line for line in lines if line["state"] == "good" and not plan.from_the_future(line["started"], now)), None)
        night = plan.last_planned(now - PATIENCE, int(settings["hour"]), settings["zone"])
        if good and good["started"] >= night:
            if good["lost"]:
                return {"what": "lost", "count": good["lost"]}
            trial = plan.how_it_went(lines).get("problem")  # a new backup makes nothing well again as long as none has come back
            return trial and {"what": "trial", "said": problems.story(trial, self.env._)}
        if notes.is_running(self.env.cr) and lines[0]["state"] == "running" and lines[0]["started"] > now - timedelta(hours=12):
            return None  # a big one takes its time, but not half a day
        if self._is_waiting(now, lines):
            return None
        failed = next((line for line in lines if line["state"] == "failed" and line["started"] >= night), None)
        return failed["problem"] if failed else {"what": "late" if self._helper_is_there() else "helper"}

    @api.model
    def trouble(self):
        """For the red mark in the top bar: its words, or nothing."""
        self._only_admins()
        return (trouble := self._trouble()) and problems.words(trouble, self.env._)[0]

    @api.model
    def _watch(self):
        """Once an hour, as a scheduled job. It never fails, because Odoo switches off a job that has been failing for a week."""
        try:
            with self.env.cr.savepoint():
                self._tell_if_needed()
        except Exception:
            _logger.exception("Nightly Backup could not look if a night is missing")

    def _tell_if_needed(self):
        trouble, params = self._trouble(), self.env["ir.config_parameter"].sudo()
        now, settings, lines = self._facts()
        today, told = f"{now.astimezone(ZoneInfo(settings['zone'])):%Y-%m-%d}", params.get_str(TOLD)
        if trouble and told != today:
            good = next((line for line in lines if line["state"] == "good"), None)
            if self._write_to_admins(trouble, good and (now - good["started"]).days):
                params.set_str(TOLD, today)
        elif told and not trouble and self._write_to_admins(None, 0):
            params.set_str(TOLD, None)

    def _write_to_admins(self, trouble, days):
        """To everybody who may change the settings, in their own language. Says if at least one of these emails went out. If none did, because the mail
        server doesn't answer for example, the next try is in an hour."""
        name, company, mails = self.env.cr.dbname, self.env.company, self.env["mail.mail"].sudo()
        for admin in self.env.ref("base.group_system").all_user_ids.filtered(lambda user: user.active and user.email):
            self = self.with_context(lang=admin.lang)
            if trouble:
                title, advice = problems.words(trouble, self.env._)
                subject = _("No backup of %(database)s: %(problem)s", database=name, problem=title)
                if trouble["what"] in ("trial", "lost"):  # there is one, but
                    subject = _("Look at the backups of %(database)s: %(problem)s", database=name, problem=title)
                last = _("There is no backup at all yet.") if days is None else _("The last good backup is less than a day old.") if not days else (
                    _("The last good backup is 1 day old.") if days == 1 else _("The last good backup is %s days old.", days))
                again = trouble["what"] not in ("trial", "lost", "late", "helper") and _("It is tried again every hour.")
                texts = [f"{title}.", advice, trouble.get("said"), last, again, _("You get this email once a day until it works again.")]
            else:
                subject = _("%s is backed up again", name)
                texts = [_("There is a good backup from last night again. You don't have to do anything.")]
            body = self.env["ir.qweb"]._render("nightly_backup.message", {
                "texts": filter(None, texts), "url": f"{self.get_base_url()}/odoo/nightly-backup", "button": _("Open Nightly Backup")})
            mails += self.env["mail.mail"].sudo().create({
                "subject": subject, "body_html": body, "email_to": admin.email_formatted, "auto_delete": False,
                "email_from": company.email_formatted or self.env.user.email_formatted})
        mails.send()
        sent = any(mail.state == "sent" for mail in mails)
        mails.unlink()  # one a day would pile up
        return sent
