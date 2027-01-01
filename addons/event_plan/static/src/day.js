import { Component, proxy, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { FillDayDialog, MomentDialog } from "./dialogs";

const LATER = [5, 10, 15, 30, 60, -5, -15];

/** The day by the minute, and next to it the link that crew and partners open. */
export class PlanDay extends Component {
    static template = "event_plan.Day";
    static components = { Dropdown, DropdownItem };
    props = useProps({ eventId: t.number(), event: t.object(), day: t.object(), call: t.function(), take: t.function() });

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.dialogs = useOwnedDialogs();
        this.state = proxy({ copied: false });
        this.later = LATER;
    }

    get groups() {
        return this.props.day.groups.map((group) => ({ ...group, lines: this.props.day.lines.filter((line) => line.group === group.day) }));
    }
    /** While the event is on: the line that comes next is where "we are late" begins. Which one that is, the server says. */
    get nextLine() {
        return this.props.event.on && !this.props.event.cancelled ? this.props.day.lines.find(({ id }) => id === this.props.day.next) : null;
    }
    minutes(count) {
        const many = Math.abs(count);
        const said = many === 60 ? _t("One hour") : _t("%s minutes", many);
        return count > 0 ? _t("%s later", said) : _t("%s earlier", said);
    }
    lasts(line) {
        return line.minutes ? _t("until %s", line.until) : "";
    }

    // ---- lines ---------------------------------------------------------------------------------------------------------------------------

    add() {
        const last = this.props.day.lines.at(-1);
        this.dialogs(MomentDialog, { day: this.props.day, clock: last ? "" : this.props.event.begin.split("T")[1], save: (values) => this.props.call("save_moment", [this.props.eventId, false, values]) });
    }
    edit(line) {
        this.dialogs(MomentDialog, {
            day: this.props.day, moment: line, save: (values) => this.props.call("save_moment", [this.props.eventId, line.id, values]),
            remove: () => this.props.call("remove_moment", [line.id]),
        });
    }
    fill() {
        this.dialogs(FillDayDialog, { eventId: this.props.eventId, orm: this.orm, save: (choice) => this.props.call("fill_day", [this.props.eventId, choice.source, choice.id]) });
    }

    /** Everything from this line on. The server only moves it if the line still stands where this page shows it, so a second tap does nothing. */
    async shift(line, minutes) {
        const answer = await this.props.call("shift", [line.id, line.seen, minutes], ({ plan }) => this.props.take(plan));
        if (!answer || !this.moved(answer)) {
            return;
        }
        this.closeUndo?.(); // the one before this can't be undone on its own any more
        const now = answer.plan.day.lines.find(({ id }) => id === line.id);
        const close = this.notification.add(answer.moved === 1 ? _t("\"%(name)s\" is at %(time)s now.", { name: line.name, time: now.time }) : _t("%(count)s lines moved. \"%(name)s\" is at %(time)s now.", { count: answer.moved, name: line.name, time: now.time }), {
            type: "success", autocloseDelay: 12000, // long enough to look at the list and change one's mind
            buttons: [{ name: _t("Undo"), onClick: async () => (await this.undo(answer.undo)) && close() }],
        });
        this.closeUndo = close;
    }
    /** Back to the start and the length that every line had. Only the server knows them all, so what it said goes back to it. */
    async undo(lines) {
        const answer = await this.props.call("undo_shift", [this.props.eventId, lines], ({ plan }) => this.props.take(plan));
        answer && this.moved(answer);
        return answer;
    }
    moved(answer) {
        if (!answer.moved) {
            this.notification.add(_t("Somebody else changed the time just now. This is how it stands."), { type: "warning" });
        }
        return answer.moved;
    }

    // ---- the link ------------------------------------------------------------------------------------------------------------------------

    makeLink() {
        return this.props.call("new_link", [this.props.eventId]);
    }
    async copy() {
        try {
            await navigator.clipboard.writeText(this.props.day.link.url);
        } catch {
            // Without https:// a browser only knows the old way, and in the Wi-Fi of a shop there often is none.
            const box = document.body.appendChild(Object.assign(document.createElement("textarea"), { value: this.props.day.link.url }));
            box.select();
            const copied = document.execCommand("copy");
            box.remove();
            if (!copied) {
                this.notification.add(this.props.day.link.url, { title: _t("Copy this link"), sticky: true });
                return;
            }
        }
        this.state.copied = true;
        setTimeout(() => (this.state.copied = false), 2500);
    }
    onNewLink() {
        this.dialogs(ConfirmationDialog, {
            title: _t("Make a new link?"), body: _t("The old link and the old QR code stop working at once. Whoever needs the page gets the new one from you."),
            confirmLabel: _t("Make a new link"), confirm: () => this.makeLink(), cancel: () => {},
        });
    }
    onStop() {
        this.dialogs(ConfirmationDialog, {
            title: _t("Switch the page off?"), body: _t("Nobody can open the link any more. You can make a new one at any time."),
            confirmLabel: _t("Switch it off"), confirm: () => this.props.call("stop_link", [this.props.eventId]), cancel: () => {},
        });
    }
}
