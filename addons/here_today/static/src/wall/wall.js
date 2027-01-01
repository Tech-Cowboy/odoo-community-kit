// The screen on the wall: first names, as big as they fit, so that everybody in the room can read them. No login and no buttons.
import { Component, onMounted, onPatched, onWillDestroy, proxy, signal, t, useProps, whenReady } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { mountComponent } from "@web/env";
import { groups, keepAsking } from "../groups";

const { DateTime, Settings } = luxon;
const EVERY = 10; // seconds
const RELOAD = 12; // hours after which the page loads itself again, to get what is new

export class Wall extends Component {
    static template = "here_today.Wall";
    props = useProps({ info: t.object() });
    main = signal.ref();
    side = signal.ref();

    setup() {
        this.state = proxy({ people: null, gone: false, online: true, now: DateTime.now().toMillis() });
        this.opened = DateTime.now();
        this.load();
        this.stayAwake();
        const stop = keepAsking(() => this.load(), EVERY);
        const timer = setInterval(() => (this.state.now = DateTime.now().plus(this.off || 0).toMillis()), 1000);
        const fit = () => this.fit();
        window.addEventListener("resize", fit);
        onMounted(fit);
        document.fonts?.ready.then(() => this.fit(true)); // the letters can still get a little wider when their font arrives
        onPatched(fit);
        onWillDestroy(() => (stop(), clearInterval(timer), window.removeEventListener("resize", fit)));
    }

    async load() {
        try {
            const { gone, now, people } = await rpc(`/here/${this.props.info.key}/now`, {}, { silent: true });
            this.state.online = true;
            this.state.gone = Boolean(gone);
            if (!gone) {
                this.off = DateTime.fromISO(now).diff(DateTime.now());
                if (JSON.stringify(people) !== JSON.stringify(this.state.people)) {
                    this.state.people = people;
                }
            }
            if (DateTime.now().diff(this.opened, "hours").hours > RELOAD) {
                window.location.reload();
            }
        } catch {
            this.state.online = false;
        }
    }
    /** A screen that shows this all day must not go to sleep. Needs https. Without it, the settings of the screen have to do it. */
    async stayAwake() {
        try {
            await navigator.wakeLock.request("screen");
        } catch {
            return;
        }
    }

    get time() {
        return DateTime.fromMillis(this.state.now).toLocaleString(DateTime.TIME_SIMPLE);
    }
    get day() {
        return DateTime.fromMillis(this.state.now).toLocaleString({ weekday: "long", month: "long", day: "numeric" });
    }
    get here() {
        return groups(this.state.people, ["here", "break"], ["here"]);
    }
    get others() {
        return groups(this.state.people, ["expected", "off", "gone"]);
    }

    /** The largest letters with which everything still fits on the screen. Only counted again when something has changed. */
    fit(again = false) {
        for (const [box, most] of [[this.main(), 0.2], [this.side(), 0.075]]) {
            const key = box && `${box.clientWidth} ${box.clientHeight} ${box.textContent}`;
            if (!box || (box.dataset.fit === key && !again)) {
                continue;
            }
            let [small, large] = [12, window.innerHeight * most];
            for (let i = 0; i < 9; i++) {
                const size = (small + large) / 2;
                box.style.fontSize = `${size}px`;
                [small, large] = box.scrollHeight > box.clientHeight + 1 || box.scrollWidth > box.clientWidth + 1 ? [small, size] : [size, large];
            }
            box.style.fontSize = `${Math.floor(small)}px`;
            box.dataset.fit = key;
        }
    }
}

export async function start(info) {
    await whenReady();
    Settings.defaultLocale = info.lang;
    Settings.defaultZone = info.tz; // the clock on that wall, whatever the screen thinks
    await mountComponent(Wall, document.body, { name: "Who is here", props: { info } });
}
