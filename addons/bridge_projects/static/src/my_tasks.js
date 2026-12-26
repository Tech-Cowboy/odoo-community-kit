// "My tasks": the start page of the crew. What is on it comes from models/my_tasks.py.
import { Component, markup, onWillStart, onWillUnmount, proxy, useListener, useProps } from "@odoo/owl";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { Mutex } from "@web/core/utils/concurrency";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { useEnv } from "@web/owl2/utils";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const { DateTime } = luxon;
const GROUPS = [["late", _t("Late")], ["today", _t("Today")], ["week", _t("Next 7 days")], ["later", _t("Later")], ["none", _t("No date")]];
const MOST = 20; // rows of a group before "Show all"
const SHAKY = 400; // two taps within this many milliseconds are one

export class MyTasks extends Component {
    static template = "bridge_projects.MyTasks";
    props = useProps({ ...standardActionServiceProps });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = proxy({ rows: [], done: [], open: false, details: false, note: "", sending: false, shown: {}, showDone: false });
        this.line = new Mutex(); // taps and reading go one after the other, so an old answer never overwrites a new tap
        this.wanted = new Map(); // taps that are still on their way: {task: done}
        this.ticked = new Set(); // done while this page is open: they stay where they are, crossed out
        this.taps = new Map();
        this.loaded = 0;

        onWillStart(async () => {
            this.canOpen = await user.hasGroup("project.group_project_user");
            await this.load();
        });
        const { bus_service } = useEnv().services;
        const changed = useDebounced(() => this.load(), 300);
        bus_service.subscribe("bridge_projects/my_tasks", changed);
        onWillUnmount(() => bus_service.unsubscribe("bridge_projects/my_tasks", changed));
        // A phone keeps a page for days, and does not listen while it sleeps.
        useListener(document, "visibilitychange", () => !document.hidden && Date.now() - this.loaded > 30000 && this.load());
    }

    // ---- reading -------------------------------------------------------------------------------------------------------------------

    /** Without a signal, what is on the screen stays there. */
    async load() {
        try {
            await this.line.exec(async () => {
                const { open, done } = await this.orm.silent.call("project.task", "my_tasks", []);
                for (const task of [...open, ...done]) {
                    task.done = this.wanted.get(task.id) ?? task.done;
                }
                this.state.rows = [...open, ...done.filter((task) => this.ticked.has(task.id))];
                this.state.done = done.filter((task) => !this.ticked.has(task.id));
                if (this.state.open) {
                    this.state.details = await this.read("my_details", this.state.open);
                }
                this.loaded = Date.now();
            });
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
        }
    }

    async read(method, id, ...args) {
        const details = await this.orm.call("project.task", method, [[id], ...args]);
        const notes = details.notes.map((note) => ({ ...note, text: markup(note.text), when: deserializeDateTime(note.when).toLocaleString(DateTime.DATETIME_MED) }));
        return { ...details, text: details.text && markup(details.text), notes };
    }

    // ---- what it looks like --------------------------------------------------------------------------------------------------------

    /** How many days from today. The times come in UTC and are shown in the time zone of whoever looks at it. */
    days(task) {
        return Math.round(deserializeDateTime(task.deadline).startOf("day").diff(DateTime.now().startOf("day"), "days").days);
    }
    group(task) {
        const days = task.deadline ? this.days(task) : NaN;
        return isNaN(days) ? "none" : days < 0 ? "late" : days === 0 ? "today" : days <= 7 ? "week" : "later";
    }
    get groups() {
        const byDay = (a, b) => (a.deadline || "9").localeCompare(b.deadline || "9") || b.important - a.important || a.id - b.id;
        const rows = [...this.state.rows].sort(byDay);
        return GROUPS.map(([id, name]) => {
            const all = rows.filter((task) => this.group(task) === id);
            return { id, name, left: all.filter((task) => !task.done).length, rows: this.state.shown[id] ? all : all.slice(0, MOST), more: this.state.shown[id] ? 0 : all.length - MOST };
        }).filter((group) => group.rows.length);
    }
    get today() {
        return DateTime.now().toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }
    get count() {
        const left = this.state.rows.filter((task) => !task.done).length;
        return left === 0 ? _t("Nothing open") : left === 1 ? _t("1 task open") : _t("%s tasks open", left);
    }
    when(task) {
        if (!task.deadline) {
            return "";
        }
        const day = deserializeDateTime(task.deadline);
        const days = this.days(task);
        if (days < 0) {
            return days === -1 ? _t("Since yesterday") : days > -15 ? _t("%s days late", -days) : _t("Since %s", day.toLocaleString({ month: "short", day: "numeric" }));
        }
        if (days === 0) {
            return day.toLocaleString(DateTime.TIME_SIMPLE);
        }
        return days === 1 ? _t("Tomorrow") : day.toLocaleString({ weekday: "short", month: "short", day: "numeric" });
    }
    about(task) {
        return [
            task.project,
            task.part_of && _t("part of %s", task.part_of),
            task.others && _t("with %s", task.others),
            task.waiting && !task.done && _t("waits for another task"),
        ].filter(Boolean).join(" · ");
    }

    notes(task) {
        return task.notes === 1 ? _t("1 note from somebody else") : _t("%s notes from others", task.notes);
    }

    // ---- what a tap does ------------------------------------------------------------------------------------------------------------

    /** The circle. It shows at once, and a second tap takes it back. If it doesn't get through, it says so and shows what is true. */
    async tick(task) {
        const now = Date.now();
        if (now - (this.taps.get(task.id) || 0) < SHAKY) {
            return;
        }
        this.taps.set(task.id, now);
        const done = !task.done;
        task.done = done;
        this.ticked.add(task.id);
        this.wanted.set(task.id, done);
        try {
            await this.line.exec(() => this.orm.silent.call("project.task", "my_tick", [[task.id], done]));
        } catch (error) {
            task.done = !done;
            this.failed(error);
        } finally {
            if (this.wanted.get(task.id) === done) {
                this.wanted.delete(task.id);
            }
        }
    }
    /** From the list of finished ones, back to where it was. */
    async back(task) {
        await this.tick(task);
        await this.load();
    }
    failed(error) {
        if (!(error instanceof ConnectionLostError)) {
            this.load();
            throw error;
        }
        this.notification.add(_t("There is no signal right now, so this did not go through. Please try again."), { type: "danger" });
    }
    async unfold(task) {
        const close = this.state.open === task.id;
        Object.assign(this.state, { open: close ? false : task.id, details: false, note: "" });
        if (!close) {
            try {
                const details = await this.read("my_details", task.id);
                if (this.state.open === task.id) {
                    this.state.details = details;
                }
            } catch (error) {
                this.state.open = false;
                this.failed(error);
            }
        }
    }
    async write() {
        const text = this.state.note.trim();
        if (!text || this.state.sending) {
            return;
        }
        this.state.sending = true;
        try {
            this.state.details = await this.read("my_note", this.state.open, text);
            this.state.note = "";
        } catch (error) {
            this.failed(error);
        } finally {
            this.state.sending = false;
        }
    }
    full(task) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: "project.task", res_id: task.id, views: [[false, "form"]] });
    }
}

registry.category("actions").add("bridge_projects.my_tasks", MyTasks);
