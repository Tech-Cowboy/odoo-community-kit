import { Component, onWillStart, proxy, signal, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useOwnedDialogs } from "@web/core/utils/hooks";

const { DateTime } = luxon;

/** One signal for each field that somebody can type into. */
const fields = (values) => Object.fromEntries(Object.entries(values).map(([name, value]) => [name, signal(value)]));

/** Nothing is deleted with one tap. The promise only ends when it is done: whoever changes their mind is back where they were. */
export const askAndDelete = (dialogs, name, remove) =>
    new Promise((done) =>
        dialogs(ConfirmationDialog, {
            title: _t("Delete \"%s\"?", name), body: _t("This can't be undone."), confirmLabel: _t("Delete"), cancelLabel: _t("Keep it"),
            confirm: async () => { await remove(); done(); }, cancel: () => {},
        })
    );

/** All small windows save the same way: once, and they stay open with what was typed if the server says no. */
class SavingDialog extends Component {
    async send(work) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await work();
            this.props.close();
        } finally {
            this.state.busy = false;
        }
    }
}

export class TaskDialog extends SavingDialog {
    static template = "event_plan.TaskDialog";
    static components = { Dialog };
    props = useProps({
        close: t.function(), begin: t.string(), people: t.array(), areas: t.array(), save: t.function(), remove: t.function().optional(), task: t.object().optional(),
        open: t.function().optional(),
    });

    setup() {
        const { task } = this.props;
        const days = task ? task.days : -7; // null: this task has no day, and keeps having none until somebody gives it one
        this.state = proxy({ busy: false });
        this.dialogs = useOwnedDialogs();
        this.form = fields({
            name: task?.name || "", days: String(Math.abs(days ?? 7)), side: days === null ? "none" : days > 0 ? "after" : "before", user: String(task?.people[0]?.id || ""), area: String(task?.area?.id || ""),
            newArea: "", hint: task?.hint || "",
        });
    }
    get others() {
        const names = (this.props.task?.people || []).slice(1).map(({ name }) => name);
        return names.length && this.form.user() === String(this.props.task.people[0].id) ? _t("Together with %s", names.join(", ")) : "";
    }
    /** What this window can't show completely, it doesn't change either: long notes, notes with formatting, and more than one tag. */
    get fixed() {
        const { task } = this.props;
        return { hint: Boolean(task && !task.hint_simple), area: Boolean(task?.more_tags.length) };
    }
    get days() {
        if (this.form.side() === "none") {
            return false;
        }
        const days = Math.round(Number(this.form.days()) || 0);
        return this.form.side() === "after" ? days : days ? -days : 0;
    }
    get date() {
        return this.days === false ? "" : DateTime.fromISO(this.props.begin).plus({ days: this.days }).toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }
    onSave() {
        const { name, user, area, newArea, hint } = this.form;
        return this.send(() =>
            this.props.save({ name: name(), days: this.days, user: Number(user()) || false, area: Number(area()) || false, new_area: area() === "new" ? newArea() : "", hint: hint() })
        );
    }
    onRemove() {
        askAndDelete(this.dialogs, this.props.task.name, () => this.send(() => this.props.remove()));
    }
}

/** Another day for the event. What that means for the plan is said here, before anything moves. */
export class MoveDialog extends SavingDialog {
    static template = "event_plan.MoveDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), event: t.object(), orm: t.object(), save: t.function() });

    setup() {
        const [day, clock] = this.props.event.begin.split("T");
        this.state = proxy({ busy: false, day, clock, says: [], asked: 0 });
    }
    get begin() {
        return `${this.state.day}T${this.state.clock}`;
    }
    get isNew() {
        return Boolean(this.state.day && this.state.clock && this.begin !== this.props.event.begin);
    }
    async onChange(name, value) {
        this.state[name] = value;
        const asked = ++this.state.asked;
        const says = this.isNew ? await this.props.orm.call("event.plan", "move_says", [this.props.event.id, this.begin]) : [];
        if (asked === this.state.asked) {
            this.state.says = says; // an answer to an older question doesn't count any more
        }
    }
    onSave() {
        return this.send(() => this.props.save(this.begin));
    }
}

export class SaveAsChecklistDialog extends SavingDialog {
    static template = "event_plan.SaveAsChecklistDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), name: t.string(), count: t.number(), lines: t.number(), save: t.function() });

    setup() {
        this.state = proxy({ busy: false });
        this.form = fields({ name: this.props.name });
    }
    onSave() {
        return this.send(() => this.props.save(this.form.name()));
    }
}

/** One line of the day. Day and time are those at the event, whatever this computer is set to. */
export class MomentDialog extends SavingDialog {
    static template = "event_plan.MomentDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), day: t.object(), save: t.function(), remove: t.function().optional(), moment: t.object().optional(), clock: t.string().optional() });

    setup() {
        const { moment, day, clock } = this.props;
        this.state = proxy({ busy: false });
        this.dialogs = useOwnedDialogs();
        this.form = fields({
            name: moment?.name || "", day: moment?.day || day.first, clock: moment?.clock || clock || "", minutes: moment?.minutes ? String(moment.minutes) : "",
            who: moment?.who.join(", ") || "", place: moment?.place || "", note: moment?.note || "", team_only: moment?.team_only || false,
        });
        this.settled = this.form.clock();
    }
    get days() {
        const { days } = this.props.day;
        const mine = this.props.moment?.day;
        return !mine || days.some(({ day }) => day === mine) ? days : [{ day: mine, name: mine }, ...days];
    }
    /** Half past midnight at an evening event is the night after it. The choice next to it shows it, so nobody has to guess.
        Decided when the field is left and not at every key: on the way to 20:00 it says 02:00. */
    settleDay() {
        const clock = this.form.clock();
        if (clock === this.settled) {
            return; // whoever chose the day by hand afterwards keeps it
        }
        this.settled = clock;
        const { first, evening } = this.props.day;
        const next = DateTime.fromISO(first).plus({ days: 1 }).toISODate();
        const night = Boolean(evening && clock && clock < "05:00");
        if (night && this.form.day() === first) {
            this.form.day.set(next);
            this.wentToNight = true;
        } else if (!night && this.wentToNight && this.form.day() === next) {
            this.form.day.set(first);
            this.wentToNight = false;
        }
    }
    get names() {
        const names = new Set(this.props.day.lines.flatMap(({ who }) => who));
        const typed = this.form.who().split(",").map((name) => name.trim());
        return [...names].filter((name) => !typed.includes(name)).slice(0, 12);
    }
    addName(name) {
        const typed = this.form.who().split(",").map((each) => each.trim()).filter(Boolean);
        this.form.who.set([...typed, name].join(", "));
    }
    onSave() {
        this.settleDay(); // Enter saves without leaving the field
        const typed = Object.fromEntries(Object.entries(this.form).map(([name, value]) => [name, value()]));
        return this.send(() => this.props.save(typed));
    }
    onRemove() {
        askAndDelete(this.dialogs, this.props.moment.name, () => this.send(() => this.props.remove()));
    }
}

/** Where the first lines of the day come from. */
export class FillDayDialog extends SavingDialog {
    static template = "event_plan.FillDayDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), eventId: t.number(), orm: t.object(), save: t.function() });

    setup() {
        this.state = proxy({ busy: false, earlier: [], lists: [] });
        onWillStart(async () => {
            Object.assign(this.state, await this.props.orm.call("event.plan", "day_choices", [this.props.eventId]));
        });
    }
    get groups() {
        const { earlier, lists } = this.state;
        return [{ name: _t("Like last time"), choices: earlier }, { name: _t("From a checklist"), choices: lists }].filter(({ choices }) => choices.length);
    }
    choose(choice) {
        return this.send(() => this.props.save(choice));
    }
}
