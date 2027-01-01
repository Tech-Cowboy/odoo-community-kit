import { Component, onWillStart, onWillUnmount, onMounted, proxy, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { PlanBudget } from "./budget";
import { PlanDay } from "./day";
import { MoveDialog, SaveAsChecklistDialog } from "./dialogs";
import { PlanPartners } from "./partners";
import { PlanStart } from "./start";
import { PlanTasks } from "./tasks";

/** The page of one event: how it stands, and behind each of the four cards what belongs to it. */
export class PlanPage extends Component {
    static template = "event_plan.Page";
    static components = { Dropdown, DropdownItem, PlanBudget, PlanDay, PlanPartners, PlanStart, PlanTasks };
    static path = "event-plan";
    static displayName = _t("Plan");
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        const { resId, action } = this.props;
        this.eventId = Number(action.params?.event || resId || 0);
        // The number stands in the address, so that a reload or a link to a colleague opens the same plan.
        this.props.updateActionState?.({ resId: this.eventId });
        this.state = proxy({ data: null, tab: "tasks", busy: false });
        onWillStart(() => this.eventId && this.again());
        // Back from another tab or from lunch: somebody else may have ticked something.
        const look = () => document.visibilityState === "visible" && this.state.data && !this.state.busy && this.again();
        onMounted(() => document.addEventListener("visibilitychange", look));
        onWillUnmount(() => document.removeEventListener("visibilitychange", look));
        this.call = this.call.bind(this);
        this.again = this.again.bind(this);
        this.take = this.take.bind(this);
    }

    take(data) {
        this.state.data = data;
    }
    async again() {
        this.take(await this.orm.call("event.plan", "load", [this.eventId]));
    }
    /** Everything on this page ends the same way: the server changes something and sends the whole page back. */
    async call(method, args, take = this.take) {
        if (this.state.busy) {
            return null;
        }
        this.state.busy = true;
        try {
            const answer = await this.orm.call("event.plan", method, args);
            take(answer);
            return answer;
        } finally {
            this.state.busy = false;
        }
    }

    get event() {
        return this.state.data.event;
    }
    get countdown() {
        const { days, on, over } = this.event;
        if (on) {
            return { big: _t("Today"), small: "" };
        }
        if (over) {
            return { big: Math.max(1, -days), small: days >= -1 ? _t("day ago") : _t("days ago") };
        }
        return { big: days, small: days === 1 ? _t("day to go") : _t("days to go") };
    }
    get cards() {
        const { counts, day, partners, budget } = this.state.data;
        const asked = partners.filter(({ state }) => state !== "no");
        const agreed = partners.filter(({ state }) => state === "agreed").length;
        const late = counts.late === 1 ? _t("One is late") : _t("%s are late", counts.late);
        const back = partners.filter((partner) => partner.due).length;
        return [
            {
                key: "tasks", name: _t("To do"), big: _t("%(done)s of %(all)s", counts), bar: counts.all ? counts.done / counts.all : 0,
                small: counts.late ? late : counts.next ? _t("Next: %s", counts.next.date) : counts.all ? _t("All done") : _t("Nothing yet"), warn: counts.late > 0,
            },
            {
                key: "partners", name: _t("Partners"), big: asked.length ? _t("%(agreed)s of %(all)s", { agreed, all: asked.length }) : "0",
                dots: ["agreed", "asked", "ask"].flatMap((step) => asked.map(({ state }) => state).filter((state) => state === step)),
                small: back ? _t("Call back: %s", back) : asked.length ? _t("agreed") : _t("Nobody yet"), warn: back > 0,
            },
            {
                key: "budget", name: _t("Budget"), big: budget.short || "0", small: budget.compare || _t("Nothing yet"),
            },
            {
                key: "day", name: _t("The day"), big: day.lines.length ? (day.lines.length === 1 ? _t("One line") : _t("%s lines", day.lines.length)) : "0",
                small: !day.lines.length ? _t("Nothing yet") : day.link ? _t("The link is out") : _t("From %s", day.lines[0].time),
            },
        ];
    }

    onMove() {
        this.dialog.add(MoveDialog, { event: this.event, orm: this.orm, save: (begin) => this.call("move", [this.eventId, begin]) });
    }
    onSaveAsChecklist() {
        const save = async (name) => {
            const made = await this.orm.call("event.plan", "save_as_checklist", [this.eventId, name]);
            const remove = this.notification.add(_t("\"%s\" is a checklist now. The next event can start from it.", made.name), {
                type: "success",
                buttons: [{ name: _t("Open it"), onClick: () => { remove(); this.openRecord("event.plan.checklist", made.id); } }],
            });
        };
        this.dialog.add(SaveAsChecklistDialog, { name: this.event.name, count: this.state.data.counts.all, lines: this.state.data.day.lines.length, save });
    }
    onCallOff() {
        const open = this.state.data.counts.all - this.state.data.counts.done;
        this.dialog.add(ConfirmationDialog, {
            title: _t("Call off what is open?"),
            body: open === 1 ? _t("One open task goes off the list. What is done stays.") : _t("%s open tasks go off everybody's list. What is done stays.", open),
            confirmLabel: _t("Call them off"),
            confirm: () => this.call("call_off", [this.eventId]),
            cancel: () => {},
        });
    }
    openRecord(model, id) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]] });
    }
    openTasks() {
        this.action.doAction({
            type: "ir.actions.act_window", name: this.event.name, res_model: "project.task", views: [[false, "kanban"], [false, "list"], [false, "form"]],
            domain: [["project_id", "=", this.state.data.plan]], context: { default_project_id: this.state.data.plan },
        });
    }
    openAll() {
        this.action.doAction("event_plan.action_all");
    }
}

registry.category("actions").add("event_plan.plan", PlanPage);
