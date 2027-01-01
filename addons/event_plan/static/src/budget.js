import { Component, proxy, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { parseFloat } from "@web/views/fields/parsers";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { askAndDelete } from "./dialogs";

/** Planned and real, next to each other, and one line on top that says how it stands. */
export class PlanBudget extends Component {
    static template = "event_plan.Budget";
    props = useProps({ eventId: t.number(), budget: t.object(), again: t.function(), call: t.function() });

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.dialogs = useOwnedDialogs();
        this.state = proxy({ busy: false });
    }
    get sides() {
        const names = {
            cost: { name: _t("We pay"), add: _t("Add a cost"), empty: _t("No costs yet."), paid: _t("Paid") },
            income: { name: _t("We get"), add: _t("Add income"), empty: _t("Nothing comes in yet."), paid: _t("Here") },
        };
        return this.props.budget.sides.map((side) => ({ ...side, words: names[side.kind] }));
    }
    /** The real amount is typed right into the table. 0 is an amount, too: they play for free. An empty field means: not known yet, and that is `false`.
        What isn't a number is said, and the field shows again what is kept. */
    async onReal(line, input) {
        const typed = input.value.replace(this.props.budget.currency, "").trim();
        let real;
        try {
            real = typed ? parseFloat(typed) : false;
        } catch {
            real = -1;
        }
        if (real < 0) {
            this.notification.add(_t("Type the amount as a number, for example 430."), { type: "danger" });
            input.value = line.real_says;
            return;
        }
        if (real !== line.real) {
            await this.orm.write("event.plan.cost", [line.id], { real: real || 0, real_known: real !== false });
            await this.props.again();
        }
        input.value = this.props.budget.sides.flatMap(({ lines }) => lines).find(({ id }) => id === line.id)?.real_says ?? "";
    }
    pay(line) {
        this.props.call("pay", [line.id, !line.paid]);
    }
    open(kind, line) {
        this.dialogs(FormViewDialog, {
            resModel: "event.plan.cost", resId: line?.id || false, title: line ? line.name : kind === "cost" ? _t("Add a cost") : _t("Add income"), size: "lg", canExpand: false,
            context: { default_event_id: this.props.eventId, default_kind: kind }, onRecordSaved: () => this.props.again(),
            removeRecord: line ? () => askAndDelete(this.dialogs, line.name, async () => { await this.orm.unlink("event.plan.cost", [line.id]); await this.props.again(); }) : undefined,
        });
    }
}
