// The clock at the top of the screen, as Odoo has it, with three things more: it asks the phone where it is if the server wants to know,
// it says what to do when that didn't work, and it has "Forgot the clock?". The rule itself is on the server, in models/employee.py.
import { ActivityMenu } from "@hr_attendance/components/attendance_menu/attendance_menu";
import { Component, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { steps, whereAmI, whyNot } from "./where";

const { DateTime } = luxon;
const LONG = 14; // hours after which a running clock was most likely forgotten
const time = (moment) => moment.toLocaleString(DateTime.TIME_SIMPLE);
const day = (moment) => moment.toLocaleString({ weekday: "long", month: "long", day: "numeric" });

/** On a phone, a menu or dialog of Odoo goes one step back in the browser's history when it closes (useBackButton in web), and the browser
 *  needs a moment for that. A dialog that opens meanwhile takes it for the phone's "back" and closes by itself. So wait, a second at most. */
async function stepBackDone() {
    for (let i = 0; i < 50 && history.state?.trapState; i++) {
        await new Promise((resolve) => setTimeout(resolve, 20));
    }
}

/** Not clocked in or out: why, and what to do about it. */
export class ClockHelp extends Component {
    static template = "clock_in_place.ClockHelp";
    static components = { Dialog };
    props = useProps({ why: t.string(), far: t.any().optional(), place: t.any().optional(), sure: t.any().optional(), going: t.boolean(), again: t.function(), forgot: t.function(), close: t.function() });

    get title() {
        return {
            away: _t("You're not at work"),
            rough: _t("This device isn't sure where it is"),
            offline: this.props.going ? _t("You're still clocked in") : _t("You're not clocked in yet"),
        }[this.props.why] || _t("Your location is needed");
    }
    get text() {
        const { why, far, place, sure, going } = this.props;
        return {
            away: going
                ? _t("This device is about %(far)s from %(place)s, and clocking out only works there. If you left already, say when.", { far, place })
                : _t("This device is about %(far)s from %(place)s. You can clock in when you're there.", { far, place }),
            rough: _t("It says: somewhere within %s. To clock in or out, it has to know exactly.", sure),
            denied: _t("Clocking in and out only works at work, so this page has to know where you are. It looks once, when you press the button, and only keeps how far away you were."),
            unknown: _t("This device couldn't find out where it is. Go outside or to a window, and try again."),
            none: _t("This browser can't tell where it is. Use your phone, or the tablet at work."),
            insecure: _t("The address of this page starts with http. Phones only say where they are to pages with https. Please tell whoever looks after your Odoo."),
            offline: _t("There is no internet right now, so nothing was saved. Try again in a moment."),
        }[why];
    }
    get steps() {
        return ["denied", "rough"].includes(this.props.why) ? steps(this.props.why) : [];
    }
    /** Clocked in, and far away: most likely they went home and forgot. */
    get left() {
        return this.props.going && this.props.why === "away";
    }
    then(action) {
        this.props.close();
        action();
    }
}

/** "I left at half past four." It counts once a manager agrees. */
export class ForgotClock extends Component {
    static template = "clock_in_place.ForgotClock";
    static components = { Dialog };
    props = useProps({ since: t.any().optional(), leaving: t.any().optional(), done: t.function(), close: t.function() });

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.start = this.props.since && deserializeDateTime(this.props.since);
        this.today = DateTime.now().toISODate();
        this.said = proxy({ day: (this.start || DateTime.now()).toISODate(), came: this.start ? this.start.toFormat("HH:mm") : "", left: "", note: "", wrong: "", busy: false });
    }
    get text() {
        return this.start ? _t("You've been clocked in since %(day)s, %(time)s.", { day: day(this.start), time: time(this.start) }) : _t("For a day when you couldn't use the clock.");
    }
    get times() {
        const at = (clock) => clock && DateTime.fromISO(`${this.said.day}T${clock}`);
        const same = this.start && this.said.day === this.start.toISODate() && this.said.came === this.start.toFormat("HH:mm");
        const came = same ? this.start : at(this.said.came); // with its seconds, or it would count as changed
        const left = at(this.said.left);
        const next = left && left.plus({ days: 1 });
        return { came, left: came && left <= came && next <= DateTime.now() ? next : left }; // a night: came at ten, left at six
    }
    get length() {
        const { came, left } = this.times;
        const minutes = came && left ? Math.round(left.diff(came, "minutes").minutes) : 0;
        return minutes ? _t("That is %(hours)s h %(minutes)s min.", { hours: Math.floor(minutes / 60), minutes: minutes % 60 }) : "";
    }
    async send() {
        const { came, left } = this.times;
        this.said.busy = true;
        try {
            await this.orm.silent.call("hr.attendance", "clock_say", [came ? serializeDateTime(came) : false, left ? serializeDateTime(left) : false, this.said.note]);
        } catch (error) {
            this.said.wrong = error instanceof ConnectionLostError ? _t("There is no internet right now. Nothing was sent.") : error.data?.message || error.message;
            return;
        } finally {
            this.said.busy = false;
        }
        this.props.close();
        this.notification.add(_t("Thank you. It counts as soon as a manager agrees."), { type: "success" });
        this.props.done();
    }
}

patch(ActivityMenu.prototype, {
    _searchReadEmployeeFill(employee) {
        super._searchReadEmployeeFill(employee);
        if (employee?.clock_asks) {
            this.state.deviceTrackingEnabled = false; // it would look for the place a second time, and keep it
        }
    },

    /** Still running since yesterday. Clocking out now would count the whole night. */
    get clockForgotten() {
        const { attendance_state: state, last_check_in: since } = this.state.employee || {};
        return state === "checked_in" && DateTime.now().diff(deserializeDateTime(since), "hours").hours > LONG;
    },
    get clockSince() {
        const start = deserializeDateTime(this.state.employee.last_check_in);
        return _t("Clocked in since %(day)s, %(time)s. Did you forget to clock out?", { day: day(start), time: time(start) });
    },
    forgotClock() {
        this.dropdown.close();
        const { attendance_state: state, last_check_in: since } = this.state.employee || {};
        this.dialogService.add(ForgotClock, { since: state === "checked_in" && since, done: () => this.searchReadEmployee() });
    },

    /** Odoo's button ends up here. This takes the place of Odoo's own function (hr_attendance, LGPL-3), and uses the same steps after the call. */
    async checking({ checkInImage = null, ...told } = {}) {
        const going = this.state.checkedIn;
        const help = async (no) => {
            await stepBackDone();
            this.dialogService.add(ClockHelp, { ...no, going, again: () => this.checking({ checkInImage }), forgot: () => this.forgotClock() });
        };
        this.state.gettingPosition = true;
        try {
            const spot = this.state.employee?.clock_asks ? await whereAmI() : told;
            if (spot.problem) {
                return await help({ why: navigator.onLine ? spot.problem : "offline" });
            }
            const employee = await rpc("/hr_attendance/systray_check_in_out", { ...spot, check_in_image: checkInImage, want: going ? "out" : "in" });
            this._searchReadEmployeeFill(employee);
            this._foldAttendanceReview();
            if (employee?.notification?.message) {
                this.notification.add(employee.notification.message, { type: employee.notification.type });
            } else if (employee?.id) {
                const now = time(DateTime.now());
                const title = this.state.checkedIn ? _t("Clocked in at %s", now) : _t("Clocked out at %s", now);
                this.notification.add(employee.clock_words || "", { title, type: "success" });
            }
        } catch (error) {
            const no = error instanceof ConnectionLostError ? { why: "offline" } : whyNot(error);
            if (!no) {
                throw error;
            }
            await help(no);
        } finally {
            this.state.gettingPosition = false;
        }
    },
});
