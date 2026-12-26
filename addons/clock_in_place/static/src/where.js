// Where this device is, as exactly as it can say within a few seconds, and what to do if it can't. Also loaded by Odoo's kiosk.
import { _t } from "@web/core/l10n/translation";

const GOOD = 40; // meters. No need to wait for anything better
const PATIENCE = 8000; // milliseconds to wait for that, once there is a first rough answer

/** { latitude, longitude, accuracy }, or { problem }: "insecure", "none", "denied" or "unknown". */
export function whereAmI() {
    if (!window.isSecureContext) {
        return Promise.resolve({ problem: "insecure" }); // browsers only tell pages with https, and localhost
    }
    if (!navigator.geolocation) {
        return Promise.resolve({ problem: "none" });
    }
    return new Promise((resolve) => {
        let best, timer, watch;
        const finish = (answer) => {
            navigator.geolocation.clearWatch(watch);
            clearTimeout(timer);
            resolve(answer);
        };
        // The first answer of a phone is often a rough one, and gets better within seconds.
        watch = navigator.geolocation.watchPosition(
            ({ coords: { latitude, longitude, accuracy } }) => {
                if (!best || accuracy < best.accuracy) {
                    best = { latitude, longitude, accuracy };
                }
                if (best.accuracy <= GOOD) {
                    finish(best);
                } else {
                    timer ||= setTimeout(() => finish(best), PATIENCE);
                }
            },
            ({ code }) => finish(best || { problem: code === 1 ? "denied" : "unknown" }),
            { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 }
        );
    });
}

/** Why the server said no: { why, far, place, sure }. Undefined if it was something else. */
export function whyNot(error) {
    const { clock_why: why, clock_far: far, clock_place: place, clock_sure: sure } = error?.data?.context || {};
    return why && { why, far, place, sure };
}

/** Which device somebody holds: "iphone", "android" or "computer". An iPad says that it is a Mac, but no Mac has a touch screen. */
export function device({ userAgent, maxTouchPoints } = navigator) {
    if (/iPhone|iPad/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1)) {
        return "iphone";
    }
    return /Android/.test(userAgent) ? "android" : "computer";
}

/** How to let the browser know where it is, step by step. */
export function steps(why, kind = device()) {
    const rough = why === "rough";
    return {
        iphone: rough
            ? [_t("Open Settings, then Privacy & Security, then Location Services."), _t("Tap Safari Websites, or the browser you use."), _t("Turn on Precise Location. Come back here and try again.")]
            : [_t("Open Settings, then Privacy & Security, then Location Services, and turn it on."), _t("Tap Safari Websites, or the browser you use. Choose While Using the App, and turn on Precise Location."), _t("Come back here, try again, and tap Allow.")],
        android: rough
            ? [_t("Open Settings, then Location, then App location permissions."), _t("Tap Chrome, or the browser you use."), _t("Turn on Use precise location. Come back here and try again.")]
            : [_t("Swipe down from the top of the screen and turn on Location."), _t("Tap the sign to the left of this page's address, then Permissions, and allow Location."), _t("Come back here and try again.")],
        computer: rough
            ? [_t("A computer often only knows the part of town it is in."), _t("Use your phone, or the tablet at work.")]
            : [_t("Click the sign to the left of this page's address and allow Location."), _t("Try again. If it still doesn't work, use your phone or the tablet at work.")],
    }[kind];
}
