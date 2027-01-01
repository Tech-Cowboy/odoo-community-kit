// How a running break is shown, the same in the menu and on the tablet.
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;
export const short = (moment) => moment.toLocaleString(DateTime.TIME_SIMPLE);
/** When a break is long enough: the next full minute, because nobody reads the seconds. Whoever is back by then had all of it. */
export const backAt = (since, minutes) => short(since.plus({ minutes, seconds: 59 }).startOf("minute"));

/** "on" is what the server says about a break: since when, and how many minutes it's meant to be. "now" is the server's clock, because the
 *  one of a phone can be wrong. What counts is the time that really passed, as on the page Breaks and on the pay sheet: 29 minutes and a half
 *  are not yet 30. */
export function breakTime(on, now) {
    const since = deserializeDateTime(on.since);
    const passed = Math.max(0, Math.floor(now.diff(since, "seconds").seconds));
    const minutes = Math.floor(passed / 60);
    const pad = (number) => String(number).padStart(2, "0");
    const hours = Math.floor(passed / 3600);
    return {
        minutes,
        counter: `${hours ? `${hours}:${pad(Math.floor(passed / 60) % 60)}` : Math.floor(passed / 60)}:${pad(passed % 60)}`,
        share: Math.min(1, passed / 60 / on.minutes),
        early: passed < on.minutes * 60,
        over: minutes > on.minutes,
        since: short(since),
        text: minutes > on.minutes ? _t("%s min over", minutes - on.minutes) : _t("Back at %s", backAt(since, on.minutes)),
    };
}
