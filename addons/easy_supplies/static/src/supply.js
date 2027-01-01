import { Component, onWillStart, onWillUpdateProps, proxy, t, useProps } from "@odoo/owl";
import { hasTouch } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";
import { useBackButton, useService } from "@web/core/utils/hooks";
import { smallPhoto } from "./photo";
import { SupplyCurve } from "./curve";
import { Stepper } from "./stepper";
import { amount, dayOf, names, nice, photo, since } from "./words";

const LATELY = 5; // so many things that happened are shown before somebody asks for more

// One supply. Whoever stands at the shelf says how many are left, and either tells whoever orders, or only saves the count.
export class SupplyCard extends Component {
    static template = "easy_supplies.Supply";
    static components = { Stepper, SupplyCurve };
    props = useProps({
        supply: t.object(), page: t.object(), send: t.function(), back: t.function(), change: t.function(), print: t.function(), here: t.function(),
    });

    setup() {
        this.orm = useService("orm");
        this.touch = hasTouch();
        Object.assign(this, { amount, dayOf, names, photo, since });
        this.state = proxy({ place: this.props.supply.places[0]?.id || false, left: null, was: null, note: "", photo: "", busy: false, done: null, details: null, all: false });
        useBackButton(() => this.props.back()); // the phone's own back button leads to the list, too
        onWillStart(() => this.load());
        onWillUpdateProps((next) => next.supply !== this.props.supply && this.load());
    }
    async load() {
        this.state.details = await this.orm.silent.call("easy.supplies", "supplies_details", [this.props.supply.id]);
    }

    // ---- how it is --------------------------------------------------------------------------------------------------------------------------------------

    get place() {
        return this.props.supply.places.find((place) => place.id === this.state.place);
    }
    get order() {
        const [coming] = this.props.supply.coming;
        return coming && this.props.page.orders.find((order) => order.id === coming.order);
    }
    get buyers() {
        return this.props.page.buyers.map((name) => name.split(" ")[0]).join(_t(" and "));
    }
    get question() {
        const { supply } = this.props;
        return supply.places.length > 1 ? _t("How many are left here?") : _t("How many are left?");
    }
    // A note and a photo are for whoever orders. A count can't carry them, so then only the message is left to send.
    get hasMessage() {
        return Boolean(this.state.note.trim() || this.state.photo);
    }
    get lately() {
        const { happened } = this.state.details;
        return this.state.all ? happened : happened.slice(0, LATELY);
    }
    happened(one) {
        if (one.kind === "count") {
            return one.none ? _t("Counted, still right") : one.more ? _t("Counted, %s more than expected", one.amount) : _t("Counted, %s used", one.amount);
        }
        return { start: _t("First count: %s", one.amount), came: _t("%s came", one.amount), gone: _t("%s taken", one.amount), moved: _t("%s moved", one.amount) }[one.kind];
    }

    // ---- what somebody says -------------------------------------------------------------------------------------------------------------------------------

    async onPhoto(ev) {
        const [file] = ev.target.files;
        ev.target.value = ""; // so that the same picture can be chosen again
        if (file) {
            this.state.photo = await smallPhoto(file);
        }
    }
    // What the books said when this person began: if somebody else counts in the meantime, the page asks before it writes over that.
    say(number) {
        Object.assign(this.state, { left: number, was: this.state.was ?? this.place?.books ?? null });
    }
    go(place) {
        Object.assign(this.state, { place: place.id, left: null, was: null });
    }
    async once(send) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            const done = await send();
            if (done) {
                Object.assign(this.state, { done, left: null, was: null, note: "", photo: "" });
            }
        } finally {
            this.state.busy = false;
        }
    }
    onSubmit() {
        return this.props.page.buyer && !this.hasMessage ? this.count() : this.tell();
    }
    tell() {
        const { left, was, place, note } = this.state;
        return this.once(async () => {
            const told = await this.props.send("supplies_report", [this.props.supply.id], { left, was, place, note, photo: this.state.photo.split(",")[1] || false });
            return told && { ...told, kind: "told", number: nice(left ?? 0) };
        });
    }
    count() {
        const { left, was, place } = this.state;
        const count = left ?? this.place?.left ?? 0;
        return this.once(async () => {
            const saved = await this.props.send("supplies_count", [[{ supply: this.props.supply.id, place, count, was: was ?? this.place?.books ?? null }]]);
            return saved && { kind: "counted", clash: saved.clashes[0], number: nice(count) };
        });
    }
    again(clash) {
        return this.once(async () => {
            const saved = await this.props.send("supplies_count", [[{ supply: clash.supply, place: clash.place, count: clash.count, was: clash.now }]]);
            return saved && { kind: "counted" };
        });
    }
}
