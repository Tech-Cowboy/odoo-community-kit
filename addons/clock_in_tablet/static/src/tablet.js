// The tablet at the wall: tap your name, tap the button, done. One page without a login, for people with wet hands and no phone.
//
//   names    everybody with a picture, who is in now, and letters to find yourself
//   person   one big button, and the PIN if they have one
//   late     the clock still runs since yesterday: when did you leave?
//   done     hello or goodbye. Goes back to the names by itself
import { Component, onWillDestroy, proxy, t, useProps, whenReady } from "@odoo/owl";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, rpc } from "@web/core/network/rpc";
import { mountComponent } from "@web/env";

const { DateTime, Settings } = luxon;
const FEW = 8; // people who find themselves without letters
const LONG = 14; // hours after which a running clock was most likely forgotten
const IDLE = 25; // seconds until somebody who walked away is forgotten
const OLD = 12; // hours after which an idle page loads itself again, to get what is new

const short = (moment) => moment.toLocaleString(DateTime.TIME_SIMPLE);
const plain = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toUpperCase(); // É is found under E
const words = (name) => plain(name).split(/[\s-]+/);

class WallClock extends Component {
    static template = "clock_in_tablet.WallClock";
    props = useProps({ now: t.function() });

    setup() {
        this.state = proxy({ now: this.props.now() });
        const timer = setInterval(() => (this.state.now = this.props.now()), 1000);
        onWillDestroy(() => clearInterval(timer));
    }
    get time() {
        return short(this.state.now);
    }
    get day() {
        return this.state.now.toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }
}

export class Tablet extends Component {
    static template = "clock_in_tablet.Tablet";
    static components = { WallClock };
    props = useProps({ info: t.object() });

    setup() {
        this.state = proxy({ view: "names", people: null, letters: "", onlyIn: false, person: null, pin: "", wrong: "", busy: false, online: true, awake: true, gone: !this.props.info.ready, left: null, answer: null });
        this.now = () => DateTime.now().plus(this.off || 0); // by the clock of the server, not of the tablet
        this.opened = DateTime.now();
        this.load();
        this.stayAwake();
        const again = () => document.visibilityState === "visible" && (this.stayAwake(), this.load());
        document.addEventListener("visibilitychange", again);
        window.addEventListener("online", again);
        window.addEventListener("offline", () => (this.state.online = false));
    }

    // ------------------------------------------------------------ the server
    async load() {
        clearTimeout(this.next);
        try {
            const { gone, now, people } = await rpc("/clock/tablet/people", {}, { silent: true });
            Object.assign(this.state, { gone: Boolean(gone), online: true });
            if (!gone) {
                this.off = deserializeDateTime(now).diff(DateTime.now());
                this.state.people = people;
            }
            if (this.state.view === "names" && DateTime.now().diff(this.opened, "hours").hours > OLD) {
                return window.location.reload();
            }
        } catch {
            this.state.online = false;
        }
        this.next = setTimeout(() => this.load(), this.state.online ? 20000 : 4000);
    }
    /** What somebody pressed. Nothing happens twice: the server knows what the button said. */
    async send(route, values, then) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.wait(IDLE);
        try {
            const answer = await rpc(`/clock/tablet/${route}`, { person: this.state.person.id, pin: this.state.pin, ...values }, { silent: true });
            if (answer.wrong) {
                Object.assign(this.state, { wrong: answer.wrong, pin: "" });
            } else {
                then(answer);
                this.load();
            }
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                this.state.online = false;
                this.load();
            } else {
                this.state.wrong = error.data?.message || _t("That didn't work. Please try again.");
            }
        } finally {
            this.state.busy = false;
        }
    }

    // ------------------------------------------------------------ who is it?
    get found() {
        const { people, letters, onlyIn } = this.state;
        const start = (words) => words.startsWith(letters);
        const found = (people || []).filter(({ name, since }) => (!onlyIn || since) && words(name).some(start));
        return found.sort((a, b) => start(words(b.name)[0]) - start(words(a.name)[0])); // first names first, everything else stays in order
    }
    /** Only letters that lead to somebody. After the first one, those that can follow. */
    get letters() {
        const { people, letters } = this.state;
        const next = (people || []).flatMap(({ name }) => words(name)).filter((word) => word.startsWith(letters)).map((word) => word[letters.length]);
        return [...new Set(next.filter(Boolean))].sort();
    }
    get many() {
        return (this.state.people || []).length > FEW;
    }
    get countIn() {
        return (this.state.people || []).filter(({ since }) => since).length;
    }
    first(name) {
        return name.split(" ")[0];
    }
    rest(name) {
        return name.split(" ").slice(1).join(" ");
    }
    letter(letter) {
        this.state.letters += letter;
        this.wait(IDLE);
    }
    sinceText({ since }) {
        const start = deserializeDateTime(since);
        return start.hasSame(this.now(), "day") ? _t("In since %s", short(start)) : _t("In since %(day)s, %(time)s", { day: start.toLocaleString({ weekday: "short" }), time: short(start) });
    }

    choose(person) {
        Object.assign(this.state, { view: "person", person, pin: "", wrong: "", answer: null });
        this.wait(IDLE);
    }
    back() {
        clearTimeout(this.timer);
        Object.assign(this.state, { view: "names", person: null, pin: "", wrong: "", letters: "", onlyIn: false, answer: null });
    }
    wait(seconds) {
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.back(), seconds * 1000);
    }

    // ------------------------------------------------------------ in and out
    get forgot() {
        const { since } = this.state.person;
        return since && this.now().diff(deserializeDateTime(since), "hours").hours > LONG;
    }
    key(digit) {
        this.state.wrong = "";
        this.state.pin = digit === "back" ? this.state.pin.slice(0, -1) : (this.state.pin + digit).slice(0, 12);
        this.wait(IDLE);
    }
    get ready() {
        return this.state.online && !this.state.busy && (!this.state.person.pin || this.state.pin);
    }
    press(want) {
        return this.send("press", { want }, (answer) => this.done(answer.since ? "in" : "out", answer));
    }
    done(kind, answer) {
        Object.assign(this.state, { view: "done", wrong: "", answer: { ...answer, kind } });
        if (kind !== "said") {
            this.state.pin = "";
        }
        this.wait(this.stay);
    }
    /** How long the last page stays. Longer if there is something to read. */
    get stay() {
        const { kind, news } = this.state.answer;
        return kind === "said" ? IDLE : this.props.info.stay + 5 * (news || []).length;
    }

    // ------------------------------------------------------------ forgot to clock out
    late() {
        const start = deserializeDateTime(this.state.person.since);
        const usual = start.plus({ hours: 8 });
        this.state.left = usual.set({ minute: Math.round(usual.minute / 15) * 15, second: 0 });
        this.state.view = "late";
        this.wait(IDLE);
    }
    shift(minutes) {
        const next = this.state.left.plus({ minutes });
        if (next > deserializeDateTime(this.state.person.since) && next < this.now()) {
            this.state.left = next;
        }
        this.wait(IDLE);
    }
    get leftDay() {
        return this.state.left.toLocaleString({ weekday: "long" });
    }
    get leftTime() {
        return short(this.state.left);
    }
    sayLeft() {
        return this.send("left", { left: serializeDateTime(this.state.left) }, (answer) => this.done("said", answer));
    }

    // ------------------------------------------------------------ hello and goodbye
    get title() {
        const { kind, name } = this.state.answer;
        return { in: _t("Hello, %s", this.first(name)), out: _t("Goodbye, %s", this.first(name)), said: _t("Thank you, %s", this.first(name)) }[kind];
    }
    get lines() {
        const { kind, since, until, minutes, manager } = this.state.answer;
        const hours = _t("%(hours)s h %(minutes)s min", { hours: Math.floor(minutes / 60), minutes: minutes % 60 });
        return {
            in: () => [_t("You're in since"), short(deserializeDateTime(since))],
            out: () => [_t("Out at %s. Today:", short(deserializeDateTime(until))), hours],
            said: () => [manager ? _t("%s has a look, then it counts.", manager) : _t("A manager has a look, then it counts."), ""],
        }[kind]();
    }

    /** What a manager answered since they said when they came or left. */
    get news() {
        return (this.state.answer.news || []).map(({ yes, who, when }) => ({ yes, text: yes ? _t("%(who)s agreed: %(when)s counts.", { who, when }) : _t("%(who)s didn't agree to %(when)s. Please talk to each other.", { who, when }) }));
    }

    // ------------------------------------------------------------ the tablet itself
    /** The screen stays on as long as the page is open. Needs https, like the location on phones. */
    async stayAwake() {
        try {
            await navigator.wakeLock.request("screen");
            this.state.awake = true;
        } catch {
            this.state.awake = false;
        }
    }
    get canFill() {
        return document.fullscreenEnabled && !document.fullscreenElement;
    }
    fill() {
        return document.documentElement.requestFullscreen();
    }
}

export async function start(info) {
    await whenReady();
    Settings.defaultLocale = info.lang;
    Settings.defaultZone = info.tz; // the clock on that wall, whatever the tablet thinks
    await mountComponent(Tablet, document.body, { name: "Tablet at the wall", props: { info } });
}
