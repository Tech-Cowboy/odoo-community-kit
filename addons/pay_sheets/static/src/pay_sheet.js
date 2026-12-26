import { Component, proxy, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { DayDialog } from "./day_dialog";
import { asClock } from "./utils";

const FEW = 6; // things to look at that are shown before "Show all"

// Everybody's hours for one pay period, day by day, and above it what to look at first. Everything it shows comes from pay.sheet._compute_sheet.
export class PaySheetField extends Component {
    static template = "pay_sheets.PaySheetField";
    props = useProps({ ...standardFieldProps });

    setup() {
        this.action = useService("action");
        this.addDialog = useOwnedDialogs();
        this.orm = useService("orm");
        this.ui = useService("ui");
        this.state = proxy({ all: false, busy: false });
        this.asClock = asClock;
        this.isSystem = user.isSystem;
    }

    get sheet() {
        return this.props.record.data[this.props.name];
    }
    get issues() {
        return this.state.all ? this.sheet.issues : this.sheet.issues.slice(0, FEW);
    }
    /** The days in weeks, so that it is easy to see where overtime comes from. */
    get weeks() {
        const weeks = [];
        for (const iso of this.sheet.days) {
            const date = luxon.DateTime.fromISO(iso);
            if (!weeks.length || date.weekday === this.sheet.week_start) {
                weeks.push({ key: iso, name: _t("Week of %s", date.minus({ days: (date.weekday - this.sheet.week_start + 7) % 7 }).toFormat("LLL d")), days: [] });
            }
            const column = ((date.weekday - this.sheet.week_start + 7) % 7) + 1; // on a phone every week is a line of seven
            weeks.at(-1).days.push({ iso, column, name: date.toFormat("ccc"), number: date.toFormat("d"), weekend: date.weekday > 5, today: iso === this.sheet.today });
        }
        return weeks;
    }
    get sums() {
        const sums = [0, 0, 0, 0];
        this.sheet.people.forEach((person) => person.total.forEach((minutes, number) => (sums[number] += minutes)));
        return sums;
    }
    get hasDouble() {
        return this.sums[2] > 0;
    }

    /** One day of one person: what stands in the cell and how it looks. */
    cell(person, day) {
        const [regular, overtime, double, off] = person.days[day.iso] || [0, 0, 0, 0];
        const worked = regular + overtime + double;
        const issues = this.sheet.issues.filter((issue) => issue.employee === person.id && issue.date === day.iso);
        const must = issues.some((issue) => issue.must);
        const parts = [
            worked && _t("%s worked", asClock(worked)),
            overtime && _t("%s of it overtime", asClock(overtime)),
            double && _t("%s of it double time", asClock(double)),
            off && _t("%s time off", asClock(off)),
            ...issues.map((issue) => issue.text),
        ];
        return {
            main: worked ? asClock(worked) : must ? "?" : off ? asClock(off) : "",
            small: double ? `+${asClock(overtime + double)}` : overtime ? `+${asClock(overtime)}` : worked && off ? _t("%s off", asClock(off)) : !worked && off ? _t("off") : "",
            title: parts.filter(Boolean).join(", ") || _t("Nothing"),
            classes: { o_overtime: overtime && !double, o_double: double, o_off: off && !worked, o_must: must, o_maybe: issues.length && !must, o_weekend: day.weekend, o_today: day.today },
        };
    }
    week(person, week) {
        return week.days.reduce((sum, day) => sum + (person.days[day.iso] || [0, 0, 0]).slice(0, 3).reduce((one, other) => one + other, 0), 0);
    }

    // ---- doing something ------------------------------------------------------------------------------------------------------------------

    openDay(employee, day) {
        this.addDialog(DayDialog, { sheet: this.props.record.resId, employee, day, isOpen: this.sheet.open, zone: this.sheet.tz, onSaved: () => this.props.record.load() });
    }
    async call(method, args = []) {
        this.state.busy = true;
        try {
            await this.orm.call("pay.sheet", method, [[this.props.record.resId], ...args]);
            await this.props.record.load();
        } finally {
            this.state.busy = false;
        }
    }
    openSettings() {
        this.action.doAction("pay_sheets.action_settings");
    }
}

registry.category("fields").add("pay_sheet", { component: PaySheetField, supportedTypes: ["json"] });
