# Staff points, text 1 of 2. By Kavalo, www.kavalo.ai, LGPL-3.
# Run once, in Odoo Enterprise. It makes three small tables, a menu to fill them in, and a group for the bridge user.
if env["ir.model"].search_count([("model", "=like", "x_points_%")]):
    raise UserError("The tables are here already. Nothing was changed.")

def table(model, name, *fields):
    made = env["ir.model"].create({"model": model, "name": name, "field_id": [(0, 0, {"name": field[0], "field_description": field[1], "ttype": field[2], **(field[3] if len(field) > 3 else {})}) for field in fields]})
    env["ir.access"].create({"name": name, "model_id": made.id, "group_id": env.ref("event.group_event_manager").id, "operation": "crud"})
    return made

# Who has points. The balance is the sum of the lines, so nobody types it.
table("x_points_person", "Staff points",
    ("x_contact_id", "Contact", "many2one", {"relation": "res.partner", "required": True, "on_delete": "restrict"}),
    ("x_name", "Name", "char", {"related": "x_contact_id.name"}))
table("x_points_line", "Points given and used",
    ("x_person_id", "Who", "many2one", {"relation": "x_points_person", "required": True, "on_delete": "cascade"}),
    ("x_name", "What for", "char", {"required": True}),
    ("x_points", "Points", "integer", {"required": True}))
person = env["ir.model"].search([("model", "=", "x_points_person")]).id
env["ir.model.fields"].create({"model_id": person, "name": "x_line_ids", "field_description": "Given and used", "ttype": "one2many", "relation": "x_points_line", "relation_field": "x_person_id"})
env["ir.model.fields"].create({"model_id": person, "name": "x_points", "field_description": "Points", "ttype": "integer", "readonly": True, "store": True,
    "depends": "x_line_ids.x_points", "compute": "for person in self:\n    person['x_points'] = sum(person.x_line_ids.mapped('x_points'))"})
# Which events staff can book, and what a place costs.
table("x_points_offer", "Workshops for points",
    ("x_event_id", "Event", "many2one", {"relation": "event.event", "required": True, "on_delete": "cascade"}),
    ("x_name", "Name", "char", {"related": "x_event_id.name"}),
    ("x_price", "Price", "integer", {"required": True}),
    ("x_booked", "Booked", "integer", {"readonly": True}))

views = {
    "x_points_person": ("""<list><field name="x_contact_id"/><field name="x_points"/></list>""", """<form><sheet><group><field name="x_contact_id"/><field name="x_points"/></group>
        <field name="x_line_ids"><list editable="top"><field name="create_date" string="When" readonly="1"/><field name="x_name"/><field name="x_points" sum="Points"/></list></field></sheet></form>"""),
    "x_points_offer": ("""<list editable="top"><field name="x_event_id"/><field name="x_price"/><field name="x_booked"/></list>""", None),
}
top = env["ir.ui.menu"].create({"name": "Staff points", "sequence": 90, "group_ids": [(4, env.ref("event.group_event_manager").id)]})
for number, (model, (rows, form)) in enumerate(views.items()):
    name = env["ir.model"].search([("model", "=", model)]).name
    env["ir.ui.view"].create([{"name": model + "." + kind, "model": model, "type": kind, "arch": arch} for kind, arch in (("list", rows), ("form", form)) if arch])
    page = env["ir.actions.act_window"].create({"name": name, "res_model": model, "view_mode": "list,form" if form else "list"})
    env["ir.ui.menu"].create({"name": name, "parent_id": top.id, "sequence": number, "action": "ir.actions.act_window,%d" % page.id})

env["res.groups"].create({"name": "Staff points bridge"})
