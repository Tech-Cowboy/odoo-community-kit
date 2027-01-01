// "Here Today": who is here, on a break, late or off. What each reader gets to see is decided on the server, in models/here.py.
import { Component, onWillDestroy, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { Dialog } from "@web/core/dialog/dialog";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { groups, keepAsking } from "../groups";

const { DateTime } = luxon;
const EVERY = 10; // seconds
const OLD = 45; // seconds without an answer until the page says so

/** How this browser got here, and the end from the server. */
const full = (end) => (end ? browser.location.origin + end : "");

/** The address for the screen on the wall, once somebody wants one. */
export class WallDialog extends Component {
    static template = "here_today.WallDialog";
    static components = { Dialog };
    props = useProps({ address: t.string(), close: t.function() });

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({ address: full(this.props.address), busy: false });
    }
    async change(what) {
        this.state.busy = true;
        try {
            this.state.address = full(await this.orm.call("here.today", "wall", [what]));
        } finally {
            this.state.busy = false;
        }
    }
    async copy() {
        await browser.navigator.clipboard.writeText(this.state.address);
        this.notification.add(_t("Copied"), { type: "success" });
    }
}

export class HerePage extends Component {
    static template = "here_today.Page";
    static components = { Layout };
    props = useProps(standardActionServiceProps);

    setup() {
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.orm = useService("orm");
        this.state = proxy({ data: null, now: null, asked: null, moved: {} });
        onWillStart(() => this.load());
        onWillDestroy(keepAsking(() => this.load().catch(() => this.tick()), EVERY));
        const timer = setInterval(() => this.tick(), 5000);
        onWillDestroy(() => clearInterval(timer));
    }

    async load() {
        const data = await this.orm.silent.call("here.today", "load", []);
        const before = Object.fromEntries((this.state.data?.people || []).map(({ id, state }) => [id, state]));
        if (this.state.data) {
            for (const { id, state } of data.people) {
                this.state.moved[id] = before[id] === state ? this.state.moved[id] || 0 : Date.now(); // whoever just came or went lights up for a moment
            }
        }
        this.off = deserializeDateTime(data.now).diff(DateTime.now()); // by the server's clock: the one of this device can be wrong
        Object.assign(this.state, { data, asked: Date.now() });
        this.tick();
    }
    tick() {
        this.state.now = DateTime.now().plus(this.off || 0).toMillis();
    }

    get now() {
        return DateTime.fromMillis(this.state.now).setZone(this.state.data.tz);
    }
    get day() {
        return this.now.toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }
    /** No answer for a while: then this is how it was, not how it is. */
    get old() {
        return Date.now() - this.state.asked > OLD * 1000 ? _t("No internet right now. This is how it was at %s.", DateTime.fromMillis(this.state.asked).setZone(this.state.data.tz).toLocaleString(DateTime.TIME_SIMPLE)) : "";
    }
    get here() {
        return groups(this.state.data.people, this.state.data.breaks ? ["here", "break"] : ["here"], ["here"]);
    }
    get others() {
        return groups(this.state.data.people, ["late", "missed", "long", "expected", "off", "gone"]);
    }
    /** Few people: then they can be larger, to be read from further away. */
    get roomy() {
        const many = (found) => found.reduce((sum, { people }) => sum + people.length, 0);
        return many(this.here) <= 9 && many(this.others) <= 8;
    }
    get count() {
        return this.state.data.people.filter(({ state }) => state === "here").length;
    }

    time(moment) {
        return deserializeDateTime(moment).setZone(this.state.data.tz).toLocaleString(DateTime.TIME_SIMPLE);
    }
    day3(moment) {
        const start = deserializeDateTime(moment).setZone(this.state.data.tz);
        return start.hasSame(this.now, "day") ? "" : `${start.toLocaleString({ weekday: "short" })} `;
    }
    minutes(moment) {
        return Math.max(0, Math.floor(this.now.diff(deserializeDateTime(moment), "minutes").minutes));
    }
    long(minutes) {
        return minutes < 60 ? _t("%s min", minutes) : _t("%(hours)s h %(minutes)s min", { hours: Math.floor(minutes / 60), minutes: minutes % 60 });
    }
    /** What stands under a name: only what the server has told this reader. */
    text(one) {
        const { state, since, again, start, left, back } = one;
        if (state === "here" && since) {
            const first = _t("since %s", this.day3(since) + this.time(since));
            return again ? [first, _t("back since %s", this.time(again))].join("\n") : first;
        }
        if (state === "break" && since) {
            const over = this.minutes(back);
            return [_t("since %s", this.time(since)), over > 0 ? _t("%s over", this.long(over)) : _t("back at %s", this.time(back))].join("\n");
        }
        if (left && ["late", "missed", "expected"].includes(state)) {
            const planned = this.day3(start) + this.time(start); // was here for one shift already, and the next one is still to come, or was missed
            return [_t("left at %s", this.day3(left) + this.time(left)), _t("planned again for %s", planned)].join("\n");
        }
        if (state === "late") {
            return _t("planned for %(start)s, %(long)s ago", { start: this.day3(start) + this.time(start), long: this.long(this.minutes(start)) });
        }
        if (state === "long") {
            return [_t("since %s", this.day3(since) + this.time(since)), _t("Forgot to clock out?")].join("\n");
        }
        if (state === "missed") {
            return _t("planned for %s", this.day3(start) + this.time(start));
        }
        return state === "expected" && start ? _t("at %s", this.time(start)) : state === "gone" && left ? _t("at %s", this.day3(left) + this.time(left)) : "";
    }
    isOver({ state, back }) {
        return state === "break" && back && this.minutes(back) > 0;
    }
    isNew({ id }) {
        return Date.now() - (this.state.moved[id] || 0) < 8000;
    }

    open({ id, name, full }) {
        if (full && this.state.data.boss) {
            return this.action.doAction({ type: "ir.actions.act_window", name, res_model: "hr.attendance", views: [[false, "list"], [false, "form"]], domain: [["employee_id", "=", id]] });
        }
    }
    openSettings() {
        return this.action.doAction("hr_attendance.action_hr_attendance_settings");
    }
    async openWall() {
        this.dialog.add(WallDialog, { address: await this.orm.call("here.today", "wall", []) });
    }
}

registry.category("actions").add("here_today.page", HerePage);
