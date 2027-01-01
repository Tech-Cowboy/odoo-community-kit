import { Component, onWillDestroy, onWillStart, proxy, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { Choose } from "./choose";
import { Connect } from "./connect";
import { Running } from "./running";

// One page for the whole connection: first the key, then the pipelines, then how it goes.
export class HighLevelPage extends Component {
    static template = "crm_highlevel.Page";
    static components = { Connect, Choose, Running };
    static path = "gohighlevel";
    static displayName = _t("GoHighLevel");
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ page: null, show: "", denied: false });
        onWillStart(() => this.load());
        const again = useDebounced(() => this.load(), 250);
        onWillDestroy(useService("bus_service").subscribe("highlevel.changed", again));
        // While something is under way, look by ourselves too: a message from the server can get lost.
        const timer = setInterval(() => (this.state.page?.looking || this.state.page?.progress) && this.load(), 3000);
        onWillDestroy(() => clearInterval(timer));
    }

    async load() {
        try {
            this.state.page = await this.orm.silent.call("highlevel.account", "page", []);
        } catch (error) {
            if (error.exceptionName === "odoo.exceptions.AccessError") {
                this.state.denied = error.data.message;
            } else if (!this.state.page) {
                throw error;
            } // else there is no connection for a moment, and what is on the page stays
        }
    }

    // What every button does: something on the server, and then the page shows how things are now.
    async call(method, ...args) {
        try {
            return await this.orm.call("highlevel.account", method, args);
        } finally {
            await this.load();
        }
    }

    get view() {
        const { state, missing } = this.state.page;
        return this.state.show || (state === "new" || missing.length ? "connect" : state === "choose" ? "choose" : "running");
    }

    show(view = "") {
        this.state.show = view;
    }
}

registry.category("actions").add("crm_highlevel.page", HighLevelPage);
