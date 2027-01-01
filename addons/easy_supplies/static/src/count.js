import { Component, proxy, t, usePlugin, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { user } from "@web/core/user";
import { useBackButton } from "@web/core/utils/hooks";
import { Stepper } from "./stepper";
import { nice, photo, since } from "./words";

const STAYS = 12 * 60 * 60 * 1000; // what was counted and not saved stays on this device for half a day

// Walk along the shelf, one place after the other. What was counted stays on the phone until it is saved, also when the page closes.
// Without a connection Odoo switches every button off, except those marked with data-available-offline: counting goes on, only saving waits.
export class CountPage extends Component {
    static template = "easy_supplies.Count";
    static components = { Stepper };
    props = useProps({ page: t.object(), send: t.function() });

    setup() {
        Object.assign(this, { nice, photo, since });
        this.connection = usePlugin(OfflinePlugin);
        this.key = `easy_supplies.count.${user.userId}.${user.activeCompany.id}`;
        let kept = {};
        try {
            kept = JSON.parse(browser.localStorage.getItem(this.key) || "{}");
        } catch {
            // somebody else wrote there: then nothing is kept
        }
        const counted = kept.at > Date.now() - STAYS ? kept.counted : {};
        this.state = proxy({ place: null, counted, clashes: [], saved: null, busy: false });
        if (this.places.length === 1) {
            this.state.place = this.places[0].id;
        }
        useBackButton(() => this.go(null), () => Boolean(this.place) && this.places.length > 1);
    }

    // ---- the places, and what is there -------------------------------------------------------------------------------------------------------------------

    get places() {
        const places = new Map();
        for (const supply of this.props.page.supplies) {
            for (const place of supply.places.length ? supply.places : [{ id: false, name: _t("No place yet"), left: 0, books: 0 }]) {
                const one = places.get(place.id) || { id: place.id, name: place.name, rows: [] };
                one.rows.push({ ...supply, here: place, key: `${supply.id}-${place.id || 0}` });
                places.set(place.id, one);
            }
        }
        for (const place of places.values()) {
            place.rows.sort((a, b) => a.name.localeCompare(b.name));
            place.done = place.rows.filter((row) => this.isCounted(row)).length;
            const times = place.rows.map((row) => row.here.counted || "").sort();
            place.oldest = times[0] || null; // the one that has waited longest says when somebody has to walk by again
        }
        return [...places.values()].sort((a, b) => a.name.localeCompare(b.name));
    }
    get place() {
        return this.places.find((place) => place.id === this.state.place);
    }
    get next() {
        const at = this.places.findIndex((place) => place.id === this.state.place);
        return this.places[(at + 1) % this.places.length];
    }
    daysAgo(value) {
        const days = Math.floor(luxon.DateTime.now().startOf("day").diff(deserializeDateTime(value).startOf("day"), "days").days);
        return days < 1 ? _t("today") : days === 1 ? _t("yesterday") : _t("%s days ago", days);
    }

    // ---- counting ---------------------------------------------------------------------------------------------------------------------------------------------

    isCounted(row) {
        return this.numberOf(row) !== null;
    }
    numberOf(row) {
        return this.state.counted[row.key]?.count ?? null;
    }
    set(row, count) {
        const { counted } = this.state;
        if (count === null) {
            delete counted[row.key];
        } else {
            // What the books said when this person began, so that the count of somebody else isn't lost.
            counted[row.key] = { supply: row.id, place: row.here.id, count, was: counted[row.key]?.was ?? row.here.books };
        }
        this.keep();
    }
    keep() {
        browser.localStorage.setItem(this.key, JSON.stringify({ at: Date.now(), counted: this.state.counted }));
    }
    right(row) {
        this.set(row, this.isCounted(row) ? null : row.here.left);
    }

    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        const { place } = this;
        const rows = place.rows.filter((row) => this.isCounted(row));
        try {
            const saved = await this.props.send("supplies_count", [rows.map((row) => this.state.counted[row.key])]);
            if (saved) {
                rows.forEach((row) => delete this.state.counted[row.key]);
                Object.assign(this.state, { clashes: saved.clashes, saved: saved.saved });
                this.keep();
                document.querySelector(".o_supplies")?.scrollTo(0, 0); // "Saved", and maybe a question, stand at the top
            }
        } finally {
            this.state.busy = false;
        }
    }
    // Two people counted the same shelf and don't agree: one of them looks again and decides.
    async settle(clash, mine) {
        const done = !mine || (await this.props.send("supplies_count", [[{ supply: clash.supply, place: clash.place, count: clash.count, was: clash.now }]]));
        if (done) {
            this.state.clashes = this.state.clashes.filter((one) => one !== clash);
        }
    }
    go(place) {
        Object.assign(this.state, { place: place ? place.id : null, saved: null, clashes: [] });
        document.querySelector(".o_supplies")?.scrollTo(0, 0);
    }
}
