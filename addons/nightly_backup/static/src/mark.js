import { Component, onWillDestroy, onWillStart, proxy } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useBus, useService } from "@web/core/utils/hooks";

const EVERY = 15 * 60 * 1000;

// The red mark in the top bar when a night is missing. Only administrators have it, and as long as all is well, there is nothing to see.
class Mark extends Component {
    static template = "nightly_backup.Mark";

    setup() {
        this.action = useService("action");
        this.orm = useService("orm");
        this.state = proxy({ words: "" });
        this.timer = browser.setInterval(() => this.look(), EVERY);
        useBus(this.env.bus, "NIGHTLY-BACKUP:CHANGED", () => this.look());
        onWillStart(() => {
            this.look(); // nobody has to wait for it
        });
        onWillDestroy(() => browser.clearInterval(this.timer));
    }
    async look() {
        try {
            this.state.words = (await this.orm.silent.call("nightly.backup", "trouble", [])) || "";
        } catch {
            // no line to the server right now. It looks again later.
        }
    }
    open() {
        return this.action.doAction("nightly_backup.action_page", { clearBreadcrumbs: true });
    }
}

registry.category("systray").add("nightly_backup.mark", { Component: Mark, isDisplayed: () => user.isSystem }, { sequence: 110 });
