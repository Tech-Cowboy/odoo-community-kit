import { Component, onMounted, onPatched, signal, t, useProps } from "@odoo/owl";
import { getStartOfLocalWeek } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { ActionHelper } from "@web/views/action_helper";
import { useDragBars } from "./timebar_drag";

const { DateTime } = luxon;
const WEEKEND = new Set([6, 7]);
// Times as short as they are written: 9–5, 4:30–7.
const short = (moment) => moment.toFormat(moment.minute ? "h:mm" : "h");

export class TimebarRenderer extends Component {
    static template = "web_timebar.TimebarRenderer";
    static components = { ActionHelper };
    // Height of a bar with the space below it, and what a column needs at least, in pixels.
    static LINE = 28;
    static NARROW = { day: 46, week: 116, month: 32, quarter: 64, year: 68 };
    // On a phone names stand above their bars, which are high enough for a thumb, and a day or a week fits the screen.
    static SMALL = { line: 44, top: 27, narrow: { day: 25, week: 52, month: 32, quarter: 40, year: 44 } };

    props = useProps({
        model: t.object(), archInfo: t.object(), canCreate: t.boolean(), canEdit: t.boolean(), onChange: t.function(), onCreate: t.function(),
        onExtra: t.function(), onOpen: t.function(), onZoom: t.function(), noContentHelp: t.string().optional(),
    });
    root = signal.ref();

    setup() {
        this.ui = useService("ui");
        this.drag = useDragBars(this);
        onMounted(() => this.scrollToNow());
        onPatched(() => {
            const { start, scale } = this.shown;
            if (this.seen !== `${scale}${start}`) {
                this.scrollToNow();
            }
        });
    }

    // Where there is not room for all columns, the present is in view.
    scrollToNow() {
        const { start, scale } = this.shown;
        this.seen = `${scale}${start}`;
        const box = this.root();
        const now = this.place(DateTime.now(), DateTime.now().plus({ minutes: 1 }));
        if (box && box.scrollWidth > box.clientWidth) {
            const names = box.querySelector(".o_timebar_corner").offsetWidth;
            box.scrollLeft = now ? this.way * (((box.scrollWidth - names) * now.left) / 100 - (this.ui.isSmall ? 0 : box.clientWidth / 3)) : 0;
        }
    }

    get shown() {
        return this.props.model.shown;
    }
    // Later is on the right, or on the left where people read from right to left. "left" in here is the side where the days begin.
    get way() {
        return localization.direction === "rtl" ? -1 : 1;
    }
    get scale() {
        return this.shown.scale;
    }
    get line() {
        return this.ui.isSmall ? this.constructor.SMALL.line : this.constructor.LINE;
    }
    get top() {
        return this.ui.isSmall ? this.constructor.SMALL.top : 4;
    }

    // ---- columns -------------------------------------------------------------------------------------------------------------------------

    // The day view leaves out the hours of the night in which nothing is.
    get hours() {
        const { start, stop } = this.shown;
        let [from, until] = [6, 20];
        for (const record of this.props.model.records) {
            if (record.start < stop && record.stop > start) {
                from = Math.min(from, record.start < start ? 24 : record.start.hour);
                until = Math.max(until, record.stop >= stop ? 0 : record.stop.hour + (record.stop.minute ? 1 : 0));
            }
        }
        return { from, until };
    }
    get columns() {
        const { start, stop, scale } = this.shown;
        const now = DateTime.now();
        const columns = [];
        const add = (from, until, label, sub, group) => columns.push({
            start: from, stop: until, label, sub, group,
            isNow: from <= now && now < until,
            isWeekend: ["week", "month"].includes(scale) && WEEKEND.has(from.weekday),
            isSlim: Boolean(this.weights) && until <= now,
        });
        if (scale === "day") {
            const { from, until } = this.hours;
            for (let hour = from; hour < until; hour++) {
                const at = start.set({ hour });
                add(at, at.plus({ hours: 1 }), this.ui.isSmall ? at.toFormat("ha").toLowerCase().slice(0, -1) : at.toFormat("h a"), "", "");
            }
        } else if (scale === "week" || scale === "month") {
            for (let day = start; day < stop; day = day.plus({ days: 1 })) {
                add(day, day.plus({ days: 1 }), day.toFormat("d"), scale === "week" ? day.toFormat(this.ui.isSmall || (this.weights && day.plus({ days: 1 }) <= now) ? "ccc" : "cccc") : day.toFormat("ccccc"), day.toFormat("LLLL yyyy"));
            }
        } else if (scale === "quarter") {
            const first = getStartOfLocalWeek(start);
            for (let week = first; week < stop; week = week.plus({ weeks: 1 })) {
                const from = DateTime.max(week, start);
                const until = DateTime.min(week.plus({ weeks: 1 }), stop);
                add(from, until, from.toFormat("d"), "", from.toFormat("LLLL yyyy"));
            }
        } else {
            for (let month = start; month < stop; month = month.plus({ months: 1 })) {
                add(month, month.plus({ months: 1 }), month.toFormat("LLL"), "", month.toFormat("yyyy"));
            }
        }
        for (const column of columns) {
            Object.assign(column, this.place(column.start, column.stop));
        }
        return columns;
    }
    // The line above the columns: months or the year.
    get spans() {
        const spans = [];
        for (const { group, left, width } of this.columns) {
            if (group && spans.at(-1)?.name === group) {
                spans.at(-1).width += width;
            } else if (group) {
                spans.push({ name: group, left, width });
            }
        }
        return ["month", "week"].includes(this.scale) && spans.length < 2 ? [] : spans;
    }
    get width() {
        const count = this.weights?.reduce((sum, weight) => sum + weight, 0) || this.columns.length;
        return count * (this.ui.isSmall ? this.constructor.SMALL.narrow : this.constructor.NARROW)[this.scale];
    }

    // ---- where something is, in percent ----------------------------------------------------------------------------------------------------

    // How wide each day is, next to the others. Nothing: all the same.
    get weights() {
        return null;
    }
    percent(units) {
        const { weights } = this;
        if (!weights) {
            return (units / this.size) * 100;
        }
        const all = weights.reduce((sum, weight) => sum + weight, 0);
        return (weights.reduce((sum, weight, day) => sum + weight * Math.min(1, Math.max(0, units - day)), 0) / all) * 100;
    }
    // The other way round, also for places before the first day and after the last one.
    unitsAt(percent) {
        const { weights } = this;
        if (!weights) {
            return (percent / 100) * this.size;
        }
        let left = (percent / 100) * weights.reduce((sum, weight) => sum + weight, 0);
        for (const [day, weight] of weights.entries()) {
            if (left < weight || day === weights.length - 1) {
                return day + left / weight;
            }
            left -= weight;
        }
    }
    // Days since the first one shown, or hours of the day; in all scales but the day a bar fills its days.
    units(moment, late) {
        const { start, scale } = this.shown;
        if (scale === "day") {
            const { from, until } = this.hours;
            const hour = moment < start ? 0 : moment >= this.shown.stop ? 24 : moment.hour + moment.minute / 60;
            return Math.min(until, Math.max(from, hour)) - from;
        }
        const day = late ? moment.minus({ milliseconds: 1 }).startOf("day").plus({ days: 1 }) : moment.startOf("day");
        return Math.round(day.diff(start, "days").days);
    }
    get size() {
        const { start, stop, scale } = this.shown;
        return scale === "day" ? this.hours.until - this.hours.from : Math.round(stop.diff(start, "days").days);
    }
    place(start, stop) {
        if (start >= this.shown.stop || (stop <= this.shown.start && start < this.shown.start)) {
            return null;
        }
        const least = this.scale === "day" ? 0.4 : 1; // so that something short can still be pressed
        const from = Math.min(Math.max(0, this.units(start)), this.size - least);
        const until = Math.max(Math.min(this.size, this.units(stop, true)), from + least);
        const left = this.percent(from);
        return { left, width: this.percent(until) - left };
    }
    // How far something moves when it is dragged by a share of the width, in steps that make sense for the scale. A bar goes to the day
    // under the pointer, which was at "grip" (in percent) when the drag began. An end of a bar goes to the edge that is nearest.
    steps(moment, share, { grip, late } = {}) {
        if (this.scale === "day") {
            return { minutes: Math.round(share * this.size * 4) * 15 };
        }
        if (!this.weights) {
            return { days: Math.round(share * this.size) };
        }
        if (grip !== undefined) {
            return { days: Math.floor(this.unitsAt(grip + share * 100)) - Math.floor(this.unitsAt(grip)) };
        }
        const units = this.units(moment, late);
        return { days: Math.round(this.unitsAt(this.percent(units) + share * 100) - units) };
    }

    // ---- rows ------------------------------------------------------------------------------------------------------------------------------

    get rows() {
        const { archInfo, canEdit } = this.props;
        const box = this.root()?.clientWidth || window.innerWidth;
        const lane = Math.max(this.width, box - (this.ui.isSmall ? 0 : 224));
        this.lane = lane;
        const beside = !archInfo.times && ["month", "quarter", "year"].includes(this.scale);
        return this.props.model.rows.map((row) => {
            const bars = [];
            const lines = [];
            if (row.isGroup) {
                bars.push(...this.summary(row));
            } else {
                const placed = row.records.map((record) => ({ record, at: this.place(record.start, record.stop) })).filter(({ at }) => at);
                placed.sort((a, b) => a.at.left - b.at.left || a.record.start - b.record.start || b.at.width - a.at.width);
                for (const { record, at } of placed) {
                    let [from, until] = [at.left, at.left + at.width];
                    // A name that does not fit into its bar stands beside it, and the next bar leaves room for it.
                    const needs = ((Math.min(190, 18 + record.name.length * 6.6)) / lane) * 100;
                    const side = !beside || needs <= at.width ? "" : until + needs <= 100 ? "after" : "before";
                    if (side) {
                        [from, until] = side === "after" ? [from, until + needs] : [from - needs, until];
                    }
                    let line = lines.findIndex((taken) => taken.every(([left, right]) => right <= from + 0.01 || left >= until - 0.01));
                    if (line < 0) {
                        line = lines.push([]) - 1;
                    }
                    lines[line].push([from, until]);
                    bars.push({ ...this.bar(record, row, at, line, canEdit, archInfo), side, needs: `${Math.round((needs * lane) / 100) - 4}px` });
                }
            }
            row.elsewhere && lines.push([[0, 100]]);
            const extras = row.extras.map((extra) => ({ extra, at: this.place(extra.start, extra.stop) })).filter(({ at }) => at);
            // Each goes right below the bars of its own days, not below the longest day of the row.
            const first = lines.length || this.ui.isSmall ? this.top : 9;
            let end = this.top + lines.length * this.line;
            const drawn = [];
            for (const each of extras) {
                const [from, until] = [each.at.left + 0.01, each.at.left + each.at.width - 0.01];
                const above = lines.findLastIndex((taken) => taken.some(([left, right]) => left < until && right > from)) + 1;
                let top = first + above * this.line;
                for (const other of drawn) {
                    if (other.left < until && other.right > from) {
                        top = Math.max(top, other.top + 20);
                    }
                }
                drawn.push({ left: from, right: until, top });
                end = Math.max(end, top + 20);
                each.isOver = each.extra.over ?? each.extra.stop < DateTime.now();
                each.style = `inset-inline-start:${each.at.left}%;width:calc(${each.at.width}% - 4px);top:${top}px`;
                each.fits = (each.at.width * lane) / 100 > 70;
            }
            const height = row.isGroup ? 30 : Math.max(36, end + 4);
            const off = row.unavailable.map((time) => ({ ...time, at: this.place(time.start, time.stop) })).filter(({ at }) => at);
            return { ...row, row, bars, height, off, extras };
        });
    }
    bar(record, row, at, line, canEdit, archInfo) {
        const { start, stop } = this.shown;
        const before = record.start < start;
        const after = record.stop > stop;
        const classes = [`o_timebar_color_${record.color}`, ...record.looks.map((look) => `o_look_${look}`)];
        before && classes.push("o_before");
        after && classes.push("o_after");
        const { model } = this.props;
        const canResize = canEdit && archInfo.resizeScales.includes(this.scale) && !this.ui.isSmall;
        return {
            record, key: `${row.id}|${record.id}`,
            classes: classes.join(" "),
            style: `inset-inline-start:${at.left}%;width:calc(${at.width}% - 4px);top:${this.top + line * this.line}px`,
            time: this.timeOf(record, at),
            name: this.nameOf(record, at),
            canStart: canResize && !before && model.canChange(archInfo.start), // also to give it one
            canStop: canResize && !after && model.canChange(archInfo.stop) && Boolean(record.values[archInfo.stop]),
        };
    }
    timeOf(record, at) {
        if (!this.props.archInfo.times || ["quarter", "year"].includes(this.scale)) {
            return "";
        }
        // A day of a month has room for "9–2" and "7–10"; longer ones say when it starts.
        const from = short(record.start);
        const full = from + "–" + (record.open ? "" : short(record.stop));
        return this.scale === "month" && full.length * 6 > (at.width * this.lane) / 100 - 15 ? from : full;
    }
    nameOf(record, at) {
        return this.scale === "month" && this.props.archInfo.times && at.width < 4 ? "" : record.name;
    }
    // "Mar 2 – May 29, 2026", for a row that has no bar in the part that is shown.
    whenOf({ start, stop }) {
        const day = (moment, year = true) => moment.toFormat(year ? "LLL d, yyyy" : "LLL d");
        const last = stop?.minus({ milliseconds: 1 });
        if (!start || !last) {
            return start ? _t("From %s", day(start)) : _t("Until %s", day(last));
        }
        return start.hasSame(last, "day") ? day(last) : `${day(start, !start.hasSame(last, "year"))} – ${day(last)}`;
    }
    // A group shows when something is on in it, as one thin line.
    summary(row) {
        const times = row.records.map((record) => this.place(record.start, record.stop)).filter(Boolean).sort((a, b) => a.left - b.left);
        const joined = [];
        for (const { left, width } of times) {
            const last = joined.at(-1);
            if (last && left <= last.left + last.width + 0.01) {
                last.width = Math.max(last.width, left + width - last.left);
            } else {
                joined.push({ left, width });
            }
        }
        return joined.map(({ left, width }, place) => ({ key: `${row.id}|${place}`, isSummary: true, style: `inset-inline-start:${left}%;width:${width}%` }));
    }
    get now() {
        const now = DateTime.now();
        const { start, stop, scale } = this.shown;
        if (now < start || now >= stop) {
            return null;
        }
        if (scale === "day") {
            const { from, until } = this.hours;
            const hour = now.hour + now.minute / 60;
            return hour < from || hour > until ? null : ((hour - from) / this.size) * 100;
        }
        return this.percent(now.diff(start, "days").days);
    }
    get title() {
        const { fields } = this.props.model;
        return this.shown.groupBy.map((name) => (name === "id" ? this.props.archInfo.title || _t("Name") : ["hr.employee", "res.users"].includes(fields[name].relation) ? _t("Person") : fields[name].string)).join(" › ");
    }
    format(number) {
        const { total } = this.props.archInfo;
        const rounded = Math.round(number * 10) / 10;
        return rounded ? `${rounded}${total === "hours" ? "\u00a0h" : ""}` : "";
    }
    // Sums under the columns. For hours every person counts, not what nobody has yet.
    get totals() {
        const { model, archInfo } = this.props;
        if (!archInfo.total) {
            return [];
        }
        const rows = model.rows.filter((row) => !row.isGroup && (archInfo.total !== "hours" || row.keys.at(-1) !== false));
        const sums = this.columns.map(({ start, stop, left, width }) => {
            const records = archInfo.total === "hours" ? rows.flatMap((row) => row.records) : model.records;
            return { left, width, sum: model.totalOf(records, start, stop) };
        });
        const most = Math.max(...sums.map(({ sum }) => sum), 1);
        return sums.map((each) => ({ ...each, height: (each.sum / most) * 100, text: this.format(each.sum) }));
    }
    // The button below the rows, for those that are left out because nothing is in them.
    get moreText() {
        const { all, quiet } = this.props.model;
        return all ? _t("Show less") : _t("Show %s more", quiet.length);
    }
    get isEmpty() {
        return !this.props.model.records.length && !this.props.model.rows.length;
    }
    isDragging() {
        return this.drag.isDragging();
    }
    open(ev, bar) {
        if (!this.isDragging()) {
            this.props.onOpen(ev.currentTarget, bar.record);
        }
    }
}
