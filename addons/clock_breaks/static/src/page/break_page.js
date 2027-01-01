// "Breaks" for managers: the week of everybody, and who didn't come back from a break. What it shows comes from models/breaks_page.py.
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { short } from "../break_time";

const { DateTime } = luxon;
export const clock = (minutes) => `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;

export class BreakPage extends Component {
    static template = "clock_breaks.Page";
    static components = { Layout };
    props = useProps(standardActionServiceProps);

    setup() {
        this.action = useService("action");
        this.notification = useService("notification");
        this.orm = useService("orm");
        this.ui = useService("ui");
        this.clock = clock;
        this.state = proxy({ week: null, day: null, back: null, busy: false, only: false });
        onWillStart(() => this.load());
    }

    // ------------------------------------------------------------ which week
    async load(day = null) {
        this.show(await this.orm.call("clock.breaks", "load", [day]));
    }
    show(week) {
        const day = this.state.day && week.days.includes(this.state.day) ? this.state.day : week.days.includes(week.today) ? week.today : week.days[0];
        Object.assign(this.state, { week, day, back: null });
    }
    turn(weeks) {
        return this.load(DateTime.fromISO(this.state.week.days[0]).plus({ weeks }).toISODate());
    }
    /** 5, or 4:30 */
    get due() {
        const { due } = this.state.week;
        return Number.isInteger(due) ? due : clock(Math.round(due * 60));
    }
    get isNow() {
        return this.state.week.days.includes(this.state.week.today);
    }
    get title() {
        const { days } = this.state.week;
        const [first, last] = [DateTime.fromISO(days[0]), DateTime.fromISO(days[6])];
        return `${first.toFormat("LLL d")} – ${last.toFormat(first.month === last.month ? "d" : "LLL d")}`;
    }
    get days() {
        return this.state.week.days.map((iso) => {
            const date = DateTime.fromISO(iso);
            const wrong = this.state.week.people.filter((one) => one.days[iso]?.mark).length;
            return { iso, name: date.toFormat("ccc"), number: date.day, today: iso === this.state.week.today, wrong };
        });
    }
    get dayName() {
        return DateTime.fromISO(this.state.day).toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }

    // ------------------------------------------------------------ people and their days
    get people() {
        const { week, only, day } = this.state;
        return week.people.filter((one) => (!this.ui.isSmall || one.days[day]) && (!only || Object.values(one.days).some(({ mark }) => mark)));
    }
    get wrong() {
        return this.state.week.people.reduce((sum, one) => sum + Object.values(one.days).filter(({ mark }) => mark).length, 0);
    }
    mark({ mark, running }) {
        return {
            missed: running ? _t("No break yet") : _t("No break"), second: running ? _t("No second break yet") : _t("No second break"),
            short: _t("Too short"), late: _t("Too late"), rest: _t("Short break too long"),
        }[mark];
    }
    total(person) {
        return Object.values(person.days).reduce((sum, { work }) => sum + work, 0);
    }
    describe(person, iso) {
        const { work, away, rest, mark } = person.days[iso];
        const parts = [
            _t("%(name)s, %(day)s", { name: person.name, day: DateTime.fromISO(iso).toLocaleString({ weekday: "long" }) }),
            _t("%s worked", clock(work)), away && _t("%s off the clock", clock(away)), rest && _t("%s of short breaks, paid", clock(rest)), mark && this.mark(person.days[iso]),
        ];
        return parts.filter(Boolean).join(", ");
    }
    open(person, iso) {
        return this.action.doAction({
            type: "ir.actions.act_window", name: person.name, res_model: "hr.attendance", views: [[false, "list"], [false, "form"]], domain: [["id", "in", person.days[iso].entries]],
        });
    }
    openSettings() {
        return this.action.doAction("hr_attendance.action_hr_attendance_settings");
    }

    // ------------------------------------------------------------ didn't come back
    local(moment) {
        return deserializeDateTime(moment).setZone(this.state.week.tz);
    }
    since({ since }) {
        const start = this.local(since);
        const today = DateTime.now().setZone(this.state.week.tz);
        const day = start.hasSame(today, "day") ? _t("today") : start.hasSame(today.minus({ days: 1 }), "day") ? _t("yesterday") : start.toLocaleString({ weekday: "long", month: "long", day: "numeric" });
        return _t("Went on a break %(day)s at %(time)s and didn't come back.", { day, time: short(start) });
    }
    askBack(one) {
        this.state.back = { entry: one.entry, came: this.local(one.came).toFormat("HH:mm"), left: this.local(one.left).toFormat("HH:mm") };
    }
    /** The two typed times with their days. A time before the one before it is on the next day: a night, with a break at eleven and back at
     *  midnight. Or a mistake, so the page says which day it takes, and the server refuses what gets too long. */
    typed(one) {
        const after = (time, moment) => {
            const at = DateTime.fromISO(`${moment.toISODate()}T${time}`, { zone: this.state.week.tz });
            return at < moment.startOf("minute") ? at.plus({ days: 1 }) : at;
        };
        const start = this.local(one.since);
        const came = after(this.state.back.came, start);
        const left = after(this.state.back.left, came.isValid ? came : start);
        const day = (moment) => (moment.isValid && !moment.hasSame(start, "day") ? moment.toLocaleString({ weekday: "long" }) : "");
        return { came, left, cameDay: day(came), leftDay: day(left) };
    }
    sayBack(one) {
        const { came, left } = this.typed(one);
        return this.put("came_back", [one.entry, serializeDateTime(came), serializeDateTime(left)], _t("Thank you. The hours after the break are there now."));
    }
    wentHome(one) {
        return this.put("went_home", [one.entry], _t("Thank you. The hours end when the break started."));
    }
    async put(method, values, thanks) {
        if (this.state.busy) {
            return; // a second click before the first one is through
        }
        this.state.busy = true;
        try {
            await this.orm.call("clock.breaks", method, values);
            this.notification.add(thanks, { type: "success" });
            await this.load(this.state.week.days[0]);
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("actions").add("clock_breaks.page", BreakPage);
