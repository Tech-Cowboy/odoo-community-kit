import { Component, onWillDestroy, onWillStart, proxy, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { RepairBoard } from "./board";
import { ReportForm } from "./report";
import { closedOn, howFar, pictureOf } from "./words";

// One page for everybody. Whoever repairs has the board on it as well. A label leads to /odoo/easy-repairs/7: 7 is the machine.
export class RepairsPage extends Component {
    static template = "easy_repairs.Page";
    static components = { RepairBoard, ReportForm };
    static path = "easy-repairs";
    static displayName = _t("Repairs");
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({ tab: "", repairs: false, mine: [], thing: null, cards: [], teams: 0 });
        Object.assign(this, { closedOn, howFar, pictureOf });
        const { params } = this.props.action;
        this.scanned = this.props.resId || params?.thing || false;
        this.asked = Number(params?.report) || false; // came from an email about this report
        onWillStart(() => this.load());

        // Somebody else changed something: load again, once, also when ten things changed at the same moment.
        const again = useDebounced(() => this.load(), 250);
        onWillDestroy(useService("bus_service").subscribe("easy_repairs.changed", again));
    }

    async load() {
        const first = !this.state.tab;
        try {
            const page = await this.orm.silent.call("maintenance.request", "easy_page", [], { thing: first && this.scanned });
            const board = page.repairs ? await this.orm.silent.call("maintenance.request", "easy_board", []) : { cards: [], teams: 0 };
            Object.assign(this.state, { repairs: page.repairs, mine: page.mine, ...board });
            if (first) {
                this.state.thing = page.thing;
                this.state.tab = page.repairs && !this.scanned && !this.asked ? "board" : "report";
            }
        } catch (error) {
            if (first || !(error instanceof ConnectionLostError)) {
                throw error;
            }
        }
    }

    // Calls a step on the server. Whatever happens, the page shows how things are now. Returns false when there was no connection.
    async send(method, args = [], values = {}) {
        try {
            return await this.orm.call("maintenance.request", method, args, values);
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
            this.notification.add(_t("There is no connection right now, so nothing was sent. Please try again."), { type: "danger" });
            return false;
        } finally {
            await this.load();
        }
    }

    get open() {
        return this.state.cards.filter((card) => card.state === "open").length;
    }
}

registry.category("actions").add("easy_repairs.page", RepairsPage);
