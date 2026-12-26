"""How a task looks in the words that both sides understand:

name, text, project, parent, stage (as numbers of Enterprise), state, priority, start, deadline, active, tags (by name),
people (who has a login on both sides, as numbers of Enterprise), crew (who has a login only here, by name)."""
from odoo import api, models

from .meet import tidy
from .twin import steps

NAMES = ["name", "description", "project_id", "parent_id", "stage_id", "state", "priority", "date_deadline", "active",
         "tag_ids", "user_ids", "recurring_task", "create_uid"]
SAME = ("name", "state", "priority", "active")  # these fields hold the same values on both sides
CREW_COLOR = 10  # green. A tag without a color doesn't show on the board.


class ProjectTask(models.Model):
    _inherit = "project.task"

    # ------------------------------------------------------------ reading
    def _bridge_ours(self):
        users = self.user_ids.filtered(lambda user: not user.share)
        return {
            "name": self.name, "text": tidy(self.description), "project": self.project_id.bridge_number, "parent": self.parent_id.bridge_number,
            "stage": self.stage_id.bridge_number, "state": self.state, "priority": self.priority or "0", "active": self.active,
            "start": str(self.timebar_start or ""), "deadline": str(self.date_deadline or ""),
            "tags": sorted(self.tag_ids.mapped("name")),
            "people": sorted(user.bridge_user for user in users if user.bridge_user),
            "crew": sorted(user.name.strip() for user in users if not user.bridge_user),
        }

    @api.model
    def _bridge_start(self, again=False):
        """The field over there that holds the planned start.

        Planning is an extra of Enterprise: without it there is no such field, and the start stays here."""
        params = self.env["ir.config_parameter"].sudo()
        if again or not params.get_str("bridge_projects.start"):
            found = self._bridge_ask("fields_get", allfields=["planned_date_begin"], attributes=["type"])
            params.set_str("bridge_projects.start", "planned_date_begin" if "planned_date_begin" in found else "none")
        start = params.get_str("bridge_projects.start")
        return start if start != "none" else None

    @api.model
    def _bridge_rows(self, domain):
        """Tasks of Enterprise, each with what it looks like in our words."""
        start = self._bridge_start()
        rows = self._bridge_ask("search_read", domain=[*domain, ("is_template", "=", False)], fields=NAMES + [start] * bool(start),
                                context={"active_test": False}, order="id")
        tags = {number for row in rows for number in row["tag_ids"]}
        tags = {tag["id"]: tag["name"] for tag in self._bridge_ask(
            "search_read", "project.tags", domain=[("id", "in", sorted(tags))], fields=["name"])} if tags else {}
        users = self.env["res.users"]
        people, crew = users._bridge_people()
        names = {}
        if any(number not in people for row in rows for number in row["user_ids"]):  # somebody new, or somebody who only works there
            names = users._bridge_match()
            people, crew = users._bridge_people()
        ours = {task.bridge_number: task for task in self._bridge_find([row["id"] for row in rows])}
        parents = set(self._bridge_find([row["parent_id"][0] for row in rows if row["parent_id"]]).mapped("bridge_number"))
        for row in rows:
            task = ours.get(row["id"], self)
            # A tag is a person if it carries the name of somebody who only has a login here. Also if that was so when both sides last agreed.
            before = ((task.bridge_agreed or {}).get("there") or {}).get("crew") or []
            named = [tags[number] for number in row["tag_ids"] if number in tags]
            row["repeats"], row["made_by"] = row["recurring_task"], row["create_uid"] and row["create_uid"][0]
            row["parent"] = row["parent_id"] and row["parent_id"][0]
            row["also"] = ", ".join(sorted(filter(None, (names.get(number) for number in row["user_ids"] if number not in people))))
            row["values"] = {
                **{name: row[name] for name in SAME}, "text": tidy(row["description"]), "project": row["project_id"] and row["project_id"][0] or 0,
                "parent": row["parent"] if row["parent"] in parents else 0, "stage": row["stage_id"] and row["stage_id"][0] or 0,
                "deadline": row["date_deadline"] or "", **({"start": row["date_deadline"] and row[start] or ""} if start else {}),
                "tags": sorted(name for name in named if name not in crew and name not in before),
                "people": sorted(number for number in row["user_ids"] if number in people),
                "crew": sorted(name for name in named if name in crew or name in before),
            }
        return rows

    @api.model
    def _bridge_there(self, number):
        rows = self._bridge_rows([("id", "=", number)])
        return rows and rows[0]["values"]

    # ------------------------------------------------------------ writing here
    def _bridge_fields(self, values, before):
        fields = {name: values[name] for name in SAME if name in values}
        if "text" in values:
            fields["description"] = tidy(values["text"], self.env["staff.bridge.enterprise"]._setting("url"))
        for name, field, model in (("project", "project_id", "project.project"), ("parent", "parent_id", "project.task")):
            if name in values:
                fields[field] = self.env[model]._bridge_find([values[name]]).id if values[name] else False  # not 0, some builds of Odoo stumble over it
        if "stage" in values:
            project = self.env["project.project"].browse(fields["project_id"]) if "project_id" in fields else self.project_id
            fields["stage_id"] = project._bridge_stage(values["stage"]).id if values["stage"] else False
        for name, field in (("start", "timebar_start"), ("deadline", "date_deadline")):
            if name in values:
                fields[field] = values[name] or False
        if "tags" in values:
            fields["tag_ids"] = steps(before["tags"], values["tags"], self._bridge_tags_here({*before["tags"], *values["tags"]}))
        people, crew = self.env["res.users"]._bridge_people()
        if "people" in values or "crew" in values:
            fields["user_ids"] = []
            for word, known in (("people", people), ("crew", crew)):  # with a login there, and only here
                had, now = ([one for one in some if one in known] for some in (before[word], values.get(word, before[word])))
                fields["user_ids"] += steps(had, now, {one: user.id for one, user in known.items()})
        return fields

    @api.model
    def _bridge_tags_here(self, names):
        """{name: number}. A tag that isn't here yet is made, in the same color."""
        tags = {tag.name: tag.id for tag in self.env["project.tags"].search([("name", "in", sorted(names))])}
        missing = sorted(set(names) - tags.keys())
        if missing:
            colors = {row["name"]: row["color"] for row in self._bridge_ask(
                "search_read", "project.tags", domain=[("name", "in", missing)], fields=["name", "color"])}
            made = self.env["project.tags"].create([{"name": name, "color": colors.get(name) or 1} for name in missing])
            tags.update({tag.name: tag.id for tag in made})
        return tags

    # ------------------------------------------------------------ writing there
    def _bridge_vals(self, values, before):
        fields = {name: values[name] for name in SAME if name in values}
        if "text" in values:
            fields["description"] = tidy(values["text"], self.env["ir.config_parameter"].sudo().get_str("staff_bridge.public_url"))
        for name, field in (("project", "project_id"), ("parent", "parent_id"), ("stage", "stage_id"), ("deadline", "date_deadline")):
            if name in values:
                fields[field] = values[name] or False
        if "start" in values:
            start = self._bridge_start()
            fields.update({start: values["start"] or False} if start else {})
        if "people" in values:
            fields["user_ids"] = steps(before["people"], values["people"], {number: number for number in (*before["people"], *values["people"])})
        if "tags" in values or "crew" in values:
            crew = values.get("crew", before["crew"])
            had, wanted = {*before["tags"], *before["crew"]}, {*values.get("tags", before["tags"]), *crew}
            fields["tag_ids"] = steps(sorted(had), sorted(wanted), self._bridge_tags_there(had ^ wanted, crew))
        return fields

    @api.model
    def _bridge_tags_there(self, names, crew):
        """{name: number}. The tags with the names of our people are all in one color, so that everybody sees what they are."""
        if not names:
            return {}
        rows = self._bridge_ask("search_read", "project.tags", domain=[("name", "in", sorted(names))], fields=["name", "color"])
        numbers = {row["name"]: row["id"] for row in rows}
        plain = [row["id"] for row in rows if row["name"] in crew and not row["color"]]
        if plain:
            self._bridge_ask("write", "project.tags", ids=plain, vals={"color": CREW_COLOR})
        missing = sorted(set(names) - numbers.keys())
        if missing:
            colors = {tag.name: tag.color for tag in self.env["project.tags"].search([("name", "in", missing)])}
            made = self._bridge_ask("create", "project.tags", vals_list=[
                {"name": name, "color": CREW_COLOR if name in crew else colors.get(name) or 1} for name in missing])
            numbers.update(zip(missing, made))
        return numbers
