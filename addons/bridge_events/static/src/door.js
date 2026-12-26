// The page at the door: who is expected, who is here, and one tap for everybody who arrives. What is on it comes from models/event.py.
import { Component, onWillDestroy, onWillStart, proxy, signal, useEffect, useListener, usePlugin, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { normalizedMatch } from "@web/core/l10n/utils/normalize";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { registry } from "@web/core/registry";
import { useAutofocus, useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { Scanner } from "./scanner";
import { arrival, dayName, details, status, timeRange } from "./words";

const REMEMBER = "bridge_events.event"; // the event that this phone had open, for when the page is loaded again
const MOST = 100; // rows at once. Whoever is further down is found by name.

export class Door extends Component {
    static template = "bridge_events.Door";
    static components = { Scanner };
    props = useProps(standardActionServiceProps);
    root = signal.ref();
    nameField = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.words = { arrival, dayName, details, status, timeRange };
        this.asked = 0;
        this.page = proxy({
            data: null, choosing: false, scanning: false, // what comes from Odoo, and which part of the page is open
            find: "", tab: "coming", all: false, // which guests are shown
            adding: null, asking: 0, busy: false, last: null, // somebody without a ticket, how many of a family, and what just happened
        });

        useAutofocus({ ref: this.nameField, mobile: true });

        // Another phone let somebody in, or something came from Enterprise. A phone that slept in a pocket looks again when it wakes up.
        const bus = useService("bus_service");
        let timer = null;
        const again = () => {
            timer = timer || browser.setTimeout(() => ((timer = null), this.load()), 200);
        };
        bus.subscribe("bridge_events.door", again);
        bus.start();
        useListener(document, "visibilitychange", () => !document.hidden && again());

        // Without a connection Odoo greys out every button that isn't marked data-available-offline. Back again: who came in meanwhile?
        this.offline = usePlugin(OfflinePlugin);
        let away = false;
        useEffect(() => {
            const now = this.offline.isOffline();
            if (away && !now) {
                again();
            }
            away = now;
        });
        onWillDestroy(() => {
            bus.unsubscribe("bridge_events.door", again);
            [timer, this.later, this.quiet].forEach(browser.clearTimeout);
        });
        onWillStart(async () => {
            this.number = Number(browser.localStorage.getItem(REMEMBER));
            await this.load();
            if (this.event.over || this.event.open === false) { // chosen yesterday, or only looked at for next week. Then rather what is on now.
                this.number = 0;
                await this.load();
            }
        });
    }

    async load() {
        const turn = ++this.asked;
        const data = await this.orm.call("door.event", "door_load", [this.number]);
        if (turn === this.asked) { // or a later question is on its way, and its answer is newer than this one
            this.page.data = data;
            this.number = data.event.id || 0;
            browser.clearTimeout(this.later);
            this.later = data.unsent ? browser.setTimeout(() => this.load(), 31000) : null; // is it still not in Enterprise?
        }
    }

    get event() {
        return this.page.data?.event;
    }

    // ---- who is shown ------------------------------------------------------------------------------------------------------------------

    get coming() {
        return this.event.expected - this.event.here;
    }

    /** A name finds everybody, also those who can't come in: whoever stands at the door with a cancelled ticket needs an answer too. */
    get found() {
        const { data, find, tab } = this.page;
        const words = find.trim().split(/\s+/).filter(Boolean);
        if (words.length) {
            const has = (guest, word) => normalizedMatch(`${guest.name} ${guest.booked_by || ""}`, word).start >= 0;
            return data.guests.filter((guest) => words.every((word) => has(guest, word)));
        }
        return data.guests.filter((guest) => guest.state === "good" && (tab === "here" ? guest.inside : guest.inside < guest.seats));
    }

    get shown() {
        return this.page.all ? this.found : this.found.slice(0, MOST);
    }

    look(tab) {
        Object.assign(this.page, { tab, find: "", all: false });
    }

    canArrive(guest) {
        return this.event.open && guest.state === "good" && guest.inside < guest.seats;
    }

    canUndo(guest) {
        return guest.inside && (this.page.tab === "here" || this.page.find);
    }

    // ---- what can be done --------------------------------------------------------------------------------------------------------------

    async choose(number) {
        browser.localStorage.setItem(REMEMBER, number);
        this.number = number;
        await this.load();
        Object.assign(this.page, { choosing: false, adding: null, asking: 0, find: "", tab: "coming", all: false, last: null });
        this.root()?.scrollTo(0, 0);
    }

    /** One thing at a time: while something is on its way, the buttons don't answer. So two quick taps are one. */
    async send(method, args, after) {
        if (this.page.busy) {
            return;
        }
        this.page.busy = true;
        try {
            const answer = await this.orm.call("door.guest", method, args);
            this.page.asking = 0;
            await this.load();
            after?.(answer);
        } finally {
            this.page.busy = false;
        }
    }

    arrived(guest, count = guest.seats - guest.inside > 1 ? 0 : 1) {
        if (!count) {
            this.page.asking = this.page.asking === guest.id ? 0 : guest.id; // a ticket for several people: how many of them are here?
            return;
        }
        return this.send("door_let_in", [[guest.id], count], ({ answer, guest: now }) => {
            if (answer === "good") {
                this.say(_t("%s is in", now.name), { id: guest.id, count });
            } else {
                this.say(_t("%(name)s was here already: %(when)s", { name: now.name, when: arrival(now) })); // the other door was faster
            }
            this.page.find = "";
        });
    }

    undo({ id, count = 0 }) { // from the message at the bottom, or from a row
        return this.send("door_take_back", [[id], count], () => this.say(_t("Taken back")));
    }

    startAdding() {
        const kinds = this.event.tickets;
        Object.assign(this.page, { adding: { name: this.page.find, ticket: kinds.length === 1 ? kinds[0].id : 0 }, find: "" });
    }

    add() {
        const { name, ticket } = this.page.adding;
        return this.send("door_add", [this.event.id, name, ticket], (guest) => {
            this.page.adding.name = "";
            this.say(_t("%s is in", guest.name), { id: guest.id });
        });
    }

    /** What just happened, at the bottom of the page, with a way back. */
    say(text, back = null) {
        browser.clearTimeout(this.quiet);
        this.page.last = { text, back };
        this.quiet = browser.setTimeout(() => (this.page.last = null), 10000);
    }
}
registry.category("actions").add("bridge_events.door", Door);
