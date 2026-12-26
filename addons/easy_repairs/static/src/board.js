import { Component, proxy, signal, t, useProps } from "@odoo/owl";
import { DateTimePickerPopover } from "@web/core/datetime/datetime_picker_popover";
import { Dialog } from "@web/core/dialog/dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_hook";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { user } from "@web/core/user";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { closedOn, howFar, names, pictureOf, plannedFor, since } from "./words";

const { DateTime } = luxon;

// From top to bottom, with what is closed to begin with.
const PARTS = [
    { key: "urgent", name: _t("Can't wait") },
    { key: "late", name: _t("Late") },
    { key: "today", name: _t("Today") },
    { key: "open", name: _t("No day yet") },
    { key: "later", name: _t("Later"), folded: true },
    { key: "closed", name: _t("Closed in the last 7 days"), folded: true },
];
const AT_FIRST = 12; // cards in each part, before somebody asks for all of them
const MORNING = 9; // a day that is chosen on the board means 9 o'clock on that day

// Why something is not needed. The reader is whoever reported it.
export class WhyDialog extends Component {
    static template = "easy_repairs.WhyDialog";
    static components = { Dialog };
    props = useProps({ close: t.function(), card: t.object(), confirm: t.function() });
    why = signal("");

    get title() {
        return this.props.card.care ? _t("Not this time") : _t("Not needed");
    }
    onConfirm() {
        this.props.close();
        this.props.confirm(this.why());
    }
}

export class RepairBoard extends Component {
    static template = "easy_repairs.Board";
    static components = { Dropdown, DropdownItem };
    props = useProps({ cards: t.array(), teams: t.number(), send: t.function() });
    root = signal.ref();

    setup() {
        this.action = useService("action");
        this.notification = useService("notification");
        this.dialogs = useOwnedDialogs();
        this.viewer = useFileViewer();
        this.picker = usePopover(DateTimePickerPopover, { position: "bottom" });
        Object.assign(this, { closedOn, howFar, names, pictureOf, plannedFor, since });
        this.state = proxy({ who: "all", find: "", busy: 0, folded: Object.fromEntries(PARTS.map(({ key, folded }) => [key, Boolean(folded)])), all: {} });
    }

    // ---- what is shown -------------------------------------------------------------------------------------------------------------------

    partOf(card) {
        if (card.state !== "open") {
            return "closed";
        }
        if (card.urgent) {
            return "urgent";
        }
        const day = card.planned && deserializeDateTime(card.planned).startOf("day");
        const today = DateTime.now().startOf("day");
        return !day ? "open" : day < today ? "late" : day > today ? "later" : "today";
    }
    isShown(card) {
        const { who, find } = this.state;
        const words = find.toLowerCase().split(/\s+/);
        const text = [card.name, card.thing, card.place, card.reporter, card.rhythm, ...card.who].join(" ").toLowerCase();
        return (who === "all" || (who === "mine" ? card.mine : !card.who.length)) && words.every((word) => text.includes(word));
    }
    get parts() {
        const parts = PARTS.map((part) => ({ ...part, cards: [], folded: this.state.folded[part.key] }));
        for (const card of this.props.cards.filter((each) => this.isShown(each))) {
            parts.find(({ key }) => key === this.partOf(card)).cards.push(card);
        }
        for (const part of parts) {
            if (["late", "today", "later"].includes(part.key)) {
                part.cards.sort((a, b) => a.planned.localeCompare(b.planned)); // the longest wait first; all others: the newest first
            }
            part.count = part.cards.length;
            part.cards = part.folded ? [] : this.state.all[part.key] ? part.cards : part.cards.slice(0, AT_FIRST);
        }
        return parts.filter(({ count }) => count);
    }
    get choices() {
        const open = this.props.cards.filter((card) => card.state === "open");
        return [
            { key: "all", name: _t("All"), count: open.length },
            { key: "mine", name: _t("Mine"), count: open.filter((card) => card.mine).length },
            { key: "nobody", name: _t("Nobody has it"), count: open.filter((card) => !card.who.length).length },
        ];
    }

    // ---- the steps -------------------------------------------------------------------------------------------------------------------------

    async step(card, method, ...args) {
        if (this.state.busy) {
            return false;
        }
        this.state.busy = card.id;
        try {
            return (await this.props.send(method, [[card.id], ...args])) !== false;
        } finally {
            this.state.busy = 0;
        }
    }
    // Whoever reported it hears about it, unless that is the one who presses the button.
    async close(card, method, ...args) {
        if (await this.step(card, method, ...args)) {
            const hears = !card.care && card.reporter && card.reporter !== user.name;
            const said = method === "easy_done" ? _t("Done.") : _t("Closed.");
            const next = card.rhythm ? _t("The next date is planned.") : hears ? _t("%s hears about it.", card.reporter) : "";
            const remove = this.notification.add(`${said} ${next}`, {
                type: "success",
                buttons: [{ name: _t("Undo"), onClick: () => { remove(); this.step(card, "easy_open_again"); } }],
            });
        }
    }
    onNotNeeded(card) {
        this.dialogs(WhyDialog, { card, confirm: (why) => this.close(card, "easy_not_needed", why) });
    }
    onPlan(card) {
        const value = card.planned ? deserializeDateTime(card.planned) : DateTime.now();
        this.picker.open(this.root().querySelector(`[data-repair="${card.id}"] .o_easy_more`), {
            pickerProps: {
                type: "date", value,
                onSelect: (day) => {
                    this.picker.close();
                    const at = card.planned ? { hour: value.hour, minute: value.minute } : { hour: MORNING, minute: 0 };
                    this.step(card, "easy_plan", serializeDateTime(day.set({ ...at, second: 0, millisecond: 0 })));
                },
            },
            showResetButton: false,
        });
    }

    open(card) {
        this.action.doAction({ type: "ir.actions.act_window", name: card.name, res_model: "maintenance.request", res_id: card.id, views: [[false, "form"]] });
    }
    look(card) {
        const source = pictureOf(card, "photo");
        this.viewer.open({ isImage: true, isViewable: true, name: card.name, defaultSource: source, downloadUrl: source });
    }
}
