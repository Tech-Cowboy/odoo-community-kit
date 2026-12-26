// The camera at the door. The answer comes in a color, with a sign and a sound, so that nobody has to read to know whether somebody may come in.
import { Component, onWillDestroy, proxy, t, useProps, xml } from "@odoo/owl";
import { BarcodeVideoScanner, isBarcodeScannerSupported } from "@web/core/barcode/barcode_video_scanner";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { arrival, dayName, details, timeRange } from "./words";

const STILL_THERE = 4000; // milliseconds in which the same code counts as the same ticket, still in front of the camera
const NEXT = 3000; // how long "Come in" stays

const ANSWERS = {
    good: { title: _t("Come in"), icon: "check" },
    how_many: { title: _t("How many are here?"), icon: "group" },
    already: { title: _t("Already here"), icon: "history" },
    other: { title: _t("For another event"), icon: "event_upcoming" },
    unpaid: { title: _t("Not paid yet"), icon: "payments" },
    cancelled: { title: _t("Cancelled"), icon: "block" },
    unknown: { title: _t("We don't know this ticket"), icon: "question_mark" },
    lost: { title: _t("No connection"), icon: "warning" },
};

/** Odoo's own scanner looks for a bar code, in a wide strip. The code on a ticket is a square, so this one looks at the whole picture. */
class WholePicture extends Component {
    static template = xml`<t t-call-slot="default"/>`;
    props = useProps({ onResize: t.function(), isReady: t.boolean(), slots: t.object() });
}
class Camera extends BarcodeVideoScanner {
    static components = { CropOverlay: WholePicture };
}

export class Scanner extends Component {
    static template = "bridge_events.Scanner";
    static components = { Camera };
    props = useProps({ event: t.object(), close: t.function(), changed: t.function() });

    setup() {
        this.orm = useService("orm");
        this.words = { arrival, dayName, details, timeRange };
        this.answers = ANSWERS;
        const camera = isBarcodeScannerSupported();
        this.page = proxy({ said: null, busy: false, trouble: camera ? "" : _t("The camera needs a secure address, one that starts with https.") });
        this.code = "";
        this.seen = 0;
        this.sound = new AudioContext(); // allowed because somebody has just tapped "Scan tickets"
        this.awake = navigator.wakeLock?.request("screen").catch(() => {}); // or the phone goes dark between two guests
        onWillDestroy(() => {
            browser.clearTimeout(this.timer);
            this.sound.close();
            this.awake?.then((lock) => lock?.release());
        });
    }

    async onCode(code) {
        const same = code === this.code && Date.now() - this.seen < STILL_THERE;
        if (same || this.page.busy || this.page.said?.answer === "how_many") {
            this.seen = same ? Date.now() : this.seen;
            return;
        }
        this.code = code;
        this.show(await this.ask("door_scan", [code, this.props.event.id]));
        this.seen = Date.now();
    }

    /** What Odoo says, or that it can't be reached. */
    async ask(method, args) {
        this.page.busy = true;
        try {
            return await this.orm.call("door.guest", method, args);
        } catch (error) {
            if (!(error instanceof ConnectionLostError)) {
                throw error;
            }
            this.code = ""; // so the same ticket is tried again, for as long as it is there
            return { answer: "lost" };
        } finally {
            this.page.busy = false;
        }
    }

    get title() {
        const { answer, event } = this.page.said;
        return answer === "other" && event.name === this.props.event.name ? _t("For another time") : ANSWERS[answer].title;
    }

    show(said) {
        browser.clearTimeout(this.timer);
        const still = said.answer === "lost" && this.page.said?.answer === "lost"; // tried again, and still no connection. One sound is enough.
        this.page.said = said;
        if (!still) {
            this.play(said.answer === "good");
        }
        if (said.answer === "good") {
            this.timer = browser.setTimeout(() => this.next(), NEXT);
            this.props.changed();
        }
    }

    next() {
        browser.clearTimeout(this.timer);
        this.page.said = null;
    }

    async letIn(count) {
        this.show(await this.ask("door_let_in", [[this.page.said.guest.id], count]));
    }

    /** The ticket is fine, but for something else today. Whoever stands at the door decides. */
    letInAnyway() {
        const { guest } = this.page.said;
        if (guest.seats - guest.inside > 1) {
            this.page.said = { answer: "how_many", guest };
        } else {
            return this.letIn(1);
        }
    }

    async takeBack() {
        const { guest, count } = this.page.said;
        const lost = await this.ask("door_take_back", [[guest.id], count]); // nothing comes back when it worked
        if (lost) {
            this.show(lost);
        } else { // the ticket may still be in front of the camera. It stays known, or it would let the same guest in again.
            this.next();
            this.props.changed();
        }
    }

    /** Two notes that go up, or a long low one. And a phone that can, shakes. */
    play(good) {
        for (const [pitch, start, length] of good ? [[660, 0, 0.1], [990, 0.11, 0.18]] : [[165, 0, 0.4]]) {
            const [tone, volume, now] = [this.sound.createOscillator(), this.sound.createGain(), this.sound.currentTime + start];
            tone.type = good ? "sine" : "square";
            tone.frequency.value = pitch;
            volume.gain.setValueAtTime(good ? 0.3 : 0.12, now);
            volume.gain.exponentialRampToValueAtTime(0.001, now + length);
            tone.connect(volume).connect(this.sound.destination);
            tone.start(now);
            tone.stop(now + length);
        }
        navigator.vibrate?.(good ? 80 : [90, 60, 90]);
    }
}
