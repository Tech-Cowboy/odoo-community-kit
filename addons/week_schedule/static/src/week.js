// The schedule of a week: our timeline (web_timebar) with what a manager does with a whole week. On a phone it is one day at a time.
import { onWillStart } from "@odoo/owl";
import { getLocalYearAndWeek, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { TimebarController } from "@web_timebar/timebar_controller";
import { TimebarModel } from "@web_timebar/timebar_model";
import { TimebarRenderer } from "@web_timebar/timebar_renderer";
import { timebarView } from "@web_timebar/timebar_view";
import { AddDialog } from "./add";
import { askAnyway, clockNote, nowAt } from "./clock";
import { PhoneWeek } from "./phone";
import { ShiftDialog } from "./shift";
import { TellDialog } from "./tell";

const FULL_WEEK = 40; // hours
const SLIM = 0.45; // how wide a day that is over is, next to the others

/** The timeline by the company's clock, wherever the browser stands. */
export class WeekModel extends TimebarModel {
    setup(params, services) {
        super.setup(params, services);
        this.isDay = Boolean(params.state?.date); // a day that was looked at before, not this moment
    }
    async load(search) {
        if (!this.zone) {
            const zone = await this.orm.call("week.schedule", "clock", []);
            this.date = this.date.setZone(zone, { keepLocalTime: this.isDay });
            this.zone = zone;
        }
        await super.load(search);
        this.countNews();
    }
    /** How many people don't know their week yet. The page doesn't wait for it. */
    async countNews() {
        const { start, scale } = this.shown;
        this.news = this.newsOf === start.toISODate() ? this.news : 0;
        if (scale === "week" && !this.ui.isSmall && (await user.hasGroup("hr.group_hr_user"))) {
            const count = await this.orm.silent.call("week.schedule", "news_count", [start.toISODate()]);
            if (this.shown.start.equals(start) && this.shown.scale === scale) {
                Object.assign(this, { news: count, newsOf: start.toISODate() });
                this.notify();
            }
        }
    }
    go(direction) {
        return direction ? super.go(direction) : this.show({ date: nowAt(this.zone) });
    }
    /** A day that was picked is that day, not the moment at which it begins here. */
    show(change) {
        const { date } = change;
        return super.show(date ? { ...change, date: date.setZone(this.zone, { keepLocalTime: true }) } : change);
    }
    moment(...args) {
        return super.moment(...args)?.setZone(this.zone);
    }
    take(data) {
        super.take(data);
        const here = (time) => ({ ...time, start: time.start.setZone(this.zone), stop: time.stop.setZone(this.zone) });
        this.unavailable = Object.fromEntries(Object.entries(this.unavailable).map(([key, times]) => [key, times.map(here)]));
        this.extras = this.extras.map(here);
        this.rows = this.makeRows();
    }
}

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
        return { model: this.props.resModel, zone: this.model.zone, isBoss: this.isBoss, add: (day, reload) => this.add({ days: [day] }, reload), tell: (first, reload) => this.tellTeam(first, reload), open: (id, reload) => this.openShift(id, reload), copy: (first, reload) => this.copyWeek(first, reload), usual: () => this.openUsual() };
    }

    /** Odoo counts the weeks by the clock of the browser. */
    get week() {
        const { start, scale } = this.model.shown;
        return scale === "week" ? getLocalYearAndWeek(start.setZone("default", { keepLocalTime: true })).week : 0;
    }
    get clockNote() {
        return clockNote(this.model.zone, this.model.shown.start);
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
        const { ids, left, why } = answer;
        const nothing = {
            over: _t("Nothing was copied, because that time is over already."),
            empty: _t("There is nothing to copy from the week before. The usual week is filled in by itself."),
            there: _t("Everything from the week before is here already."),
        };
        const message = !ids.length ? nothing[why] : ids.length === 1 ? _t("One shift copied from the week before.") : _t("%s shifts copied from the week before.", ids.length);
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

    /** One message for everybody for whom something is new. First a look at who gets what. */
    tellTeam(first = this.model.shown.start.toISODate(), reload = this.reload) {
        const told = async ({ sent, left }) => {
            await reload();
            const message = sent === 1 ? _t("One person was told.") : _t("%s people were told.", sent);
            this.notification.add(left.length ? _t("%(message)s Nothing could be sent to %(left)s.", { message, left: left.join(", ") }) : message, { type: "success" });
        };
        this.dialogs(TellDialog, { first, told, print: () => this.printWeek(first) });
    }
    printWeek(first = this.model.shown.start.toISODate()) {
        window.open(`/week_schedule/print/${first}?companies=${user.activeCompanies.map(({ id }) => id).join("-")}`, "_blank");
    }

    // ---- one shift ---------------------------------------------------------------------------------------------------------------------

    openCard(target, record) {
        return this.isBoss ? this.openShift(record.id) : super.openCard(target, record);
    }
    openShift(id, reload = this.reload) {
        this.dialogs(ShiftDialog, { model: this.props.resModel, shift: id, zone: this.model.zone, formView: this.props.archInfo.formViewId, changed: reload });
    }
    createNow() {
        const { from, until } = this.props.archInfo.hours;
        const day = this.isToday ? nowAt(this.model.zone).startOf("day") : this.model.shown.start;
        return this.onCreate(null, day.plus({ hours: from }), day.plus({ hours: until }));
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
        const clock = (moment) => moment.toFormat("HH:mm", { numberingSystem: "latn" }); // as a time field wants it, in every language
        const hour = (number) => `${String(number).padStart(2, "0")}:00`;
        return this.add({
            days: days.slice(0, 7), person: row?.keys[groupBy.indexOf("employee_ids")] || undefined,
            from: scale === "day" ? clock(start) : hour(from), to: scale !== "day" ? hour(usual) : clock(until),
        });
    }
    add(more, reload = this.reload) {
        const week = this.model.rangeOf("week", luxon.DateTime.fromISO(more.days[0])).start.toISODate();
        this.dialogs(AddDialog, { ...more, week, zone: this.model.zone, saved: async (message, ids) => { await reload(); this.done(message, ids, reload); } });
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
        return !words.flat().length || askAnyway(this.dialogs, words.flat());
    }
}

export class WeekRenderer extends TimebarRenderer {
    static template = "week_schedule.WeekRenderer";

    /** Days that are over make room for today and the days to come. */
    get weights() {
        const over = Math.floor(luxon.DateTime.now().diff(this.shown.start, "days").days);
        return this.scale === "week" && !this.ui.isSmall && over > 0 && over < 7 ? Array.from({ length: 7 }, (_, day) => (day < over ? SLIM : 1)) : null;
    }
    /** Where the line of the present is, in the view of a day. */
    get now() {
        if (this.scale !== "day") {
            return super.now;
        }
        const now = nowAt(this.props.model.zone);
        const { from, until } = this.hours;
        const hour = now.hour + now.minute / 60;
        return now < this.shown.start || now >= this.shown.stop || hour < from || hour > until ? null : ((hour - from) / this.size) * 100;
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

registry.category("views").add("week_schedule", { ...timebarView, Model: WeekModel, Controller: WeekController, Renderer: WeekRenderer });
