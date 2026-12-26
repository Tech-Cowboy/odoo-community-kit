// Everybody's usual week: people by weekdays. The coming weeks are filled in from it, see models/usual.py.
import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { useSend } from "@web_timebar/timebar_utils";
import { clockNote, place } from "./clock";

const { DateTime, Info } = luxon;
const DAYS = Info.weekdays("long").map((name, index) => ({ id: String(index), name, short: Info.weekdays("short")[index] }));
// 17.5 is "17:30" for a time field, and back.
const clock = (hour) => `${String(Math.floor(hour)).padStart(2, "0")}:${String(Math.round((hour % 1) * 60)).padStart(2, "0")}`;
const hour = (text) => Number(text.split(":")[0]) + Number(text.split(":")[1]) / 60;
const text = (hours) => DateTime.fromISO(`2000-01-01T${clock(hours)}`).toFormat(hours % 1 ? "h:mm a" : "h a");

export class UsualDialog extends Component {
    static template = "week_schedule.UsualDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), saved: t.function(), people: t.array(), person: t.number().optional(), day: t.string().optional(), usual: t.object().optional() });

    setup() {
        this.orm = useService("orm");
        this.days = DAYS;
        const { usual, person, day } = this.props;
        this.state = proxy({
            person: person || 0, days: [usual?.weekday ?? day].filter((one) => one !== undefined), from: clock(usual?.hour_from ?? 9), to: clock(usual?.hour_to ?? 17),
            name: usual?.name || "", note: usual?.note || "", since: usual?.since || "", until: usual?.until || "", some: Boolean(usual?.until), busy: false,
        });
        this.send = useSend(this.state, () => this.props.saved());
    }
    get title() {
        const { usual, person, people } = this.props;
        const who = people.find((one) => one.id === person)?.name;
        return usual ? _t("%(who)s, every %(day)s", { who, day: DAYS[usual.weekday].name }) : who ? _t("Usual week of %s", who) : _t("Add to the usual week");
    }
    get ready() {
        const { person, days, from, to, name, busy } = this.state;
        return Number(person) && days.length && name.trim() && from && to && from < to && !busy;
    }
    toggle(day) {
        const { days } = this.state;
        this.state.days = this.props.usual ? [day] : days.includes(day) ? days.filter((one) => one !== day) : [...days, day];
    }
    async run(method, args) {
        if (await this.send(method, () => this.orm.call("week.schedule", method, args))) {
            this.props.close();
        }
    }
    save() {
        const { person, days, from, to, name, note, since, until } = this.state;
        const { usual } = this.props;
        const vals = { employee_id: Number(person), hour_from: hour(from), hour_to: hour(to), name, note, since: since || false, until: until || false };
        return this.run("save_usual", usual ? [{ ...vals, weekday: days[0] }, usual.id] : [vals, null, days]);
    }
}

export class UsualWeek extends Component {
    static template = "week_schedule.UsualWeek";
    static components = { Layout };
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.days = DAYS;
        this.clockNote = clockNote;
        this.page = proxy({ data: null });
        this.load = async () => {
            this.page.data = await this.orm.call("week.schedule", "usual", []);
        };
        onWillStart(this.load);
    }
    on(person, day) {
        return person.usual.filter((line) => line.weekday === day.id);
    }
    when(line) {
        return `${text(line.hour_from)} – ${text(line.hour_to)}`;
    }
    edit(person, day, usual) {
        this.dialog.add(UsualDialog, { people: this.page.data.people, person: person?.id, day: day?.id, usual, saved: this.load });
    }
    /** Somebody of another company, where the clock is another one. */
    clockOf(person) {
        return _t("%s time", place(person.clock));
    }
    openSchedule() {
        this.action.doAction("week_schedule.action_schedule", { clearBreadcrumbs: true });
    }
}

registry.category("actions").add("week_schedule.usual", UsualWeek);
