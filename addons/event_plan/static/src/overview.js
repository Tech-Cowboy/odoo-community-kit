import { Component, onMounted, onWillStart, onWillUnmount, proxy, signal, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const AT_FIRST = 8; // cards, before somebody asks for all of them

/** All events on one page: how each one stands, and below what is due in the next two weeks, whatever event it is for. */
export class PlanOverview extends Component {
    static template = "event_plan.Overview";
    static path = "event-plans";
    static displayName = _t("Event plans");
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = proxy({ data: null, all: false, busy: 0 });
        this.person = signal("");
        onWillStart(() => this.again());
        const look = () => document.visibilityState === "visible" && !this.state.busy && this.again();
        onMounted(() => document.addEventListener("visibilitychange", look));
        onWillUnmount(() => document.removeEventListener("visibilitychange", look));
    }
    async again() {
        this.state.data = await this.orm.call("event.plan", "overview", []);
    }

    get events() {
        return this.state.all ? this.state.data.events : this.state.data.events.slice(0, AT_FIRST);
    }
    get due() {
        const person = this.person();
        return this.state.data.due.filter((line) => !person || line.people.includes(person));
    }
    get groups() {
        return this.state.data.headings.map((heading) => ({ ...heading, lines: this.due.filter((line) => line.group === heading.group) })).filter(({ lines }) => lines.length);
    }
    get says() {
        const { due, late } = this.state.data;
        const soon = due.length - late;
        const first = !late ? "" : late === 1 ? _t("One thing is late. ") : _t("%s things are late. ", late);
        return first + (!soon ? _t("Nothing else is due in the next two weeks.") : soon === 1 ? _t("One is due in the next two weeks.") : _t("%s are due in the next two weeks.", soon));
    }
    days(card) {
        if (card.cancelled) {
            return _t("Cancelled");
        }
        if (card.on) {
            return _t("Today");
        }
        if (card.over) {
            return _t("Over");
        }
        return card.days === 1 ? _t("Tomorrow") : _t("in %s days", card.days);
    }
    stands(card) {
        if (!card.plan) {
            return _t("No plan yet");
        }
        if (card.late) {
            return card.late === 1 ? _t("One task is late") : _t("%s tasks are late", card.late);
        }
        return card.next ? _t("Next: %(name)s, %(date)s", card.next) : card.all ? _t("Everything is done") : _t("Nothing on the list yet");
    }
    width(card) {
        return `width:${card.all ? Math.round((card.done / card.all) * 100) : 0}%`;
    }

    openPlan(id) {
        this.action.doAction("event_plan.action_plan", { props: { resId: id } });
    }
    openEvents() {
        this.action.doAction("event.action_event_view");
    }
    async tick(line) {
        if (!this.state.busy) {
            this.state.busy = line.id;
            try {
                await this.orm.call("event.plan", "tick", [line.id, true]);
                await this.again();
            } finally {
                this.state.busy = 0;
            }
        }
    }
}

registry.category("actions").add("event_plan.all", PlanOverview);
