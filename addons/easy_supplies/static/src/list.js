import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { DateTimePickerPopover } from "@web/core/datetime/datetime_picker_popover";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { deserializeDate, serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { amount, dayOf, names, photo, said } from "./words";

const PARTS = { out: _t("Out"), low: _t("Running low"), unknown: _t("Not counted yet"), enough: _t("Enough") };
const AT_FIRST = 24; // supplies in each part, before somebody asks for all of them
const LONG = 42; // days: the bar is full when it lasts six weeks or more

// What is out, what runs low, what is on its way, what is enough. The most urgent first, and the shortest first in each part.
export class SupplyList extends Component {
    static template = "easy_supplies.List";
    static components = { Dropdown, DropdownItem };
    props = useProps({ page: t.object(), kept: t.object(), send: t.function(), open: t.function(), change: t.function(), print: t.function(), here: t.function() });

    setup() {
        this.action = useService("action");
        this.picker = usePopover(DateTimePickerPopover, { position: "bottom" });
        this.state = this.props.kept.list ??= proxy({ find: "", kind: "", place: "", all: {}, asks: false, what: "", asked: null });
        Object.assign(this.state, { asks: Boolean(this.state.what), asked: null });
        Object.assign(this, { amount, dayOf, names, photo, said });
        onWillStart(async () => {
            this.purchase = await user.hasGroup("purchase.group_purchase_user");
        });
    }

    // ---- what is shown ---------------------------------------------------------------------------------------------------------------------------------

    fits(supply) {
        const { find, kind, place } = this.state;
        const text = [supply.name, supply.kind, ...supply.places.map((each) => each.name)].join(" ").toLowerCase();
        return (!kind || supply.kind === kind) && (!place || supply.places.some((each) => each.name === place)) && find.toLowerCase().split(/\s+/).every((word) => text.includes(word));
    }
    get shown() {
        return this.props.page.supplies.filter((supply) => this.fits(supply));
    }
    parts(...keys) {
        return keys.map((key) => {
            const supplies = this.shown.filter((supply) => supply.state === key).sort((a, b) => (a.days ?? 9e9) - (b.days ?? 9e9));
            return { key, name: PARTS[key], count: supplies.length, supplies: this.state.all[key] ? supplies : supplies.slice(0, AT_FIRST) };
        }).filter(({ count }) => count);
    }
    get urgent() {
        return this.parts("out", "low");
    }
    get rest() {
        return this.parts("unknown", "enough");
    }
    // On its way: one card for each order, because that is how it comes in at the door.
    get orders() {
        const shown = new Set(this.shown.map((supply) => supply.id));
        return this.props.page.orders.filter((order) => order.lines.some((line) => shown.has(line.supply)));
    }
    choices(of) {
        const all = this.props.page.supplies.flatMap((supply) => (of === "kind" ? [supply.kind] : supply.places.map((place) => place.name)));
        return [...new Set(all)].filter(Boolean).sort((a, b) => a.localeCompare(b));
    }
    // In one sentence, before anything else.
    get headline() {
        const count = (state) => this.props.page.supplies.filter((supply) => supply.state === state).length;
        const [out, low] = [count("out"), count("low")];
        if (!out && !low) {
            return this.props.page.supplies.some((supply) => supply.state === "enough") ? _t("Enough of everything") : _t("Supplies");
        }
        return [out && _t("%s out", out), low && _t("%s running low", low)].filter(Boolean).join(", ");
    }

    full(supply) {
        return supply.days === null || !supply.days ? 0 : Math.max(4, Math.min(100, (supply.days / LONG) * 100));
    }

    // ---- something that isn't on the list ------------------------------------------------------------------------------------------------------------------

    async ask() {
        const { what } = this.state;
        if (what.trim()) {
            const asked = await this.props.send("supplies_report", [], { what });
            if (asked) {
                Object.assign(this.state, { asked: { ...asked, what }, what: "" });
            }
        }
    }

    // ---- an order that is on its way, for whoever orders --------------------------------------------------------------------------------------------------------

    onAnotherDay(order) {
        const card = document.querySelector(`[data-order="${order.id}"] .o_supply_more`);
        this.picker.open(card, {
            pickerProps: {
                type: "date", value: deserializeDate(order.day),
                onSelect: (day) => {
                    this.picker.close();
                    this.props.send("supplies_another_day", [order.id, serializeDate(day)]);
                },
            },
            showResetButton: false,
        });
    }
    showOrder(order) {
        this.action.doAction({ type: "ir.actions.act_window", name: order.name, res_model: "purchase.order", res_id: order.id, views: [[false, "form"]] });
    }
}
