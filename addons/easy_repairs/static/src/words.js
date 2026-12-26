import { deserializeDate, deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;

export const names = (people) => people.join(", ");

// "Today", "Tomorrow", "Tue, Dec 29", and with the year only when it is far away
export function dayOf(moment) {
    const days = Math.round(moment.startOf("day").diff(DateTime.now().startOf("day"), "days").days);
    const near = { [-1]: _t("Yesterday"), 0: _t("Today"), 1: _t("Tomorrow") }[days];
    return near ? String(near) : moment.toFormat(Math.abs(days) < 300 ? "ccc, LLL d" : "LLL d, yyyy");
}
// The same in the middle of a line: "Fixed, yesterday"
const inside = (day) => (/\d/.test(day) ? day : day.toLowerCase());

// "just now", "20 minutes ago", "yesterday", "Dec 20"
export function since(value) {
    const moment = deserializeDateTime(value);
    const minutes = DateTime.now().diff(moment, "minutes").minutes;
    if (minutes < 1) {
        return String(_t("just now"));
    }
    return minutes < 60 * 24 * 6 ? moment.toRelative() : moment.toFormat("LLL d");
}

export const plannedFor = (report) => (report.planned ? dayOf(deserializeDateTime(report.planned)) : "");
export const closedOn = (report) => (report.closed ? inside(dayOf(deserializeDate(report.closed))) : "");

// What became of a report, for whoever wrote it.
export function howFar(report) {
    if (report.state === "done") {
        return String(_t("Fixed"));
    }
    if (report.state === "cancelled") {
        return String(_t("Not needed"));
    }
    if (report.who.length) {
        return String(report.who.length > 1 ? _t("%s have it", names(report.who)) : _t("%s has it", names(report.who)));
    }
    return String(_t("Nobody has it yet"));
}

export const thingPhoto = (thing, field = "photo_small") => `/web/image/maintenance.equipment/${thing.id || thing}/${field}?unique=${thing.version || ""}`;
// The photo somebody took, or else the picture of the machine.
export const pictureOf = (report, field = "photo_small") =>
    report.photo ? `/web/image/maintenance.request/${report.id}/${field}?unique=${report.version}` : thingPhoto(report.thing_photo, field);
