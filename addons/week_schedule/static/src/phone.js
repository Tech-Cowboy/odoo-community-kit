// The schedule on a phone: one day at a time, with cards to tap. Staff sign up here, managers also plan.
import { Component, onWillStart, proxy, status, t, useProps } from "@odoo/owl";
import { getStartOfLocalWeek } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { timeRange, useSend } from "@web_timebar/timebar_utils";
import { momentAt, nowAt } from "./clock";

const { DateTime } = luxon;

export class PhoneWeek extends Component {
    static template = "week_schedule.PhoneWeek";
    props = useProps({ model: t.string(), zone: t.string(), isBoss: t.boolean(), add: t.function(), open: t.function(), copy: t.function(), usual: t.function(), tell: t.function() });

    setup() {
        this.orm = useService("orm");
        this.timeRange = timeRange;
        this.page = proxy({ first: "", day: "", shifts: [], news: 0, busy: false });
        this.load = async (day = this.page.day) => {
            if (status(this) === "destroyed") {
                return; // "Undo" can be pressed on the page after this one
            }
            const first = getStartOfLocalWeek(DateTime.fromISO(day)).toISODate();
            const asked = (this.asked = Symbol());
            const { shifts, news } = await this.orm.call("week.schedule", "page", [first]);
            if (asked === this.asked) {
                Object.assign(this.page, { first, day, news, shifts: shifts.map((one) => ({ ...one, from: momentAt(this.props.zone, one.start), to: momentAt(this.props.zone, one.stop) })) });
            }
        };
        this.send = useSend(this.page, () => this.load());
        onWillStart(() => this.load(nowAt(this.props.zone).toISODate()));
    }

    get days() {
        return Array.from({ length: 7 }, (_, index) => {
            const date = DateTime.fromISO(this.page.first, { zone: this.props.zone }).plus({ days: index });
            const shifts = this.page.shifts.filter((one) => one.from.hasSame(date, "day"));
            return { iso: date.toISODate(), date, isToday: date.hasSame(nowAt(this.props.zone), "day"), shifts, missing: shifts.reduce((sum, one) => sum + one.open_spots, 0) };
        });
    }
    get day() {
        return this.days.find((one) => one.iso === this.page.day);
    }
    get title() {
        const { date, isToday } = this.day;
        return isToday ? _t("Today, %s", date.toFormat("LLLL d")) : date.toFormat("cccc, LLLL d");
    }
    go(weeks) {
        return this.load(DateTime.fromISO(this.page.day).plus({ weeks }).toISODate());
    }
    open(shift) {
        return this.props.isBoss && this.props.open(shift.id, () => this.load());
    }
    change(shift, method) {
        return this.send(shift.id, () => this.orm.call(this.props.model, method, [[shift.id]]));
    }
}
