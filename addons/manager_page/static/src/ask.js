import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { Component, onMounted, onWillStart, proxy, signal, t, useProps } from "@odoo/owl";

const MANY = 8; // people, before there is a field to search in

// The small window before an answer: why, who, when, or only "are you sure". It stays open with all that was typed until the answer got through.
export class Ask extends Component {
    static template = "manager_page.Ask";
    static components = { Dialog };
    props = useProps({
        button: t.object(),
        people: t.function(),
        send: t.function(),
        close: t.function(),
    });

    setup() {
        this.field = signal.ref();
        this.state = proxy({ given: this.props.button.value || "", people: [], find: "", sure: null, busy: false, missing: false });
        onWillStart(async () => {
            if (this.props.button.ask === "who") {
                this.state.people = await this.props.people();
            }
        });
        onMounted(() => this.field()?.focus());
    }

    get many() {
        return this.state.people.length > MANY;
    }

    get found() {
        const words = this.state.find.trim().toLowerCase();
        return this.state.people.filter((person) => person.name.toLowerCase().includes(words));
    }

    get label() {
        return this.props.button.send || this.props.button.label;
    }

    get example() {
        return this.props.button.must ? _t("For example: please add the receipt") : _t("In your own words, or leave it empty");
    }

    // Somebody who isn't free can do it all the same, when the manager knows better. But not because a finger slipped.
    choose(person) {
        if (person.sure && this.state.sure !== person.id) {
            this.state.sure = person.id;
            return;
        }
        return this.send(person.id);
    }

    async send(given = this.state.given) {
        if (this.state.busy) {
            return;
        }
        if (this.props.button.must && !given.trim()) {
            this.state.missing = true;
            this.field().focus();
            return;
        }
        this.state.busy = true;
        try {
            if (await this.props.send(given)) {
                this.props.close();
            }
        } finally {
            this.state.busy = false;
        }
    }
}
