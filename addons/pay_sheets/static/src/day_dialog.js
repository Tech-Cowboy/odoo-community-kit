import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { asClock } from "./utils";

const { DateTime } = luxon;

// One day of one person: when they came and went. A manager puts it right here, no matter into how many pieces Odoo has cut it.
export class DayDialog extends Component {
    static template = "pay_sheets.DayDialog";
    static components = { Dialog };
    props = useProps({ sheet: t.number(), employee: t.number(), day: t.string(), isOpen: t.boolean(), zone: t.string(), onSaved: t.function(), close: t.function() });

    setup() {
        this.orm = useService("orm");
        this.asClock = asClock;
        this.state = proxy({ day: null, rows: [], busy: false });
        onWillStart(() => this.load());
    }
    async load() {
        const day = await this.orm.call("pay.sheet", "day", [[this.props.sheet], this.props.employee, this.props.day]);
        this.state.rows = day.stretches.map((one) => ({ ...one, was: `${one.start} ${one.stop} ${one.pause}` }));
        this.state.day = day;
        if (!this.state.rows.length && this.props.isOpen && !day.off.length) {
            this.add();
        }
    }

    get rows() {
        return this.state.rows.filter((row) => !row.gone);
    }
    get changed() {
        return this.state.rows.filter((row) => (row.gone ? row.ids.length : `${row.start} ${row.stop} ${row.pause}` !== row.was));
    }
    /** When they came and left with the times as they stand in the boxes, each as [the moment, whether that clock time comes twice]. Like on
     *  the server: what nobody touched stays what it was. When the clocks go back, the same hour comes twice, and typed anew it is the first. */
    moments(row) {
        const reads = (moment) => moment.toFormat("yyyy-MM-dd HH:mm");
        return [[row.start, 0, row.came], [row.stop, this.isNextDay(row) ? 1 : 0, row.went]].map(([clock, days, was]) => {
            const typed = DateTime.fromISO(`${this.props.day}T${clock}`, { zone: this.props.zone }).plus({ days }).getPossibleOffsets();
            const before = was && DateTime.fromISO(was, { zone: "utc" }).setZone(this.props.zone);
            return before && reads(before) === reads(typed[0]) ? [before, false] : [typed[0], typed.length > 1];
        });
    }
    length(row) {
        if (!row.start || !row.stop) {
            return "";
        }
        const [[came], [left]] = this.moments(row);
        return asClock(Math.max(left.diff(came, "minutes").minutes - (Number(row.pause) || 0), 0));
    }
    isTwice(row) {
        return row.start && row.stop && this.moments(row).some(([, twice]) => twice);
    }
    isNextDay(row) {
        return row.start && row.stop && row.stop <= row.start;
    }

    add() {
        this.state.rows.push({ ids: [], start: "", stop: "", pause: 0, points: [], was: "  0" });
    }
    async save() {
        const stretches = this.changed.map(({ ids, start, stop, pause, gone }) => ({ ids, start, stop, pause: Number(pause) || 0, gone: Boolean(gone) }));
        await this.send("save_day", [this.props.employee, this.props.day, stretches]);
    }
    async settle(row) {
        await this.send("settle", [row.ids, row.seen]);
    }
    async send(method, args) {
        this.state.busy = true;
        try {
            await this.orm.call("pay.sheet", method, [[this.props.sheet], ...args]);
            this.props.close();
            await this.props.onSaved();
        } finally {
            this.state.busy = false;
        }
    }
}
