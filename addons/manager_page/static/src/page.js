import { Component, onMounted, onWillStart, proxy, signal, useListener, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { closestScrollableY } from "@web/core/utils/scrolling";
import { useSetupAction } from "@web/search/action_hook";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { Ask } from "./ask";

const { DateTime } = luxon;
const OLD = 15000; // milliseconds after which the page loads again when somebody comes back to it
const LEAVES = 220; // how long a row takes to go, see page.scss

// All that waits for a manager. The server says what that is and what each button is called, this shows it and sends the answers.
export class ManagerPage extends Component {
    static template = "manager_page.Page";
    static components = { Layout };
    static path = "manager";
    static displayName = _t("Manager");
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.ui = useService("ui");
        this.addDialog = useOwnedDialogs();
        this.page = signal.ref();
        this.turn = 0; // only the newest answer of the server counts
        this.state = proxy({ data: null, no: "", old: false, all: this.props.state?.all || false, busy: {}, leaving: {}, several: "", chosen: {} });
        useSetupAction({ getLocalState: () => ({ all: this.state.all, top: this.scroller?.scrollTop }) });
        onWillStart(() => this.load());
        onMounted(() => {
            if (this.props.state?.top && this.scroller) {
                this.scroller.scrollTop = this.props.state.top; // back from what they had opened, at the same place
            }
        });
        useListener(document, "visibilitychange", () => this.comeBack());
        useListener(window, "focus", () => this.comeBack());
        useListener(window, "keydown", (ev) => this.onKey(ev));
    }

    // ------------------------------------------------------------ what the page shows
    async load(quiet = false) {
        const turn = ++this.turn;
        try {
            const data = await (quiet ? this.orm.silent : this.orm).call("manager.page", "show", [this.state.several || null]);
            if (turn === this.turn) {
                Object.assign(this.state, { data, old: false });
                this.keepSeveral();
                this.loadedAt = Date.now();
            }
        } catch (error) {
            if (quiet && error instanceof ConnectionLostError) {
                this.state.old = true; // what is on the page stays there, and says that it may be old
            } else if (error.exceptionName === "odoo.exceptions.AccessError") {
                this.state.no = error.data.message;
            } else {
                throw error;
            }
        }
    }

    comeBack() {
        if (document.visibilityState === "visible" && this.loadedAt && Date.now() - this.loadedAt > OLD && !Object.keys(this.state.busy).length) {
            this.loadedAt = Date.now();
            this.load(true);
        }
    }

    get areas() {
        return this.state.data.areas.filter((area) => this.state.all || area.mine);
    }

    get split() {
        return this.state.data.areas.some((area) => !area.mine);
    }

    count(areas) {
        return areas.flatMap((area) => area.parts).reduce((sum, part) => sum + part.count, 0);
    }

    get mine() {
        return this.count(this.state.data.areas.filter((area) => area.mine));
    }

    get everything() {
        return this.count(this.state.data.areas);
    }

    get headline() {
        const count = this.count(this.areas);
        if (this.state.all && this.split) {
            return count === 1 ? _t("1 thing waits for an answer") : _t("%s things wait for an answer", count);
        }
        return count === 1 ? _t("1 thing waits for you") : count ? _t("%s things wait for you", count) : _t("Nothing waits for you");
    }

    get date() {
        return DateTime.fromISO(this.state.data.today).toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }

    // What comes next, for somebody who is done: something with a time, or else what is due. Who is off doesn't count.
    get next() {
        for (const day of this.state.data.week) {
            const coming = day.things.filter((one) => one.next);
            const thing = coming.find((one) => one.at) || coming[0];
            if (thing) {
                return { text: thing.text, when: [day.name, thing.at].filter(Boolean).join(", ") };
            }
        }
        return null;
    }

    get aside() {
        const { working, off, week } = this.state.data;
        return Boolean(working || off || week.some((day) => day.things.length));
    }

    leaf(day) {
        const date = DateTime.fromISO(day);
        return { month: date.toFormat("LLL"), day: date.day, weekday: date.toFormat("ccc") };
    }

    key(part, row) {
        return `${part.name}:${row.id}`;
    }

    // ------------------------------------------------------------ opening things
    get scroller() {
        return this.page() && closestScrollableY(this.page());
    }

    open([model, id]) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]] });
    }

    openAll(part) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: part.title,
            res_model: part.all.model,
            domain: part.all.domain,
            views: [[false, "list"], [false, "form"]],
        });
    }

    goTo(area) {
        this.page().querySelector(`[data-area="${area.id}"]`).scrollIntoView({ behavior: "smooth", block: "start" });
    }

    // ------------------------------------------------------------ answering
    press(part, row, button) {
        if (this.state.busy[this.key(part, row)]) {
            return;
        }
        if (!button.ask) {
            return this.send(part, row, button);
        }
        this.addDialog(Ask, {
            button,
            people: () => this.people(part, row),
            send: (given) => this.send(part, row, button, given),
        });
    }

    async people(part, row) {
        const found = await this.orm.call("manager.page", "people", [part.name, row.id]);
        if (found.gone) {
            this.after(part, row, found);
        }
        return found.people || [];
    }

    // True if the server has it. That counts as well when another manager came first: then there is nothing left to ask.
    async send(part, row, button, given = null) {
        const key = this.key(part, row);
        this.state.busy[key] = button.name;
        try {
            const result = await this.orm.call("manager.page", "answer", [part.name, row.id, button.name, given, row.seen]);
            await this.after(part, row, result, button);
            return true;
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                this.load(true); // the app said no. Maybe something has changed in the meantime
                throw error; // Odoo shows what the app says
            }
            this.notification.add(_t("No connection right now. Please look whether it went through, and try again."), { type: "danger" });
            return false;
        } finally {
            delete this.state.busy[key];
        }
    }

    // ------------------------------------------------------------ the same answer for several rows
    get parts() {
        return this.state.data.areas.flatMap((area) => area.parts);
    }

    // The buttons that work for several rows at once, each with the rows that have it
    shared(rows) {
        const buttons = {};
        for (const row of rows) {
            for (const button of row.buttons.filter((one) => one.many)) {
                (buttons[button.name] ||= { ...button, rows: [] }).rows.push(row);
            }
        }
        return Object.values(buttons);
    }

    // Two are answered faster one by one
    canSeveral(part) {
        return this.state.several !== part.name && this.shared(part.rows).some((button) => button.rows.length > 2);
    }

    canChoose(row) {
        return row.buttons.some((button) => button.many);
    }

    chosen(part) {
        return part.rows.filter((row) => this.state.chosen[row.id]);
    }

    // What the bar below the rows offers. Before the first tick it shows what there will be.
    offers(part) {
        const chosen = this.chosen(part);
        return this.shared(chosen.length ? chosen : part.rows).map((button) => ({ ...button, rows: chosen.length ? button.rows : [] }));
    }

    async several(part) {
        Object.assign(this.state, { several: part.name, chosen: {} });
        await this.load(true);
    }

    endSeveral() {
        Object.assign(this.state, { several: "", chosen: {} });
        return this.load(true);
    }

    // After the page has loaded again: what somebody else has answered isn't chosen any more, and when nothing is left, it's over.
    keepSeveral() {
        const part = this.parts.find((one) => one.name === this.state.several);
        if (!part) {
            Object.assign(this.state, { several: "", chosen: {} });
        } else {
            this.state.chosen = Object.fromEntries(this.chosen(part).map((row) => [row.id, true]));
        }
    }

    tick(row) {
        this.state.chosen[row.id] = !this.state.chosen[row.id];
    }

    tickAll(part) {
        const rows = part.rows.filter((row) => this.canChoose(row));
        const all = rows.every((row) => this.state.chosen[row.id]);
        this.state.chosen = all ? {} : Object.fromEntries(rows.map((row) => [row.id, true]));
    }

    pressMany(part, button) {
        if (!button.ask) {
            return this.sendMany(part, button);
        }
        const names = button.rows.slice(0, 3).map((row) => row.title).join(", ");
        const more = button.rows.length - 3;
        this.addDialog(Ask, {
            button: { ...button, help: more > 0 ? _t("%(names)s and %(count)s more", { names, count: more }) : names },
            people: async () => (await this.orm.call("manager.page", "people", [part.name, button.rows.map((row) => row.id)])).people,
            send: (given) => this.sendMany(part, button, given),
        });
    }

    async sendMany(part, button, given = null) {
        this.state.busy.several = button.name;
        try {
            const result = await this.orm.call("manager.page", "answer_many", [part.name, button.rows.map((row) => [row.id, row.seen]), button.name, given]);
            this.turn++;
            this.tellMany(part, result, result.undo.length && (() => this.undoMany(part, button, result.undo)));
            for (const id of result.gone) {
                this.state.leaving[`${part.name}:${id}`] = true;
            }
            await new Promise((resolve) => setTimeout(resolve, result.gone.length ? LEAVES : 0));
            this.state.chosen = {};
            await this.load(true);
            this.state.leaving = {};
            return true;
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                this.load(true);
                throw error;
            }
            this.notification.add(_t("No connection right now. Please look whether it went through, and try again."), { type: "danger" });
            return false;
        } finally {
            delete this.state.busy.several;
        }
    }

    // What worked, and by name what didn't
    tellMany(part, { say, failed }, undo) {
        const title = (id) => part.rows.find((row) => row.id === id)?.title;
        const missed = failed.slice(0, 3).map((one) => _t("Not %(what)s: %(why)s", { what: title(one.id), why: one.say }));
        if (failed.length > 3) {
            missed.push(_t("And %s more didn't work.", failed.length - 3));
        }
        this.tell({ say: [say, ...missed].filter(Boolean).join(" "), late: failed.length > 0 }, undo || undefined);
    }

    async undoMany(part, button, rows) {
        this.close?.();
        this.lastUndo = null;
        try {
            this.tellMany(part, await this.orm.call("manager.page", "undo_many", [part.name, rows, button.name]));
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
            this.tell({ say: _t("No connection right now. Please try again."), late: true }, () => this.undoMany(part, button, rows));
        } finally {
            await this.load(true);
        }
    }

    // The row goes at once, then the page loads again, so that all the numbers are right.
    async after(part, row, result, button) {
        this.turn++; // whatever is still on its way is older than this answer
        const next = this.nextRow(part, row);
        const undo = result.undo && (() => this.undo(part, row, button, result.undo));
        this.tell(result, undo);
        if (result.gone) {
            this.state.leaving[this.key(part, row)] = true;
            await new Promise((resolve) => setTimeout(resolve, LEAVES));
            part.rows = part.rows.filter((one) => one.id !== row.id);
            part.count--;
            delete this.state.leaving[this.key(part, row)];
        }
        await this.load(true);
        next && this.focusRow(next);
    }

    tell(result, undo) {
        this.close?.();
        this.lastUndo = undo;
        this.close = this.notification.add(result.say, {
            type: result.late ? "warning" : "success",
            className: "o_manager_said",
            autocloseDelay: undo ? 12000 : 6000,
            buttons: undo ? [{ name: _t("Undo"), onClick: undo }] : [],
            // Once this message is gone (the twelve seconds passed, or it was closed), a later U must do nothing.
            onClose: () => {
                if (this.lastUndo === undo) {
                    this.lastUndo = null;
                }
            },
        });
    }

    async undo(part, row, button, { before, stamp }) {
        this.close?.();
        this.lastUndo = null;
        try {
            this.tell(await this.orm.call("manager.page", "undo", [part.name, row.id, button.name, before, stamp]));
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
            this.tell({ say: _t("No connection right now. Please try again."), late: true }, () => this.undo(part, row, button, { before, stamp }));
        } finally {
            await this.load(true);
        }
    }

    // ------------------------------------------------------------ with the keyboard: up and down, 1 and 2, U
    get rows() {
        return this.page() ? [...this.page().querySelectorAll(".o_manager_row .o_open")] : [];
    }

    // Whoever works with the keyboard goes on with the row after the one that is gone.
    nextRow(part, row) {
        const here = this.rows.findIndex((one) => one.closest(".o_manager_row").contains(document.activeElement));
        const answered = this.rows.findIndex((one) => one.dataset.key === this.key(part, row));
        return here >= 0 && here === answered ? [this.rows[here + 1]?.dataset.key, this.rows[here - 1]?.dataset.key].filter(Boolean) : null;
    }

    focusRow(keys) {
        requestAnimationFrame(() => keys.map((key) => this.rows.find((one) => one.dataset.key === key)).find(Boolean)?.focus({ focusVisible: true }));
    }

    onKey(ev) {
        const typing = ev.target.closest?.("input, textarea, select, [contenteditable], .o_main_navbar, .o-dropdown--menu");
        if (typing || ev.ctrlKey || ev.metaKey || ev.altKey || this.ui.activeElement !== document || !this.state.data) {
            return;
        }
        const here = this.rows.findIndex((one) => one.closest(".o_manager_row").contains(document.activeElement));
        const step = { ArrowDown: 1, j: 1, ArrowUp: -1, k: -1 }[ev.key];
        if (step && this.rows.length) {
            ev.preventDefault();
            const row = this.rows[Math.max(0, Math.min(this.rows.length - 1, here + step))];
            row.focus({ focusVisible: true });
            row.scrollIntoView({ block: "nearest" });
        } else if ((ev.key === "1" || ev.key === "2") && here >= 0) {
            ev.preventDefault();
            // A held-down key must answer once, not run on down the rows as the focus moves.
            if (!ev.repeat) {
                this.rows[here].closest(".o_manager_row").querySelectorAll(".o_answer")[Number(ev.key) - 1]?.click();
            }
        } else if (ev.key === "Escape" && this.state.several) {
            this.endSeveral();
        } else if (ev.key.toLowerCase() === "u" && this.lastUndo) {
            ev.preventDefault();
            if (!ev.repeat) {
                this.lastUndo();
            }
        }
    }
}

registry.category("actions").add("manager_page.page", ManagerPage);
