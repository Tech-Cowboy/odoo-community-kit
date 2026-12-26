/** @odoo-module **/
// The timeline: people, projects or anything else as rows, time as columns, a bar for each record that can be dragged.
//
//   <timebar date_start="start" date_stop="stop" rows="employee_ids" default_scale="week" scales="day,week,month"
//          color="…" progress="…" label="…" times="1" total="hours" display_unavailability="1" empty_rows="1" resize="day"
//          default_hours="9-17" form_view_id="%(…)d" decoration-danger="…" decoration-info="…" js_class="…">
//       <field name="…"/>                      read for the bars, the decorations and the small card
//       <templates><t t-name="popover-body">…  what the small card shows, written like a card; without it: times and the fields
//   </timebar>
//
//   rows            up to two fields; whoever wants other rows picks "Group by" in the search bar (default_group_by does the same, but
//                   the search bar then shows it)
//   color           a many2one, a selection, a text (the same word always has the same color) or a number (0 to 11); label: a field instead of the record's name; times="1" puts the hours first,
//                   times="0" leaves them out of the small card as well
//   total           "hours" or "count" (or a number field) for every row and every column
//   empty_rows      also rows with nothing in them (server: _timebar_all_keys, _timebar_everybody); a row that _timebar_groups marks as
//                   `optional` waits behind a button below the others then
//   fixed_rows="1"  bars stay in their row (nobody gives a day off to somebody else)
//   rows="id"       a row for each record; dragging over it sets its dates. string="Project" is what stands above the names
//   resize          scales in which the ends of a bar can be dragged ("day,week"; "0" never); default: all
//   decoration-danger red edge, -warning yellow edge, -info stripes, -muted pale, -success a tick
//
// Server (models/timebar.py): timebar_read, with these to override for a model: _timebar_keys (rows a record is in), _timebar_all_keys, _timebar_groups,
// _timebar_nobody (the name of the row for nobody), _timebar_about (on the model of the rows: picture, second line), _timebar_unavailable, _timebar_extras.
//
// To build on it, register a view of your own and name it in js_class:
//   registry.category("views").add("my_schedule", { ...timebarView, Model: MyModel, Renderer: MyRenderer, Controller: MyController });
//   1. Classes inherit TimebarModel (load, move, resize, create values), TimebarRenderer (what is drawn, all getters) and TimebarController.
//   2. Records of other models as thin read-only bars in the same rows: _timebar_extras on the server.
//   3. Own buttons: `static buttons = "my_module.MyButtons"` on the controller is a template in the bar above (this = the controller);
//      `static popoverButtons = "…"` one in the small card (this.props.record.values has the fields, this.props.controller the controller).
//   4. `async beforeMove(change)` on the controller runs before anything is saved and may ask; false refuses it. `change` has
//      record, kind ("move", "start", "stop"), start and stop (luxon, the new ones), from and to (rows: {keys, name, …}).
//   5. `getCreateContext(row, start, stop)` on the controller fills in new records; `onCreate` opens them.
import { registry } from "@web/core/registry";
import { TimebarArchParser } from "./timebar_arch_parser";
import { TimebarController } from "./timebar_controller";
import { TimebarModel } from "./timebar_model";
import { TimebarRenderer } from "./timebar_renderer";

export const timebarView = {
    type: "timebar",
    ArchParser: TimebarArchParser,
    Controller: TimebarController,
    Model: TimebarModel,
    Renderer: TimebarRenderer,
    searchMenuTypes: ["filter", "groupBy", "favorite"],
    props: ({ arch, relatedModels, resModel, ...props }, view) => ({
        ...props,
        arch,
        relatedModels,
        resModel,
        archInfo: new view.ArchParser().parse(arch, relatedModels, resModel),
        Model: view.Model,
        Renderer: view.Renderer,
    }),
};
registry.category("views").add("timebar", timebarView);
