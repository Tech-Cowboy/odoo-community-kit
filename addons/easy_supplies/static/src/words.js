import { browser } from "@web/core/browser/browser";
import { deserializeDate, deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { formatFloat } from "@web/core/utils/numbers";
import { parseFloat as parseNumber } from "@web/views/fields/parsers";

const { DateTime } = luxon;
const PARTS = { "¼": 0.25, "½": 0.5, "¾": 0.75 };

export const names = (people) => people.join(", ");

// Priya: “I took the last one”. Or, without a note: Priya, 2 hours ago.
export const said = (report) => (report.note ? `${names(report.who)}: “${report.note}”` : `${names(report.who)}, ${since(report.when)}`);

// "today", "tomorrow", "Tue, Jan 5", and with the year only when it is far away
export function dayOf(value) {
    const day = typeof value === "string" ? deserializeDate(value) : value;
    const days = Math.round(day.startOf("day").diff(DateTime.now().startOf("day"), "days").days);
    const near = { [-1]: _t("yesterday"), 0: _t("today"), 1: _t("tomorrow") }[days];
    return near ? String(near) : day.toFormat(Math.abs(days) < 300 ? "ccc, LLL d" : "LLL d, yyyy");
}

// "just now", "20 minutes ago", "Dec 20"
export function since(value) {
    const moment = deserializeDateTime(value);
    const minutes = DateTime.now().diff(moment, "minutes").minutes;
    if (minutes < 1) {
        return String(_t("just now"));
    }
    return minutes < 60 * 24 * 6 ? moment.toRelative() : moment.toFormat("LLL d");
}

// 2, 1½, 0.3
export function nice(number) {
    const rounded = Math.round(number * 100) / 100;
    const whole = Math.floor(rounded);
    const part = Object.keys(PARTS).find((sign) => Math.abs(PARTS[sign] - (rounded - whole)) < 0.001);
    return part ? `${whole || ""}${part}` : String(rounded);
}

// What people type: "2", "2.5", "2,5", "2½", "1,234.50". Odoo's own reader of numbers does it, and this adds the halves. Nothing sensible is null.
export function read(text) {
    const clean = text.trim();
    const part = PARTS[clean.slice(-1)] || 0;
    const whole = part ? clean.slice(0, -1).trim() : clean;
    if (!whole && !part) {
        return null;
    }
    try {
        const number = (whole ? parseNumber(whole) : 0) + part;
        return number >= 0 && number < 1e6 ? number : null;
    } catch {
        return null; // letters, for example
    }
}

// Without https a browser doesn't hand out its clipboard. Then the text goes the old way: select it, and copy what is selected.
export async function copyText(text) {
    if (browser.navigator.clipboard) {
        return browser.navigator.clipboard.writeText(text).then(() => true, () => false);
    }
    const field = Object.assign(document.createElement("textarea"), { value: text });
    document.body.append(field);
    field.select();
    const copied = document.execCommand("copy");
    field.remove();
    return copied;
}

export const amount = (number, thing) => `${number < 1000 ? nice(number) : formatFloat(number, { trailingZeros: false })} ${number > 0 && number <= 1 ? thing.unit : thing.units}`;
export const photo = (supply) => `/web/image/product.product/${supply.id}/image_256?unique=${supply.version}`;
