// A new shift, on one day or on several. One press on a kind of work fills in its usual times.
import { Component, onMounted, onWillStart, proxy, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { useSend } from "@web_timebar/timebar_utils";

const { DateTime } = luxon;
const hour = (clock) => Number(clock.split(":")[0]) + Number(clock.split(":")[1]) / 60;

export class AddDialog extends Component {
    static template = "week_schedule.AddDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), saved: t.function(), days: t.array(), week: t.string(), person: t.number().optional(), from: t.string().optional(), to: t.string().optional() });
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
    get times() {
        const { days, from, to } = this.state;
        return from && to && from < to ? days.map((day) => [from, to].map((clock) => serializeDateTime(DateTime.fromISO(`${day}T${clock}`)))) : [];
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
        return !this.state.busy && this.state.name.trim() && this.times.length;
    }
    get does() {
        const { days, weekly, person } = this.state;
        return weekly && person ? _t("Add to the usual week") : days.length > 1 ? _t("Add %s shifts", days.length) : _t("Add the shift");
    }

    /** Without a connection it stays open, with everything that was typed. */
    async save() {
        const { name, note, person, days, from, to, needed, open, weekly } = this.state;
        const ids = await this.send("save", () => this.orm.call("week.schedule", "add", [{ name, note, person, days, hour_from: hour(from), hour_to: hour(to), needed, is_open: open && !person, weekly: weekly && Boolean(person) }]));
        if (ids) {
            this.props.saved(!ids.length ? _t("It is in the usual week now, and on the schedule of the next four weeks.") : ids.length === 1 ? _t("%s is on the schedule.", name) : _t("%(name)s is on the schedule, %(count)s times.", { name, count: ids.length }), ids);
            this.props.close();
        }
    }
}
