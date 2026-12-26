// The schedule of a week: our timeline (web_timebar) with what a manager does with a whole week. On a phone it is one day at a time.
import { onWillStart } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { TimebarController } from "@web_timebar/timebar_controller";
import { TimebarRenderer } from "@web_timebar/timebar_renderer";
import { timebarView } from "@web_timebar/timebar_view";
import { AddDialog } from "./add";
import { PhoneWeek } from "./phone";
import { ShiftDialog } from "./shift";

const FULL_WEEK = 40; // hours
const SLIM = 0.45; // how wide a day that is over is, next to the others

export class WeekController extends TimebarController {
    static template = "week_schedule.WeekController";
    static components = { ...TimebarController.components, PhoneWeek };
    static buttons = "week_schedule.Buttons";

    setup() {
        super.setup();
        this.orm = useService("orm");
        onWillStart(async () => {
            this.isBoss = await user.hasGroup("hr.group_hr_user");
        });
    }

    get canCreate() {
        return this.isBoss && super.canCreate;
    }
    get canEdit() {
        return this.isBoss && super.canEdit;
    }
    get phoneProps() {
        return { model: this.props.resModel, isBoss: this.isBoss, add: (day, reload) => this.add({ days: [day] }, reload), open: (id, reload) => this.openShift(id, reload), copy: (first, reload) => this.copyWeek(first, reload), usual: () => this.openUsual() };
    }

    // ---- a whole week ------------------------------------------------------------------------------------------------------------------

    openUsual() {
        return this.action.doAction("week_schedule.action_usual");
    }
    /** The week before, once more, with a way back. */
    async copyWeek(first = this.model.shown.start.toISODate(), reload = this.reload) {
        const answer = await this.send("copy", () => this.orm.call("week.schedule", "copy_week", [first]));
        if (!answer) {
            return;
        }
        await reload();
        const { ids, left } = answer;
        const message = !ids.length ? _t("Everything from the week before is here already.") : ids.length === 1 ? _t("One shift copied from the week before.") : _t("%s shifts copied from the week before.", ids.length);
        this.done(left.length ? _t("%(message)s Left out: %(left)s.", { message, left: left.join("; ") }) : message, ids, reload, left.length ? "warning" : "success");
    }
    /** Says what was done, with "Undo" for what is new. */
    done(message, ids, reload, type = "success") {
        const undo = async () => {
            if (await this.send("undo", () => this.orm.call("week.schedule", "take_back", [ids]))) {
                close();
                await reload();
            }
        };
        const close = this.notification.add(message, { type, autocloseDelay: 12000, buttons: ids.length ? [{ name: _t("Undo"), onClick: undo }] : [] });
    }

    // ---- one shift ---------------------------------------------------------------------------------------------------------------------

    openCard(target, record) {
        return this.isBoss ? this.openShift(record.id) : super.openCard(target, record);
    }
    openShift(id, reload = this.reload) {
        this.dialogs(ShiftDialog, { model: this.props.resModel, shift: id, formView: this.props.archInfo.formViewId, changed: reload });
    }
    onCreate(row, start, stop) {
        const days = [];
        for (let day = start.startOf("day"); day < stop; day = day.plus({ days: 1 })) {
            days.push(day.toISODate());
        }
        const { groupBy, scale } = this.model.shown;
        // One hour of a day was pressed: that is when it starts.
        const until = scale === "day" && stop.diff(start, "hours").hours <= 1 ? start.plus({ hours: 4 }) : stop;
        const { from, until: usual } = this.props.archInfo.hours;
        const clock = (moment) => moment.toFormat("HH:mm");
        const hour = (number) => `${String(number).padStart(2, "0")}:00`;
        return this.add({
            days: days.slice(0, 7), person: row?.keys[groupBy.indexOf("employee_ids")] || undefined,
            from: scale === "day" ? clock(start) : hour(from), to: scale !== "day" ? hour(usual) : until.hasSame(start, "day") ? clock(until) : "23:45",
        });
    }
    add(more, reload = this.reload) {
        const week = this.model.rangeOf("week", luxon.DateTime.fromISO(more.days[0])).start.toISODate();
        this.dialogs(AddDialog, { ...more, week, saved: async (message, ids) => { await reload(); this.done(message, ids, reload); } });
    }

    /** Somebody who is off, busy, or beyond 40 hours: the manager hears about it first, and may still decide so. */
    async beforeMove({ record, start, stop, from, to }) {
        const given = from && to && from.id !== to.id;
        const moved = !start.equals(record.start) || !stop.equals(record.stop);
        const people = new Set(moved ? record.values.employee_ids.map((one) => one.id) : []);
        if (given && this.model.shown.groupBy[0] === "employee_ids") {
            people.delete(from.keys[0]);
            people.add(to.keys[0]);
        }
        people.delete(false);
        const words = await Promise.all([...people].map((id) => this.orm.call("week.schedule", "check", [id, serializeDateTime(start), serializeDateTime(stop), record.id])));
        return !words.flat().length || this.ask(words.flat());
    }
    ask(words) {
        return new Promise((resolve) => this.dialogs(ConfirmationDialog, {
            title: _t("Do it anyway?"), body: words.join("\n"), confirmLabel: _t("Do it anyway"), cancelLabel: _t("Leave it as it was"),
            confirm: () => resolve(true), cancel: () => resolve(false),
        }, { onClose: () => resolve(false) }));
    }
}

export class WeekRenderer extends TimebarRenderer {
    static template = "week_schedule.WeekRenderer";

    /** Days that are over make room for today and the days to come. */
    get weights() {
        const over = Math.floor(luxon.DateTime.now().diff(this.shown.start, "days").days);
        return this.scale === "week" && !this.ui.isSmall && over > 0 && over < 7 ? Array.from({ length: 7 }, (_, day) => (day < over ? SLIM : 1)) : null;
    }
    bar(record, row, ...rest) {
        const bar = super.bar(record, row, ...rest);
        return { ...bar, classes: record.stop < luxon.DateTime.now() ? `${bar.classes} o_week_over` : bar.classes, count: this.isNobody(row) && record.values.open_spots > 1 ? record.values.open_spots : 0 };
    }
    isNobody(row) {
        return this.shown.groupBy.at(-1) === "employee_ids" && !row.isGroup && !row.keys.at(-1);
    }
    /** The hours of a person. In the row of nobody: how many places are to fill. */
    totalOf(row) {
        if (!this.isNobody(row)) {
            return this.format(row.total);
        }
        const count = row.records.reduce((sum, { values }) => sum + values.open_spots, 0);
        return count ? _t("%s to fill", count) : "";
    }
    isTooMuch(row) {
        return this.scale === "week" && row.keys.at(-1) && row.total > FULL_WEEK;
    }
}

registry.category("views").add("week_schedule", { ...timebarView, Controller: WeekController, Renderer: WeekRenderer });
