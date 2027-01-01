// A break button in Odoo's menu for clocking in and out. The server decides what a press means, see models/employee.py.
import { ActivityMenu } from "@hr_attendance/components/attendance_menu/attendance_menu";
import { onWillDestroy } from "@odoo/owl";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { breakTime } from "../break_time";

const { DateTime } = luxon;

/** Where the phone is, if "Clock in at Work" is installed and wants to know. Its own dialogs explain what to do when that didn't work. */
const place = () => odoo.loader.modules.get("@clock_in_place/where");

patch(ActivityMenu.prototype, {
    setup() {
        super.setup();
        Object.assign(this.state, { breaks: null, breakNow: null, breakSure: false, breakBusy: false });
        const timer = setInterval(() => this.tickBreak(), 1000);
        onWillDestroy(() => clearInterval(timer));
        this.lazySession.getValue("break_state", (breaks) => this.fillBreaks(breaks));
    },
    _searchReadEmployeeFill(employee) {
        super._searchReadEmployeeFill(employee);
        this.fillBreaks(employee?.breaks);
    },
    fillBreaks(breaks) {
        this.breakClock = breaks && deserializeDateTime(breaks.now).diff(DateTime.now());
        Object.assign(this.state, { breaks: breaks || null, breakSure: false });
        this.tickBreak();
        this.fitMenu();
    },
    /** On a phone, Odoo's menu keeps the height that it had when it opened. It measures again when the window changes, so say that it did. */
    fitMenu() {
        if (this.ui.isSmall && this.dropdown.isOpen) {
            setTimeout(() => window.dispatchEvent(new Event("resize")), 50);
        }
    },
    tickBreak() {
        const now = this.state.breaks?.on ? DateTime.now().plus(this.breakClock).startOf("second").toMillis() : null;
        if (now !== this.state.breakNow) {
            this.state.breakNow = now;
        }
    },

    get onBreak() {
        const { breaks, breakNow } = this.state;
        return breaks?.on && breakNow ? { kind: breaks.on.kind, ...breakTime(breaks.on, DateTime.fromMillis(breakNow)) } : null;
    },
    get breakButtons() {
        const { breaks, checkedIn } = this.state;
        if (!breaks || !checkedIn || breaks.on) {
            return [];
        }
        const texts = {
            meal: { name: _t("Start my break"), text: _t("%s min, unpaid", breaks.meal), icon: "restaurant" },
            rest: { name: _t("Short break"), text: _t("%s min, paid", breaks.rest), icon: "coffee" },
        };
        return breaks.kinds.map((kind) => ({ kind, ...texts[kind] }));
    },
    get breakText() {
        const { kind, since } = this.onBreak;
        return kind === "meal" ? _t("Your break since %s, off the clock", since) : _t("Your short break since %s, paid", since);
    },
    /** Back before the break was long enough: a tap by mistake, or on purpose? */
    back() {
        if (this.onBreak?.early && !this.state.breakSure) {
            this.state.breakSure = true;
            return this.fitMenu();
        }
        return this.pressBreak("back");
    },

    async pressBreak(want) {
        if (this.state.breakBusy) {
            return;
        }
        this.state.breakBusy = true;
        const was = this.onBreak;
        try {
            const moves = this.state.breaks.on?.kind === "meal" || want === "meal"; // only these two are clocked
            const spot = moves && want !== "home" && this.state.employee?.clock_asks ? await place().whereAmI() : {};
            if (spot.problem) {
                return this.breakTrouble(navigator.onLine ? _t("Your phone couldn't say where it is. Go outside or to a window, and try again.") : null);
            }
            const picture = moves && want === "back" ? this.cameraCapture?.() : null; // coming back is clocking in, and Odoo can want a picture for that
            const employee = await rpc("/clock_breaks/press", { want, latitude: spot.latitude, longitude: spot.longitude, accuracy: spot.accuracy, check_in_image: picture });
            this._searchReadEmployeeFill(employee);
            this._foldAttendanceReview();
            if (want === "home") {
                this.notification.add(_t("Your work ended when the break started, at %s.", was.since), { title: _t("See you"), type: "success" });
            } else if (!this.onBreak) {
                this.notification.add(was && employee.break_over ? _t("Your break: %s min", was.minutes) : "", // on an old page, it was over already
                    { title: _t("Welcome back"), type: "success" });
            } // on a break: the menu counts already
            if (employee.notification?.message) {
                this.notification.add(employee.notification.message, { type: employee.notification.type });
            }
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                return this.breakTrouble(null);
            }
            if (!error.data?.name?.startsWith("odoo.")) {
                throw error; // a mistake in the program, not an answer
            }
            await this.searchReadEmployee(); // the page was out of date: now it shows what is true
            this.breakTrouble(error.data.message);
        } finally {
            this.state.breakBusy = false;
        }
    },
    breakTrouble(text) {
        this.notification.add(text || _t("There is no internet right now, so nothing was saved. Try again in a moment."), { type: "danger" });
    },
});
