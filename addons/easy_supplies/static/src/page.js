import { Component, onWillDestroy, onWillStart, proxy, signal, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { useSetupAction } from "@web/search/action_hook";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { CountPage } from "./count";
import { HereDialog } from "./here";
import { SupplyList } from "./list";
import { OrderPage } from "./order";
import { SupplyCard } from "./supply";

// One page for everybody. Whoever orders has one part more. A label leads to /odoo/supplies/7: 7 is the supply.
export class SuppliesPage extends Component {
    static template = "easy_supplies.Page";
    static components = { CountPage, OrderPage, SupplyCard, SupplyList };
    static path = "supplies";
    static displayName = _t("Supplies");
    props = useProps(standardActionServiceProps);
    root = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.dialogs = useOwnedDialogs();
        // Whoever comes back from Odoo's form lands where they were. "kept" is what they typed and searched on the list and on the
        // orders: it is still there after a look at one supply, at another part of the page, or at that form.
        const { tab, open, kept } = this.props.state || { tab: "list", open: Number(this.props.resId || this.props.action.params?.supply) || false, kept: {} };
        this.kept = kept;
        this.state = proxy({ tab, open, page: null });
        useSetupAction({ getLocalState: () => ({ tab: this.state.tab, open: this.state.open, kept }) });
        Object.assign(this, { scrolled: 0, asked: 0, shown: 0 });
        onWillStart(() => this.load());

        // Somebody else counted, ordered or took something in: load again, once, also when ten things changed at the same moment.
        const again = useDebounced(() => this.load(), 300);
        onWillDestroy(useService("bus_service").subscribe("easy_supplies.changed", again));
    }

    // What whoever orders wants to get at another store this time goes along: then the price, the unit and the days are the ones of that store.
    async load() {
        const turn = ++this.asked;
        try {
            const page = await this.orm.silent.call("easy.supplies", "supplies_page", [{ ...this.kept.order?.store }]);
            if (turn > this.shown) { // an answer that comes late doesn't push a newer one aside
                this.shown = turn;
                this.state.page = page;
            }
        } catch (error) {
            if (!this.state.page || !(error instanceof ConnectionLostError)) {
                throw error;
            }
        }
        return this.state.page;
    }

    // Sends something to the server. Whatever happens, the page shows how things are now. Returns false when there was no connection.
    async send(method, args = [], values = {}) {
        try {
            return (await this.orm.call("easy.supplies", method, args, values)) ?? true;
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
            this.notification.add(_t("There is no connection right now, so nothing was saved. Please try again."), { type: "danger" });
            return false;
        } finally {
            await this.load();
        }
    }

    // ---- one supply, and back to the list where it was ----------------------------------------------------------------------------------------------

    get supply() {
        return this.state.page.supplies.find((supply) => supply.id === this.state.open);
    }
    open(id) {
        this.scrolled = this.root().scrollTop;
        this.state.open = id;
        this.root().scrollTop = 0;
    }
    back() {
        this.state.open = false;
        requestAnimationFrame(() => this.root()?.scrollTo(0, this.scrolled));
    }
    go(tab) {
        Object.assign(this.state, { tab, open: false });
        this.root().scrollTop = 0;
    }

    // ---- for all parts of the page -----------------------------------------------------------------------------------------------------------------

    get toOrder() {
        return this.state.page.supplies.filter((supply) => ["out", "low"].includes(supply.state)).length + this.state.page.asked.length;
    }
    here(order) {
        this.dialogs(HereDialog, { order, halves: this.state.page.halves, buyer: this.state.page.buyer, send: this.send.bind(this) });
    }
    // Odoo's form for one supply. Or an empty one, maybe for something that somebody asked for.
    async change(supply, asked) {
        const context = asked ? { default_name: asked.name, supply_asked_for: asked.id } : {};
        const [template] = supply ? await this.orm.read("product.product", [supply.id], ["product_tmpl_id"], { load: "" }) : [];
        const action = await this.action.loadAction("easy_supplies.supplies");
        const form = action.views.filter(([, kind]) => kind === "form");
        this.action.doAction({ ...action, views: form, res_id: template?.product_tmpl_id || false }, { additionalContext: context });
    }
    print(supplies, report = "easy_supplies.labels") {
        this.action.doAction(report, { additionalContext: { active_ids: supplies.map((supply) => supply.id) } });
    }
}

registry.category("actions").add("easy_supplies.page", SuppliesPage);
