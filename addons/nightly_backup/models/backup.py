"""One line for each backup, and what the page shows of them.

The backups themselves are made by the helper, see engine/helper.py. It writes these lines. Odoo reads them, and leaves a note when somebody
clicks on a button."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.sql_db import db_connect
from odoo.tools import config

from ..engine import helper, notes, places, plan, problems, sheet

NIGHTS = 30  # on the strip of the page


class NightlyBackup(models.Model):
    _name = "nightly.backup"
    _description = "Nightly Backup"
    _order = "started desc, id desc"

    name = fields.Char("Name in the bucket or folder", required=True, readonly=True)
    place = fields.Char("Bucket or folder", required=True, readonly=True)  # the page and the helper only look at those of the place that is chosen now
    series = fields.Char("The folder of this database in it", readonly=True)  # and of this folder. It is another one when the database gets another name.
    state = fields.Selection([("waiting", "Waiting"), ("running", "Running"), ("good", "Good"), ("failed", "Failed")], required=True, readonly=True)
    started = fields.Datetime(required=True, readonly=True)
    finished = fields.Datetime(readonly=True)
    step = fields.Char(readonly=True)  # where it is right now: door, database, files, reading, trial
    done = fields.Float(readonly=True)  # bytes of this step. Bytes and records are Float here, because an Integer ends at 2 GB.
    tries = fields.Integer(readonly=True)
    problem = fields.Json(readonly=True)  # what went wrong, see engine/problems.py
    records = fields.Float(readonly=True)
    files = fields.Integer("Number of files", readonly=True)
    missing = fields.Integer("Files that were missing on the disk before already", readonly=True)
    lost = fields.Integer("How many of them the last good backup still had", readonly=True)
    uncleared = fields.Json("Why older ones could not be cleared away after it", readonly=True)
    database_size = fields.Float(readonly=True)
    files_size = fields.Float(readonly=True)
    encrypted = fields.Boolean(readonly=True)
    same_disk = fields.Boolean("In a folder on the disk of Odoo itself", readonly=True)
    parts = fields.Json(readonly=True)  # size and fingerprint of each part, as they were sent
    tried = fields.Datetime("Tried out", readonly=True)
    trial = fields.Json(readonly=True)  # what came back

    _name_once = models.Constraint("UNIQUE (place, series, name)", "There is a backup with this name already.")

    # ------------------------------------------------------------ what everything below looks at
    def _only_admins(self):
        """Backups hold everything about everybody. Every method without an underscore can be called by everybody who can log in, so it asks here first."""
        if not self.env.user._is_system():
            raise AccessError(_("Only administrators have to do with the backups."))

    def _facts(self):
        """(now, the settings, the lines), read the same way as the helper reads them."""
        self.env.flush_all()
        return datetime.now(timezone.utc), notes.settings_of(self.env.cr), notes.lines(self.env.cr)

    def _helper_is_there(self):
        self.env.cr.execute("SELECT 1 FROM pg_stat_activity WHERE application_name = %s", [helper.NAME])
        return bool(self.env.cr.fetchone())

    # ------------------------------------------------------------ the page
    @api.model
    def overview(self):
        """Everything on the page."""
        self._only_admins()
        now, settings, lines = self._facts()
        good, tried = [line for line in lines if line["state"] == "good"], next((line for line in lines if line["tried"]), None)
        return {
            **self._state(now, settings, lines),
            "database": self.env.cr.dbname,
            "last": self._line(good[0], settings) if good else None,
            "lines": [self._line(line, settings) for line in lines if line["state"] in ("good", "failed")],
            "nights": self._nights(now, settings, lines),
            "next": max(plan.next_backup(now, settings, lines), now).isoformat(),
            "zone": settings["zone"],
            "place": self._place(settings),
            "uncleared": self._words(good[0]["uncleared"]) if good and good[0]["uncleared"] else None,
            "same_disk": bool(good and good[0]["same_disk"] and settings.get("place") == "folder"),
            "days": int(settings["days"]),
            "months": int(settings["months"]),
            "sunday": bool(settings.get("sunday")),
            "broken": "problem" in plan.how_it_went(lines),  # the last trial didn't work
            "skipped": self._words(tried["trial"]["skipped"]) if tried and "skipped" in (tried["trial"] or {}) else None,  # or there was no room for it
            "sheet": self._sheet_state(settings),
        }

    def _state(self, now, settings, lines):
        """The one thing that somebody has to see first. "kind" gives it its color: good, bad, busy or quiet."""
        newest = next(iter(lines), {})
        running = notes.is_running(self.env.cr)
        trying = next((line for line in lines if line["step"] == "trial"), None) if running else None
        if notes.is_a_copy(self.env.cr):
            return {"kind": "quiet", "title": _("This is a copy"),
                    "text": _("Backups are switched off in here. Otherwise they would get mixed up with those of the real database.")}
        if not settings.get("place"):
            return {"kind": "quiet", "title": _("There is no backup yet"), "setup": True,
                    "text": _("Say where the backups go. The first one is made right after that.")}
        if not self._helper_is_there():
            return {"kind": "bad", **self._words({"what": "helper"})}
        if running and not trying:
            return {"kind": "busy", "title": _("A backup is being made"), "step": newest.get("step") or "door", "done": newest.get("done") or 0}
        if trying:
            return {"kind": "busy", "title": _("The newest backup is being tried out"),
                    "text": _("It comes back as a database of its own, is compared, and that copy is deleted again.")}
        if self._is_waiting(now, lines) or any("asked" in (line["trial"] or {}) for line in lines) or not lines:
            return {"kind": "busy", "title": _("The helper begins in a moment"), "text": ""}
        if newest["state"] == "failed":
            return {"kind": "bad", **self._words(newest["problem"]), "failed": True, "other": newest["problem"]["what"] == "other"}
        if trouble := self._trouble():
            return {"kind": "bad", **self._words(trouble), "trial": trouble["what"] == "trial", "lost": trouble["what"] == "lost"}
        return {"kind": "good", "title": _("All is well"), "text": ""}

    def _words(self, note):
        title, advice = problems.words(note, self.env._)
        return {"title": title, "text": advice, "said": note.get("said") or ""}

    def _line(self, line, settings):
        """A line of the list. Its problem comes in the language of the reader."""
        return {
            "id": line["id"], "name": line["name"], "state": line["state"], "started": line["started"].isoformat(),
            "night": f"{line['started'].astimezone(ZoneInfo(settings['zone'])):%Y-%m-%d}",
            "size": problems.size((line["database_size"] or 0) + (line["files_size"] or 0)), "records": line["records"] or 0, "files": line["files"] or 0,
            "missing": line["missing"] or 0, "encrypted": bool(line["encrypted"]), "tries": line["tries"] or 0,
            "tried": line["tried"] and line["tried"].isoformat(), "trial": "records" in (line["trial"] or {}),
            "problem": self._words(line["problem"])["title"] if line["problem"] else "",
        }

    def _nights(self, now, settings, lines):
        """The last nights, the oldest first: "good", "failed", "missing", or "before" there was any backup. A night lasts until the next backup is planned."""
        hour, zone = int(settings["hour"]), settings["zone"]
        end, nights = plan.next_planned(now, hour, zone), []
        first = min((line["started"] for line in lines if line["state"] == "good"), default=now)
        for _night in range(min(NIGHTS, max(int(settings["days"]), 1))):  # older ones are gone from the list, and would look as if they had never been
            start = plan.last_planned(end - timedelta(seconds=1), hour, zone)
            states = {line["state"] for line in lines if start <= line["started"] < end}
            state = next((state for state in ("good", "failed") if state in states), "before" if end <= first else "missing")
            nights.append({"day": f"{start.astimezone(ZoneInfo(zone)):%Y-%m-%d}", "state": state})
            end = start
        if nights[0]["state"] == "missing" and first > now - timedelta(hours=1) and not lines:
            nights[0]["state"] = "before"
        return nights[::-1]

    def _place(self, settings):
        if settings.get("place") == "folder":
            return {"kind": "folder", "name": settings.get("folder", ""), "host": "", "encrypted": bool(notes.passphrase(settings))}
        return {"kind": settings.get("place", ""), "name": settings.get("bucket", ""), "encrypted": bool(notes.passphrase(settings)),
                "host": places.name_of(settings).partition("/")[0]}

    # ------------------------------------------------------------ the buttons
    @api.model
    def back_up_now(self):
        self._only_admins()
        _now, settings, lines = self._facts()
        if notes.is_a_copy(self.env.cr) or not settings.get("place"):
            raise UserError(_("Say first where the backups go, under Settings > Nightly Backup."))
        self._ask(settings, lines)
        return self.overview()

    def _ask(self, settings, lines):
        """Lets a line wait for the helper. Two clicks are still one backup, and a new try of tonight's goes into the same line."""
        now = datetime.now(timezone.utc)
        if any(line["state"] == "waiting" for line in lines):
            return
        night = plan.last_planned(now, int(settings["hour"]), settings["zone"])
        if lines and lines[0]["state"] == "failed" and lines[0]["started"] >= night:
            self.sudo().browse(lines[0]["id"]).state = "waiting"
        elif not (lines and lines[0]["state"] == "running" and notes.is_running(self.env.cr)):
            self.sudo().create({"name": now.strftime(plan.STAMP), "place": places.name_of(settings), "series": settings["series"], "state": "waiting", "started": fields.Datetime.now()})
        self._wake()

    @api.model
    def try_it_out(self):
        self._only_admins()
        _now, _settings, lines = self._facts()
        good = next((line for line in lines if line["state"] == "good"), None)
        if not good:
            raise UserError(_("There is no backup yet that could be tried out."))
        self.sudo().browse(good["id"]).trial = {**(good["trial"] or {}), "asked": True}
        self._wake()
        return self.overview()

    @api.model
    def take_over(self):
        """The other server is gone, and this one goes on with its backups, see Making.is_ours()."""
        self._only_admins()
        self.env["ir.config_parameter"].sudo().set_str("nightly_backup.takeover", "True")
        return self.back_up_now()

    @api.model
    def go_on_without_them(self):
        """Files are gone in Odoo, and somebody knows it. From now on that is how it is, and older backups are cleared away again."""
        self._only_admins()
        self.sudo().search([("lost", ">", 0)]).lost = 0
        return self.overview()

    def _wake(self):
        """The helper looks once a minute anyway. It only takes notice when all of this is saved, so it is told after that."""
        def tell():
            with db_connect(config["db_system"]).cursor() as cr:
                cr.execute(f"NOTIFY {helper.NAME}")
        self.env.cr.postcommit.add(tell)

    # ------------------------------------------------------------ the emergency sheet
    def _sheet_state(self, settings):
        """Has it been saved since something on it was changed?"""
        saved = settings.get("sheet", "")
        return "" if not saved else "saved" if saved == sheet.mark(settings) else "old"

    @api.model
    def emergency_sheet(self):
        """All that is needed when the server is gone, with the key and the passphrase. The page saves it as a file."""
        self._only_admins()
        _now, settings, _lines = self._facts()
        if not settings.get("place"):
            raise UserError(_("Say first where the backups go, under Settings > Nightly Backup."))
        self.env["ir.config_parameter"].sudo().set_str("nightly_backup.sheet", sheet.mark(settings))
        name = self.env.cr.dbname
        today = fields.Date.context_today(self)
        return {"name": f"{name}-emergency-sheet.txt", "text": "\n".join((
            _("EMERGENCY SHEET FOR THE BACKUPS OF %s", name),
            _("%(company)s, %(day)s", company=self.env.company.name, day=today),
            "",
            _("Keep this somewhere else than on the server: in your password manager, or printed in a drawer."),
            _("Whoever has it can read everything that is in your backups."),
            "",
            _("The way back, step by step, is here:"),
            problems.HELP + "#the-emergency",
            "",
            _("This command reads the lines below:"),
            f"docker compose exec -T backup odoo backup restore {name} --real --sheet < {name}-emergency-sheet.txt",
            "",
            sheet.lines(settings), ""))}
