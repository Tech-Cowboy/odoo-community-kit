import { Component, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { formatCurrency } from "@web/core/currency";
import { serializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { copyText, dayOf, names, nice, photo, read, said, since } from "./words";
import { Stepper } from "./stepper";

const { DateTime } = luxon;

// An answer instead of an order. The reader is whoever said that it runs low.
export class AnswerDialog extends Component {
    static template = "easy_supplies.Answer";
    static components = { Dialog };
    props = useProps({ close: t.function(), report: t.object(), send: t.function() });

    setup() {
        this.names = names;
        this.state = proxy({ text: "" });
    }
    async onSend() {
        if (await this.props.send("supplies_answer", [this.props.report.id, this.state.text])) {
            this.props.close();
        }
    }
}

// What runs low, one list for each store. Change it, take something out, add something. "Ordered" writes it into Odoo as a purchase order.
export class OrderPage extends Component {
    static template = "easy_supplies.Order";
    static components = { Stepper };
    props = useProps({ page: t.object(), kept: t.object(), load: t.function(), send: t.function(), open: t.function(), change: t.function() });

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.dialogs = useOwnedDialogs();
        Object.assign(this, { dayOf, names, nice, photo, said, since });
        // What this person changed: quantity, price and store of a supply, which ones are taken out and which are added, and the day for each store.
        this.state = this.props.kept.order ??= proxy({
            quantity: {}, price: {}, store: {}, out: {}, added: {}, day: {}, adding: null, find: "", busy: false, done: [], choosing: null, stores: [],
        });
        Object.assign(this.state, { adding: null, choosing: null, done: [] }); // a search that was open, and what was said after the last order, don't stay
        this.search = useDebounced(async () => {
            this.state.stores = await this.orm.silent.call("easy.supplies", "supplies_stores", [this.state.find]);
        }, 200);
    }

    // ---- the lists ------------------------------------------------------------------------------------------------------------------------------------------

    isOnTheList(supply) {
        if (supply.id in this.state.added) {
            return true;
        }
        // In a draft in Purchase already: whoever orders sees that, and adds it only if it really is missing there.
        return ["out", "low"].includes(supply.state) && !this.state.out[supply.id] && !supply.buy.drafts.length;
    }
    get lists() {
        const lists = new Map();
        for (const supply of this.props.page.supplies.filter((each) => this.isOnTheList(each))) {
            // The server says which store it is, also for what was moved to another one. Only the name of a store that isn't in Odoo yet is known here.
            const chosen = this.state.store[supply.id];
            const store = { id: supply.buy.store, name: supply.buy.store_name || (chosen && !chosen.id && chosen.name) || "" };
            const key = store.id || (store.name ? `new ${store.name}` : "none");
            const list = lists.get(key) || { key, store, rows: [], every: supply.buy.every, currency: supply.buy.currency };
            list.rows.push({ ...supply, quantity: this.state.quantity[supply.id] ?? supply.buy.quantity, price: this.state.price[supply.id] ?? supply.buy.price });
            lists.set(key, list);
        }
        for (const list of lists.values()) {
            list.rows.sort((a, b) => (a.days ?? 9e9) - (b.days ?? 9e9));
            list.lead = Math.max(...list.rows.map((row) => row.buy.lead));
            list.unpriced = list.rows.filter((row) => !row.price).length;
            list.total = list.rows.reduce((sum, row) => sum + (row.quantity || 0) * row.price, 0);
            list.day = this.state.day[list.key] || serializeDate(DateTime.now().plus({ days: list.lead }));
            list.ready = list.rows.every((row) => row.quantity > 0) && list.key !== "none";
        }
        return [...lists.values()].sort((a, b) => (a.key === "none") - (b.key === "none") || a.store.name.localeCompare(b.store.name));
    }
    get drafts() {
        return this.props.page.supplies.filter((supply) => ["out", "low"].includes(supply.state) && supply.buy.drafts.length && !(supply.id in this.state.added));
    }
    money(number, list) {
        return formatCurrency(number, list.currency);
    }
    // So many are enough until this day.
    until(row) {
        if (!row.per_day || !row.quantity) {
            return "";
        }
        const days = (row.left + row.quantity * row.buy.inside) / row.per_day;
        return days > 700 ? _t("more than two years") : dayOf(DateTime.now().plus({ days: Math.floor(days) }));
    }
    unitOf(row) {
        return row.quantity > 0 && row.quantity <= 1 ? row.buy.unit : row.buy.units;
    }

    // ---- change it -------------------------------------------------------------------------------------------------------------------------------------------

    takeOut(row) {
        delete this.state.added[row.id];
        this.state.out[row.id] = true;
    }
    get taken() {
        return this.props.page.supplies.filter((supply) => this.state.out[supply.id] && !supply.buy.drafts.length && ["out", "low"].includes(supply.state));
    }
    // Afterwards the field shows what was understood: "14,5" becomes "$ 14.50". No number means no price.
    typedPrice(row, list, ev) {
        const price = read(ev.target.value.replace(/^\D*?(?=[.,]?\d)|\D+$/g, "")) ?? 0; // without "$" in front, or "kr." behind it
        this.state.price[row.id] = price;
        ev.target.value = price ? this.money(price, list) : "";
    }
    get found() {
        const words = this.state.find.toLowerCase().split(/\s+/);
        return this.props.page.supplies.filter((supply) => !this.isOnTheList(supply) && words.every((word) => supply.name.toLowerCase().includes(word))).slice(0, 8);
    }
    startAdding(list) {
        Object.assign(this.state, { adding: list ? list.key : "any", find: "", choosing: null });
    }
    async add(supply, list) {
        if (list && list.key !== "none") {
            await this.move(supply, list.store);
        }
        delete this.state.out[supply.id];
        this.state.added[supply.id] = true;
        this.state.adding = null;
    }
    startChoosing(row) {
        Object.assign(this.state, { choosing: row.id, adding: null, find: "", stores: [] });
        this.search();
    }
    onFindStore(ev) {
        this.state.find = ev.target.value;
        this.search();
    }
    async choose(row, store) {
        await this.move(row, store);
        this.state.choosing = null;
    }
    // It moves when the server has said what it costs there, by what it is sold, and when it comes. A price that was typed here was for the other store.
    async move(supply, store) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.store[supply.id] = store;
        try {
            const page = await this.props.load();
            delete this.state.price[supply.id];
            const typed = this.state.quantity[supply.id];
            const now = page.supplies.find((one) => one.id === supply.id);
            if (typed && now) { // two cases of ten are twenty boxes
                this.state.quantity[supply.id] = Math.ceil((typed * supply.buy.inside) / now.buy.inside - 0.001);
            }
        } finally {
            this.state.busy = false;
        }
    }
    rhythm(list, name, ev) {
        const days = read(ev.target.value);
        if (days >= 1 && list.store.id) {
            this.props.send("supplies_rhythm", [list.store.id], { [name]: days });
        }
    }

    // ---- ordered ---------------------------------------------------------------------------------------------------------------------------------------------

    async ordered(list) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            const lines = list.rows.map((row) => ({
                supply: row.id, quantity: row.quantity, unit: row.buy.unit_id, price: row.price, typed: row.id in this.state.price, known: row.coming.map((order) => order.line),
            }));
            const done = await this.props.send("supplies_order", [list.store.id || false, lines], { day: list.day, store_name: list.store.id ? "" : list.store.name });
            if (done) {
                for (const row of list.rows) {
                    ["quantity", "price", "store", "added", "out"].forEach((name) => delete this.state[name][row.id]);
                }
                this.state.done.unshift({ ...done, unpriced: list.rows.filter((row) => !row.price).map((row) => row.name), told: [...new Set(list.rows.flatMap((row) => row.report?.who || []))] });
                document.querySelector(".o_supplies")?.scrollTo(0, 0);
            }
        } finally {
            this.state.busy = false;
        }
    }
    // The list as text, for the store's website, a message or the phone.
    async copy(list) {
        if (await copyText(list.rows.map((row) => `${nice(row.quantity)} ${this.unitOf(row)} ${row.name}`).join("\n"))) {
            this.notification.add(_t("Copied. Paste it into a message, or read it out on the phone."), { type: "success" });
        } else {
            this.notification.add(_t("This browser doesn't let Odoo copy. Please select the list yourself."), { type: "warning" });
        }
    }
    answer(report) {
        this.dialogs(AnswerDialog, { report, send: this.props.send });
    }
}
