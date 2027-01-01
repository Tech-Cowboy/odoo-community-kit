// Breaks on the tablet at the wall, for people with wet hands and no phone. This is only loaded there, together with clock_in_tablet.
import { Tablet } from "@clock_in_tablet/tablet";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { backAt, breakTime, short } from "../break_time";

patch(Tablet.prototype, {
    async load() {
        await super.load();
        if (this.state.online && !this.state.gone) {
            try {
                this.state.breaks = await rpc("/clock/tablet/breaks", {}, { silent: true });
            } catch {
                this.state.breaks ||= {}; // the page says already that there is no internet
            }
        }
    },
    choose(person) {
        super.choose(person);
        this.state.breakSure = false;
    },

    /** The break that somebody is on right now. */
    breakOf(person) {
        const on = this.state.breaks?.on?.[person.id];
        return on && { kind: on.kind, ...breakTime(on, this.now()) };
    },
    breakText(person) {
        return _t("On a break since %s", this.breakOf(person).since);
    },
    /** Somebody on a short break is still clocked in, but not "in now": the same as on the page of Here Today. */
    get countIn() {
        return (this.state.people || []).filter((person) => person.since && !this.breakOf(person)).length;
    },
    get found() {
        return super.found.filter((person) => !this.state.onlyIn || !this.breakOf(person));
    },
    /** After a break: since when they're back. Here Today says since when they are here at all, and both are right. */
    sinceText(person) {
        const back = this.state.breaks?.people?.[person.id]?.back;
        const start = back && back === person.since && deserializeDateTime(back);
        return start && start.hasSame(this.now(), "day") ? _t("Back since %s", short(start)) : super.sinceText(person);
    },
    get theirBreak() {
        return this.breakOf(this.state.person);
    },
    get breakButtons() {
        const { breaks, person } = this.state;
        if (!person.since || this.theirBreak || this.forgot) {
            return [];
        }
        const texts = {
            meal: { name: _t("Start my break"), text: _t("%s min, unpaid", breaks?.minutes?.meal), icon: "restaurant" },
            rest: { name: _t("Short break"), text: _t("%s min, paid", breaks?.minutes?.rest), icon: "coffee" },
        };
        return (breaks?.people?.[person.id]?.kinds || []).map((kind) => ({ kind, ...texts[kind] }));
    },

    pressBreak(want) {
        const was = this.theirBreak;
        if (want === "back" && was?.early && !this.state.breakSure) {
            this.state.breakSure = true;
            return this.wait(25);
        }
        const kind = { back: "back", home: "home" }[want] || "break";
        return this.send("break", { want }, (answer) => this.done(kind, { ...answer, was }));
    },
    get title() {
        const { kind, name } = this.state.answer;
        const titles = { break: _t("Enjoy your break, %s", this.first(name)), back: _t("Welcome back, %s", this.first(name)), home: _t("Goodbye, %s", this.first(name)) };
        return titles[kind] || super.title;
    },
    get lines() {
        const { kind, break_since: since, break_minutes: minutes, was } = this.state.answer;
        const start = since && deserializeDateTime(since);
        const lines = {
            break: () => [_t("Back at"), start ? backAt(start, minutes) : ""],
            back: () => (was && start ? [_t("Your break was"), _t("%s min", was.minutes)] : ["", ""]), // without a start, it was over already
            home: () => [_t("Your work ended at"), start ? short(start) : ""],
        }[kind];
        return lines ? lines() : super.lines;
    },
});
