"""The two directions, and the safety net."""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.tools.mail import email_normalize
from odoo.tools.sql import escape_like_value

from .files import FILES
from .links import LINKS, PLAIN, SHARED
from .talk import TALK

MANY = 20  # applicants missing at once: more than anybody takes out by hand
RECENT = 30  # days of conversation that the comparison looks through


class Applicant(models.Model):
    _inherit = "hr.applicant"

    # ------------------------------------------------------------ Enterprise -> Community
    @api.model
    def _bridge_in(self, number):
        rows, applicant = self._bridge_rows([("id", "=", number)]), self.search([("bridge_number", "=", number)])
        if not rows or not rows[0]["for_us"]:
            if not applicant:
                return _("Deleted there, or not for one of our jobs. Nothing to do")
            if rows and not applicant.bridge_from_there:
                applicant.write({"bridge_on": False, "bridge_number": 0})
                return _("%s. Stays here, but this job is not shared any more", applicant.partner_name)
            applicant.unlink()
            return _("Removed, with their files and messages")
        row = rows[0]
        if applicant:
            done = applicant._bridge_take(row)
        elif row["made_by"] == self.env["staff.bridge.enterprise"]._me():
            return _("Made here, nothing to do")
        elif not row["values"]["active"]:
            return _("%s. Already refused or archived, stays there", row["values"]["partner_name"])
        else:
            applicant, done = self._bridge_add(row), [_("Added")]
        files, messages = applicant._bridge_files_in(), applicant._bridge_talk_in(row["contact"])
        done += [_("files: %s", files)] if files else []
        done += [_("messages: %s", messages)] if messages else []
        return f"{applicant.partner_name}. " + (", ".join(done) or _("No change"))

    @api.model
    def _bridge_add(self, row):
        """Somebody applied there."""
        values = self._bridge_values(row["values"])
        if not values["recruiter_id"]:
            del values["recruiter_id"]  # nobody we know: then whoever looks after this job here
        applicant = self.with_context(mail_create_nosubscribe=True, mail_create_nolog=True).create(
            {**values, "bridge_on": True, "bridge_number": row["number"], "bridge_from_there": True})
        ours = applicant._bridge_ours()
        applicant.bridge_agreed = {name: [row["values"][name], ours[name]] for name in SHARED}
        # “Applied on” is the day they applied, not the day the copy was made. Odoo doesn't let us say so when we create it.
        self.env.cr.execute("UPDATE hr_applicant SET create_date = %s WHERE id = %s", (row["applied"], applicant.id))
        applicant.invalidate_recordset(["create_date"])
        return applicant

    def _bridge_take(self, row):
        """Take over what changed there, unless it was also changed here. Then ours wins. Returns the names of what is new."""
        theirs, ours = row["values"], self._bridge_ours()
        agreed = {name: (self.bridge_agreed or {}).get(name, [None, ours[name]]) for name in SHARED}
        same = [name for name in SHARED if ours[name] == agreed[name][1]]  # untouched here since we last agreed
        news = [name for name in same if theirs[name] != agreed[name][0]]
        if "recruiter_id" in news and (theirs["recruiter_id"] and not self._bridge_here("recruiter_id", theirs["recruiter_id"])
                                       or self.recruiter_id and not self._bridge_there(self.recruiter_id)[0]):
            news.remove("recruiter_id")  # recruiters are employees, and each side has some that the other one doesn't know. They stay.
        if news:
            values = self._bridge_values({name: theirs[name] for name in news})
            # The Safety net counts who is archived or deleted. Refusing somebody is everyday work, so that doesn't count (bridge_ended).
            applicant = self.with_context(bridge_ended=True) if values.get("refuse_reason_id") else self
            applicant.write({**values, "refuse_date": row["refused"]} if "refuse_reason_id" in news else values)
            # Choosing one thing makes Odoo choose others by itself: a job brings its recruiter, a stage puts the state back to normal.
            wanted = {**ours, **values}
            again = {name: wanted[name] for name in (*LINKS, "kanban_state") if self._bridge_ours()[name] != wanted[name]}
            if again:
                self.write(again)
        ours = self._bridge_ours()
        self.bridge_agreed = {**agreed, **{name: [theirs[name], ours[name]] for name in same}}
        return [self._fields[name].string for name in news]

    @api.model
    def _bridge_values(self, theirs):
        """Their values, as we write them."""
        values = {name: value for name, value in theirs.items() if name in PLAIN}
        values.update({name: self._bridge_here(name, theirs[name]).id for name in LINKS if name in theirs})
        if "categ_ids" in theirs:
            values["categ_ids"] = [fields.Command.set([self._bridge_here("categ_ids", tag).id for tag in theirs["categ_ids"]])]
        if "partner_name" in values:
            values["partner_name"] = values["partner_name"] or theirs.get("email_from") or _("No name")
        return values

    # ------------------------------------------------------------ Community -> Enterprise
    @api.model
    def _bridge_out(self, number):
        applicant = self.browse(number).exists()
        if not applicant:
            return _("Deleted in the meantime")
        done = [] if applicant.bridge_number else applicant._bridge_add_there()
        rows = self._bridge_rows([("id", "=", applicant.bridge_number)])
        if not rows or not rows[0]["for_us"]:
            self.env["staff.bridge.job"]._add_work("in", "applicant", applicant.bridge_number)
            return _("%s. Changed there, looking again", applicant.partner_name)
        done += applicant._bridge_send(rows[0])
        files = applicant._bridge_files().filtered(lambda file: not file.bridge_file)
        if files:
            files._bridge_files_out(applicant.bridge_number)
            done.append(_("files: %s", len(files)))
        if applicant.bridge_hire and not applicant.bridge_contact:
            applicant._bridge_hire_there(rows[0]["contact"])
            done.append(_("Staff ticked"))
        return f"{applicant.partner_name}. " + (_("%s sent", ", ".join(done)) if done else _("No change"))

    def _bridge_to_theirs(self, names):
        """These fields as Enterprise writes them, and as we compare them. A recruiter it doesn't know is left out."""
        ours, values, theirs = self._bridge_ours(), {}, {}
        for name in names:
            values[name] = theirs[name] = ours[name]
            if name in LINKS and ours[name]:
                values[name], theirs[name] = self._bridge_there(self[name])
            elif name == "categ_ids":
                pairs = [self._bridge_there(tag) for tag in self.categ_ids]
                values[name], theirs[name] = [[6, 0, [pair[0] for pair in pairs]]], sorted(pair[1] for pair in pairs)
        return {name: value for name, value in values.items() if value is not None}, theirs

    def _bridge_add_there(self):
        """Typed in here: Enterprise gets them as well. If its first stage has an email for new applicants, it sends that."""
        ask, me = self.env["staff.bridge.enterprise"]._ask, self.env["staff.bridge.enterprise"]._me()
        ours = self._bridge_ours()
        values, theirs = self._bridge_to_theirs([name for name in SHARED if ours[name] and name not in ("active", "refuse_reason_id")])
        # If an earlier try broke off halfway, they are there already. Then only the number is missing.
        known = self.search([("bridge_number", ">", 0)]).mapped("bridge_number")
        same = [(name, "=", values.get(name, False)) for name in ("partner_name", "email_from", "job_id")]
        found = ask("hr.applicant", "search", domain=[*same, ("create_uid", "=", me), ("id", "not in", known)], limit=1, context={"active_test": False})
        self.bridge_number = (found or ask("hr.applicant", "create", vals_list=[values], context={"mail_create_nosubscribe": True}))[0]
        agreed = {name: [theirs.get(name) or ([] if name == "categ_ids" else False), ours[name]] for name in SHARED}
        # Refusing them is something else, and comes right after this if it happened already.
        self.bridge_agreed = {**agreed, "active": [True, True], "refuse_reason_id": [False, False]}
        return [_("Entered there")]

    def _bridge_send(self, row):
        """Only what changed here. Returns the names of it."""
        ask, ids = self.env["staff.bridge.enterprise"]._ask, [self.bridge_number]
        ours, agreed = self._bridge_ours(), self.bridge_agreed or {}
        news = [name for name in SHARED if ours[name] != agreed.get(name, [None, ours[name]])[1]]
        values, theirs = self._bridge_to_theirs(news)
        active, active_there = values.pop("active", None), row["values"]["active"]
        if active and not active_there:
            ask("hr.applicant", "action_unarchive", ids=ids)  # this puts them back into the first stage, so the one chosen here has to follow
            values["stage_id"] = self._bridge_there(self.stage_id)[0] if self.stage_id else False
        if "stage_id" in values:
            values["kanban_state"] = self.kanban_state  # a new stage puts it back to normal
        refuse = active is False and active_there and values.pop("refuse_reason_id", False)
        if values:
            ask("hr.applicant", "write", ids=ids, vals=values)
        if refuse:
            # The same as the Refuse button there, so nothing is skipped: the reason, the date, and the email that belongs to the reason.
            # Whether there is one, Enterprise decides itself, unless somebody here said that they don't want it.
            dialog = {"applicant_ids": [[6, 0, ids]], "refuse_reason_id": refuse, **({} if self.bridge_refuse_email else {"send_mail": False})}
            ask("applicant.get.refuse.reason", "action_refuse_reason_apply", ids=ask("applicant.get.refuse.reason", "create", vals_list=[dialog]))
        elif active is False and active_there:
            ask("hr.applicant", "action_archive", ids=ids)
        self.bridge_agreed = {**agreed, **{name: [theirs[name] if theirs[name] is not None else row["values"][name], ours[name]] for name in news}}
        return [self._fields[name].string for name in news]

    def _bridge_hire_there(self, contact):
        """Find or make their contact, and tick Staff. The Staff Bridge brings them back as an employee."""
        there, email = self.env["staff.bridge.enterprise"], email_normalize(self.email_from or "")
        same = [("name", "=ilike", escape_like_value(self.partner_name))]
        # A family can share one email address. Then Odoo gives them one contact, so the name has to fit as well.
        tries = [[("id", "=", contact)]] if contact else []
        tries.append([("email_normalized", "=", email)] if email else [("email", "=", False), ("phone", "=", self.partner_phone or False)])
        ours, found = {"email": self.email_from, "phone": self.partner_phone}, []
        for domain in tries:
            found = found or there._ask("res.partner", "search_read", domain=same + domain, fields=["email", "phone"], limit=1)
        if not found:
            [number] = there._ask("res.partner", "create", vals_list=[{"name": self.partner_name, **ours}])
            found = [{"id": number, **ours}]
        values = {there._setting("field"): True, **{name: value for name, value in ours.items() if value and not found[0][name]}}
        if self.job_id:
            values["function"] = self.job_id.name
        there._ask("res.partner", "write", ids=[found[0]["id"]], vals=values)
        self.bridge_contact = found[0]["id"]
        self.env["staff.bridge.job"]._add("in", self.bridge_contact)  # no need to wait for the webhook

    @api.model
    def _bridge_delete_there(self, model, number):
        """Only what the bridge itself made there."""
        there = self.env["staff.bridge.enterprise"]
        ours = there._ask(model, "search", domain=[("id", "=", number), ("create_uid", "=", there._me())], context={"active_test": False})
        if ours:
            there._ask(model, "unlink", ids=ours)
        return _("Deleted there") if ours else _("Not there any more")

    # ------------------------------------------------------------ the safety net
    @api.model
    def _bridge_compare(self, sure=0):
        """Read the applicants of both sides, and queue whatever is different. `sure`: so many may be missing, somebody looked at it."""
        there, jobs = self.env["staff.bridge.enterprise"], self.env["staff.bridge.job"]
        me, rows = there._me(), {row["number"]: row for row in self._bridge_rows([("active", "=", True)]) if row["for_us"]}
        ours = self.search([("bridge_on", "=", True)])
        here = {applicant.bridge_number: applicant for applicant in ours if applicant.bridge_number}
        numbers = {applicant.id: applicant.bridge_number for applicant in ours}
        into = {number for number, row in rows.items() if (here[number]._bridge_differs(row) if number in here else row["made_by"] != me)}

        # Files and messages that didn't get here, and files that were deleted there.
        files = ours._bridge_files()
        copies = {file.bridge_file: numbers[file.res_id] for file in files if file.bridge_file and numbers[file.res_id] in rows}
        theirs = there._ask("ir.attachment", "search_read", domain=[*FILES, ("res_id", "in", list(rows))], fields=["res_id"])
        theirs = {file["id"]: file["res_id"] for file in theirs}
        into |= {theirs[file] for file in theirs.keys() - copies.keys()} & here.keys()
        into |= {copies[file] for file in copies.keys() - theirs.keys()}
        since = fields.Datetime.to_string(fields.Datetime.now() - timedelta(days=RECENT))
        talk = there._ask("mail.message", "search_read", domain=[*TALK, ("res_id", "in", list(rows)), ("date", ">=", since)], fields=["message_id", "res_id"])
        known = set(self.env["mail.message"].search([("message_id", "in", [one["message_id"] for one in talk])]).mapped("message_id"))
        into |= {one["res_id"] for one in talk if one["message_id"] not in known} & here.keys()

        # Refused or deleted there, and it didn't get here either.
        missing = {number for number, applicant in here.items() if applicant.active and number not in rows}
        # Those who are refused here aren't in that list anyway, so ask for them. Whoever was deleted there must not be left over here.
        refused = [number for number, applicant in here.items() if not applicant.active]
        found = there._ask("hr.applicant", "search_read", domain=[("id", "in", refused)], fields=["job_id"], context={"active_test": False}) if refused else []
        missing |= set(refused) - {row["id"] for row in found if there._job_travels(row["job_id"] and row["job_id"][1])}
        count, stop = len(into | missing), ""
        if len(missing) > max(MANY, sure):
            stop = _("%s applicants are not in Enterprise any more, or not for one of the jobs you share. Nothing was removed here. "
                     "If that is right, press Try again. If not, check the settings and the rights of the bridge user.", len(missing))
        jobs._bridge_stop(stop, len(missing))
        if stop:
            missing = set()

        unsent = set(files.filtered(lambda file: not file.bridge_file).mapped("res_id"))
        out = ours.filtered(lambda one: not one.bridge_number or one.id in unsent or one._bridge_waits())
        for number in into | missing:
            jobs._add_work("in", "applicant", number, once=True)
        for applicant in out:
            jobs._add_work("out", "applicant", applicant.id, once=True)
        return count + len(out)

    def _bridge_differs(self, row):
        """Did Enterprise change something since we last agreed?"""
        return any(row["values"][name] != (self.bridge_agreed or {}).get(name, [None])[0] for name in SHARED)

    def _bridge_waits(self):
        """Did we change something that Enterprise doesn't have yet?"""
        ours, agreed = self._bridge_ours(), self.bridge_agreed or {}
        return any(ours[name] != agreed.get(name, [None, None])[1] for name in SHARED) or self.bridge_hire and not self.bridge_contact
