import { browser } from "@web/core/browser/browser";
import { deserializeDate, deserializeDateTime, getEndOfLocalWeek, getStartOfLocalWeek, serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { user } from "@web/core/user";
import { KeepLast } from "@web/core/utils/concurrency";
import { Model } from "@web/model/model";

const { DateTime } = luxon;

export const SCALES = {
    day: { description: _t("Day"), step: { days: 1 }, unit: "hour" },
    week: { description: _t("Week"), step: { weeks: 1 }, unit: "day" },
    month: { description: _t("Month"), step: { months: 1 }, unit: "day" },
    quarter: { description: _t("Quarter"), step: { months: 3 }, unit: "week" },
    year: { description: _t("Year"), step: { years: 1 }, unit: "month" },
};
const hours = (start, stop) => Math.max(0, stop.diff(start, "hours").hours);

export class TimebarModel extends Model {
    static services = ["notification", "ui"];

    setup({ archInfo, fields, resModel, context, state }, { notification, ui }) {
        Object.assign(this, { archInfo, fields, resModel, notification, ui });
        this.keepLast = new KeepLast();
        this.key = `timeline,${this.env.config.viewId || resModel}`;
        const kept = browser.localStorage.getItem(this.key);
        this.scale = state?.scale || (archInfo.scales.includes(kept) ? kept : this.ui.isSmall && archInfo.scales.includes("day") ? "day" : archInfo.defaultScale);
        this.date = state?.date ? DateTime.fromISO(state.date) : context.initial_date ? deserializeDateTime(context.initial_date) : DateTime.now();
        this.folded = new Set(state?.folded || []);
        this.all = Boolean(state?.all);
        this.search = {};
        this.rows = [];
        this.records = [];
    }

    get state() {
        return { scale: this.scale, date: this.date.toISODate(), folded: [...this.folded], all: this.all };
    }

    // ---- what is looked at -------------------------------------------------------------------------------------------------------

    rangeOf(scale, date) {
        if (scale === "week") {
            return { start: getStartOfLocalWeek(date), stop: getEndOfLocalWeek(date).plus({ milliseconds: 1 }).startOf("day") };
        }
        const start = date.startOf(scale);
        return { start, stop: start.plus(SCALES[scale].step) };
    }

    async show(change) {
        Object.assign(this, change);
        browser.localStorage.setItem(this.key, this.scale);
        await this.load();
        this.notify();
    }
    go(direction) {
        return this.show({ date: direction ? this.date.plus({ [Object.keys(SCALES[this.scale].step)[0]]: Object.values(SCALES[this.scale].step)[0] * direction }) : DateTime.now() });
    }

    get groupBy() {
        const chosen = (this.search.groupBy || []).map((name) => name.split(":")[0]).filter((name) => this.canGroupBy(name));
        return (chosen.length ? chosen : this.archInfo.defaultGroupBy).slice(0, 2);
    }
    canGroupBy(name) {
        return ["many2one", "many2many", "selection", "char"].includes(this.fields[name]?.type);
    }

    get domain() {
        const { start, stop } = this.archInfo;
        const at = (name, moment, late) => (this.fields[name].type === "date" ? serializeDate(late ? moment.minus({ milliseconds: 1 }) : moment) : serializeDateTime(moment));
        const from = [stop, this.fields[stop].type === "date" ? ">=" : ">", at(stop, this.range.start)];
        const until = [start, this.fields[start].type === "date" ? "<=" : "<", at(start, this.range.stop, true)];
        return [
            ...(this.search.domain || []),
            // both are known, only the end, or only the start
            "|", "|", "&", from, until,
            "&", "&", [start, "=", false], from, [stop, this.fields[stop].type === "date" ? "<=" : "<", at(stop, this.range.stop, true)],
            "&", "&", [stop, "=", false], until, [start, ">=", at(start, this.range.start)],
        ];
    }

    get specification() {
        const inner = { many2one: { fields: { display_name: {} } }, many2many: { fields: { display_name: {} } }, one2many: { fields: { display_name: {} } } };
        return Object.fromEntries(this.archInfo.fieldNames.map((name) => [name, inner[this.fields[name].type] || {}]));
    }

    async load(search = {}) {
        this.search = { ...this.search, ...search };
        this.range = this.rangeOf(this.scale, this.date);
        const groupBy = this.groupBy;
        const { start, stop } = this.range;
        const data = await this.keepLast.add(this.fetch(groupBy, serializeDateTime(start), serializeDateTime(stop)));
        this.shown = { groupBy, start, stop, scale: this.scale };
        this.take(data);
    }
    fetch(groupBy, start, stop) {
        return this.orm.call(this.resModel, "timebar_read", [this.domain, groupBy, this.specification, start, stop], {
            context: this.search.context,
            empty_rows: this.archInfo.emptyRows,
            ends: [this.archInfo.start, this.archInfo.stop],
            search: this.search.domain || [],
            unavailable: this.archInfo.unavailable,
        });
    }

    hasData() {
        return this.records.length > 0;
    }

    // ---- records and rows --------------------------------------------------------------------------------------------------------

    take({ records, groups, unavailable, extras, count }) {
        this.shown.count = count;
        this.groups = groups.map((known) => new Map(known.map((group, place) => [String(group.id), { ...group, place }])));
        this.records = records.map((values) => this.makeRecord(values));
        const span = (values) => ({ ...values, start: deserializeDateTime(values.start), stop: deserializeDateTime(values.stop) });
        this.unavailable = Object.fromEntries(Object.entries(unavailable).map(([key, times]) => [key, times.map(span)]));
        this.extras = extras.map(span);
        this.rows = this.makeRows();
    }

    moment(name, value, late) {
        if (!value) {
            return null;
        }
        return this.fields[name].type === "date" ? deserializeDate(value).plus({ days: late ? 1 : 0 }) : deserializeDateTime(value);
    }
    makeRecord(values) {
        const { archInfo } = this;
        let start = this.moment(archInfo.start, values[archInfo.start]);
        let stop = this.moment(archInfo.stop, values[archInfo.stop], true);
        const open = !stop;
        if (!stop) {
            stop = start < DateTime.now() ? DateTime.now() : start.plus({ hours: 1 });
        }
        start ||= stop.minus({ milliseconds: 1 }).startOf("day");
        stop = DateTime.max(start, stop);
        const context = { ...this.plain(values), uid: user.userId, now: serializeDateTime(DateTime.now()), today: serializeDate(DateTime.now()) };
        const looks = archInfo.decorations.filter(({ when }) => evaluateBooleanExpr(when, context)).map(({ look }) => look);
        return {
            id: values.id, values, start, stop, open, looks,
            name: this.labelOf(values),
            color: this.colorOf(values[archInfo.color]),
            progress: archInfo.progress ? Math.min(100, Math.max(0, values[archInfo.progress] * (this.fields[archInfo.progress].type === "float" ? 100 : 1))) : 0,
        };
    }
    plain(values) {
        const one = (value) => (Array.isArray(value) ? value.map((each) => each.id ?? each) : value && typeof value === "object" ? value.id : value);
        return Object.fromEntries(Object.entries(values).map(([name, value]) => [name, one(value)]));
    }
    labelOf(values) {
        const value = values[this.archInfo.label];
        if (typeof value === "number") {
            return value >= 0.05 ? Math.round(value * 10) / 10 + "\u00a0h" : ""; // nothing yet for whoever is still here
        }
        return (value && typeof value === "object" ? value.display_name : value) || values.display_name || "";
    }
    colorOf(value) {
        const number = Array.isArray(value) ? value[0]?.id : value && typeof value === "object" ? value.id : value;
        if (typeof number === "string") {
            // The same word has the same color everywhere: "Repair" is never blue on one page and green on the next.
            const values = (this.fields[this.archInfo.color].selection || []).map(([key]) => key);
            const place = values.length ? values.indexOf(number) : [...number.trim().toLowerCase()].reduce((sum, letter) => (sum * 31 + letter.charCodeAt()) % 9973, 7);
            return (Math.max(0, place) % 11) + 1;
        }
        return number ? ((number - 1) % 11) + 1 : 0;
    }

    makeRows() {
        const [first, second] = this.groups;
        this.quiet = []; // groups that can do without a row, because nothing is in them
        if (!first) {
            return [this.finish({ id: "all", keys: [], level: 0, name: _t("All"), records: this.records })];
        }
        const inRows = new Map();
        for (const record of this.records) {
            for (const key of record.values.__keys[0]) {
                for (const other of second ? record.values.__keys[1] : [null]) {
                    const id = second ? `${key}/${other}` : String(key);
                    inRows.has(id) || inRows.set(id, []);
                    inRows.get(id).push(record);
                }
            }
        }
        const rows = [];
        const has = (group) => Boolean(group.when?.some(Boolean)); // dates already: nothing in its row may overwrite them
        const used = new Set(this.records.flatMap((record) => record.values.__keys[0].map(String)));
        for (const [key, group] of first) {
            const extras = second ? [] : this.extras.filter((extra) => String(extra.key) === key);
            if (group.optional && !extras.length && !used.has(key)) {
                this.quiet.push(group);
                if (!this.all) {
                    continue;
                }
            }
            if (!second) {
                const records = inRows.get(key) || [];
                rows.push(this.finish({ ...group, id: key, keys: [group.id], level: 0, records, extras, closed: group.closed || has(group), elsewhere: this.elsewhere({ ...group, records }) }));
                continue;
            }
            const inside = [];
            for (const [other, sub] of second) {
                const records = inRows.get(`${key}/${other}`);
                records && inside.push(this.finish({ ...sub, id: `${key}/${other}`, keys: [group.id, sub.id], level: 1, records }));
            }
            const records = [...new Set(inside.flatMap((row) => row.records))];
            rows.push(this.finish({ ...group, id: key, keys: [group.id], level: 0, isGroup: true, isFolded: this.folded.has(key), records }));
            this.folded.has(key) || rows.push(...inside);
        }
        return rows;
    }
    // Where each record has a row: when it is, if it has no bar in the part that is shown.
    elsewhere({ when, records }) {
        const [start, stop] = (when || []).map((value, late) => this.moment([this.archInfo.start, this.archInfo.stop][late], value, late));
        return records.length || !(start || stop) ? null : { start, stop, isLater: (start || stop) >= this.shown.stop };
    }
    finish(row) {
        return { extras: [], ...row, unavailable: this.unavailable[row.keys[0]] || [], total: this.totalOf(row.records) };
    }
    toggle(row) {
        this.folded.has(row.id) ? this.folded.delete(row.id) : this.folded.add(row.id);
        this.rows = this.makeRows();
        this.notify();
    }

    toggleAll() {
        this.all = !this.all;
        this.rows = this.makeRows();
        this.notify();
    }

    // How much a record counts for between two moments: hours, one, or its share of a number.
    weight(record, start = this.shown.start, stop = this.shown.stop) {
        const { total } = this.archInfo;
        const share = hours(DateTime.max(start, record.start), DateTime.min(stop, record.stop));
        if (total === "hours") {
            return share;
        }
        if (this.fields[total]) {
            return share && (record.values[total] * share) / hours(record.start, record.stop);
        }
        return share || (record.start >= start && record.start < stop) ? 1 : 0;
    }
    totalOf(records, start, stop) {
        return this.archInfo.total ? records.reduce((sum, record) => sum + this.weight(record, start, stop), 0) : 0;
    }

    // ---- changes -------------------------------------------------------------------------------------------------------------------

    serialize(name, moment, late) {
        return this.fields[name].type === "date" ? serializeDate(late ? moment.minus({ milliseconds: 1 }) : moment) : serializeDateTime(moment);
    }
    canChange(name) {
        return !this.fields[name].readonly;
    }
    get canMoveInTime() {
        return this.canChange(this.archInfo.start) || this.canChange(this.archInfo.stop);
    }
    // Between rows only where the rows are something a record can be given.
    get canMoveRows() {
        return !this.archInfo.fixedRows && this.shown.groupBy.length > 0 && this.shown.groupBy.every((name) => !this.fields[name].readonly);
    }
    // The new values of a record that was dragged, and the names of what has to stay as it is: when one end was pulled, the other one.
    changeOf({ record, kind, start, stop, from, to }) {
        const { archInfo } = this;
        const values = {};
        const had = record.values;
        if (kind !== "stop" && !start.equals(record.start) && (had[archInfo.start] || kind === "start") && this.canChange(archInfo.start)) {
            // A first start is in the morning of that day.
            const first = had[archInfo.start] || this.shown.scale === "day" ? start : start.set({ hour: archInfo.hours.from });
            values[archInfo.start] = this.serialize(archInfo.start, first);
        }
        if (kind !== "start" && !stop.equals(record.stop) && had[archInfo.stop] && this.canChange(archInfo.stop)) {
            values[archInfo.stop] = this.serialize(archInfo.stop, stop, true);
        }
        const ends = [archInfo.start, archInfo.stop].filter((name) => this.canChange(name));
        const keep = ends.some((name) => name in values) ? ends.filter((name) => !(name in values)) : [];
        if (from && to && from.id !== to.id) {
            this.shown.groupBy.forEach((name, level) => {
                const [old, now] = [from.keys[level], to.keys[level]];
                if (old === now || now === undefined) {
                    return;
                }
                values[name] = this.fields[name].type === "many2many" ? [...(old ? [[3, old]] : []), ...(now ? [[4, now]] : [])] : now;
            });
        }
        return { values, keep };
    }
    // Answers with what was there before, for "Undo": only the server knows what somebody else has changed in the meantime.
    change(id, values, more = {}) {
        return this.env.services.orm.call(this.resModel, "timebar_change", [[id], values], { ...more, context: this.search.context });
    }
    // What is there afterwards is up to "send" in the controller. The orm of env, because "Undo" can be pressed on the page after this one.
    write(ids, values) {
        return this.env.services.orm.write(this.resModel, ids, values, { context: this.search.context });
    }
    remove(id) {
        return this.env.services.orm.unlink(this.resModel, [id], { context: this.search.context });
    }
}
