"""What the home screen asks the server: the numbers on the tiles, and the records that the search finds.

Another module adds its own with a few lines: see _waiting and _kinds, and docs/home-screen.md."""
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, time, timedelta

from odoo import _, api, fields, models
from odoo.fields import Domain

EACH = 5  # so many records of each kind are shown
LOOK_AT = 40  # out of so many, the ones that begin with what was typed come first


class WebTiles(models.AbstractModel):
    _name = "web.tiles"
    _description = "Home Screen with Tiles"

    # ---- what the home screen asks for -----------------------------------------------------------------------------------------------

    @api.model
    def load(self):
        """The numbers on the tiles, as {menu of the app: [[how many, of what], …]}."""
        found = defaultdict(Counter)
        for app, count, what in self._waiting() if self.env.user._is_internal() else []:
            found[app][what] += count
        return {app: [[count, what] for what, count in waiting.items() if count] for app, waiting in found.items() if any(waiting.values())}

    @api.model
    def find(self, text):
        """The records that have all of these words in what they are found by, a few of each kind."""
        words = (text or "").lower().split()
        if len("".join(words)) < 2 or not self.env.user._is_internal():
            return []
        kinds = {model: name for model, name in self._kinds().items() if model in self.env and self.env[model].has_access("read")}
        apps, found = self._apps_of(kinds), []
        for model, kind in kinds.items():
            if model not in apps:
                continue  # this person has no app to open it with
            Model = self.env[model]
            domain = Domain.AND(Domain("display_name", "ilike", word) for word in words)
            if "is_template" in Model._fields:
                domain &= Domain("is_template", "=", False)  # a pattern for new projects or tasks, not one of them
            records = Model.search(domain, limit=LOOK_AT).sorted(lambda record: not self._begins(record.display_name, words))[:EACH]
            found += [{"model": model, "id": record.id, "name": record.display_name, "kind": kind, "app": apps[model]} for record in records]
        return found

    def _begins(self, name, words):
        return all(re.search(rf"\b{re.escape(word)}", (name or "").lower()) for word in words)

    # ---- what another module adds to -------------------------------------------------------------------------------------------------

    @api.model
    def _waiting(self):
        """What waits for this person, as a list of (menu of the app, how many, of what). The same words in one app are added up."""
        env, me, found = self.env, self.env.user, []
        if "mail.activity" in env:
            due = env["mail.activity"]._read_group(
                [("user_id", "=", me.id), ("date_deadline", "<=", fields.Date.context_today(self)), ("res_model", "!=", False)],
                ["res_model"], ["res_id:count_distinct"])
            apps = self._apps_of([model for model, _count in due])
            found += [(apps[model], count, _("due")) for model, count in due if model in apps]
        if "project.task" in env and env["project.task"].has_access("read"):
            Task, open_ones = env["project.task"], [("user_ids", "in", me.ids), ("date_deadline", "<", self._end_of_today()), ("is_closed", "=", False)]
            private = Task.search_count([*open_ones, ("project_id", "=", False)])
            found += [("project.menu_main_pm", Task.search_count(open_ones) - private, _("due")), ("project_todo.menu_todo_todos", private, _("due"))]
        return found

    @api.model
    def _kinds(self):
        """What the search looks through besides the apps and their pages, as {model: what to call it}. What is not installed, or not
        for this person, is left out by itself. Which fields count is up to the model: _rec_names_search, or else its name."""
        team = self.env.get("hr.employee")
        return {
            "res.partner": _("Contacts"),
            "crm.lead": _("Leads"),
            "project.task": _("Tasks"),
            "project.project": _("Projects"),
            # Most people may read only the public part of their colleagues.
            "hr.employee" if team is not None and team.has_access("read") else "hr.employee.public": _("Employees"),
            "hr.applicant": _("Applicants"),
            "calendar.event": _("Meetings"),
            "event.event": _("Events"),
            "maintenance.equipment": _("Equipment"),
            "maintenance.request": _("Repairs"),
            "survey.survey": _("Surveys"),
            "product.template": _("Products"),
            "sale.order": _("Sales orders"),
            "purchase.order": _("Purchase orders"),
            "account.move": _("Invoices and bills"),
        }

    # ---- helpers ---------------------------------------------------------------------------------------------------------------------

    def _apps_of(self, names):
        """{model: menu of the app it belongs to}, as far as this person has such an app. The best one is of the module that made the
        model (tasks belong to Project), then the one that shows it on an early page (Contacts before CRM > Customers), then the first."""
        menus, best = self.env["ir.ui.menu"].sudo(False).load_menus(False), {}  # sudo(False): only what this person may see
        Window = self.env["ir.actions.act_window"].sudo()
        actions = {menu["action_id"] for menu in menus.values() if menu.get("action_model") == Window._name}
        shows = {action.id: action.res_model for action in Window.search_fetch([("id", "in", list(actions)), ("res_model", "in", list(names))], ["res_model"])}

        def pages(menu):
            yield menu
            for child in menu["children"]:
                yield from pages(menus[child])

        for app in map(menus.get, menus["root"]["children"]):
            name = app["xmlid"] or str(app["id"])  # an app that somebody made by hand has no external ID
            for place, page in enumerate(pages(app)):
                model = page["action_model"] == Window._name and shows.get(page["action_id"])
                foreign = model and name.split(".")[0] != self.env[model]._original_module
                if model and (model not in best or (foreign, place) < best[model][0]):
                    best[model] = (foreign, place), name
        return {model: name for model, (_rank, name) in best.items()}

    def _end_of_today(self):
        """Midnight where this person is, not where the company or the server is, as it is stored: in UTC."""
        midnight = datetime.combine(fields.Date.context_today(self) + timedelta(days=1), time(), self.env.tz)
        return midnight.astimezone(UTC).replace(tzinfo=None)
