// One shift: who is on it, who else could be, and whether staff may sign up for it. A tick is saved at once.
import { Component, onWillStart, proxy, status, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { timeRange, useSend } from "@web_timebar/timebar_utils";

export class ShiftDialog extends Component {
    static template = "week_schedule.ShiftDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), model: t.string(), shift: t.number(), changed: t.function(), formView: t.any().optional() });

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.state = proxy({ shift: null, people: [], find: "", busy: false });
        this.send = useSend(this.state, async () => {
            await this.props.changed();
            if (status(this) !== "destroyed") {
                await this.load();
            }
        });
        onWillStart(() => this.load());
    }

    async load() {
        const [shift] = await this.orm.searchRead(this.props.model, [["id", "=", this.props.shift]], ["name", "note", "start", "stop", "needed", "is_open", "color"]);
        if (!shift) {
            return this.props.close();
        }
        const people = await this.orm.call("week.schedule", "people", [shift.start, shift.stop, shift.id]);
        // Whoever was just ticked stays where they are.
        const place = new Map(this.state.people.map((one, index) => [one.id, index]));
        this.state.people = place.size ? people.sort((a, b) => (place.get(a.id) ?? 999) - (place.get(b.id) ?? 999)) : people;
        this.state.shift = shift;
    }

    get when() {
        const { start, stop } = this.state.shift;
        const from = deserializeDateTime(start);
        return `${from.toFormat("cccc, LLLL d")}, ${timeRange(from, deserializeDateTime(stop))}`;
    }
    get shown() {
        const find = this.state.find.trim().toLowerCase();
        return this.state.people.filter((one) => one.name.toLowerCase().includes(find));
    }
    get on() {
        return this.state.people.filter((one) => one.on).map((one) => one.id);
    }
    get free() {
        return Math.max(this.state.shift.needed - this.on.length, 0);
    }
    says(one) {
        const words = one.why || _t("free");
        return `${words[0].toUpperCase()}${words.slice(1)}${one.hours ? _t(", %s h this week", one.hours) : ""}`;
    }

    /** The tick shows at once, and goes back when nothing got through. */
    async toggle(one) {
        const was = this.on;
        one.on = !one.on;
        const now = this.on;
        if (!(await this.send("put", () => this.orm.call("week.schedule", "put", [this.props.shift, now, was])))) {
            one.on = !one.on;
        }
    }
    write(vals) {
        return this.send("write", () => this.orm.write(this.props.model, [this.props.shift], vals));
    }
    edit() {
        const { model, shift, formView, changed } = this.props;
        this.props.close();
        this.dialog.add(FormViewDialog, { resModel: model, resId: shift, viewId: formView || false, title: this.state.shift.name, onRecordSaved: changed });
    }
    remove() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Delete this shift?"), body: `${this.state.shift.name}, ${this.when}`, confirmLabel: _t("Delete"), confirmClass: "btn-danger", cancelLabel: _t("Keep it"), cancel: () => {},
            confirm: () => this.send("delete", async () => {
                await this.orm.unlink(this.props.model, [this.props.shift]);
                this.props.close();
            }),
        });
    }
}
