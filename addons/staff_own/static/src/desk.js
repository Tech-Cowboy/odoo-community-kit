import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const FIRST = 8; // lines of each part. The others are one click away, so that nothing pushes the next part off the page.

// The start page. What is on it comes from staff.desk on the server: see models/desk.py for what a line can have.
export class StaffDesk extends Component {
    static template = "staff_own.Desk";
    static components = { Layout };

    props = useProps(standardActionServiceProps);

    setup() {
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.orm = useService("orm");
        this.state = proxy({ parts: [], buttons: [], busy: false, all: [] });
        onWillStart(() => this.load());
    }
    // For the reader first, then what managers look after.
    get sides() {
        return [this.state.parts.filter((part) => part.order < 100), this.state.parts.filter((part) => part.order >= 100)].filter((parts) => parts.length);
    }

    shown(part) {
        return this.state.all.includes(part.order) ? part.lines : part.lines.slice(0, FIRST);
    }

    async load() {
        Object.assign(this.state, await this.orm.call("staff.desk", "load", []));
    }
    // One record, a list that is searched already, or something new.
    open({ action, id, context }) {
        return this.action.doAction(action, context ? { additionalContext: context } : { viewType: "form", props: id ? { resId: id } : {} });
    }
    press(line) {
        if (line.confirm) {
            return this.dialog.add(ConfirmationDialog, { title: line.button, body: line.confirm, confirmLabel: line.button, confirm: () => this.run(line), cancel: () => {} });
        }
        return this.run(line);
    }
    async run(line) {
        if (this.state.busy) {
            return; // a second click before the first one is through
        }
        this.state.busy = true;
        try {
            const next = await this.orm.call(line.model, line.method, [line.ids], line.seen ? { context: line.seen } : {});
            if (next?.type) {
                await this.action.doAction(next);
            }
            await this.load();
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("actions").add("staff_own.desk", StaffDesk);
