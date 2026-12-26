import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { Group } from "@web/model/relational_model/group";
import { english, inSentence, tidy } from "./tidy";

/**
 * Better names for groups: the columns of a board and the headings of a list.
 *
 *  - days: "Today", "Tomorrow", "Fri, Jan 8"
 *  - without a value: "Nobody yet" for people, "No project" for a project, instead of "None" everywhere
 *
 * Only where Odoo speaks English. In other languages the names stay as Odoo has translated them.
 */
const { DateTime } = luxon;
const PEOPLE = ["res.users", "hr.employee", "hr.employee.public"];
/** An empty one of these is not "nothing": it is No, or 0. */
const NEVER_EMPTY = ["boolean", "integer", "float", "monetary"];

/** "Today", "Tomorrow" or "Yesterday", and otherwise a short date that starts with the day of the week. */
export function dayName(day) {
    const today = DateTime.now().startOf("day");
    const away = Math.round(day.startOf("day").diff(today, "days").days);
    const near = { [-1]: _t("Yesterday"), 0: _t("Today"), 1: _t("Tomorrow") }[away];
    // The year only helps when the day is far away. In December, nobody asks which year January 8 is in.
    const year = Math.abs(away) < 180 ? {} : { year: "numeric" };
    return near || day.toLocaleString({ weekday: "short", month: "short", day: "numeric", ...year });
}

/** The name of the group in which the field has no value. */
export function emptyName({ relation, string, falsy_value_label: own }) {
    if (PEOPLE.includes(relation)) {
        return _t("Nobody yet");
    }
    // Some fields have a word of their own that says more, for example a task without a project is private.
    return own || _t("No %(what)s", { what: inSentence(string) });
}

function isOneDay({ from, to }) {
    return from && to && Math.round(to.diff(from, "days").days) === 1;
}

patch(Group.prototype, {
    setup() {
        super.setup(...arguments);
        if (!tidy || !english) {
            return;
        }
        const field = this.groupByField;
        if (this.range && isOneDay(this.range)) {
            this.displayName = dayName(this.range.from);
        } else if (this.value === false && !NEVER_EMPTY.includes(field.type)) {
            this.displayName = emptyName(field);
        }
    },
});
