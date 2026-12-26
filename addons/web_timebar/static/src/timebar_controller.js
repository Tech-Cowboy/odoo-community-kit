import { Component, proxy, signal, status, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DateTimePickerPopover } from "@web/core/datetime/datetime_picker_popover";
import { getLocalYearAndWeek } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { usePopover } from "@web/core/popover/popover_hook";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { useModel } from "@web/model/model";
import { useSetupAction } from "@web/search/action_hook";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { Layout } from "@web/search/layout";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { standardViewProps } from "@web/views/standard_view_props";
import { ViewScaleSelector } from "@web/views/view_components/view_scale_selector";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";
import { useSend } from "./timebar_utils";
import { SCALES } from "./timebar_model";
import { TimebarPopover } from "./timebar_popover";

export class TimebarController extends Component {
    static template = "web_timebar.TimebarController";
    static components = { CogMenu, Layout, SearchBar, ViewScaleSelector };
    static Popover = TimebarPopover;
    // Names of templates with own buttons: in the bar above, and in the small card of a record.
    static buttons = null;
    static popoverButtons = null;

    props = useProps({ ...standardViewProps, archInfo: t.object(), Model: t.function(), Renderer: t.function() });
    dateRef = signal.ref();

    setup() {
        this.action = useService("action");
        this.dialogs = useOwnedDialogs();
        this.notification = useService("notification");
        this.ui = useService("ui");
        this.model = useModel(this.props.Model, this.modelParams);
        this.state = proxy({ busy: false });
        this.reload = async () => status(this) !== "destroyed" && this.model.show({}); // "Undo" can be pressed on the page after this one
        this.send = useSend(this.state, this.reload);
        this.searchBarToggler = useSearchBarToggler();
        this.popover = usePopover(this.constructor.Popover, { position: "bottom", popoverClass: "o_timebar_popover", useBottomSheet: this.ui.isSmall });
        this.picker = usePopover(DateTimePickerPopover, { position: "bottom" });
        useSetupAction({ getLocalState: () => this.model.state });
    }

    get modelParams() {
        const { archInfo, fields, resModel, context, state } = this.props;
        return { archInfo, fields, resModel, context, state };
    }
    get canCreate() {
        return this.props.archInfo.canCreate;
    }
    get canEdit() {
        return this.props.archInfo.canEdit;
    }
    get rendererProps() {
        return {
            model: this.model,
            archInfo: this.props.archInfo,
            canCreate: this.canCreate,
            canEdit: this.canEdit,
            onChange: this.change.bind(this),
            onCreate: this.onCreate.bind(this),
            onExtra: this.openExtra.bind(this),
            onOpen: this.openCard.bind(this),
            onZoom: (date) => this.zoom(date),
            noContentHelp: this.props.info?.noContentHelp,
        };
    }

    // ---- the bar above ---------------------------------------------------------------------------------------------------------------

    get scales() {
        return Object.fromEntries(this.props.archInfo.scales.map((scale) => [scale, { description: SCALES[scale].description }]));
    }
    get title() {
        const { start, stop, scale } = this.model.shown;
        const last = stop.minus({ days: 1 });
        const small = this.ui.isSmall;
        if (scale === "day") {
            return start.toFormat(small ? "ccc, LLL d" : "cccc, LLLL d, yyyy");
        }
        if (scale === "week") {
            const month = small || start.year !== last.year ? "LLL d" : "LLLL d";
            const first = start.toFormat(start.year === last.year ? month : month + ", yyyy");
            const until = last.toFormat((last.hasSame(start, "month") ? "d" : month) + (small ? "" : ", yyyy"));
            return first + " – " + until;
        }
        if (scale === "quarter") {
            return start.toFormat("LLL") + " – " + last.toFormat("LLL yyyy");
        }
        return start.toFormat(scale === "month" ? "LLLL yyyy" : "yyyy");
    }
    get week() {
        return this.model.shown.scale === "week" ? getLocalYearAndWeek(this.model.shown.start).week : 0;
    }
    // The server sends 3,000 bars at most. Whoever looks at the page has to know when that is not everything.
    get missing() {
        const { count } = this.model.shown;
        const { length } = this.model.records;
        const number = (value) => value.toLocaleString(user.lang);
        return count > length ? _t("Here are %(some)s of %(all)s. Choose a shorter time or search for less to see the others.", { some: number(length), all: number(count) }) : "";
    }
    get isToday() {
        const { start, stop } = this.model.shown;
        const now = luxon.DateTime.now();
        return start <= now && now < stop;
    }
    // A press on a day, a week or a month opens it.
    zoom(date) {
        const { scales } = this.props.archInfo;
        const into = { year: ["month"], quarter: ["week", "month"], month: ["day", "week"], week: ["day"] }[this.model.shown.scale];
        const scale = into?.find((each) => scales.includes(each));
        return scale && this.model.show({ date, scale });
    }
    pickDate() {
        this.picker.open(this.dateRef(), {
            pickerProps: { type: "date", value: this.model.date, onSelect: (date) => { this.picker.close(); this.model.show({ date }); } },
            showResetButton: false,
        });
    }

    // ---- open, make, change ------------------------------------------------------------------------------------------------------------

    openDialog(props) {
        this.popover.close();
        return new Promise((resolve) => this.dialogs(
            FormViewDialog,
            { resModel: this.props.resModel, viewId: this.props.archInfo.formViewId, size: "lg", ...props, onRecordSaved: (record) => { this.saved = true; props.onRecordSaved?.(record); } },
            {
                onClose: async () => {
                    if (this.saved && status(this) === "mounted") {
                        await this.model.show({});
                    }
                    this.saved = false;
                    resolve();
                },
            }
        ));
    }
    openRecord(record) {
        return this.openDialog({ resId: record.id, title: record.name, context: this.props.context });
    }
    openCard(target, record) {
        this.popover.open(target, { record, controller: this });
    }
    openExtra(extra) {
        return this.dialogs(FormViewDialog, { resModel: extra.model, resId: extra.id, title: extra.name, size: "lg", onRecordSaved: () => this.model.show({}) });
    }
    getCreateContext(row, start, stop) {
        const { archInfo } = this.props;
        const context = { ...this.props.context };
        if (start) {
            context[`default_${archInfo.start}`] = this.model.serialize(archInfo.start, start);
            context[`default_${archInfo.stop}`] = this.model.serialize(archInfo.stop, stop, true);
        }
        (row?.keys || []).forEach((key, level) => {
            const name = this.model.shown.groupBy[level];
            if (key) {
                context[`default_${name}`] = this.props.fields[name].type === "many2many" ? [key] : key;
            }
        });
        return context;
    }
    onCreate(row, start, stop) {
        if (row && this.model.shown.groupBy[0] === "id") {
            return this.giveDates(row, start, stop);
        }
        return this.openDialog({ context: this.getCreateContext(row, start, stop), title: _t("New") });
    }
    // Where each record has a row, dragging over it gives that record its dates, unless it has some.
    async giveDates(row, start, stop) {
        const { archInfo } = this.props;
        const [id] = row.keys;
        const values = { [archInfo.start]: this.model.serialize(archInfo.start, start), [archInfo.stop]: this.model.serialize(archInfo.stop, stop, true) };
        const before = await this.send(id, () => this.model.change(id, values, { empty: Object.keys(values) }));
        if (before) {
            this.offerUndo(_t("%s has new dates", row.name), id, before);
        }
    }
    // "New" in the bar above: today at the usual hours, or the first day that is shown.
    createNow() {
        const { from, until } = this.props.archInfo.hours;
        const day = this.isToday ? luxon.DateTime.now().startOf("day") : this.model.shown.start;
        return this.onCreate(null, day.plus({ hours: from }), day.plus({ hours: until }));
    }
    // May ask something first; false leaves everything as it was.
    async beforeMove(change) {
        return true;
    }
    async change(change) {
        const { values, keep } = this.model.changeOf(change);
        const { id } = change.record;
        const before = Object.keys(values).length && (await this.send(id, async () => (await this.beforeMove(change, values)) && this.model.change(id, values, { keep })));
        if (before) {
            this.offerUndo(this.describe(change), id, before);
        }
    }
    offerUndo(text, id, before) {
        const close = this.notification.add(text, {
            type: "success",
            buttons: [{ name: _t("Undo"), onClick: async () => (await this.send(id, () => this.model.write([id], before))) && close() }],
        });
    }
    describe({ record, start, from, to, kind }) {
        if (from && to && from.id !== to.id) {
            return to.keys.at(-1) ? _t("%(what)s is now with %(who)s", { what: record.name, who: to.name }) : _t("%(what)s: %(who)s", { what: record.name, who: to.name });
        }
        return kind === "move" ? _t("%(what)s moved to %(when)s", { what: record.name, when: start.toFormat(this.model.shown.scale === "day" ? "h:mm a" : "ccc, LLL d") }) : _t("%s changed", record.name);
    }
    remove(record) {
        this.popover.close();
        this.dialogs(ConfirmationDialog, {
            title: _t("Delete %s?", record.name),
            body: _t("It is gone for everybody, and cannot be brought back."),
            confirmLabel: _t("Delete"),
            confirmClass: "btn-danger",
            confirm: () => this.send(record.id, () => this.model.remove(record.id)),
            cancel: () => {},
        });
    }
}
