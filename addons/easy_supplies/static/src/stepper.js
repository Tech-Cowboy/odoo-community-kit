import { Component, onPatched, proxy, t, useProps } from "@odoo/owl";
import { nice, read } from "./words";

// Big plus and minus, a half, and a number to type. Until somebody touches it, it shows in grey what should be there.
export class Stepper extends Component {
    static template = "easy_supplies.Stepper";
    props = useProps({
        value: t.or([t.number(), t.literal(null)]), change: t.function(), label: t.string(), hint: t.number().optional(0), unit: t.string().optional(""),
        halves: t.boolean().optional(true), quiet: t.boolean().optional(false),
    });

    setup() {
        this.state = proxy({ typed: null });
        // Two quick taps can come before a slow phone has drawn the first one: then the second one goes on from here.
        this.tapped = null;
        onPatched(() => (this.tapped = null));
    }
    get shown() {
        const { value } = this.props;
        return this.state.typed ?? (value === null ? "" : nice(value));
    }
    get hint() {
        return nice(this.props.hint);
    }
    get now() {
        return this.tapped ?? this.props.value ?? this.props.hint;
    }

    step(by) {
        this.state.typed = null;
        this.tapped = Math.max(0, Math.round((this.now + by) * 100) / 100);
        this.props.change(this.tapped);
    }
    half() {
        const { now } = this;
        this.step(now % 1 ? Math.floor(now) - now : 0.5);
    }
    // While somebody types, their own text stays: "2." is on the way to "2.5".
    onInput(ev) {
        this.tapped = null;
        this.state.typed = ev.target.value;
        this.props.change(read(ev.target.value));
    }
    onDone() {
        this.state.typed = null;
    }
}
