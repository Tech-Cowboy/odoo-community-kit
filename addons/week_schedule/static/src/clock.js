// One clock for typing, checking and showing: the company's. The server says which one that is, see _zone in models/schedule.py. Whoever sits
// somewhere else reads so on the page.
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { DateTimeField, dateTimeField } from "@web/views/fields/datetime/datetime_field";
import { formatDateTime } from "@web/views/fields/formatters";

const { DateTime, Settings } = luxon;
export const place = (zone) => zone.split("/").at(-1).replaceAll("_", " ");

export const nowAt = (zone) => DateTime.now().setZone(zone);
export const momentAt = (zone, value) => deserializeDateTime(value, { tz: zone });
/** The place of the company's clock, if the clock of this computer shows another time. */
export const elsewhere = (zone, moment = DateTime.now()) => (moment.setZone(zone).offset === moment.toLocal().offset ? "" : place(zone));

export function clockNote(zone, moment) {
    const there = elsewhere(zone, moment);
    return there && _t("Times go by the clock of the company: %(there)s. This device is set to %(here)s.", { there, here: place(Settings.defaultZone.name) });
}

/** The manager hears about it first, and may still decide so. */
export function askAnyway(open, words) {
    return new Promise((resolve) => open(ConfirmationDialog, {
        title: _t("Do it anyway?"), body: words.join("\n"), confirmLabel: _t("Do it anyway"), cancelLabel: _t("Leave it as it was"),
        confirm: () => resolve(true), cancel: () => resolve(false),
    }, { onClose: () => resolve(false) }));
}

/** A date and time in a form or a list, by the same clock. It needs the field "clock". */
export class ClockField extends DateTimeField {
    get zone() {
        return this.props.record.data.clock || undefined;
    }
    getRecordValue() {
        const value = super.getRecordValue();
        return value && this.zone ? value.setZone(this.zone) : value;
    }
    getPickerProps() {
        return { ...super.getPickerProps(), ...(this.zone && { tz: this.zone }) };
    }
    getFormattedValue(index, numeric) {
        const value = this.values[index];
        if (!value || !this.zone) {
            return super.getFormattedValue(index, numeric);
        }
        const there = elsewhere(this.zone, value);
        return formatDateTime(value, { tz: this.zone, showSeconds: false, showTime: true, numeric }) + (there && ` (${there})`);
    }
}
registry.category("fields").add("week_clock", { ...dateTimeField, component: ClockField, fieldDependencies: [{ name: "clock", type: "char", readonly: true }] });
