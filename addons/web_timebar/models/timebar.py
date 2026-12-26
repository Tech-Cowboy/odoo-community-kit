"""The timeline: rows of people, projects or whatever a list can be grouped by, with a bar for everything that has a start and an end.

The view itself is in static/src/timebar (how to use and extend it is written at the top of timebar_view.js). Here is what the server has to
say to it: the type of the view, and one read that brings everything a timeline shows."""
from lxml import etree

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

ATTRIBUTES = {
    "__validate__", "string", "class", "js_class", "create", "edit", "delete", "sample",
    "date_start", "date_stop", "rows", "default_group_by", "default_scale", "scales", "default_hours", "label", "times", "color", "progress",
    "total", "display_unavailability", "empty_rows", "fixed_rows", "resize", "form_view_id",
}
FIELDS = ("date_start", "date_stop", "color", "progress", "label")
SCALES = {"day", "week", "month", "quarter", "year"}
MANY = 3000


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    type = fields.Selection(selection_add=[("timebar", "Timebar")])

    def _is_qweb_based_view(self, view_type):
        return super()._is_qweb_based_view(view_type) or view_type == "timebar"

    def _get_view_info(self):
        return {"timebar": {"icon": "timebar"}} | super()._get_view_info()

    def _postprocess_tag_timebar(self, node, name_manager, node_info):
        for name in filter(None, (*(node.get(attribute) for attribute in FIELDS), *(node.get("rows") or node.get("default_group_by") or "").split(","))):
            name_manager.has_field(node, name, node_info)

    def _validate_tag_timebar(self, node, name_manager, node_info):
        if not node_info["validate"]:
            return
        for child in node.iterchildren(tag=etree.Element):
            if child.tag not in ("field", "templates"):
                self._raise_view_error(f"A timeline holds fields and templates, not {child.tag}", child)
        for name in node.attrib:
            if name not in ATTRIBUTES and not name.startswith("decoration-"):
                self._raise_view_error(f"A timeline does not know the attribute {name}", node)
        if not node.get("date_start") or not node.get("date_stop"):
            self._raise_view_error("A timeline needs date_start and date_stop", node)
        if unknown := set(filter(None, [*node.get("scales", "").split(","), node.get("default_scale")])) - SCALES:
            self._raise_view_error(f"A timeline does not know the scale {', '.join(unknown)}", node)
        self._postprocess_tag_timebar(node, name_manager, node_info)


class IrActionsActWindowView(models.Model):
    _inherit = "ir.actions.act_window.view"

    view_mode = fields.Selection(selection_add=[("timebar", "Timebar")], ondelete={"timebar": "cascade"})


class Base(models.AbstractModel):
    _inherit = "base"

    @api.model
    def timebar_read(self, domain, groupby, specification, start, stop, empty_rows=False, unavailable=False, ends=(), search=None):
        """Everything a timeline shows between two moments, with the rights of the reader.

        :param domain: what to show; the page has put the two moments into it
        :param groupby: names of up to two fields that make the rows
        :param ends: names of the fields with the start and the end. Where each record has a row, the row then says when it is.
        :param search: what was searched for, without the two moments: rows of other records are left out
        :return: records (as web_read gives them, each with the keys of its rows), groups (per field, what is known of each key),
                 unavailable (per key of the first field), extras (thin bars of something else in the same rows), count (how many there are,
                 which can be more than are sent)
        """
        start, stop = fields.Datetime.to_datetime(start), fields.Datetime.to_datetime(stop)
        records = self.search(domain, limit=MANY + 1)
        count = self.search_count(domain) if len(records) > MANY else len(records)
        records = records[:MANY]
        keys = [records._timebar_keys(name) for name in groupby]
        rows = records.web_read(specification)
        for record, row in zip(records, rows):
            row["__keys"] = [found[record.id] for found in keys]
        groups = []
        for level, name in enumerate(groupby):
            used = {key for found in keys[level].values() for key in found}
            if empty_rows and not level:
                everything = self._timebar_all_keys(name)
                used.update(self.search(Domain(search or []) & Domain("id", "in", everything)).ids if name == "id" else everything)
            groups.append(self._timebar_groups(name, used))
        if ends and groupby and groupby[0] == "id":
            self._timebar_when(groups[0], ends)
        people = [group["id"] for group in groups[0] if group["id"]] if groups else []
        return {
            "records": rows,
            "groups": groups,
            "unavailable": self._timebar_unavailable(groupby[0], people, start, stop) if unavailable and people else {},
            "extras": self._timebar_extras(groupby[0], people, start, stop) if groupby else [],
            "count": count,
        }

    def timebar_change(self, values, keep=(), empty=()):
        """Change what one bar stands for, and answer with what was there before: that is what "Undo" writes.

        :param keep: names of fields that stay as they are. Some of Odoo's models calculate the end again when the start changes, and a repair
                     of three days would be one of an hour.
        :param empty: names of fields that have to be empty. When somebody has filled them in in the meantime, nothing changes.
        """
        self.ensure_one()
        before = self.read([*{*values, *keep, *empty}], load=None)[0]
        if any(before[name] for name in empty):
            raise UserError(_("%s has dates already. They were not changed.", self.display_name))
        self.write({**{name: before[name] for name in keep}, **values})
        return {name: [Command.set(before[name])] if self._fields[name].type == "many2many" else before[name] for name in {*values, *keep}}

    @api.model
    def _timebar_when(self, rows, ends):
        """When each record is that has a row, because that can be outside of the part that is shown."""
        known = {record["id"]: record for record in self.browse([row["id"] for row in rows]).web_read({name: {} for name in ends})}
        for row in rows:
            row["when"] = [known[row["id"]][name] for name in ends]

    def _timebar_keys(self, name):
        """The rows each record is in: ids, or values of a selection; False stands for nobody or nothing."""
        if name == "id":  # a row for each
            return {record.id: [record.id] for record in self}
        kind = self._fields[name].type
        if kind in ("many2many", "one2many"):
            return {record.id: record[name].ids or [False] for record in self}
        return {record.id: [record[name].id if kind == "many2one" else record[name] or False] for record in self}

    @api.model
    def _timebar_all_keys(self, name):
        """Rows that are there also when nothing is in them."""
        if name == "id":
            return self._timebar_everybody()
        field = self._fields[name]
        if field.type == "selection":
            return [value for value, _label in field._description_selection(self.env)]
        return self.env[field.comodel_name]._timebar_everybody() if field.relational else []

    @api.model
    def _timebar_everybody(self):
        """All that get a row of their own where this is what the rows are."""
        return []

    @api.model
    def _timebar_groups(self, name, keys):
        """What is known of each row, in the order of the rows: whatever has nobody comes first. A row that is `closed` takes nothing in,
        one that is `optional` is only shown when something is in it, or on demand."""
        field, found = self._fields[name], []
        if False in keys:
            found.append({"id": False, "name": self._timebar_nobody(name)})
        if field.type == "selection":
            return found + [{"id": value, "name": label} for value, label in field._description_selection(self.env) if value in keys]
        if not field.relational and name != "id":
            return found + [{"id": key, "name": str(key)} for key in sorted(filter(None, keys))]
        others = self.env[self._name if name == "id" else field.comodel_name].sudo().with_context(active_test=False).browse(sorted(filter(None, keys))).exists()
        others = others.search([("id", "in", others.ids)])
        about = others._timebar_about()
        return found + [{"id": other.id, "name": other.display_name, **about.get(other.id, {})} for other in others]

    @api.model
    def _timebar_nobody(self, name):
        field = self._fields[name]
        return "Nobody yet" if field.relational and field.comodel_name in ("hr.employee", "res.users") else f"No {field.string.lower()}"

    def _timebar_about(self):
        """More about each row: `picture` (an address) and `sub` (a second line)."""
        if "avatar_128" not in self._fields:
            return {}
        return {record.id: {"picture": f"/web/image/{self._name}/{record.id}/avatar_128"} for record in self}

    @api.model
    def _timebar_unavailable(self, name, ids, start, stop):
        """Times shaded in a row, as {id: [{start, stop, name}]}. timebar_time_off fills it with days off."""
        return {}

    @api.model
    def _timebar_extras(self, name, ids, start, stop):
        """Something else in the same rows, as thin bars that cannot be moved: a list of
        {key (the row), start, stop, name, color (0 to 11), model, id (what a press opens)}."""
        return []
