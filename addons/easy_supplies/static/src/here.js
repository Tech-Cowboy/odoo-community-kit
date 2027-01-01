import { Component, proxy, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { Stepper } from "./stepper";
import { amount } from "./words";

// The van is here. Usually everything is in it, so that is filled in, and only what differs has to be changed.
export class HereDialog extends Component {
    static template = "easy_supplies.Here";
    static components = { Dialog, Stepper };
    props = useProps({ close: t.function(), order: t.object(), halves: t.boolean(), buyer: t.boolean(), send: t.function() });

    setup() {
        this.amount = amount;
        this.state = proxy({ came: Object.fromEntries(this.props.order.lines.map((line) => [line.id, line.expected])), rest: "later", sure: false, busy: false });
    }
    set(line, number) {
        this.state.came[line.id] = number;
        this.state.sure = false;
    }
    // More than was ordered can be true, but it's rather a slip of the finger: 120 for 12. So that gets a question first.
    get tooMany() {
        return this.props.order.lines.filter((line) => this.state.came[line.id] > line.expected);
    }
    get missing() {
        return this.props.order.lines.some((line) => (this.state.came[line.id] ?? 0) < line.expected);
    }
    get nothing() {
        return this.props.order.lines.every((line) => !this.state.came[line.id]);
    }
    // Whoever unpacks can say that the rest isn't coming. When nothing at all came of something, whoever orders decides.
    get mayCallOff() {
        return this.props.buyer || this.props.order.lines.every((line) => this.state.came[line.id]);
    }
    get rest() {
        return this.missing && this.mayCallOff ? this.state.rest : "later";
    }
    get canSave() {
        return !this.state.busy && (!this.nothing || this.rest === "never");
    }
    async onSave() {
        if (this.tooMany.length && !this.state.sure) {
            this.state.sure = true;
            return;
        }
        this.state.busy = true;
        try {
            const lines = this.props.order.lines.map((line) => ({ line: line.id, came: this.state.came[line.id] ?? 0, expected: line.expected }));
            if (await this.props.send("supplies_here", [this.props.order.id, lines, this.rest])) {
                this.props.close();
            }
        } catch (error) {
            this.props.close(); // somebody else was faster: the page behind shows how it is now
            throw error;
        } finally {
            this.state.busy = false;
        }
    }
}
