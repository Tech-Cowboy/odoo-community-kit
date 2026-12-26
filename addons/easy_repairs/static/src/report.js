import { Component, onWillDestroy, proxy, signal, t, useProps } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { hasTouch } from "@web/core/browser/feature_detection";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { smallPhoto } from "./photo";
import { names, since, thingPhoto } from "./words";

const DRAFT = "easy_repairs.draft";
const EMPTY = { find: "", found: [], text: "", urgent: false, photo: "", missing: false, busy: false, sent: null };

// What is it about, what is wrong, a photo, can it wait. Only the line about what is wrong has to be filled in.
export class ReportForm extends Component {
    static template = "easy_repairs.ReportForm";
    props = useProps({ thing: t.any().optional(), send: t.function() });
    textRef = signal.ref();

    setup() {
        this.orm = useService("orm");
        this.since = since;
        this.names = names;
        this.thingPhoto = thingPhoto;
        this.touch = hasTouch();
        // Some phones close the page while the camera is open. What was written is there again when they come back.
        const draft = JSON.parse(browser.sessionStorage.getItem(DRAFT) || "{}");
        const { thing } = this.props;
        this.state = proxy({ ...EMPTY, thing: thing?.id ? thing : null, unknown: thing?.id === false, ...draft });
        this.search = useDebounced(async () => {
            const { find } = this.state;
            const found = find.trim() ? await this.orm.silent.call("maintenance.request", "easy_things", [find]) : [];
            this.state.found = find === this.state.find ? found : this.state.found; // not the answer to what was typed before
        }, 200);
        onWillDestroy(() => browser.sessionStorage.removeItem(DRAFT));
    }

    write(values) {
        Object.assign(this.state, { missing: false, ...values });
        const { text, find, urgent } = this.state;
        browser.sessionStorage.setItem(DRAFT, JSON.stringify({ text, find, urgent }));
    }

    // ---- what it is about: something from the list, or in words what is not on it ------------------------------------------------------------

    onFind(ev) {
        this.write({ find: ev.target.value });
        this.search();
    }
    async choose(thing) {
        this.write({ find: "", found: [], unknown: false, thing });
        Object.assign(this.state, { thing: await this.orm.call("maintenance.request", "easy_thing", [thing.id]) });
    }
    somethingElse() {
        this.write({ thing: null });
    }

    // ---- the photo ---------------------------------------------------------------------------------------------------------------------------

    async onPhoto(ev) {
        const [file] = ev.target.files;
        ev.target.value = ""; // so that the same picture can be chosen again
        if (file) {
            this.state.photo = await smallPhoto(file);
        }
    }

    // ---- send --------------------------------------------------------------------------------------------------------------------------------

    async onSend() {
        const { text, thing, find, urgent, photo, busy } = this.state;
        if (busy) {
            return;
        }
        if (!text.trim()) {
            this.state.missing = true;
            return this.textRef()?.focus();
        }
        this.state.busy = true;
        try {
            const about = { thing: thing?.id || false, about: find, urgent, photo: photo.split(",")[1] || false };
            const sent = await this.props.send("easy_report", [text], about);
            if (sent) {
                Object.assign(this.state, { ...EMPTY, thing: null, unknown: false, sent });
                browser.sessionStorage.removeItem(DRAFT);
            }
        } finally {
            this.state.busy = false;
        }
    }
    another() {
        this.state.sent = null;
    }
}
