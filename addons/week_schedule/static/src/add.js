// A new shift, on one day or on several. One press on a kind of work fills in its usual times.
import { Component, onMounted, onWillStart, proxy, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { useSend } from "@web_timebar/timebar_utils";
import { elsewhere } from "./clock";

const { DateTime } = luxon;
const hour = (clock) => Number(clock.split(":")[0]) + Number(clock.split(":")[1]) / 60;

export class AddDialog extends Component {
    static template = "week_schedule.AddDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), saved: t.function(), days: t.array(), week: t.string(), zone: t.string(), person: t.number().optional(), from: t.string().optional(), to: t.string().optional() });
    first = signal.ref();

    setup() {
        this.orm = useService("orm");
        const { days, person, from, to, week } = this.props;
        this.state = proxy({ name: "", note: "", person: person || 0, days, from: from || "09:00", to: to || "17:00", needed: 1, open: false, weekly: false, kinds: [], people: [], words: [], busy: false });
        this.send = useSend(this.state, async () => {});
        this.week = Array.from({ length: 7 }, (_, index) => DateTime.fromISO(week).plus({ days: index })).map((date) => ({ iso: date.toISODate(), date }));
        onWillStart(async () => {
            [this.state.kinds] = await Promise.all([this.orm.call("week.schedule", "kinds", []), this.look()]);
        });
        const { isSmall } = useService("ui"); // there the keyboard would cover half of it
        onMounted(() => isSmall || this.first()?.focus());
    }

    get title() {
        const { days, person } = this.state;
        const who = this.state.people.find((one) => one.id === person)?.name;
        const day = days.length === 1 ? DateTime.fromISO(days[0]).toFormat("cccc, LLLL d") : _t("New shifts");
        return who ? _t("%(day)s: %(who)s", { day, who }) : day;
    }
    /** From ten in the evening to six: until the next day. */
    get isNight() {
        const { from, to } = this.state;
        return Boolean(from && to && to < from);
    }
    get times() {
        const { days, from, to } = this.state;
        const at = (day, clock) => DateTime.fromISO(`${day}T${clock}`, { zone: this.props.zone });
        return from && to && from !== to ? days.map((day) => [at(day, from), at(day, to).plus({ days: this.isNight ? 1 : 0 })].map((moment) => serializeDateTime(moment))) : [];
    }
    get isWeekly() {
        return this.state.weekly && Boolean(this.state.person);
    }
    /** What is special about the times that were typed. */
    get hint() {
        const { from, to } = this.state;
        const there = elsewhere(this.props.zone);
        return [
            there && _t("%s time.", there),
            from && from === to ? _t("A shift has to end after it starts.") : this.isNight && (this.isWeekly ? _t("In the usual week, a shift has to end on the day it starts.") : _t("It ends on the next day.")),
        ].filter(Boolean).join(" ");
    }

    /** Who is free then, and what speaks against whoever was chosen. */
    async look() {
        const { times } = this;
        const { person } = this.state;
        const asked = (this.asked = Symbol());
        const [people, ...words] = times.length ? await Promise.all([
            this.orm.call("week.schedule", "people", times[0]),
            ...(person ? times.map((time) => this.orm.call("week.schedule", "check", [person, ...time])) : []),
        ]) : [this.state.people];
        if (asked === this.asked) {
            Object.assign(this.state, { people, words: [...new Set(words.flat())] });
        }
    }
    change(values) {
        Object.assign(this.state, values);
        return this.look();
    }
    give(person) {
        return this.change({ person: Number(person) });
    }
    toggle(day) {
        const { days } = this.state;
        return this.change({ days: days.includes(day) ? days.filter((one) => one !== day) : [...days, day].sort() });
    }
    get groups() {
        const { people } = this.state;
        return [[_t("Free"), people.filter((one) => !one.why)], [_t("Not free"), people.filter((one) => one.why)]].filter(([, some]) => some.length);
    }
    get ready() {
        return !this.state.busy && this.state.name.trim() && this.times.length && !(this.isNight && this.isWeekly);
    }
    get does() {
        const { days } = this.state;
        return this.isWeekly ? _t("Add to the usual week") : days.length > 1 ? _t("Add %s shifts", days.length) : _t("Add the shift");
    }

    /** Without a connection it stays open, with everything that was typed. */
    async save() {
        const { name, note, person, days, from, to, needed, open } = this.state;
        const { isWeekly } = this;
        const answer = await this.send("save", () => this.orm.call("week.schedule", "add", [{ name, note, person, days, hour_from: hour(from), hour_to: hour(to), needed, is_open: open && !person, weekly: isWeekly }]));
        if (answer) {
            const ids = isWeekly ? [] : answer;
            const usual = answer.first
                ? _t("It is in the usual week now, from %s on. The schedule is filled in four weeks ahead.", DateTime.fromISO(answer.first).toFormat("LLLL d"))
                : _t("It is in the usual week now, and on the schedule of the next four weeks.");
            this.props.saved(isWeekly ? usual : ids.length === 1 ? _t("%s is on the schedule.", name) : _t("%(name)s is on the schedule, %(count)s times.", { name, count: ids.length }), ids);
            this.props.close();
        }
    }
}
