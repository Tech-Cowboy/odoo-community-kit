// Times and tickets, the way people say them. The clock is the one of the phone: it is at the door, whatever the settings of Odoo say.
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;
const time = (date) => date.toLocaleString(DateTime.TIME_SIMPLE);
const dayAndTime = (date) => date.toLocaleString({ month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

export function dayName(value) {
    const day = deserializeDateTime(value);
    const days = Math.round(day.startOf("day").diff(DateTime.now().startOf("day"), "days").days);
    const near = { 0: _t("Today"), 1: _t("Tomorrow"), "-1": _t("Yesterday") };
    return near[days] || day.toLocaleString({ weekday: "long", month: "long", day: "numeric" });
}

/** "2:00 PM – 5:00 PM", or with the last day if it goes on until then. */
export function timeRange({ start, stop }) {
    const [first, last] = [deserializeDateTime(start), deserializeDateTime(stop)];
    return `${time(first)} – ${last.diff(first, "hours").hours < 18 ? time(last) : dayAndTime(last)}`;
}

/** Is it on? "On now", "Starts in 25 minutes", "Is over". */
export function status({ start, stop }) {
    const now = DateTime.now();
    const minutes = Math.ceil(deserializeDateTime(start).diff(now, "minutes").minutes);
    if (deserializeDateTime(stop) < now) {
        return _t("Is over");
    }
    return minutes <= 0 ? _t("On now") : minutes === 1 ? _t("Starts in 1 minute") : minutes < 60 ? _t("Starts in %s minutes", minutes) : "";
}

export function details({ ticket, seats, booked_by, walk_in }) {
    const parts = [ticket, seats > 1 && _t("lets in %s", seats), booked_by && _t("booked by %s", booked_by), walk_in && _t("came without a ticket")];
    return parts.filter(Boolean).join(" · ");
}

/** When, and who let them in. If it wasn't one of us, it was done in Enterprise. */
export function arrival({ inside, seats, arrived_at, arrived_by }) {
    const at = arrived_at ? deserializeDateTime(arrived_at) : DateTime.now();
    const when = at.hasSame(DateTime.now(), "day") ? time(at) : dayAndTime(at);
    const who = arrived_by ? _t("%(when)s, by %(who)s", { when, who: arrived_by[1] }) : _t("%s, marked in Enterprise", when);
    return inside < seats ? _t("%(inside)s of %(seats)s here, last at %(who)s", { inside, seats, who }) : who;
}
