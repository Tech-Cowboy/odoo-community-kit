// What the page and the screen on the wall have in common.
import { _t } from "@web/core/l10n/translation";

const NAMES = {
    here: () => _t("Here now"), break: () => _t("On a break"), late: () => _t("Late"), missed: () => _t("Didn't clock in"), expected: () => _t("Not here yet"),
    long: () => _t("Clock still running"), off: () => _t("Off today"), gone: () => _t("Gone home"),
};

/** The people in their groups, in that order. Groups with nobody in them are left out, apart from those in "always". */
export function groups(people, keys, always = []) {
    return keys.map((key) => ({ key, name: NAMES[key](), people: people.filter(({ state }) => state === key) })).filter(({ key, people }) => people.length || always.includes(key));
}

/** Asks again every few seconds as long as somebody can see the page, and at once when they look at it again. Returns how to stop. */
export function keepAsking(load, seconds) {
    let timer = null;
    let stopped = false;
    const next = async () => {
        clearTimeout(timer);
        if (document.visibilityState === "visible") {
            await load();
        }
        if (!stopped) {
            clearTimeout(timer);
            timer = setTimeout(next, seconds * 1000);
        }
    };
    const seen = () => document.visibilityState === "visible" && next();
    document.addEventListener("visibilitychange", seen);
    window.addEventListener("online", seen);
    timer = setTimeout(next, seconds * 1000);
    return () => {
        stopped = true;
        clearTimeout(timer);
        document.removeEventListener("visibilitychange", seen);
        window.removeEventListener("online", seen);
    };
}
